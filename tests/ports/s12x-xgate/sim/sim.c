/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.c - register-level models for the host tests of the S12X port: the S12SCIV5 serial interface (the registers and flags the port touches:
 * SCIBDH/BDL/CR1, SCIASR1/ACR1/ACR2, SCICR2, SCISR1/SR2, SCIDRL, with the flag-clearing rule, break detect, bit-error detect, framing, overrun and
 * the transmitter's break and byte timing), the PIT's channel 0, the XGATE's channel/interrupt routing with its software trigger and the CPU leg
 * (SIF), and the CPU's hand-off interrupt. They sit on the bench's virtual bus through the hook of tests/bench/vbus_ext.h, so the bench's scenarios,
 * scripted nodes and faults run unchanged against the port's real engine.
 *
 * Written from the MC9S12XE reference manual (chapter 20 SCI, 17 PIT, 10 XGATE, 6 INT, 1 device overview) as DESIGN.md cites it.
 * What it models and what it does not is listed in tests/ports/s12x-xgate/README.md.
 *
 * Two checks run all the time (a violation prints a line and stops the run with status 3):
 *   ownership  - the engine never writes a field the CPU side owns and the CPU side never writes one the engine owns (linp_shared.h tags),
 *                compared at every XGATE thread boundary;
 *   register   - the CPU side never touches an SCI register at run time (DESIGN.md 3.1: only the engine does), counted per SCI.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>

#include "lin.h"
#include "vbus.h"
#include "vbus_ext.h"

#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_host.h"
#include "linp_diag.h"
#include "sim.h"


#define NSCI 3U
#define CHANNELS 128U

/* the SCI register blocks (RM appendix E) */
static const unsigned sci_base[NSCI] = { 0x00C8U, 0x00D0U, 0x00B8U };
static const unsigned sci_chan[NSCI] = { LINP_CH_SCI0, LINP_CH_SCI1, LINP_CH_SCI2 };

typedef struct
{
    int used;
    unsigned sci;
    /* registers */
    linp_u8 bdh;
    linp_u8 bdl;
    linp_u8 cr1;
    linp_u8 cr2;
    linp_u8 sr2;
    linp_u8 acr1;
    linp_u8 acr2;
    linp_u8 asr1;
    linp_u8 sr1;
    linp_u8 rxdata;
    linp_u8 sr1_seen;              /* flags present when SCISR1 was last read: the next read of SCIDRL clears them */
    int berr_block;                /* BERRIF set: no transmission until it is cleared (RM 20.4.5.5) */
    int sbk_active;
    vb_time_t sbk_t0;
    vb_time_t tx_end;              /* the transmitter is busy until */
    unsigned long cpu_reg_access;  /* register accesses made while the CPU side was running (must stay 0 after setup) */
    unsigned long n_tx;
    unsigned long n_rx;
    unsigned long n_lost;          /* bytes lost to overrun */
} sci_t;

static sci_t scis[NSCI];

static struct
{
    int routed[CHANNELS];
    int xge;
    int xgie;
    unsigned long addr_skew;
    unsigned xgprio;
    unsigned long pit_load;
    int pit_on;
    int pit_inte;
    int pit_ptf;
    unsigned long pit_acc_ns;
    int swt;
    linp_u16 xgif[CHANNELS / 16U];
    int xg_sched;
    int cpu_sched;
    int in_xg;
    int cur_ch;
    int irq_off;
    vb_time_t cpu_busy_until;
    sim_config_t cfg;
    void (*testpoint)(unsigned n);
    unsigned long xg_runs[CHANNELS];
    unsigned long cpu_isr_runs[CHANNELS];
    unsigned long unrouted_irq;
    unsigned long irq_seen[CHANNELS];
    int force_unrouted[CHANNELS];
    unsigned long ownership_checks;
    int own_valid;
    unsigned char own_cpu[NSCI][sizeof(linp_inst_t)];
    unsigned char own_xg[NSCI][sizeof(linp_inst_t)];
    unsigned long max_xg_loop;
} sim;

static linp_inst_t *inst_of(unsigned sci)
{
#if LINP_SCI0_ENABLED
    if (sci == 0U)
    {
        return &linp_sci0;
    }
#endif
#if LINP_SCI1_ENABLED
    if (sci == 1U)
    {
        return &linp_sci1;
    }
#endif
#if LINP_SCI2_ENABLED
    if (sci == 2U)
    {
        return &linp_sci2;
    }
#endif
    return NULL;
}

static unsigned long long bit_ns(void)
{
    return (unsigned long long)vb_ext_bit_ns();
}

static void fail(const char *what)
{
    printf("SIM VIOLATION: %s\n", what);
    fflush(stdout);
    exit(3);
}

/* ---- configuration ---------------------------------------------------------------------------------------------------------------- */
static void cfg_defaults(void)
{
    memset(&sim.cfg, 0, sizeof(sim.cfg));
    sim.cfg.xg_latency_ns = 0ULL;
    sim.cfg.cpu_latency_ns = 0ULL;
    sim.cfg.phys_bus_hz = LINP_BUS_HZ;
    sim.cfg.check_ownership = 1;
    sim.cfg.pit_period_pct = 100U;
}

sim_config_t *sim_config(void)
{
    return &sim.cfg;
}

static void env_overrides(void)
{
    const char *v;

    v = getenv("LINP_SIM_XG_LAT_NS");
    if ((v != NULL) && (v[0] != '\0'))
    {
        sim.cfg.xg_latency_ns = (vb_time_t)atol(v);
    }
    v = getenv("LINP_SIM_CPU_LAT_NS");
    if ((v != NULL) && (v[0] != '\0'))
    {
        sim.cfg.cpu_latency_ns = (vb_time_t)atol(v);
    }
}

/* ---- ownership check -------------------------------------------------------------------------------------------------------------- */
/* The block's owners (linp_shared.h), byte by byte so that the field order may change: the CPU side owns [cmd_head .. cmd_tail) and cmd[], the engine owns everything from
   cmd_tail on except cmd[]; [0 .. cmd_head) is initialised data that only setup_once writes, before any channel is routed. */
static int in_cmd_ring(size_t off)
{
    return (off >= offsetof(linp_inst_t, cmd)) && (off < offsetof(linp_inst_t, cmd) + sizeof(((linp_inst_t *)0)->cmd));
}

static int owned_by_cpu(size_t off)
{
    return ((off >= offsetof(linp_inst_t, cmd_head)) && (off < offsetof(linp_inst_t, cmd_tail))) || in_cmd_ring(off);
}

static int owned_by_engine(size_t off)
{
    return (off >= offsetof(linp_inst_t, cmd_tail)) && !in_cmd_ring(off);
}

typedef struct
{
    size_t off;
    const char *name;
} field_name_t;

#define FIELD(f) { offsetof(linp_inst_t, f), #f }
static const char *field_at(size_t off)
{
    static const field_name_t fields[] = {
        FIELD(base), FIELD(sci), FIELD(slot), FIELD(cmd_head), FIELD(evt_tail), FIELD(epoch), FIELD(pad_c), FIELD(cmd_tail), FIELD(evt_head), FIELD(mode),
        FIELD(activity), FIELD(rx_cnt), FIELD(ep), FIELD(fseq), FIELD(id), FIELD(pid), FIELD(n), FIELD(k), FIELD(hid), FIELD(fresh), FIELD(hsleep),
        FIELD(t_pid), FIELD(cmd_seen), FIELD(pend), FIELD(txb), FIELD(cnt), FIELD(cmd), FIELD(evt)
    };
    const char *best = "?";
    size_t best_off = 0U;
    size_t i;

    for (i = 0U; i < sizeof(fields) / sizeof(fields[0]); i++)
    {
        if ((fields[i].off <= off) && (fields[i].off >= best_off))
        {
            best = fields[i].name;
            best_off = fields[i].off;
        }
    }
    return best;
}

static void snapshot(unsigned char (*dst)[sizeof(linp_inst_t)], int cpu_region)
{
    unsigned s;

    for (s = 0U; s < NSCI; s++)
    {
        linp_inst_t *p = inst_of(s);

        if (p != NULL)
        {
            size_t i;

            for (i = 0U; i < sizeof(linp_inst_t); i++)
            {
                if (cpu_region ? owned_by_cpu(i) : owned_by_engine(i))
                {
                    dst[s][i] = ((const unsigned char *)p)[i];
                }
            }
        }
    }
}

static void compare(unsigned char (*snap)[sizeof(linp_inst_t)], int cpu_region, const char *who)
{
    unsigned s;

    for (s = 0U; s < NSCI; s++)
    {
        linp_inst_t *p = inst_of(s);

        if (p != NULL)
        {
            size_t i;

            for (i = 0U; i < sizeof(linp_inst_t); i++)
            {
                if ((cpu_region ? owned_by_cpu(i) : owned_by_engine(i)) && (((const unsigned char *)p)[i] != snap[s][i]))
                {
                    char buf[160];

                    snprintf(buf, sizeof(buf), "single writer: %s wrote %s of SCI%u (byte offset %u)", who, field_at(i), s, (unsigned)i);
                    fail(buf);
                }
            }
        }
    }
}

/* ---- interrupt levels and the XGATE/CPU legs ---------------------------------------------------------------------------------------- */
static int sci_line(const sci_t *s)
{
    return (((s->cr2 & LINP_CR2_RIE) != 0U) && ((s->sr1 & (LINP_SR1_RDRF | LINP_SR1_OR)) != 0U)) ||
           (((s->cr2 & LINP_CR2_TIE) != 0U) && ((s->sr1 & LINP_SR1_TDRE) != 0U)) ||
           (((s->cr2 & LINP_CR2_TCIE) != 0U) && ((s->sr1 & LINP_SR1_TC) != 0U)) ||
           (((s->cr2 & LINP_CR2_ILIE) != 0U) && ((s->sr1 & LINP_SR1_IDLE) != 0U)) ||
           (((s->acr1 & LINP_ACR1_BKDIE) != 0U) && ((s->asr1 & LINP_ASR1_BKDIF) != 0U)) ||
           (((s->acr1 & LINP_ACR1_BERRIE) != 0U) && ((s->asr1 & LINP_ASR1_BERRIF) != 0U)) ||
           (((s->acr1 & 0x80U) != 0U) && ((s->asr1 & LINP_ASR1_RXEDGIF) != 0U));
}

/* The level of a channel's request line (before routing). */
static int channel_level(unsigned ch)
{
    unsigned s;

    for (s = 0U; s < NSCI; s++)
    {
        if (sci_chan[s] == ch)
        {
            return scis[s].used && sci_line(&scis[s]);
        }
    }
    if (ch == LINP_CH_PIT0)
    {
        return sim.pit_ptf && sim.pit_inte;
    }
    if (ch == LINP_CH_SWT0)
    {
        return sim.swt;
    }
    return 0;
}

static void xg_dispatch(void *ctx, unsigned a, unsigned long long b);
static void cpu_dispatch(void *ctx, unsigned a, unsigned long long b);

static void update_requests(void)
{
    unsigned ch;
    int any = 0;

    for (ch = 0U; ch < CHANNELS; ch++)
    {
        if (channel_level(ch))
        {
            if (sim.routed[ch] && sim.xge)
            {
                any = 1;
            }
            else if (!sim.routed[ch])
            {
                sim.unrouted_irq++;
                sim.irq_seen[ch]++;
            }
        }
    }
    if (any && !sim.xg_sched)
    {
        sim.xg_sched = 1;
        vb_ext_at(vb_now_ns() + sim.cfg.xg_latency_ns, xg_dispatch, NULL, 0U, 0ULL);
    }
}

/* The firmware's two vector tables, as INTEGRATION.md section 3 gives them: the XGATE's (channel -> thread entry, the `xgate.cxgate` of the firmware) and the CPU's
   (channel -> service routine of the XGATE-to-CPU leg, in the application's interrupt table). The models reach the port's engine and CPU side only through them, so the thread entries and the
   service routines of src/linp_xgate_threads.c and src/linp_isr_s12x.c are what every scenario runs. A request for a channel the table does not name is the XGATE's
   software error (the hardware would start at a garbage address) and stops the run. */
typedef struct
{
    unsigned ch;
    void (*xg_entry)(int dataptr);
    void (*cpu_isr)(void);
} vector_t;

static const vector_t vectors[] = {
#if LINP_SCI0_ENABLED
    { LINP_CH_SCI0, LINP_xg_sci0, LINP_isr_sci0 },
#endif
#if LINP_SCI1_ENABLED
    { LINP_CH_SCI1, LINP_xg_sci1, LINP_isr_sci1 },
#endif
#if LINP_SCI2_ENABLED
    { LINP_CH_SCI2, LINP_xg_sci2, LINP_isr_sci2 },
#endif
    { LINP_CH_SWT0, LINP_xg_cmd, LINP_isr_swt0 },
    { LINP_CH_PIT0, LINP_xg_tick, LINP_isr_tick },
};

static const vector_t *vector_of(unsigned ch)
{
    size_t i;

    for (i = 0U; i < sizeof(vectors) / sizeof(vectors[0]); i++)
    {
        if (vectors[i].ch == ch)
        {
            return &vectors[i];
        }
    }
    return NULL;
}

static void run_thread(unsigned ch)
{
    const vector_t *v = vector_of(ch);

    sim.xg_runs[ch]++;
    if (v == NULL)
    {
        fail("an XGATE channel is requested that has no entry in the XGATE vector table");
    }
    if (sim.cfg.check_ownership)
    {
        if (sim.own_valid)
        {
            compare(sim.own_xg, 0, "the CPU side");           /* anything changed in the engine's region since it last ran was written by the CPU */
        }
        snapshot(sim.own_cpu, 1);
    }
    sim.in_xg = 1;
    sim.cur_ch = (int)ch;
    v->xg_entry(0);
    sim.in_xg = 0;
    sim.cur_ch = -1;
    if (sim.cfg.check_ownership)
    {
        compare(sim.own_cpu, 1, "the engine");
        snapshot(sim.own_xg, 0);
        sim.own_valid = 1;
        sim.ownership_checks++;
    }
}

static void xg_dispatch(void *ctx, unsigned a, unsigned long long b)
{
    unsigned long loops = 0UL;
    int ran;
    unsigned ch;

    (void)ctx;
    (void)a;
    (void)b;
    sim.xg_sched = 0;
    do
    {
        ran = 0;
        for (ch = CHANNELS; ch-- > 0U;)                          /* the highest vector address wins (RM 6.4.2); all threads run at XGATE priority 1 to completion */
        {
            if (channel_level(ch) && sim.routed[ch] && sim.xge)
            {
                run_thread(ch);
                ran = 1;
                loops++;
                break;
            }
        }
        if (loops > 100000UL)
        {
            fail("an XGATE thread is requested again and again without the request going away (livelock)");
        }
    } while (ran);
    if (loops > sim.max_xg_loop)
    {
        sim.max_xg_loop = loops;
    }
}

/* ---- CPU leg ---------------------------------------------------------------------------------------------------------------------- */
static void cpu_request(void)
{
    vb_time_t t;

    if (sim.cpu_sched)
    {
        return;
    }
    sim.cpu_sched = 1;
    t = vb_now_ns() + sim.cfg.cpu_latency_ns;
    if (t < sim.cpu_busy_until)
    {
        t = sim.cpu_busy_until;
    }
    vb_ext_at(t, cpu_dispatch, NULL, 0U, 0ULL);
}

static int xgif_test(unsigned ch)
{
    return ((sim.xgif[ch >> 4] >> (ch & 15U)) & 1U) != 0U;
}

static void cpu_dispatch(void *ctx, unsigned a, unsigned long long b)
{
    unsigned ch;
    int ran;
    unsigned long loops = 0UL;

    (void)ctx;
    (void)a;
    (void)b;
    sim.cpu_sched = 0;
    if (!sim.xgie)
    {
        return;                                                  /* XGMCTL.XGIE clear: the XGATE's outgoing interrupts are disabled, the flags stay set (RM 6.4.3.1, 10.3.1.1) */
    }
    do
    {
        ran = 0;
        for (ch = CHANNELS; ch-- > 0U;)
        {
            if (xgif_test(ch))
            {
                const vector_t *v = vector_of(ch);

                /* the CPU vector of the channel: the port's service routine clears the flag first, then does its work; a routine that leaves the flag set is requested again */
                sim.cpu_isr_runs[ch]++;
                if (v == NULL)
                {
                    fail("an XGATE-to-CPU interrupt is raised for a channel that has no entry in the CPU vector table");
                }
                v->cpu_isr();
                ran = 1;
                loops++;
                break;
            }
        }
        if (loops > 100000UL)
        {
            fail("the CPU hand-off interrupt is requested again and again (livelock)");
        }
    } while (ran);
    update_requests();
}

void linp_host_notify_cpu(unsigned ch)
{
    (void)ch;
    if (sim.cur_ch < 0)
    {
        fail("SIF outside an XGATE thread");
    }
    sim.xgif[(unsigned)sim.cur_ch >> 4] = (linp_u16)(sim.xgif[(unsigned)sim.cur_ch >> 4] | (1U << ((unsigned)sim.cur_ch & 15U)));
    cpu_request();
}

void linp_host_xgif_clear(unsigned ch)
{
    sim.xgif[ch >> 4] = (linp_u16)(sim.xgif[ch >> 4] & ~(1U << (ch & 15U)));
}

void linp_host_trigger_xgate(void)
{
    sim.swt = 1;
    update_requests();
}

void linp_host_swt_clear(void)
{
    sim.swt = 0;
}

void linp_host_pit_ack(void)
{
    sim.pit_ptf = 0;
}

linp_u8 linp_host_irq_save(void)
{
    linp_u8 old = (linp_u8)sim.irq_off;

    sim.irq_off = 1;
    return old;
}

void linp_host_irq_restore(linp_u8 saved)
{
    sim.irq_off = (int)saved;
}

void linp_host_testpoint(unsigned n)
{
    if (sim.testpoint != NULL)
    {
        sim.testpoint(n);
    }
}

void linp_host_spin(void)
{
    xg_dispatch(NULL, 0U, 0ULL);
}

int linp_host_xgate_running(void)
{
    return sim.xge;
}

int linp_host_xgie(void)
{
    return sim.xgie;
}

unsigned long linp_host_addr_skew(void)
{
    return sim.addr_skew;
}

void linp_host_route(unsigned ch, unsigned rqst, unsigned prio)
{
    (void)prio;
    if ((ch < CHANNELS) && !sim.force_unrouted[ch])
    {
        sim.routed[ch] = (int)rqst;
    }
    update_requests();
}

void linp_host_pit_setup(unsigned long load)
{
    sim.pit_load = load;
    sim.pit_on = 1;
    sim.pit_inte = 1;
    sim.pit_ptf = 0;
    sim.pit_acc_ns = 0UL;
}

unsigned linp_host_xgprio(void)
{
    return sim.xgprio;
}

linp_u16 linp_host_time16(void)
{
    return (linp_u16)((vb_now_ns() * 24ULL) / 1000ULL);
}

unsigned linp_host_fhl(void)
{
    return (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? 1U : 0U;
}

/* the PIT: the bench's 500 us timer calls this; the PIT sets PTF0 every (PITLD + 1) / f_bus, derived from the registers the port programmed */
static void pit_tick(vb_time_t now)
{
    unsigned long long period_ns;

    (void)now;
    if (!sim.pit_on)
    {
        return;
    }
    period_ns = ((unsigned long long)(sim.pit_load + 1UL) * 1000000000ULL) / (unsigned long long)sim.cfg.phys_bus_hz;
    period_ns = (period_ns * sim.cfg.pit_period_pct) / 100ULL;
    sim.pit_acc_ns += (unsigned long)((unsigned long long)TIME_OUT_UNIT_US * 1000ULL);
    while (sim.pit_acc_ns >= period_ns)
    {
        sim.pit_acc_ns -= (unsigned long)period_ns;
        sim.pit_ptf = 1;
    }
    update_requests();
}

/* ---- SCI -------------------------------------------------------------------------------------------------------------------------- */
static sci_t *sci_by_base(unsigned base)
{
    unsigned s;

    for (s = 0U; s < NSCI; s++)
    {
        if (sci_base[s] == base)
        {
            return &scis[s];
        }
    }
    return NULL;
}

static unsigned long sbr_of(const sci_t *s)
{
    return ((unsigned long)(s->bdh & 0x1FU) << 8) | (unsigned long)s->bdl;
}

/* a node whose bit rate is off by more than the receiver can absorb (RM 20.4.6.5: about 3.75 % to 4.6 %) corrupts every byte; 3.5 % is the limit used */
static int baud_ok(const sci_t *s)
{
    unsigned long sbr = sbr_of(s);
    long long actual;
    long long diff;

    if (sbr == 0UL)
    {
        return 0;
    }
    actual = (long long)(sim.cfg.phys_bus_hz / (16UL * sbr));
    diff = actual - 19200LL;
    if (diff < 0)
    {
        diff = -diff;
    }
    return (diff * 1000LL) <= (19200LL * 35LL);
}

static void sci_changed(void)
{
    update_requests();
}

static void set_rx_byte(sci_t *s, linp_u8 v, unsigned flags, int framing_error)
{
    if ((s->sr1 & LINP_SR1_RDRF) != 0U)
    {
        s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_OR);          /* software did not read the data register in time: the new byte is lost (RM 20.3.2.7) */
        s->n_lost++;
    }
    else
    {
        s->rxdata = v;
        s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_RDRF);
        if (framing_error)
        {
            s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_FE);
        }
        s->n_rx++;
    }
    (void)flags;
}

static void sci_on_break(void *ctx, vb_time_t t_start, vb_time_t t_end, int own)
{
    sci_t *s = (sci_t *)ctx;
    unsigned long long dominant_bits = (unsigned long long)(t_end - t_start) / bit_ns();       /* the bus's break plus its delimiter bit */

    (void)own;
    if (((s->cr2 & LINP_CR2_RE) == 0U) || !baud_ok(s))
    {
        return;
    }
    if (dominant_bits < 11ULL)
    {
        /* fewer than 10 dominant bit times: the break detector (RM 20.4.5.3: 10 consecutive zeros for 8-bit frames) does not fire; the SCI reads a byte of zeros with a bad stop bit */
        set_rx_byte(s, 0x00U, 0U, 1);
        sci_changed();
        return;
    }
    if ((s->acr2 & LINP_ACR2_BKDFE) != 0U)
    {
        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BKDIF);
    }
    else
    {
        set_rx_byte(s, 0x00U, 0U, 1);                       /* the break character is a framing error with data 0 (RM 20.4.5.3) */
    }
    sci_changed();
}

static void sci_on_break_lost(void *ctx, vb_time_t t_start, vb_time_t t_end)
{
    sci_t *s = (sci_t *)ctx;

    (void)t_start;
    (void)t_end;
    if ((s->acr2 & (0x06U)) != 0U)
    {
        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BERRIF);
        s->berr_block = 1;
        s->tx_end = vb_now_ns();
    }
    sci_changed();
}

static void sci_on_byte(void *ctx, vb_time_t t_end, linp_u8 wire, unsigned flags, linp_u8 sent, int own, int idx)
{
    sci_t *s = (sci_t *)ctx;
    int mismatch;

    (void)t_end;
    (void)idx;
    if (!baud_ok(s))
    {
        /* every byte of a node at the wrong bit rate arrives as noise with a bad stop bit */
        if ((s->cr2 & LINP_CR2_RE) != 0U)
        {
            set_rx_byte(s, (linp_u8)(wire ^ 0x5AU), 0U, 1);
            sci_changed();
        }
        return;
    }
    mismatch = own && (((flags & VB_EXT_DROPPED) != 0U) || (wire != sent));
    if (own && mismatch && ((s->acr2 & 0x06U) != 0U))
    {
        /* the bit-error detector compared the bit it sent with the bit it read at the sample point: transmission aborted (RM 20.4.5.5) */
        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BERRIF);
        s->berr_block = 1;
        s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_TDRE | LINP_SR1_TC);
    }
    if ((flags & VB_EXT_DROPPED) != 0U)
    {
        sci_changed();
        return;
    }
    if ((s->cr2 & LINP_CR2_RE) != 0U)
    {
        if ((flags & VB_EXT_OVERRUN) != 0U)
        {
            s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_OR);
            s->n_lost++;
        }
        else
        {
            set_rx_byte(s, wire, flags, ((flags & VB_EXT_FRAMING) != 0U));
        }
    }
    sci_changed();
}

typedef struct
{
    sci_t *s;
    unsigned long long len;
} pulse_arg_t;

static void sci_pulse_byte(void *ctx, unsigned a, unsigned long long b)
{
    sci_t *s = (sci_t *)ctx;

    if ((s->cr2 & LINP_CR2_RE) != 0U)
    {
        set_rx_byte(s, (linp_u8)(a & 0xFFU), 0U, ((a >> 8) & 1U) != 0U);
        sci_changed();
    }
    (void)b;
}

/* a dominant pulse: the receiver sees a start bit, samples each data bit at (i + 1.5) bit times after the falling edge and the stop bit at 9.5 */
static void sci_on_pulse(void *ctx, vb_time_t t_end, vb_time_t len_ns)
{
    sci_t *s = (sci_t *)ctx;
    unsigned long long t = bit_ns();
    unsigned long long start;
    unsigned i;
    unsigned v = 0xFFU;
    unsigned fe = 0U;
    unsigned long long when;

    if (((s->cr2 & LINP_CR2_RE) == 0U) || !baud_ok(s))
    {
        return;
    }
    start = t_end - len_ns;
    if (len_ns * 2ULL <= t)
    {
        return;                                              /* shorter than half a bit: the start bit is not confirmed (RM 20.4.6.3) */
    }
    if (len_ns >= 10ULL * t)
    {
        if ((s->acr2 & LINP_ACR2_BKDFE) != 0U)
        {
            s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BKDIF);
            sci_changed();
        }
        else
        {
            set_rx_byte(s, 0x00U, 0U, 1);
            sci_changed();
        }
        return;
    }
    for (i = 0U; i < 8U; i++)
    {
        if ((len_ns * 2ULL) > (2ULL * i + 3ULL) * t)        /* (i + 1.5) bit times < the pulse length */
        {
            v &= ~(1U << i);
        }
    }
    if ((len_ns * 2ULL) > 19ULL * t)                         /* the stop bit sample (9.5 bit times) is dominant too */
    {
        fe = 1U;
    }
    when = start + (19ULL * t) / 2ULL;
    if (when < t_end)
    {
        when = t_end;
    }
    vb_ext_at(when, sci_pulse_byte, s, v | (fe << 8), 0ULL);
}

static const vb_ext_ops_t sci_ops = { sci_on_break, sci_on_break_lost, sci_on_byte, sci_on_pulse };

/* A dominant level that starts `after_us` from now and lasts `length_us`, seen by this SCI's receiver only (the bus model does not know of it: nothing else may drive the bus while it
   lasts). The bus model delivers a pulse at its END; a UART reports a long one 10 bit times after its start, when the break detector fires (RM 20.4.5.3), and then nothing more however
   long the level is held: the early report that the idle-window test (LP-11.9, `E`) needs and that a pulse delivered at its end cannot show. Shorter than 10 bit times: not modelled here. */
static void sci_dominant_break(void *ctx, unsigned a, unsigned long long b)
{
    sci_t *s = (sci_t *)ctx;

    (void)a;
    (void)b;
    if (((s->cr2 & LINP_CR2_RE) == 0U) || !baud_ok(s))
    {
        return;
    }
    if ((s->acr2 & LINP_ACR2_BKDFE) != 0U)
    {
        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BKDIF);
    }
    else
    {
        set_rx_byte(s, 0x00U, 0U, 1);
    }
    sci_changed();
}

void sim_inject_dominant(unsigned sci, unsigned long after_us, unsigned long length_us)
{
    unsigned long long bit = bit_ns();

    if ((sci < NSCI) && scis[sci].used && ((unsigned long long)length_us * 1000ULL >= 10ULL * bit))
    {
        vb_ext_at(vb_now_ns() + (vb_time_t)after_us * 1000ULL + 10ULL * bit, sci_dominant_break, &scis[sci], 0U, 0ULL);
    }
}

/* the transmitter */
static void sci_tx_byte(sci_t *s, linp_u8 v)
{
    vb_time_t now = vb_now_ns();
    vb_time_t t0 = (s->tx_end > now) ? s->tx_end : now;
    vb_time_t t1 = t0 + 10ULL * bit_ns();

    if (((s->cr2 & LINP_CR2_TE) == 0U) || s->berr_block)
    {
        return;                                              /* transmitter off, or held by an uncleared bit error: the byte is discarded */
    }
    s->n_tx++;
    s->tx_end = t1;
    s->sr1 = (linp_u8)(s->sr1 & ~LINP_SR1_TC);
    if (!baud_ok(s))
    {
        return;                                              /* a wrong bit rate: the bus sees nothing it can use; the node's own receiver mis-reads its echo */
    }
    if (vb_ext_tx_byte(s->sci, t1, v) != 0)
    {
        /* muted: the line stays recessive while the SCI drives it dominant: bit error at the start bit's sample point */
        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BERRIF);
        s->berr_block = 1;
        sci_changed();
    }
}

unsigned long sim_cpu_register_accesses(unsigned sci)
{
    return (sci < NSCI) ? scis[sci].cpu_reg_access : 0UL;
}

linp_u8 linp_host_rd8(linp_u16 base, linp_u8 off)
{
    sci_t *s = sci_by_base(base);
    linp_u8 v = 0U;

    if ((s == NULL) || !s->used)
    {
        fail("read of an SCI that is not in the model");
    }
    if (!sim.in_xg)
    {
        s->cpu_reg_access++;
    }
    switch (off)
    {
        case 0U: v = ((s->sr2 & LINP_SR2_AMAP) != 0U) ? s->asr1 : s->bdh; break;
        case 1U: v = ((s->sr2 & LINP_SR2_AMAP) != 0U) ? s->acr1 : s->bdl; break;
        case 2U: v = ((s->sr2 & LINP_SR2_AMAP) != 0U) ? s->acr2 : s->cr1; break;
        case 3U: v = s->cr2; break;
        case 4U:
            v = s->sr1;
            s->sr1_seen = (linp_u8)(v & (LINP_SR1_RDRF | LINP_SR1_OR | LINP_SR1_NF | LINP_SR1_FE | LINP_SR1_PF | LINP_SR1_IDLE));
            break;
        case 5U: v = s->sr2; break;
        case 6U: v = 0U; break;
        case 7U:
            v = s->rxdata;
            /* status register read first, then the data register: the flags that were set at the status read are cleared (RM 20.3.2.7) */
            s->sr1 = (linp_u8)(s->sr1 & ~s->sr1_seen);
            s->sr1_seen = 0U;
            sci_changed();
            break;
        default: break;
    }
    return v;
}

void linp_host_wr8(linp_u16 base, linp_u8 off, linp_u8 v)
{
    sci_t *s = sci_by_base(base);

    if ((s == NULL) || !s->used)
    {
        fail("write to an SCI that is not in the model");
    }
    if (!sim.in_xg)
    {
        s->cpu_reg_access++;
    }
    switch (off)
    {
        case 0U:
            if ((s->sr2 & LINP_SR2_AMAP) != 0U)
            {
                s->asr1 = (linp_u8)(s->asr1 & ~(v & (LINP_ASR1_RXEDGIF | LINP_ASR1_BERRIF | LINP_ASR1_BKDIF)));   /* write 1 to clear */
                if ((v & LINP_ASR1_BERRIF) != 0U)
                {
                    s->berr_block = 0;
                }
            }
            else
            {
                s->bdh = v;
            }
            break;
        case 1U:
            if ((s->sr2 & LINP_SR2_AMAP) != 0U)
            {
                s->acr1 = v;
            }
            else
            {
                s->bdl = v;
            }
            break;
        case 2U:
            if ((s->sr2 & LINP_SR2_AMAP) != 0U)
            {
                s->acr2 = v;
                if ((v & 0x06U) == 0U)
                {
                    s->asr1 = (linp_u8)(s->asr1 & ~LINP_ASR1_BERRIF);                  /* the flag is cleared when the feature is disabled */
                    s->berr_block = 0;
                }
                if ((v & LINP_ACR2_BKDFE) == 0U)
                {
                    s->asr1 = (linp_u8)(s->asr1 & ~LINP_ASR1_BKDIF);
                }
            }
            else
            {
                s->cr1 = v;
            }
            break;
        case 3U:
        {
            linp_u8 old = s->cr2;

            s->cr2 = v;
            if ((v & LINP_CR2_SBK) != 0U)
            {
                if ((old & LINP_CR2_SBK) == 0U)
                {
                    vb_time_t now = vb_now_ns();

                    s->sbk_active = 1;
                    s->sbk_t0 = (s->tx_end > now) ? s->tx_end : now;
                }
            }
            else if ((old & LINP_CR2_SBK) != 0U)
            {
                if (s->sbk_active && ((v & LINP_CR2_TE) != 0U))
                {
                    /* SBK toggled: one break character of 13 bit times (BRK13) then the idle bit */
                    s->tx_end = s->sbk_t0 + (unsigned long long)vb_ext_break_bits() * bit_ns() + bit_ns();
                    s->sr1 = (linp_u8)(s->sr1 & ~LINP_SR1_TC);
                    if (!baud_ok(s) || (((s->sr2 & LINP_SR2_BRK13) == 0U)))
                    {
                        /* a break of 10 bit times (BRK13 = 0) is too short for a LIN break: nothing the bus would call one */
                    }
                    else if (!s->berr_block && (vb_ext_tx_break(s->sci, s->sbk_t0) != 0))
                    {
                        s->asr1 = (linp_u8)(s->asr1 | LINP_ASR1_BERRIF);
                        s->berr_block = 1;
                    }
                }
                s->sbk_active = 0;
            }
            if (((old & LINP_CR2_TE) != 0U) && ((v & LINP_CR2_TE) == 0U))
            {
                s->sr1 = (linp_u8)(s->sr1 | LINP_SR1_TC | LINP_SR1_TDRE);
            }
            sci_changed();
            break;
        }
        case 4U:
            break;
        case 5U:
            s->sr2 = (linp_u8)((s->sr2 & 0x01U) | (v & 0xFEU));
            break;
        case 7U:
            sci_tx_byte(s, v);
            sci_changed();
            break;
        default:
            break;
    }
}

/* ---- the bench side --------------------------------------------------------------------------------------------------------------- */
int linp_host_instance_ok(unsigned sci)
{
    return vb_ext_bus_of(sci) >= 0;
}

void linp_host_bind(unsigned sci, lin_state_t *st)
{
    sci_t *s;

    if (sci >= NSCI)
    {
        return;
    }
    s = &scis[sci];
    if (!s->used)
    {
        memset(s, 0, sizeof(*s));
        s->used = 1;
        s->sci = sci;
        s->sr1 = (linp_u8)(LINP_SR1_TDRE | LINP_SR1_TC);
        s->bdl = 4U;                                              /* reset value (RM 20.3.2.1) */
    }
    if (vb_ext_bus_of(sci) >= 0)
    {
        vb_ext_register(sci, &sci_ops, s);
    }
    vb_ext_bind_state(sci, st);
}

void linp_host_bind_cb(unsigned sci, lin_callback_t cb)
{
    vb_ext_bind_callback(sci, cb);
}

void linp_host_note_event(unsigned sci, unsigned ev)
{
    vb_ext_note_event(sci, (lin_event_id_t)ev);
}

static unsigned long u32v(const linp_u32 *c)
{
    return ((unsigned long)c->hi << 16) | (unsigned long)c->lo;
}

/* LINP_SIM_DUMP=1: counters, modes and both trace rings of every SCI at exit (the first thing to read when a scenario fails) */
static void sim_dump(void)
{
    unsigned s;
    unsigned i;

    if (getenv("LINP_SIM_DUMP") == NULL)
    {
        return;
    }
    for (s = 0U; s < NSCI; s++)
    {
        linp_inst_t *p = inst_of(s);

        if ((p != NULL) && scis[s].used)
        {
            printf("SCI%u mode %u ep %u fseq %u rx_cnt %u | brk %lu fe %u ovr %u nf %u csum %u rdbk %u berr %u hdr %u shrt %u wake %u rx_ok %lu tx_ok %lu evdrop %u stale %u dec_n %lu thr_max %u orphan %u\n",
                   s, (unsigned)p->mode, (unsigned)p->ep, (unsigned)p->fseq, (unsigned)p->rx_cnt, u32v(&p->cnt.brk), (unsigned)p->cnt.fe, (unsigned)p->cnt.ovr,
                   (unsigned)p->cnt.nf, (unsigned)p->cnt.csum, (unsigned)p->cnt.rdbk, (unsigned)p->cnt.berr, (unsigned)p->cnt.hdr, (unsigned)p->cnt.shrt,
                   (unsigned)p->cnt.wake, u32v(&p->cnt.rx_ok), u32v(&p->cnt.tx_ok), (unsigned)p->cnt.evdrop, (unsigned)p->cnt.stale, u32v(&p->cnt.dec_n),
                   (unsigned)p->cnt.thr_max, (unsigned)p->cnt.orphan);
        }
    }
    for (s = 0U; s < NSCI; s++)
    {
        if (scis[s].used)
        {
            const vb_events_t *ve = vb_events(s);

            printf("SCI%u events to the core:", s);
            for (i = 0U; i < 15U; i++)
            {
                if (ve->count[i] != 0UL)
                {
                    printf(" ev%u=%lu", i, ve->count[i]);
                }
            }
            printf("\n");
        }
    }
    printf("engine trace (oldest first; kind: 1 break 2 sync 3 pid 4 rxdone 5 txdone 6 err 7 mode 8 cmd 9 wake 13 berr):\n");
    for (i = 0U; i < LINP_TRACE_DEPTH; i++)
    {
        const linp_trace_t *t = &linp_glob.xg_trace[(linp_glob.xg_trace_head + i) & (LINP_TRACE_DEPTH - 1U)];

        if (t->kind != 0U)
        {
            printf("  tick %3u tcnt %5u sci%u kind %2u a %3u b %3u\n", (unsigned)t->tick, (unsigned)t->t, (unsigned)(t->kind >> 4), (unsigned)(t->kind & 15U), (unsigned)t->a, (unsigned)t->b);
        }
    }
    printf("CPU trace (oldest first; kind 10 hand-off a=event, 11 stale, 12 decide, 14 tick lag):\n");
    for (i = 0U; i < LINP_TRACE_DEPTH; i++)
    {
        linp_trace_t t;

        if ((LINP_DiagTrace(1U, (unsigned char)i, &t) != 0U) && (t.kind != 0U))
        {
            printf("  tick %3u tcnt %5u sci%u kind %2u a %3u b %3u\n", (unsigned)t.tick, (unsigned)t.t, (unsigned)(t.kind >> 4), (unsigned)(t.kind & 15U), (unsigned)t.a, (unsigned)t.b);
        }
    }
}

static void sim_reset_hook(void)
{
    memset(scis, 0, sizeof(scis));
    memset(&sim, 0, sizeof(sim));
    sim.xge = 1;
    sim.xgie = 1;
    sim.xgprio = 1U;
    sim.cur_ch = -1;
    cfg_defaults();
    env_overrides();
    memset(&linp_glob, 0, sizeof(linp_glob));
    linp_cpu_host_reset();
}

void sim_install(void)
{
    vb_ext_set_reset_hook(sim_reset_hook);
    vb_ext_set_tick_hook(pit_tick);
    sim_reset_hook();
}

/* the bench programs know nothing about the models: they are hooked in before main() */
static void sim_auto_install(void) __attribute__((constructor));
static void sim_auto_install(void)
{
    sim_install();
    atexit(sim_dump);
}

void sim_set_testpoint(void (*fn)(unsigned n))
{
    sim.testpoint = fn;
}

void sim_set_xgate_enabled(int on)
{
    sim.xge = on;
    update_requests();
}

void sim_set_addr_skew(unsigned long skew)
{
    sim.addr_skew = skew;
}

void sim_set_xgie(int on)
{
    sim.xgie = on;
    if (on)
    {
        cpu_request();                                           /* whatever the XGATE raised while the enable was off is delivered now */
    }
}

void sim_cpu_busy_until(vb_time_t t)
{
    sim.cpu_busy_until = t;
}

void sim_run_xgate_now(void)
{
    xg_dispatch(NULL, 0U, 0ULL);
}

unsigned long sim_xgate_runs(unsigned ch)
{
    return (ch < CHANNELS) ? sim.xg_runs[ch] : 0UL;
}

unsigned long sim_cpu_isr_runs(unsigned ch)
{
    return (ch < CHANNELS) ? sim.cpu_isr_runs[ch] : 0UL;
}

unsigned long sim_unrouted_irqs(void)
{
    return sim.unrouted_irq;
}

unsigned long sim_ownership_checks(void)
{
    return sim.ownership_checks;
}

unsigned long sim_sci_lost_bytes(unsigned sci)
{
    return (sci < NSCI) ? scis[sci].n_lost : 0UL;
}

unsigned long sim_sci_regs(unsigned sci, unsigned which)
{
    sci_t *s;

    if (sci >= NSCI)
    {
        return 0UL;
    }
    s = &scis[sci];
    switch (which)
    {
        case SIM_REG_SBR: return sbr_of(s);
        case SIM_REG_CR2: return s->cr2;
        case SIM_REG_SR1: return s->sr1;
        case SIM_REG_SR2: return s->sr2;
        case SIM_REG_ASR1: return s->asr1;
        case SIM_REG_ACR1: return s->acr1;
        case SIM_REG_ACR2: return s->acr2;
        default: return 0UL;
    }
}

void sim_unroute(unsigned ch)
{
    if (ch < CHANNELS)
    {
        sim.routed[ch] = 0;
        sim.force_unrouted[ch] = 1;
    }
}

unsigned long sim_cpu_vector_hits(unsigned ch)
{
    return (ch < CHANNELS) ? sim.irq_seen[ch] : 0UL;
}

void sim_cpu_write_xg_field_for_test(unsigned sci)
{
    linp_inst_t *p = inst_of(sci);

    if (p != NULL)
    {
        p->activity = (linp_u8)(p->activity + 7U);        /* a field the engine owns */
    }
}

void sim_force_sci_flags(unsigned sci, unsigned asr1_set)
{
    if ((sci < NSCI) && scis[sci].used)
    {
        scis[sci].asr1 = (linp_u8)(scis[sci].asr1 | asr1_set);
        update_requests();
    }
}
