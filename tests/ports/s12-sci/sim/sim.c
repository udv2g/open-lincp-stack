/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.c (tests/ports/s12-sci) - register-level models for the host tests of the CPU-engine S12 port (ports/s12-sci/): the S12SCIV5 serial interface (the registers and flags
 * the engine touches, with the flag-clearing rule, break detect, bit-error detect, framing, overrun and the transmitter's break and byte timing: the same chapter 20 serves the
 * MC9S12XE and the MC9S12G, revision 05.05 of both), the part's interrupt module (S12XINTV2: configuration data per vector, RQST and a level 1 to 7, the CPU takes a request above
 * its processing level when the I bit is clear; S12SINTV1: no registers, served in vector order), the tick timer (the PIT's channels 0 and 1 on the XET256, the TIM's output compare
 * on the G96) and the CPU's interrupt mask. They sit on the bench's virtual bus through the hook of tests/bench/vbus_ext.h, so the bench's scenarios, scripted nodes and faults run
 * unchanged against the port's real engine, and ports/s12-sci/src/linp_hal_s12sci.c runs as it is against the register bus below.
 *
 * Written from the MC9S12XE reference manual (chapter 20 SCI, 18 PIT, 6 INT, 1 device overview) and the MC9S12G reference manual (chapter 20 SCI, 23 TIM, 6 INT, 1 device overview).
 * What it models and what it does not: tests/ports/s12-sci/README.md.
 *
 * Checks that run all the time (a violation prints a line and stops the run with status 3):
 *   ownership  - the engine never writes a field the CPU side owns and the CPU side never writes one the engine owns (linp_shared.h tags), compared at every entry and exit of the engine;
 *   register   - the CPU side never touches an SCI register outside the engine (counted per SCI);
 *   critical   - the engine is only ever entered with the I bit set (an interrupt, or the command producer's critical section): nothing else may enter it;
 *   part       - a register that the part does not have (the S12G's interrupt configuration registers) is not touched.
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

/* the SCI register blocks and interrupt channels of the part (the part table) */
static const unsigned sci_base[NSCI] = { LINP_SCI0_BASE, LINP_SCI1_BASE, LINP_SCI2_BASE };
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
    unsigned long n_brk13;         /* break characters sent, by length (BRK13 and SCICR1.M: 10, 11, 13 or 14 bit times, RM 20.3.2.7) */
    unsigned long n_brk14;
    unsigned long n_brk_other;
    unsigned long n_tx9;           /* bytes sent with SCICR1.M set: a 9-bit frame, one bit longer than LIN's */
} sci_t;

static sci_t scis[NSCI];

#define SRC_TICK NSCI              /* interrupt sources: the SCIs 0..2, then the tick timer, then the doorbell */
#define SRC_DOORBELL (NSCI + 1U)
#define NSRC (NSCI + 2U)

static struct
{
    /* the CPU and its interrupt module */
    int irq_off;                   /* the I bit */
    int in_isr;                    /* an interrupt service routine is running (the hardware sets I on entry; nothing here clears it) */
    int isr_ch;
    unsigned cur_level;            /* processing level of what runs: 0 main loop, the level of the running interrupt */
    vb_time_t busy_until;          /* code of level busy_level runs until this time (the application's RTI pass) */
    unsigned busy_level;
    vb_time_t sched_at;            /* the time of the earliest dispatch event that is scheduled (0: none) */
    unsigned cfg_reg[CHANNELS];    /* S12XINTV2 INT_CFDATA of each vector (RQST bit 7, PRIOLVL 2:0), reset 1: CPU, level 1 */
    unsigned cfaddr;
    int unrouted[CHANNELS];        /* the vector is not in the firmware's CPU table */
    int line_prev[NSRC];
    vb_time_t asserted_at[NSRC];
    unsigned long isr_runs[CHANNELS];
    unsigned long irq_seen[CHANNELS];
    unsigned long unrouted_irq;
    unsigned long xg_requests[CHANNELS];
    /* the tick timer */
    unsigned long long tick_gen;   /* events of an older generation are dead (the timer was restarted) */
    int pit_pite;
    unsigned pit_ce;
    unsigned pit_inte;
    unsigned pit_tf;
    unsigned pit_mux;
    unsigned pit_mtld[2];
    unsigned long pit_ld[2];
    vb_time_t pit_next1;           /* channel 1 free-runs once enabled: its flag sets again this long after a clear (lazy, so a period of 1 us costs no events) */
    unsigned tim_ie;
    unsigned tim_flag;
    unsigned tim_ocpd;
    unsigned tim_tios;
    unsigned tim_tc[8];
    unsigned long tick_hw_merges;
    unsigned long bus_rd[0x400];
    unsigned long bus_wr[0x400];
    /* the engine and the checks */
    int in_engine;
    unsigned long unmasked_entries;
    sim_config_t cfg;
    void (*testpoint)(unsigned n);
    unsigned long ownership_checks;
    int own_valid;
    unsigned char own_cpu[NSCI][sizeof(linp_inst_t)];
    unsigned char own_xg[NSCI][sizeof(linp_inst_t)];
} sim;

/* events handed to the core, by the interrupt they were handed in: index 0 = outside any interrupt, 1 + channel otherwise */
static unsigned long ev_by_isr[CHANNELS + 1U];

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

/* ---- the CPU's interrupt mask, the engine's entry rules, time ----------------------------------------------------------------------- */
static void irq_update(void);
#define update_requests irq_update          /* the SCI model below calls it when a flag or an enable changes */

linp_u8 linp_host_irq_save(void)
{
    linp_u8 old = (linp_u8)sim.irq_off;

    sim.irq_off = 1;
    return old;
}

void linp_host_irq_restore(linp_u8 saved)
{
    sim.irq_off = (int)saved;
    if (!sim.irq_off)
    {
        irq_update();                                           /* what was requested while the I bit was set is taken now */
    }
}

void linp_host_testpoint(unsigned n)
{
    if (sim.testpoint != NULL)
    {
        sim.testpoint(n);
    }
}

/* the free-running counter's real rate: 24 MHz in a typical build (ECT TSCR2 prescale /2 at 48 MHz, TIM prescale /1 at 24 MHz); on the part whose tick is a compare of the counter itself
   (the S12G96's TIM) a timer that is not what the software believes is the counter's rate (sim_config()->pit_period_pct), on the S12XET256 it is the PIT's period */
static unsigned long long tcnt_hz(void)
{
#if defined(LINP_PART_XET256)
    return 24000000ULL;
#else
    return (24000000ULL * 100ULL) / (unsigned long long)sim.cfg.pit_period_pct;
#endif
}

linp_u16 linp_host_time16(void)
{
    return (linp_u16)((vb_now_ns() * tcnt_hz()) / 1000000000ULL);
}

unsigned linp_host_fhl(void)
{
    return (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? 1U : 0U;
}

/* ---- the engine: one entry at a time, only with the I bit set, ownership compared at the boundaries --------------------------------- */
/* ---- ownership check -------------------------------------------------------------------------------------------------------------- */
#if !LINP_DIRECT_CALL      /* the single-writer check of the ring build; a direct-call block has one writer (ports/common/engine/include/linp_inst_dc.h) */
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


#endif

void linp_host_engine_enter(void)
{
    if (sim.in_engine)
    {
        fail("the byte engine is entered while it is running (two contexts in the engine)");
    }
    if (!sim.irq_off)
    {
        sim.unmasked_entries++;
        fail("the byte engine is entered with the I bit clear: only an interrupt or the command producer's critical section may enter it (DESIGN.md 4)");
    }
#if !LINP_DIRECT_CALL
    if (sim.cfg.check_ownership)
    {
        if (sim.own_valid)
        {
            compare(sim.own_xg, 0, "the CPU side");            /* anything changed in the engine's region since the engine last ran was written by the CPU side */
        }
        snapshot(sim.own_cpu, 1);
    }
#endif
    sim.in_engine = 1;
}

void linp_host_engine_leave(void)
{
    sim.in_engine = 0;
#if !LINP_DIRECT_CALL
    if (getenv("LINP_SIM_TRACE") != NULL)
    {
        unsigned q;

        for (q = 0U; q < NSCI; q++)
        {
            linp_inst_t *pp = inst_of(q);

            if ((pp != NULL) && scis[q].used)
            {
                printf("   engine left: sci%u mode %u k %u n %u pid %02X evh %u evt %u cmdh %u cmdt %u\n", q, (unsigned)pp->mode, (unsigned)pp->k, (unsigned)pp->n, (unsigned)pp->pid, (unsigned)pp->evt_head, (unsigned)pp->evt_tail, (unsigned)pp->cmd_head, (unsigned)pp->cmd_tail);
            }
        }
    }
    if (sim.cfg.check_ownership)
    {
        compare(sim.own_cpu, 1, "the engine");
        snapshot(sim.own_xg, 0);
        sim.own_valid = 1;
        sim.ownership_checks++;
    }
#endif
}

#if !LINP_DIRECT_CALL
void linp_host_engine_cmd(void)
{
    linp_host_engine_enter();
    linp_engine_cmd();
    linp_host_engine_leave();
}
#endif

/* ---- the interrupt module and the CPU ------------------------------------------------------------------------------------------------- */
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

#if defined(LINP_PART_XET256)
#define PART_HAS_LEVELS 1
#else
#define PART_HAS_LEVELS 0
#endif

#if defined(LINP_PART_XET256)
#define PIT_PERIOD_NS(ch) ((((unsigned long long)sim.pit_mtld[(sim.pit_mux >> (ch)) & 1U] + 1ULL) * ((unsigned long long)sim.pit_ld[ch] + 1ULL) * 1000000000ULL) / \
                           (unsigned long long)sim.cfg.phys_bus_hz)

/* PIT channel 1 free-runs once enabled; its time-out flag is evaluated when looked at (a period of 1 us would otherwise be a million events a second) */
static unsigned pit_flags(void)
{
    unsigned tf = sim.pit_tf;

    if (sim.pit_pite && ((sim.pit_ce & 2U) != 0U) && (vb_now_ns() >= sim.pit_next1))
    {
        tf |= 2U;
    }
    return tf;
}
#endif

static int src_channel(unsigned src)
{
    if (src < NSCI)
    {
        return (int)sci_chan[src];
    }
    if (src == SRC_TICK)
    {
        return (int)LINP_CH_PIT0;
    }
#if defined(LINP_PART_XET256)
    return (int)LINP_CH_DOORBELL;
#else
    return -1;
#endif
}

static int src_line(unsigned src)
{
    if (src < NSCI)
    {
        return scis[src].used && sci_line(&scis[src]);
    }
#if defined(LINP_PART_XET256)
    if (src == SRC_TICK)
    {
        return ((pit_flags() & 1U) != 0U) && ((sim.pit_inte & 1U) != 0U);
    }
    return ((pit_flags() & 2U) != 0U) && ((sim.pit_inte & 2U) != 0U);
#else
    if (src == SRC_TICK)
    {
        return ((sim.tim_flag & sim.tim_ie & (1U << LINP_TICK_TIM_CH)) != 0U);
    }
    return 0;
#endif
}

/* what the interrupt module says about a vector: 0 = not for the CPU or disabled, else the level (S12XINTV2: PRIOLVL while RQST is 0; S12SINTV1: every request is level 1, order by vector) */
static unsigned src_level(unsigned src)
{
    int ch = src_channel(src);

    if (ch < 0)
    {
        return 0U;
    }
#if PART_HAS_LEVELS
    return ((sim.cfg_reg[ch] & 0x80U) != 0U) ? 0U : (sim.cfg_reg[ch] & 7U);
#else
    return 1U;
#endif
}

typedef struct
{
    unsigned ch;
    void (*isr)(void);
} vector_t;

/* The firmware's CPU vector table as INTEGRATION.md section 3 gives it: channel (vector / 2) -> the port's routine. The models reach the port only through it. */
static const vector_t vectors[] = {
#if LINP_SCI0_ENABLED
    { LINP_CH_SCI0, LINP_isr_sci0 },
#endif
#if LINP_SCI1_ENABLED
    { LINP_CH_SCI1, LINP_isr_sci1 },
#endif
#if LINP_SCI2_ENABLED
    { LINP_CH_SCI2, LINP_isr_sci2 },
#endif
    { LINP_CH_PIT0, LINP_isr_tick },
#if LINP_RAISED && defined(LINP_PART_XET256)
    { LINP_CH_DOORBELL, LINP_isr_doorbell },
#endif
};

static const vector_t *vector_of(int ch)
{
    size_t i;

    if ((ch < 0) || sim.unrouted[ch])
    {
        return NULL;
    }
    for (i = 0U; i < sizeof(vectors) / sizeof(vectors[0]); i++)
    {
        if ((int)vectors[i].ch == ch)
        {
            return &vectors[i];
        }
    }
    return NULL;
}

/* when the interrupt of a source can start: its request line rose a while ago (the CPU's entry latency; the engine's own interrupts add the SCI latency), and the code that runs
   now (the RTI's pass) either is below the request's level (S12XINTV2) or does not allow it at all */
static vb_time_t src_earliest(unsigned src, unsigned level)
{
    vb_time_t t = sim.asserted_at[src] + sim.cfg.cpu_latency_ns + ((src < NSCI) ? sim.cfg.xg_latency_ns : 0ULL) + ((src == SRC_DOORBELL) ? sim.cfg.doorbell_latency_ns : 0ULL);
    int blocked = (vb_now_ns() < sim.busy_until) && (!PART_HAS_LEVELS || (level <= sim.busy_level));

    if (blocked && (t < sim.busy_until))
    {
        t = sim.busy_until;
    }
    return t;
}

static void dispatch_event(void *ctx, unsigned a, unsigned long long b);

/* the best request the CPU would take now (highest level, then highest vector), or NSRC; and the soonest time one could start (0 when none is pending) */
static unsigned pick(int ready_now, vb_time_t *soonest)
{
    unsigned src;
    unsigned best = NSRC;
    unsigned best_level = 0U;
    int best_ch = -1;

    *soonest = 0ULL;
    for (src = 0U; src < NSRC; src++)
    {
        int ch = src_channel(src);
        unsigned level;
        vb_time_t t;

        if ((ch < 0) || !src_line(src))
        {
            continue;
        }
        level = src_level(src);
        if (level == 0U)
        {
            if (PART_HAS_LEVELS && ((sim.cfg_reg[ch] & 0x80U) != 0U))
            {
                sim.xg_requests[ch]++;                          /* the request is for the XGATE, which has nothing for it */
            }
            continue;
        }
        if (vector_of(ch) == NULL)
        {
            continue;                                           /* counted when it rose */
        }
        t = src_earliest(src, level);
        if ((*soonest == 0ULL) || (t < *soonest))
        {
            *soonest = t;
        }
        if (ready_now && (t > vb_now_ns()))
        {
            continue;
        }
        if (ready_now && (vb_now_ns() < sim.busy_until) && PART_HAS_LEVELS && (level <= sim.busy_level))
        {
            continue;
        }
        if ((level > best_level) || ((level == best_level) && (ch > best_ch)))
        {
            best = src;
            best_level = level;
            best_ch = ch;
        }
    }
    return best;
}

static void dispatch_now(void)
{
    unsigned long loops = 0UL;

    if (sim.in_isr || sim.irq_off)
    {
        return;                                                 /* the I bit is set: inside an interrupt, or inside a critical section */
    }
    for (;;)
    {
        vb_time_t soonest;
        unsigned src = pick(1, &soonest);
        int ch;
        const vector_t *v;
        unsigned level;

        if (src >= NSRC)
        {
            break;
        }
        ch = src_channel(src);
        v = vector_of(ch);
        level = src_level(src);
        sim.isr_runs[ch]++;
        if (getenv("LINP_SIM_TRACE") != NULL)
        {
            printf("[%llu ns] isr ch %02X level %u\n", (unsigned long long)vb_now_ns(), (unsigned)ch, level);
        }
        sim.in_isr = 1;
        sim.isr_ch = ch;
        sim.cur_level = level;
        sim.irq_off = 1;                                        /* the CPU sets the I bit on entry; the port's routines never clear it */
        v->isr();
        sim.irq_off = 0;
        sim.in_isr = 0;
        sim.isr_ch = -1;
        sim.cur_level = 0U;
        loops++;
        if (loops > 100000UL)
        {
            fail("an interrupt is requested again and again without the request going away (livelock)");
        }
    }
}

/* assertion edges, and the one event that starts the soonest interrupt */
static void irq_update(void)
{
    unsigned src;
    vb_time_t soonest;

    for (src = 0U; src < NSRC; src++)
    {
        int line = src_line(src);

        if (line && !sim.line_prev[src])
        {
            int ch = src_channel(src);

            sim.asserted_at[src] = vb_now_ns();
            if ((ch >= 0) && (src_level(src) != 0U) && (vector_of(ch) == NULL))
            {
                sim.unrouted_irq++;
                sim.irq_seen[ch]++;
            }
        }
        sim.line_prev[src] = line;
    }
    if (sim.in_isr || sim.irq_off)
    {
        return;
    }
    (void)pick(0, &soonest);
    if (soonest != 0ULL)
    {
        vb_time_t t = (soonest > vb_now_ns()) ? soonest : vb_now_ns();

        if ((sim.sched_at == 0ULL) || (t < sim.sched_at))        /* nothing scheduled, or a request that can start before what is: one more event (a later one that fires finds nothing to do) */
        {
            sim.sched_at = t;
            vb_ext_at(t, dispatch_event, NULL, 0U, 0ULL);
        }
    }
}

static void dispatch_event(void *ctx, unsigned a, unsigned long long b)
{
    (void)ctx;
    (void)a;
    (void)b;
    if (vb_now_ns() >= sim.sched_at)
    {
        sim.sched_at = 0ULL;
    }
    dispatch_now();
    irq_update();
}

void sim_irq_now(void)
{
    dispatch_now();
    irq_update();
}

void sim_cpu_busy_at_level(vb_time_t t, unsigned level)
{
    sim.busy_until = t;
    sim.busy_level = level;
    irq_update();
}

void sim_cpu_busy_until(vb_time_t t)
{
    sim_cpu_busy_at_level(t, LINP_RTI_IRQ_LEVEL);
}

/* ---- the register bus of the part: interrupt module, PIT, TIM, counter ------------------------------------------------------------------------------ */
static void tick_timer_event(void *ctx, unsigned a, unsigned long long b);

#if defined(LINP_PART_XET256)
static void pit0_arm(void)
{
    sim.tick_gen++;
    if (sim.pit_pite && ((sim.pit_ce & 1U) != 0U))
    {
        unsigned long long period = (PIT_PERIOD_NS(0) * sim.cfg.pit_period_pct) / 100ULL;

        vb_ext_at(vb_now_ns() + period, tick_timer_event, NULL, 0U, sim.tick_gen);
    }
}
#endif

#if !defined(LINP_PART_XET256)
static void tim_arm(unsigned ch)
{
    unsigned long long dt = (unsigned long long)((sim.tim_tc[ch] - (unsigned)linp_host_time16()) & 0xFFFFU);

    if (dt == 0ULL)
    {
        dt = 65536ULL;                                           /* equal now: the next match is a counter wrap away */
    }
    sim.tick_gen++;
    vb_ext_at(vb_now_ns() + (dt * 1000000000ULL) / tcnt_hz(), tick_timer_event, NULL, ch + 100U, sim.tick_gen);
}
#endif

static void tick_timer_event(void *ctx, unsigned a, unsigned long long gen)
{
    (void)ctx;
#if defined(LINP_PART_XET256)
    (void)a;
    if ((gen != sim.tick_gen) || !sim.pit_pite || ((sim.pit_ce & 1U) == 0U))
    {
        return;
    }
    if ((sim.pit_tf & 1U) != 0U)
    {
        sim.tick_hw_merges++;                                    /* the flag was still set: this time-out merges into it (RM 18.3.0.6) */
    }
    sim.pit_tf |= 1U;
    pit0_arm();
#else
    unsigned ch = a - 100U;

    if ((gen != sim.tick_gen) || ((sim.tim_tios & (1U << ch)) == 0U))
    {
        return;
    }
    if ((sim.tim_flag & (1U << ch)) != 0U)
    {
        sim.tick_hw_merges++;
    }
    sim.tim_flag |= (1U << ch);
    tim_arm(ch);                                                 /* free-running: it matches again a whole counter wrap later unless TC moves */
#endif
    irq_update();
}

static void bus_check(unsigned addr)
{
    if (addr >= 0x400U)
    {
        fail("a register access outside the model");
    }
}

linp_u8 linp_host_bus_rd8(unsigned addr)
{
    bus_check(addr);
    sim.bus_rd[addr]++;
#if defined(LINP_PART_XET256)
    if ((addr >= 0x127U) && (addr <= 0x12FU))
    {
        return (addr == 0x127U) ? (linp_u8)sim.cfaddr : (linp_u8)(sim.cfg_reg[(sim.cfaddr >> 1) + (addr - 0x128U)] & 0x87U);
    }
    switch (addr)
    {
        case 0x340U: return (linp_u8)(sim.pit_pite ? 0x80U : 0x00U);
        case 0x342U: return (linp_u8)sim.pit_ce;
        case 0x343U: return (linp_u8)sim.pit_mux;
        case 0x344U: return (linp_u8)sim.pit_inte;
        case 0x345U: return (linp_u8)pit_flags();
        case 0x346U: return (linp_u8)sim.pit_mtld[0];
        case 0x347U: return (linp_u8)sim.pit_mtld[1];
        case 0x348U: return (linp_u8)(sim.pit_ld[0] >> 8);
        case 0x349U: return (linp_u8)(sim.pit_ld[0] & 0xFFU);
        case 0x34CU: return (linp_u8)(sim.pit_ld[1] >> 8);
        case 0x34DU: return (linp_u8)(sim.pit_ld[1] & 0xFFU);
        default: break;
    }
    if ((addr == 0x44U) || (addr == 0x45U))
    {
        return (addr == 0x44U) ? (linp_u8)(linp_host_time16() >> 8) : (linp_u8)(linp_host_time16() & 0xFFU);
    }
    printf("SIM VIOLATION: the port read register 0x%03X, which the model of the MC9S12XET256 does not give it\n", addr);
#else
    if ((addr >= 0x127U) && (addr <= 0x12FU))
    {
        fail("the port read the interrupt module's configuration registers (INT_CFADDR/CFDATA): the S12G's INT (S12SINTV1) has none");
    }
    switch (addr)
    {
        case 0x40U: return (linp_u8)sim.tim_tios;
        case 0x44U: return (linp_u8)(linp_host_time16() >> 8);
        case 0x45U: return (linp_u8)(linp_host_time16() & 0xFFU);
        case 0x4CU: return (linp_u8)sim.tim_ie;
        case 0x4EU: return (linp_u8)sim.tim_flag;
        case 0x6CU: return (linp_u8)sim.tim_ocpd;
        default: break;
    }
    if ((addr >= 0x50U) && (addr <= 0x5FU))
    {
        unsigned ch = (addr - 0x50U) >> 1;

        return ((addr & 1U) == 0U) ? (linp_u8)(sim.tim_tc[ch] >> 8) : (linp_u8)(sim.tim_tc[ch] & 0xFFU);
    }
    printf("SIM VIOLATION: the port read register 0x%03X, which the model of the MC9S12G96 does not give it\n", addr);
#endif
    fflush(stdout);
    exit(3);
    return 0U;
}

void linp_host_bus_wr8(unsigned addr, linp_u8 v)
{
    bus_check(addr);
    sim.bus_wr[addr]++;
#if defined(LINP_PART_XET256)
    if ((addr >= 0x127U) && (addr <= 0x12FU))
    {
        if (addr == 0x127U)
        {
            sim.cfaddr = v & 0xF0U;
        }
        else
        {
            unsigned ch = (sim.cfaddr >> 1) + (addr - 0x128U);

            if (ch >= CHANNELS)
            {
                fail("an interrupt configuration register outside the vector table");
            }
            sim.cfg_reg[ch] = v & 0x87U;
        }
        irq_update();
        return;
    }
    switch (addr)
    {
        case 0x340U:
        {
            int was = sim.pit_pite;

            sim.pit_pite = ((v & 0x80U) != 0U);
            if (!sim.pit_pite)
            {
                sim.pit_tf = 0U;                                 /* the flags are cleared while the module is off (RM 18.3.0.1) */
                sim.tick_gen++;
            }
            else if (!was)
            {
                pit0_arm();
                sim.pit_next1 = vb_now_ns() + (vb_time_t)PIT_PERIOD_NS(1);
            }
            break;
        }
        case 0x342U:
        {
            unsigned old = sim.pit_ce;

            sim.pit_ce = v;
            if (((old ^ v) & 1U) != 0U)
            {
                if ((v & 1U) == 0U)
                {
                    sim.pit_tf &= ~1U;
                    sim.tick_gen++;
                }
                else
                {
                    pit0_arm();
                }
            }
            if (((old ^ v) & 2U) != 0U)
            {
                if ((v & 2U) == 0U)
                {
                    sim.pit_tf &= ~2U;
                }
                else
                {
                    sim.pit_next1 = vb_now_ns() + (vb_time_t)PIT_PERIOD_NS(1);
                }
            }
            break;
        }
        case 0x343U: sim.pit_mux = v; break;
        case 0x344U: sim.pit_inte = v; break;
        case 0x345U:
        {
            unsigned f = pit_flags();

            sim.pit_tf = f & ~(unsigned)v;                       /* write 1 clears (RM 18.3.0.6) */
            if (((unsigned)v & 2U) != 0U)
            {
                sim.pit_next1 = vb_now_ns() + (vb_time_t)PIT_PERIOD_NS(1);   /* channel 1 free-runs: its flag sets again one period later */
            }
            break;
        }
        case 0x346U: sim.pit_mtld[0] = v; break;
        case 0x347U: sim.pit_mtld[1] = v; break;
        case 0x348U: sim.pit_ld[0] = (sim.pit_ld[0] & 0xFFUL) | ((unsigned long)v << 8); break;
        case 0x349U: sim.pit_ld[0] = (sim.pit_ld[0] & 0xFF00UL) | v; break;
        case 0x34CU: sim.pit_ld[1] = (sim.pit_ld[1] & 0xFFUL) | ((unsigned long)v << 8); break;
        case 0x34DU: sim.pit_ld[1] = (sim.pit_ld[1] & 0xFF00UL) | v; break;
        default:
            printf("SIM VIOLATION: the port wrote register 0x%03X, which the model of the MC9S12XET256 does not give it\n", addr);
            fflush(stdout);
            exit(3);
    }
    irq_update();
#else
    if ((addr >= 0x127U) && (addr <= 0x12FU))
    {
        fail("the port wrote the interrupt module's configuration registers (INT_CFADDR/CFDATA): the S12G's INT (S12SINTV1) has none");
    }
    switch (addr)
    {
        case 0x40U:
        {
            unsigned old = sim.tim_tios;

            sim.tim_tios = v;
            if (((old ^ v) & 0xFFU) != 0U)
            {
                unsigned ch;

                for (ch = 0U; ch < 8U; ch++)
                {
                    if ((((old ^ v) & (1U << ch)) != 0U) && ((v & (1U << ch)) != 0U))
                    {
                        tim_arm(ch);
                    }
                }
            }
            break;
        }
        case 0x4CU: sim.tim_ie = v; break;
        case 0x4EU: sim.tim_flag &= ~(unsigned)v; break;          /* write 1 to clear: a plain store of one bit clears that bit only */
        case 0x6CU: sim.tim_ocpd = v; break;
        default:
            if ((addr >= 0x50U) && (addr <= 0x5FU))
            {
                unsigned ch = (addr - 0x50U) >> 1;

                fail("the port wrote one byte of a timer compare register: TCn is written as a word (RM 23.1: accessing the halves separately may not give the same result)");
                (void)ch;
            }
            printf("SIM VIOLATION: the port wrote register 0x%03X, which the model of the MC9S12G96 does not give it\n", addr);
            fflush(stdout);
            exit(3);
    }
    irq_update();
#endif
}

linp_u16 linp_host_bus_rd16(unsigned addr)
{
    bus_check(addr);
    sim.bus_rd[addr]++;
    if ((addr == 0x44U) && true)
    {
        return linp_host_time16();
    }
#if !defined(LINP_PART_XET256)
    if ((addr >= 0x50U) && (addr <= 0x5EU) && ((addr & 1U) == 0U))
    {
        return (linp_u16)sim.tim_tc[(addr - 0x50U) >> 1];
    }
#endif
    printf("SIM VIOLATION: the port read the word at 0x%03X, which the model does not give it\n", addr);
    fflush(stdout);
    exit(3);
    return 0U;
}

void linp_host_bus_wr16(unsigned addr, linp_u16 v)
{
    bus_check(addr);
    sim.bus_wr[addr]++;
#if !defined(LINP_PART_XET256)
    if ((addr >= 0x50U) && (addr <= 0x5EU) && ((addr & 1U) == 0U))
    {
        unsigned ch = (addr - 0x50U) >> 1;

        sim.tim_tc[ch] = v;
        if ((sim.tim_tios & (1U << ch)) != 0U)
        {
            tim_arm(ch);                                         /* a new compare value: the next match is when the counter gets there */
        }
        irq_update();
        return;
    }
#endif
    printf("SIM VIOLATION: the port wrote the word at 0x%03X, which the model does not give it\n", addr);
    (void)v;
    fflush(stdout);
    exit(3);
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
    if (getenv("LINP_SIM_TRACE") != NULL)
    {
        printf("[%llu ns] sci%u on_byte %02X own %d flags %u\n", (unsigned long long)vb_now_ns(), s->sci, wire, own, flags);
    }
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

/* the transmitter */
static void sci_tx_byte(sci_t *s, linp_u8 v)
{
    vb_time_t now = vb_now_ns();
    if (getenv("LINP_SIM_TRACE") != NULL)
    {
        printf("[%llu ns] sci%u tx byte %02X (cr2 %02X berr_block %d)\n", (unsigned long long)now, s->sci, v, s->cr2, s->berr_block);
    }
    vb_time_t t0 = (s->tx_end > now) ? s->tx_end : now;
    vb_time_t t1 = t0 + (((s->cr1 & LINP_CR1_M) != 0U) ? 11ULL : 10ULL) * bit_ns();      /* a 9-bit frame (M) is one bit longer */

    if (((s->cr2 & LINP_CR2_TE) == 0U) || s->berr_block)
    {
        return;                                              /* transmitter off, or held by an uncleared bit error: the byte is discarded */
    }
    s->n_tx++;
    if ((s->cr1 & LINP_CR1_M) != 0U)
    {
        s->n_tx9++;
    }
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
    if (!sim.in_engine)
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
    if (!sim.in_engine)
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
                    /* SBK toggled: one break character of 10 or 13 bit times (BRK13), one more with the 9-bit frame (M), then the idle bit. The bus delivers a break of
                       its own length (vb_set_break_bits, VB_BREAK_BITS): the SCI's own length is counted here, and the tests compare the two */
                    unsigned own = (((s->sr2 & LINP_SR2_BRK13) != 0U) ? 13U : 10U) + (((s->cr1 & LINP_CR1_M) != 0U) ? 1U : 0U);

                    if (own == 13U)
                    {
                        s->n_brk13++;
                    }
                    else if (own == 14U)
                    {
                        s->n_brk14++;
                    }
                    else
                    {
                        s->n_brk_other++;
                    }
                    s->tx_end = s->sbk_t0 + (unsigned long long)own * bit_ns() + bit_ns();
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
    ev_by_isr[sim.in_isr ? (1U + (unsigned)sim.isr_ch) : 0U]++;
    vb_ext_note_event(sci, (lin_event_id_t)ev);
}

#if !LINP_DIRECT_CALL
static unsigned long u32v(const linp_u32 *c)
{
    return ((unsigned long)c->hi << 16) | (unsigned long)c->lo;
}
#endif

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

#if !LINP_DIRECT_CALL
        if ((p != NULL) && scis[s].used)
        {
            printf("SCI%u mode %u ep %u fseq %u rx_cnt %u | brk %lu fe %u ovr %u nf %u csum %u rdbk %u berr %u hdr %u shrt %u wake %u rx_ok %lu tx_ok %lu evdrop %u stale %u dec_n %lu thr_max %u orphan %u\n",
                   s, (unsigned)p->mode, (unsigned)p->ep, (unsigned)p->fseq, (unsigned)p->rx_cnt, u32v(&p->cnt.brk), (unsigned)p->cnt.fe, (unsigned)p->cnt.ovr,
                   (unsigned)p->cnt.nf, (unsigned)p->cnt.csum, (unsigned)p->cnt.rdbk, (unsigned)p->cnt.berr, (unsigned)p->cnt.hdr, (unsigned)p->cnt.shrt,
                   (unsigned)p->cnt.wake, u32v(&p->cnt.rx_ok), u32v(&p->cnt.tx_ok), (unsigned)p->cnt.evdrop, (unsigned)p->cnt.stale, u32v(&p->cnt.dec_n),
                   (unsigned)p->cnt.thr_max, (unsigned)p->cnt.orphan);
        }
#else
        if ((p != NULL) && scis[s].used)
        {
            printf("SCI%u mode %u rx_cnt %u\n", s, (unsigned)p->mode, (unsigned)p->rx_cnt);
        }
#endif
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
#if (LINP_TRACE_DEPTH > 0U) && !LINP_DIRECT_CALL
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
#endif
}


unsigned long sim_events_in_isr(int ch)
{
    return ((ch >= 0) && ((unsigned)ch < CHANNELS)) ? ev_by_isr[(unsigned)ch + 1U] : ev_by_isr[0];
}

static void sim_reset_hook(void)
{
    unsigned ch;

    memset(scis, 0, sizeof(scis));
    memset(&sim, 0, sizeof(sim));
    memset(ev_by_isr, 0, sizeof(ev_by_isr));
    for (ch = 0U; ch < CHANNELS; ch++)
    {
        sim.cfg_reg[ch] = 1U;                                    /* out of reset every request is for the CPU at level 1 (RM 6.3.2.4); the S12G has no such register */
    }
    sim.isr_ch = -1;
    sim.busy_level = LINP_RTI_IRQ_LEVEL;
    cfg_defaults();
    env_overrides();
#if !LINP_DIRECT_CALL
    memset(&linp_glob, 0, sizeof(linp_glob));
    linp_cpu_host_reset();
#endif
}

/* The bench's 500 us timer calls lin_lld_timeout_service itself unless an external node's tick hook is installed: here the tick is the models' own (the PIT or the TIM, an interrupt, linp_cpu_tick),
   so the bench's timer does nothing. */
static void bench_tick_does_nothing(vb_time_t now)
{
    (void)now;
}

void sim_install(void)
{
    vb_ext_set_reset_hook(sim_reset_hook);
    vb_ext_set_tick_hook(bench_tick_does_nothing);
    sim_reset_hook();
}

/* LINP_SIM_BREAK_REPORT set: at exit, what each SCI in use sent in the last run (the break option, LINP_BREAK_BITS: the tests check every break's length and that no byte
   went out as a 9-bit frame) */
static void sim_break_report(void)
{
    unsigned i;

    if (getenv("LINP_SIM_BREAK_REPORT") == NULL)
    {
        return;
    }
    for (i = 0U; i < NSCI; i++)
    {
        if (scis[i].used)
        {
            printf("sim sci %u: breaks 13 %lu 14 %lu other %lu, 9-bit bytes %lu, cr1 %02X\n", i, scis[i].n_brk13, scis[i].n_brk14, scis[i].n_brk_other, scis[i].n_tx9,
                   (unsigned)scis[i].cr1);
        }
    }
}

/* the bench programs know nothing about the models: they are hooked in before main() */
static void sim_auto_install(void) __attribute__((constructor));
static void sim_auto_install(void)
{
    sim_install();
    atexit(sim_dump);
    atexit(sim_break_report);
}

void sim_set_testpoint(void (*fn)(unsigned n))
{
    sim.testpoint = fn;
}

unsigned long sim_cpu_isr_runs(unsigned ch)
{
    return (ch < CHANNELS) ? sim.isr_runs[ch] : 0UL;
}

int sim_isr_channel(void)
{
    return sim.in_isr ? sim.isr_ch : -1;
}

unsigned sim_isr_level(void)
{
    return sim.cur_level;
}

unsigned long sim_cpu_vector_hits(unsigned ch)
{
    return (ch < CHANNELS) ? sim.irq_seen[ch] : 0UL;
}

unsigned long sim_unrouted_irqs(void)
{
    return sim.unrouted_irq;
}

void sim_unroute(unsigned ch)
{
    if (ch < CHANNELS)
    {
        sim.unrouted[ch] = 1;
    }
}

void sim_route_to_xgate(unsigned ch)
{
    if (ch < CHANNELS)
    {
        sim.cfg_reg[ch] = 0x81U;                                 /* RQST = 1, level 1: an application's XGATE set-up routed this vector to the XGATE */
    }
}

unsigned long sim_xgate_requests(unsigned ch)
{
    return (ch < CHANNELS) ? sim.xg_requests[ch] : 0UL;
}

unsigned long sim_ownership_checks(void)
{
    return sim.ownership_checks;
}

unsigned long sim_sci_lost_bytes(unsigned sci)
{
    return (sci < NSCI) ? scis[sci].n_lost : 0UL;
}

unsigned long sim_engine_entries_unmasked(void)
{
    return sim.unmasked_entries;
}

unsigned long sim_tick_hw_merges(void)
{
    return sim.tick_hw_merges;
}

unsigned long sim_tick_timer_hz(void)
{
    return (unsigned long)tcnt_hz();
}

unsigned long sim_bus_reads(unsigned addr)
{
    return (addr < 0x400U) ? sim.bus_rd[addr] : 0UL;
}

unsigned long sim_bus_writes(unsigned addr)
{
    return (addr < 0x400U) ? sim.bus_wr[addr] : 0UL;
}

/* the application's registers around the port's: set before l_ifc_init (poke) and looked at after (peek), without counting as the port's accesses */
void sim_bus_poke8(unsigned addr, unsigned v)
{
    unsigned long r = sim.bus_rd[addr];
    unsigned long w = sim.bus_wr[addr];

    linp_host_bus_wr8(addr, (linp_u8)v);
    sim.bus_rd[addr] = r;
    sim.bus_wr[addr] = w;
}

unsigned sim_bus_peek8(unsigned addr)
{
    unsigned long r = sim.bus_rd[addr];
    unsigned v = linp_host_bus_rd8(addr);

    sim.bus_rd[addr] = r;
    return v;
}

void sim_tim_flag_set(unsigned mask)
{
    sim.tim_flag |= mask;                                         /* a flag of the application's own channel that is pending */
    irq_update();
}

unsigned sim_tim_flags(void)
{
    return sim.tim_flag;
}

unsigned sim_int_cfdata(unsigned ch)
{
#if PART_HAS_LEVELS
    return (ch < CHANNELS) ? sim.cfg_reg[ch] : 0U;
#else
    (void)ch;
    return 0U;
#endif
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
        case SIM_REG_CR1: return s->cr1;
        case SIM_REG_BRK13: return s->n_brk13;
        case SIM_REG_BRK14: return s->n_brk14;
        case SIM_REG_BRK_OTHER: return s->n_brk_other;
        case SIM_REG_TX9: return s->n_tx9;
        default: return 0UL;
    }
}

void sim_cpu_write_xg_field_for_test(unsigned sci)
{
    linp_inst_t *p = inst_of(sci);

    if (p != NULL)
    {
        p->activity = (linp_u8)(p->activity + 7U);        /* a field the engine owns */
    }
}

void sim_sci_cr1_set_for_test(unsigned sci, unsigned bits)
{
    if (sci < NSCI)
    {
        scis[sci].cr1 = (linp_u8)(scis[sci].cr1 | bits);
    }
}

void sim_force_sci_flags(unsigned sci, unsigned asr1_set)
{
    if ((sci < NSCI) && scis[sci].used)
    {
        scis[sci].asr1 = (linp_u8)(scis[sci].asr1 | asr1_set);
        irq_update();
    }
}
