/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.c (tests/ports/lpc55-flexcomm) - register-level models for the host tests of the FLEXCOMM port (ports/lpc55-flexcomm/): the Flexcomm USART function (CFG, CTL, STAT with its
 * flags that clear by writing 1, the break detector and its two edges, INTENSET, BRG and OSR, the 16-entry receive and transmit FIFOs with the flags of each received entry, the FIFO
 * interrupts), the tick CTIMER (a free-running 32-bit counter, MR0 to MR3 as equality matches with their own flags), the NVIC (eight priorities, enables, pending), SYSCON's clock
 * select, divider, gate and reset registers, IOCON, and the CPU's interrupt mask. They sit on the bench's virtual bus through the hook of tests/bench/vbus_ext.h, so the bench's scenarios,
 * scripted nodes and faults run unchanged against the port's real engine, and ports/lpc55-flexcomm/src/linp_hal_flexcomm.c runs as it is against the register bus below.
 *
 * Written from the LPC553x Reference Manual Rev. 4 (chapter 41 Flexcomm, 33 CTIMER, 8 SYSCON, 7 IOCON, 5 interrupts) and the Arm architecture's NVIC. Where the manual
 * says two things (DESIGN.md section 11) the model has a switch for each reading (sim.h): a test that must hold under both runs under both. What it models and what it does not:
 * tests/ports/lpc55-flexcomm/README.md.
 *
 * Checks that run all the time (a violation prints a line and stops the run with status 3):
 *   ownership  - the engine never writes a field the CPU side owns and the CPU side never writes one the engine owns (linp_shared.h tags), compared at every entry and exit of the engine;
 *   register   - the engine's virtual registers and sequences are used from the engine only (counted per slot);
 *   critical   - the engine is only entered from a context nothing else that enters it can preempt: with PRIMASK set, or from an interrupt at the core's NVIC priority; never while it runs;
 *   part       - a register the part does not have, an address the model does not decode, a USART register before the USART function is selected, a Flexcomm whose bus clock is off,
 *                a Flexcomm that is not a LIN slot, a read of an empty FIFO, a write to a full one, a Flexcomm touched before the board's pins were set: all stop the run.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#include <stdint.h>

#include "lin.h"
#include "vbus.h"
#include "vbus_ext.h"

#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_host.h"
#include "linp_diag.h"
#include "sim.h"

#define NSLOT 3U
#define NFC 8U
#define NSRC (NSLOT + 1U)                 /* interrupt sources: the Flexcomm of each slot, then the tick CTIMER */
#define FIFO_DEPTH 16U
#define NIRQ 96U

static const uint32_t fc_base_tab[NFC] = LINP_PART_FC_BASES;
static const unsigned slot_fc[NSLOT] = { LINP_SLOT0_FLEXCOMM, LINP_SLOT1_FLEXCOMM, LINP_SLOT2_FLEXCOMM };
static const unsigned slot_on[NSLOT] = { LINP_SCI0_ENABLED, LINP_SCI1_ENABLED, LINP_SCI2_ENABLED };

typedef struct
{
    uint8_t data;
    uint32_t flags;
    int in_break_window;               /* written while a break was held (the continuous reading): a stray character */
} rx_entry_t;

typedef struct
{
    int used;                          /* bound to a LIN slot (the bench's external node) */
    unsigned fc;
    int slot;
    uint32_t pselid;
    uint32_t cfg;
    uint32_t ctl;
    uint32_t stat;                     /* the flags that clear by writing 1: DELTARXBRK, START, FRAMERRINT ... (not RXBRK, which is a level) */
    uint32_t intenset;
    uint32_t brg;
    uint32_t osr;
    uint32_t fifocfg;
    uint32_t fifotrig;
    uint32_t fifointenset;
    int rxbrk;                         /* STAT.RXBRK: the detector's state */
    int rxerr;
    int txerr;
    rx_entry_t rx[FIFO_DEPTH];
    unsigned rxn;
    struct
    {
        uint8_t v;
        int in_break_window;
    } tx[FIFO_DEPTH];
    unsigned txn;
    vb_time_t tx_end;                  /* the transmitter is busy until */
    int brk_hold;                      /* TXBRKEN is holding the line dominant (the continuous reading) */
    int tx_stall;                      /* a fault of the test: the transmitter takes no character from its FIFO */
    vb_time_t pend_flag_at;            /* a break flag (the rise) is due at this time and has not been applied (0: none) */
    int pend_flag_own;                 /* it is the flag of the node's own break (its fall was scheduled with it) */
    int early_own;                     /* the receiver has already reported the node's own break (11 bit times in): the bus's delivery of it at its end is not a second one */
    vb_time_t brk_t0;
    unsigned long long gen;            /* events of an older generation are dead */
    unsigned long long hold_gen;
    unsigned long n_rx;
    unsigned long n_lost;
    unsigned long n_tx;
    unsigned long n_breaks;
    unsigned long n_short;
    unsigned long n_stray;
    unsigned long vreg_access;         /* uses of the engine's virtual registers outside the engine */
    unsigned long rx_max;
    vb_time_t last_hold_len;
    unsigned noise_left;               /* bytes still to receive with RXNOISE (sim_fc_noise_next) */
    unsigned refill_left;              /* entries still to put back as an interrupt reads them (sim_fc_feed) */
    vb_time_t brk_end_at;              /* the end of the last break the module sent, until the next character starts (0: none) */
    vb_time_t last_delim;              /* the recessive time between that end and the next start bit */
    vb_time_t en_at;                   /* the receiver was last enabled (CFG.ENABLE 0 -> 1) at this time */
} fc_t;

static fc_t fcs[NFC];

static struct
{
    /* the CPU, the NVIC and its interrupt sources */
    int irq_off;                       /* PRIMASK */
    int in_isr;
    int isr_ch;                        /* the channel of the running interrupt routine, or -1 */
    unsigned exec_prio;                /* the NVIC priority of what runs: 8 for the main loop */
    vb_time_t busy_until;
    unsigned busy_prio;
    int busy_masked;
    vb_time_t sched_at;
    uint32_t iser[3];
    uint8_t ipr[NIRQ];
    int pend[NIRQ];
    int unrouted[NSRC];
    int line_prev[NSRC];
    vb_time_t asserted_at[NSRC];
    unsigned long isr_runs[NSRC];
    unsigned long irq_seen[NSRC];
    unsigned long unrouted_irq;
    /* SYSCON */
    uint32_t presetctrl1;
    uint32_t presetctrl2;
    uint32_t ahbclkctrl1;
    uint32_t ahbclkctrl2;
    uint32_t clkunlock;
    uint32_t fcclksel[NFC];
    uint32_t fcclkdiv[NFC];
    uint32_t ctclksel[5];
    uint32_t ctclkdiv[5];
    uint32_t frgctrl[NFC];
    uint32_t frgclksel[NFC];
    unsigned div_unstable_left[16];
    unsigned long clk_writes_lost;
    uint32_t iocon[64];
    /* the tick CTIMER */
    uint32_t ct_ir;
    uint32_t ct_tcr;
    uint32_t ct_pr;
    uint32_t ct_mcr;
    uint32_t ct_mr[4];
    uint32_t ct_tc_base;               /* the counter at ct_t0 */
    vb_time_t ct_t0;
    unsigned long long ct_gen[4];
    int ct_fired[4];                   /* a match has been delivered for the compare value ct_fired_mr[n] (cleared when the register is written) */
    uint32_t ct_fired_mr[4];
    int ct_missed[4];                  /* the compare was written too close ahead of the counter and was passed before it took effect (ct_mr_late_counts) */
    unsigned long ct_missed_n;
    unsigned long ct_reasserts;
    unsigned long tick_hw_merges;
    /* the engine and the checks */
    int in_engine;
    unsigned long unmasked_entries;
    sim_config_t cfg;
    vb_time_t hold_from;
    vb_time_t hold_to;
    vb_time_t poll_adv_ns;             /* time the code in this interrupt has spent in bounded polls: the counter reads later and a pending flag arrives */
    unsigned long stat_race_hits;
    void (*testpoint)(unsigned n);
    unsigned long ownership_checks;
    int own_valid;
    unsigned char own_cpu[NSLOT][sizeof(linp_inst_t)];
    unsigned char own_xg[NSLOT][sizeof(linp_inst_t)];
    unsigned long bus_faults;
    unsigned long pin_calls[NSLOT];
    unsigned long phy_on[NSLOT];
    unsigned long phy_off[NSLOT];
} sim;

static unsigned long ev_by_isr[NSRC + 1U];

static void irq_update(void);
static void dispatch_event(void *ctx, unsigned a, unsigned long long b);
static void ct_arm(unsigned n);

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

static void failf(const char *fmt, unsigned long a, unsigned long b)
{
    char buf[200];

    snprintf(buf, sizeof(buf), fmt, a, b);
    sim.bus_faults++;
    fail(buf);
}

static linp_inst_t *inst_of(unsigned slot)
{
#if LINP_SCI0_ENABLED
    if (slot == 0U)
    {
        return &linp_sci0;
    }
#endif
#if LINP_SCI1_ENABLED
    if (slot == 1U)
    {
        return &linp_sci1;
    }
#endif
#if LINP_SCI2_ENABLED
    if (slot == 2U)
    {
        return &linp_sci2;
    }
#endif
    return NULL;
}

static int slot_of_fc(unsigned fc)
{
    unsigned s;

    for (s = 0U; s < NSLOT; s++)
    {
        if (slot_on[s] && (slot_fc[s] == fc))
        {
            return (int)s;
        }
    }
    return -1;
}

/* ---- configuration ----------------------------------------------------------------------------------------------------------------- */
static void cfg_defaults(void)
{
    memset(&sim.cfg, 0, sizeof(sim.cfg));
    sim.cfg.check_ownership = 1;
    sim.cfg.pit_period_pct = 100U;
    sim.cfg.txbrk_reading = 0U;
    sim.cfg.txbrk_selfclear = 1U;
    sim.cfg.break_delim_bits = 1U;
    sim.cfg.break_threshold_bits = 11U;
    sim.cfg.break_char = 1U;
    sim.cfg.break_flag_delay_x10 = 5U;
    sim.cfg.break_flag_mode = 0U;
    sim.cfg.rxlvl_edge = 0U;
    sim.cfg.own_break_early = 1U;
    sim.cfg.rxbrk_at_enable = 1U;              /* observed on a part (no published record): a line held dominant at the enable is flagged the threshold after it, with no start detected */
    sim.cfg.clkunlock_enforced = 2U;           /* observed on a part (no published record; DESIGN.md O-5): raising CLKUNLOCK to 1 freezes the clock configuration, a write to a select or divider is lost while it is 1 */
    sim.cfg.clkdiv_unstable_reads = 0U;
    sim.cfg.fro12_hz = 12000000UL;
    sim.cfg.main_hz = 12000000UL;
}

sim_config_t *sim_config(void)
{
    return &sim.cfg;
}

static void env_u(const char *name, unsigned *dst)
{
    const char *v = getenv(name);

    if ((v != NULL) && (v[0] != '\0'))
    {
        *dst = (unsigned)atol(v);
    }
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
    env_u("LINP_SIM_TXBRK_READING", &sim.cfg.txbrk_reading);
    env_u("LINP_SIM_TXBRK_SELFCLEAR", &sim.cfg.txbrk_selfclear);
    env_u("LINP_SIM_BREAK_DELIM_BITS", &sim.cfg.break_delim_bits);
    env_u("LINP_SIM_BREAK_THRESHOLD_BITS", &sim.cfg.break_threshold_bits);
    env_u("LINP_SIM_BREAK_CHAR", &sim.cfg.break_char);
    env_u("LINP_SIM_BREAK_FLAG_DELAY_X10", &sim.cfg.break_flag_delay_x10);
    env_u("LINP_SIM_BREAK_FLAG_MODE", &sim.cfg.break_flag_mode);
    env_u("LINP_SIM_RXLVL_EDGE", &sim.cfg.rxlvl_edge);
    env_u("LINP_SIM_OWN_BREAK_EARLY", &sim.cfg.own_break_early);
    env_u("LINP_SIM_CLKUNLOCK", &sim.cfg.clkunlock_enforced);
    env_u("LINP_SIM_STAT_RACE", &sim.cfg.stat_race);
    env_u("LINP_SIM_RXBRK_AT_ENABLE", &sim.cfg.rxbrk_at_enable);
    env_u("LINP_SIM_CT_MATCH_LEVEL", &sim.cfg.ct_match_level);
    env_u("LINP_SIM_CT_MR_LATE", &sim.cfg.ct_mr_late_counts);
    v = getenv("LINP_SIM_MAIN_HZ");
    if ((v != NULL) && (v[0] != '\0'))
    {
        sim.cfg.main_hz = (unsigned long)atol(v);
    }
    v = getenv("LINP_SIM_PHYS_BUS_HZ");
    if ((v != NULL) && (v[0] != '\0'))
    {
        sim.cfg.phys_bus_hz = (unsigned long)atol(v);
    }
}

/* ---- the CPU's interrupt mask, the engine's entry rules ------------------------------------------------------------------------------ */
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
        irq_update();                                           /* what was requested while PRIMASK was set is taken now */
    }
}

void linp_host_testpoint(unsigned n)
{
    if (sim.testpoint != NULL)
    {
        sim.testpoint(n);
    }
}

unsigned linp_host_spin_ns(unsigned ns)
{
    sim.poll_adv_ns += (vb_time_t)ns;
    return 0U;
}

unsigned linp_host_fhl(void)
{
    return (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? 1U : 0U;
}

/* ---- ownership check: the block's owners (linp_shared.h), byte by byte so that the field order may change ------------------------------------------------------------------- */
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

    for (s = 0U; s < NSLOT; s++)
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

    for (s = 0U; s < NSLOT; s++)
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

                    snprintf(buf, sizeof(buf), "single writer: %s wrote %s of slot %u (byte offset %u)", who, field_at(i), s, (unsigned)i);
                    fail(buf);
                }
            }
        }
    }
}

void linp_host_engine_enter(void)
{
    if (sim.in_engine)
    {
        fail("the byte engine is entered while it is running (two contexts in the engine)");
    }
    if (!sim.irq_off && !(sim.in_isr && (sim.exec_prio == (unsigned)LINP_NVIC_PRIO)))
    {
        sim.unmasked_entries++;
        fail("the byte engine is entered from a context that another entrant could preempt: only PRIMASK set or an interrupt at the core's NVIC priority may enter it (DESIGN.md 4)");
    }
    if (sim.cfg.check_ownership)
    {
        if (sim.own_valid)
        {
            compare(sim.own_xg, 0, "the CPU side");
        }
        snapshot(sim.own_cpu, 1);
    }
    sim.in_engine = 1;
}

void linp_host_engine_leave(void)
{
    sim.in_engine = 0;
    if (sim.cfg.check_ownership)
    {
        compare(sim.own_cpu, 1, "the engine");
        snapshot(sim.own_xg, 0);
        sim.own_valid = 1;
        sim.ownership_checks++;
    }
}

void linp_host_engine_cmd(void)
{
    linp_host_engine_enter();
    linp_engine_cmd();
    linp_host_engine_leave();
}

void linp_host_vreg_access(unsigned slot)
{
    if ((slot < NSLOT) && !sim.in_engine)
    {
        fcs[slot_fc[slot]].vreg_access++;
    }
}

/* ---- clocks (the real ones: what the registers give, from the real sources) ------------------------------------------------------------ */
static unsigned long src_hz_fc(unsigned sel)
{
    switch (sel)
    {
        case 0U: return sim.cfg.main_hz;
        case 2U: return sim.cfg.fro12_hz;
        case 3U: return 0UL;                                      /* the 96 MHz FRO's output is off at reset (RM 9.3.1.4) */
        case 4U: return 1000000UL;
        case 6U: return 32768UL;
        default: return 0UL;                                      /* 1 (documented two ways: the model gives no clock), 5 (MCLK), 7 */
    }
}

static unsigned long src_hz_ct(unsigned sel)
{
    switch (sel)
    {
        case 0U: return sim.cfg.main_hz;
        case 4U: return 1000000UL;
        case 6U: return 32768UL;
        default: return 0UL;                                      /* the PLLs, the 96 MHz FRO (off), MCLK, none */
    }
}

static unsigned long fc_func_hz(unsigned fc)
{
    uint32_t d = sim.fcclkdiv[fc];

    if (sim.cfg.phys_bus_hz != 0UL)
    {
        return sim.cfg.phys_bus_hz;
    }
    if ((d & LINP_CLKDIV_HALT) != 0U)
    {
        return 0UL;                                               /* the divider is stopped: no function clock (reset state) */
    }
    return src_hz_fc((unsigned)(sim.fcclksel[fc] & 7U)) / ((unsigned long)(d & LINP_CLKDIV_DIV) + 1UL);
}

static unsigned long ct_func_hz(void)
{
    uint32_t d = sim.ctclkdiv[LINP_TICK_CTIMER];

    if ((d & LINP_CLKDIV_HALT) != 0U)
    {
        return 0UL;
    }
    return src_hz_ct((unsigned)(sim.ctclksel[LINP_TICK_CTIMER] & 7U)) / ((unsigned long)(d & LINP_CLKDIV_DIV) + 1UL);
}

/* the counter's real rate in counts per second: the function clock over the prescaler, scaled by the timer-rate error that a scenario sets */
static unsigned long long ct_rate(void)
{
    unsigned long long r = (unsigned long long)ct_func_hz() / ((unsigned long long)sim.ct_pr + 1ULL);

    return (r * 100ULL) / (unsigned long long)sim.cfg.pit_period_pct;
}

unsigned long sim_tick_timer_hz(void)
{
    return (unsigned long)ct_rate();
}

static uint32_t ct_tc_at(vb_time_t t)
{
    unsigned long long dt;
    unsigned long long rate;
    unsigned long long counts;

    if ((sim.ct_tcr & LINP_TCR_CEN) == 0U)
    {
        return sim.ct_tc_base;
    }
    rate = ct_rate();
    dt = t - sim.ct_t0;
    counts = (dt / 1000000000ULL) * rate + ((dt % 1000000000ULL) * rate) / 1000000000ULL;
    return (uint32_t)((sim.ct_tc_base + counts) & 0xFFFFFFFFULL);
}

static void ct_rebase(void)
{
    sim.ct_tc_base = ct_tc_at(vb_now_ns());
    sim.ct_t0 = vb_now_ns();
}

/* ---- the Flexcomm USART ------------------------------------------------------------------------------------------------------------------- */
static void fc_kick_event(void *ctx, unsigned a, unsigned long long b);

/* the frame the port programs: 8 data bits, no parity, one stop bit (CFG bits 0, 3:2, 5:4 and 6); anything else, and the node's frames and everybody else's disagree */
static int fc_format_ok(const fc_t *f)
{
    return (f->cfg & 0x7DUL) == (LINP_CFG_ENABLE | LINP_CFG_DATALEN_8);
}

static unsigned long fc_baud_x100(const fc_t *f)
{
    unsigned long hz = fc_func_hz(f->fc);
    unsigned long osr = (unsigned long)(f->osr & 0xFU) + 1UL;
    unsigned long div = (unsigned long)(f->brg & 0xFFFFU) + 1UL;

    if (hz == 0UL)
    {
        return 0UL;
    }
    return (hz * 100UL) / (div * osr);
}

/* a node whose bit rate is off by more than the oversampled receiver can absorb corrupts every byte; 3.5 % is the limit used */
static int fc_baud_ok(const fc_t *f)
{
    long long actual = (long long)fc_baud_x100(f);
    long long diff = actual - 1920000LL;

    if ((actual == 0LL) || !fc_format_ok(f))
    {
        return 0;
    }
    if (diff < 0)
    {
        diff = -diff;
    }
    return (diff * 1000LL) <= (1920000LL * 35LL);
}

static int fc_enabled(const fc_t *f)
{
    return ((f->cfg & LINP_CFG_ENABLE) != 0U) && (fc_func_hz(f->fc) != 0UL);
}

static int fc_rx_ready(const fc_t *f)
{
    return fc_enabled(f) && ((f->fifocfg & LINP_FIFOCFG_ENABLERX) != 0U) && f->used;
}

static int fc_tx_ready(const fc_t *f)
{
    return fc_enabled(f) && ((f->fifocfg & LINP_FIFOCFG_ENABLETX) != 0U);
}

static unsigned fc_rx_trigger(const fc_t *f)
{
    return (unsigned)((f->fifotrig >> 16) & 0xFU) + 1U;
}

static int fc_peripheral_irq(const fc_t *f)
{
    return (f->intenset & f->stat & LINP_INTEN_ALL) != 0U;
}

static int fc_rxlvl_flag(const fc_t *f)
{
    return ((f->fifotrig & LINP_FIFOTRIG_RXLVLENA) != 0U) && (f->rxn >= fc_rx_trigger(f));
}

/* the module's one interrupt line: the FIFO's level and error interrupts that are enabled, and the USART's own enabled flags */
static int fc_line(const fc_t *f)
{
    if (!fc_enabled(f))
    {
        return 0;
    }
    return (((f->fifointenset & LINP_FIFOINT_RXERR) != 0U) && f->rxerr) || (((f->fifointenset & LINP_FIFOINT_TXERR) != 0U) && f->txerr) ||
           (((f->fifointenset & LINP_FIFOINT_RXLVL) != 0U) && fc_rxlvl_flag(f) && !sim.cfg.rxlvl_edge) || fc_peripheral_irq(f);
}

static void nvic_pend(unsigned irq)
{
    if (irq < NIRQ)
    {
        sim.pend[irq] = 1;
    }
}

/* STAT.START: the receiver saw a start (a falling edge of its input) since software last cleared it. Observed on a part (no published record): a break the line enters while the receiver is on sets it before
   the break's flag; a line already dominant when the receiver is enabled never does (its flag, the threshold after the enable, comes with START clear) */
static void fc_start_seen(fc_t *f)
{
    if (fc_rx_ready(f))
    {
        f->stat |= LINP_STAT_START;
    }
}

static void fc_push(fc_t *f, uint8_t data, uint32_t flags)
{
    if (!fc_rx_ready(f))
    {
        return;
    }
    f->stat |= LINP_STAT_START;                                   /* every character began with a start bit */
    if (f->rxn >= FIFO_DEPTH)
    {
        f->rxerr = 1;                                             /* the FIFO overflowed: the entry that arrives is lost (the manual does not say which is) */
        f->n_lost++;
    }
    else
    {
        f->rx[f->rxn].data = data;
        f->rx[f->rxn].flags = flags;
        f->rxn++;
        f->n_rx++;
        if ((unsigned long)f->rxn > f->rx_max)
        {
            f->rx_max = f->rxn;
        }
        if (sim.cfg.rxlvl_edge && ((f->fifointenset & LINP_FIFOINT_RXLVL) != 0U) && fc_rxlvl_flag(f) && (f->rxn == fc_rx_trigger(f)))
        {
            nvic_pend(LINP_PART_FC_IRQ(f->fc));                  /* the level increased to the trigger: one request, not a level */
            if (f->slot >= 0)
            {
                sim.asserted_at[f->slot] = vb_now_ns();          /* the request has a time, so the interrupt's latency counts from it as it does for a level */
            }
        }
    }
    irq_update();
}

static int tracing(void)
{
    static int t = -1;

    if (t < 0)
    {
        t = (getenv("LINP_SIM_TRACE") != NULL) ? 1 : 0;
    }
    return t;
}

static void fc_flag_break_edge(fc_t *f, int level)
{
    if (tracing())
    {
        printf("[%llu ns] fc%u RXBRK -> %d\n", (unsigned long long)vb_now_ns(), f->fc, level);
    }
    f->rxbrk = level;
    f->stat |= LINP_STAT_DELTARXBRK;
    irq_update();
}

/* O-1: in LIN mode the break's character (0x00 with a framing error) enters the FIFO before the break's flag: the model pushes it at 10.5 bit times (the part: by 10.25), and the flag follows at 11 */
static void fc_push_break_char(fc_t *f)
{
    if ((sim.cfg.break_char != 0U) && ((f->cfg & LINP_CFG_LINMODE) != 0U))
    {
        fc_push(f, 0x00U, LINP_FIFORD_FRAMERR);
    }
}

static void fc_ev_rxbrk_fall(void *ctx, unsigned a, unsigned long long gen);

/* the flag's rise, at its time or earlier when the code that is polling STAT has used up the time (linp_host_spin_ns) */
static void fc_apply_flag_rise(fc_t *f)
{
    if (f->pend_flag_at == 0ULL)
    {
        return;
    }
    f->pend_flag_at = 0ULL;
    fc_start_seen(f);                                             /* a break that began while the receiver was on */
    if (f->pend_flag_own)
    {
        f->early_own = 1;
    }
    else
    {
        f->gen++;
        vb_ext_at(vb_now_ns() + bit_ns(), fc_ev_rxbrk_fall, f, 0U, f->gen);
    }
    fc_flag_break_edge(f, 1);
}

static void fc_ev_flag_rise(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    (void)gen;
    if (f->pend_flag_at != vb_now_ns())
    {
        return;                                                   /* the flag was applied early by a poll, or cancelled, or this is the event of an earlier one */
    }
    if (!fc_rx_ready(f))
    {
        f->pend_flag_at = 0ULL;
        return;
    }
    fc_apply_flag_rise(f);
}

static void fc_ev_break_char(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    if ((gen != f->gen) || !fc_rx_ready(f))
    {
        return;
    }
    fc_push_break_char(f);
}

static void fc_ev_rxbrk_fall(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    if ((gen != f->gen) || !fc_rx_ready(f) || !f->rxbrk)
    {
        return;
    }
    fc_flag_break_edge(f, 0);
}

/* a break that the bus delivered (at its end): the detector flags it now. LIN mode flags a dominant stretch of the threshold or more; otherwise the receiver sees a zero character with a
   framing error (RM 41.3.2.4, 41.3.2.5) */
static void fc_rx_break(fc_t *f, unsigned long long dominant_bits)
{
    fc_start_seen(f);
    if (((f->cfg & LINP_CFG_LINMODE) == 0U) || (dominant_bits < (unsigned long long)sim.cfg.break_threshold_bits))
    {
        /* not a break to the detector: 9 dominant bit times are a start bit and eight zero data bits with a good stop bit (the byte 0x00); the stop bit is sampled at 9.5 bit times, so 10 or more are
           a zero byte with a framing error (RM 41.3.2.4: a break is also seen as a character in standard mode) */
        if (dominant_bits >= 10ULL)
        {
            fc_push(f, 0x00U, LINP_FIFORD_FRAMERR);
        }
        else if (dominant_bits >= 9ULL)
        {
            fc_push(f, 0x00U, 0UL);
        }
        return;
    }
    fc_push_break_char(f);
    if (sim.cfg.break_flag_mode == 1U)
    {
        f->stat |= LINP_STAT_DELTARXBRK;                          /* the whole break between two reads: the change flag, the state already back */
        irq_update();
        return;
    }
    f->pend_flag_own = 0;
    f->pend_flag_at = vb_now_ns() + ((sim.cfg.break_char != 0U) ? (((vb_time_t)sim.cfg.break_flag_delay_x10 * bit_ns()) / 10ULL) : 0ULL);   /* the lag is the character's: a part with none flags at once */
    vb_ext_at(f->pend_flag_at, fc_ev_flag_rise, f, 0U, f->gen);
}

static int line_held(void)
{
    return (sim.hold_to != 0ULL) && (vb_now_ns() >= sim.hold_from) && (vb_now_ns() < sim.hold_to);
}

static void fc_on_break(void *ctx, vb_time_t t_start, vb_time_t t_end, int own)
{
    fc_t *f = (fc_t *)ctx;

    (void)t_start;
    (void)t_end;
    if (!fc_rx_ready(f) || !fc_baud_ok(f) || line_held())
    {
        return;
    }
    if (own && f->early_own)
    {
        f->early_own = 0;                                         /* reported 11 bit times into the break already (clean bus only): this is the same break, delivered at its end */
        return;
    }
    fc_rx_break(f, (unsigned long long)vb_ext_break_bits());
}

static void fc_on_break_lost(void *ctx, vb_time_t t_start, vb_time_t t_end)
{
    (void)ctx;
    (void)t_start;
    (void)t_end;
    /* the bus did not carry the node's break: its receiver sees nothing, and there is no bit-error detector to say so */
}

static void fc_on_byte(void *ctx, vb_time_t t_end, linp_u8 wire, unsigned flags, linp_u8 sent, int own, int idx)
{
    fc_t *f = (fc_t *)ctx;

    (void)t_end;
    (void)sent;
    (void)own;
    (void)idx;
    if (!fc_rx_ready(f) || line_held())
    {
        return;
    }
    if (!fc_baud_ok(f))
    {
        fc_push(f, (uint8_t)(wire ^ 0x5AU), LINP_FIFORD_FRAMERR);   /* every byte of a node at the wrong bit rate arrives as noise with a bad stop bit */
        return;
    }
    if ((flags & VB_EXT_DROPPED) != 0U)
    {
        return;                                                   /* the node's own byte did not come back: nothing is received */
    }
    if ((flags & VB_EXT_OVERRUN) != 0U)
    {
        f->rxerr = 1;                                             /* the bench lost a byte on top of an unread one: the FIFO overflow flag */
        f->n_lost++;
        irq_update();
        return;
    }
    if (f->noise_left > 0U)
    {
        f->noise_left--;
        f->stat |= LINP_STAT_RXNOISEINT;                          /* a sample of the byte disagreed with the others: the entry is flagged, the byte is kept (RM 41.3.5.1.4, 41.3.5.13) */
        fc_push(f, wire, LINP_FIFORD_RXNOISE | (((flags & VB_EXT_FRAMING) != 0U) ? LINP_FIFORD_FRAMERR : 0UL));
        return;
    }
    fc_push(f, wire, ((flags & VB_EXT_FRAMING) != 0U) ? LINP_FIFORD_FRAMERR : 0UL);
}

static void fc_ev_pulse_byte(void *ctx, unsigned a, unsigned long long b)
{
    fc_t *f = (fc_t *)ctx;

    (void)b;
    fc_push(f, (uint8_t)(a & 0xFFU), (((a >> 8) & 1U) != 0U) ? LINP_FIFORD_FRAMERR : 0UL);
}

/* a dominant pulse: the receiver sees a start bit, samples each data bit at (i + 1.5) bit times after the falling edge and the stop bit at 9.5; a pulse of the break threshold or more is a break */
static void fc_on_pulse(void *ctx, vb_time_t t_end, vb_time_t len_ns)
{
    fc_t *f = (fc_t *)ctx;
    unsigned long long t = bit_ns();
    unsigned long long start;
    unsigned i;
    unsigned v = 0xFFU;
    unsigned fe = 0U;
    unsigned long long when;

    if (!fc_rx_ready(f) || !fc_baud_ok(f) || line_held() || (len_ns * 2ULL <= t))
    {
        return;                                                   /* shorter than half a bit: the start bit is not confirmed */
    }
    if (((f->cfg & LINP_CFG_LINMODE) != 0U) && (len_ns >= (unsigned long long)sim.cfg.break_threshold_bits * t))
    {
        fc_rx_break(f, (unsigned long long)(len_ns / t));
        return;
    }
    start = t_end - len_ns;
    for (i = 0U; i < 8U; i++)
    {
        if ((len_ns * 2ULL) > (2ULL * i + 3ULL) * t)              /* (i + 1.5) bit times < the pulse length */
        {
            v &= ~(1U << i);
        }
    }
    if ((len_ns * 2ULL) > 19ULL * t)                              /* the stop bit sample (9.5 bit times) is dominant too */
    {
        fe = 1U;
    }
    when = start + (19ULL * t) / 2ULL;
    if (when < t_end)
    {
        when = t_end;
    }
    vb_ext_at(when, fc_ev_pulse_byte, f, v | (fe << 8), 0ULL);
}

static void ev_hold_edge(void *ctx, unsigned level, unsigned long long b)
{
    unsigned fc;

    (void)ctx;
    (void)b;
    for (fc = 0U; fc < NFC; fc++)
    {
        fc_t *f = &fcs[fc];

        if (!fc_rx_ready(f) || ((f->cfg & LINP_CFG_LINMODE) == 0U))
        {
            continue;
        }
        if (level != 0U)
        {
            if (line_held() && !f->rxbrk && (f->en_at <= sim.hold_from))
            {
                f->stat |= LINP_STAT_START;                       /* the line fell while the receiver was on: a start */
                fc_flag_break_edge(f, 1);                         /* the line has been dominant for the threshold */
            }
            /* a hold that began before the receiver was enabled is the reading of sim_config_t.rxbrk_at_enable (fc_ev_held_at_enable), not this edge */
        }
        else if (f->rxbrk && !line_held())
        {
            fc_flag_break_edge(f, 0);
        }
    }
}

/* reading 1 of a line held dominant at the enable: the detector counts the threshold from the enable and flags it then, with no start (STAT.START stays clear). `en` is the enable's time:
   a later switch-off and on makes this event dead */
static void fc_ev_held_at_enable(void *ctx, unsigned a, unsigned long long en)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    if (((vb_time_t)en != f->en_at) || !fc_rx_ready(f) || ((f->cfg & LINP_CFG_LINMODE) == 0U) || !line_held() || f->rxbrk)
    {
        return;
    }
    fc_flag_break_edge(f, 1);
}

void sim_hold_dominant(vb_time_t from, vb_time_t to)
{
    sim.hold_from = from;
    sim.hold_to = to;
    vb_ext_at(from + (vb_time_t)sim.cfg.break_threshold_bits * bit_ns(), ev_hold_edge, NULL, 1U, 0ULL);
    vb_ext_at(to, ev_hold_edge, NULL, 0U, 0ULL);
}

static const vb_ext_ops_t fc_ops = { fc_on_break, fc_on_break_lost, fc_on_byte, fc_on_pulse };

/* the transmitter: characters leave the FIFO one at a time as the line is free; a break character when TXBRKEN asks for one in the reading where it is one-shot */
static void fc_tx_run(fc_t *f)
{
    vb_time_t now = vb_now_ns();

    while ((f->txn > 0U) && (f->tx_end <= now) && ((f->ctl & LINP_CTL_TXDIS) == 0U) && !f->brk_hold && !f->tx_stall && fc_tx_ready(f))
    {
        uint8_t v = f->tx[0].v;
        int stray = f->tx[0].in_break_window;
        unsigned i;
        vb_time_t t0 = now;

        for (i = 1U; i < f->txn; i++)
        {
            f->tx[i - 1U] = f->tx[i];
        }
        f->txn--;
        if (!fc_baud_ok(f))
        {
            f->tx_end = t0 + 10ULL * bit_ns();
            continue;                                             /* a wrong bit rate: the bus sees nothing it can use */
        }
        if (((f->ctl & LINP_CTL_TXBRKEN) != 0U) && ((f->cfg & LINP_CFG_LINMODE) != 0U) && (sim.cfg.txbrk_reading == 0U))
        {
            /* LIN mode, TXBRKEN and a character: a break of the bus's break length, then the delimiter (RM 41.3.2.5) */
            if (vb_ext_tx_break((unsigned)f->slot, t0) == 0)
            {
                f->n_breaks++;
            }
            f->last_hold_len = (vb_time_t)vb_ext_break_bits() * bit_ns();
            f->brk_end_at = t0 + f->last_hold_len;
            f->tx_end = t0 + ((vb_time_t)vb_ext_break_bits() + (vb_time_t)sim.cfg.break_delim_bits) * bit_ns();
            if (sim.cfg.own_break_early != 0U)
            {
                f->gen++;
                if ((unsigned long long)sim.cfg.break_threshold_bits <= (unsigned long long)vb_ext_break_bits())
                {
                    vb_ext_at(t0 + (21ULL * bit_ns()) / 2ULL, fc_ev_break_char, f, 0U, f->gen);                      /* the character, 10.5 bit times in */
                    f->pend_flag_own = 1;
                    f->pend_flag_at = t0 + (vb_time_t)sim.cfg.break_threshold_bits * bit_ns();
                    vb_ext_at(f->pend_flag_at, fc_ev_flag_rise, f, 0U, f->gen);
                    vb_ext_at(t0 + (vb_time_t)vb_ext_break_bits() * bit_ns(), fc_ev_rxbrk_fall, f, 0U, f->gen);
                }
            }
            if (sim.cfg.txbrk_selfclear != 0U)
            {
                f->ctl &= ~LINP_CTL_TXBRKEN;
            }
        }
        else
        {
            f->tx_end = t0 + 10ULL * bit_ns();
            f->n_tx++;
            if ((f->brk_end_at != 0ULL) && (t0 >= f->brk_end_at))
            {
                f->last_delim = t0 - f->brk_end_at;                  /* the delimiter: from the break's end to this start bit */
            }
            f->brk_end_at = 0ULL;
            if (stray && (v == 0x00U))
            {
                f->n_stray++;                                     /* the dummy character written while a break was held: it goes out after the break */
            }
            (void)vb_ext_tx_byte((unsigned)f->slot, f->tx_end, v);   /* muted: the line stays recessive and nothing comes back */
        }
    }
    if ((f->txn > 0U) && (f->tx_end > now))
    {
        vb_ext_at(f->tx_end, fc_kick_event, f, 0U, 0ULL);          /* start the next character when this one is done (idempotent: it carries no generation, so it cannot cancel a pending break edge) */
    }
}

static void fc_kick_event(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    (void)gen;
    fc_tx_run(f);
    irq_update();
}

static void fc_ev_hold_rise(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    if ((gen != f->hold_gen) || !f->brk_hold || (f->pend_flag_at != vb_now_ns()))
    {
        return;
    }
    fc_apply_flag_rise(f);                                        /* the line has been dominant for the threshold: the receiver flags it */
}

static void fc_ev_hold_char(void *ctx, unsigned a, unsigned long long gen)
{
    fc_t *f = (fc_t *)ctx;

    (void)a;
    if ((gen != f->hold_gen) || !f->brk_hold || !fc_rx_ready(f))
    {
        return;
    }
    fc_push_break_char(f);                                        /* 10.5 bit times into the held break: the character, then the flag */
}

static void fc_write_ctl(fc_t *f, uint32_t v)
{
    uint32_t old = f->ctl;
    vb_time_t now = vb_now_ns();

    if (tracing())
    {
        printf("[%llu ns] fc%u CTL %02X -> %02X\n", (unsigned long long)now, f->fc, (unsigned)old, (unsigned)v);
    }

    f->ctl = v & (LINP_CTL_TXBRKEN | LINP_CTL_TXDIS);
    if (((old & LINP_CTL_TXBRKEN) == 0U) && ((v & LINP_CTL_TXBRKEN) != 0U) && ((sim.cfg.txbrk_reading == 1U) || ((f->cfg & LINP_CFG_LINMODE) == 0U)))
    {
        /* continuous: the line is dominant from now (once a character in progress is done) until TXBRKEN is cleared */
        f->brk_hold = 1;
        f->brk_t0 = (f->tx_end > now) ? f->tx_end : now;
        f->hold_gen++;
        if (sim.cfg.own_break_early != 0U)
        {
            vb_ext_at(f->brk_t0 + (21ULL * bit_ns()) / 2ULL, fc_ev_hold_char, f, 0U, f->hold_gen);
            f->pend_flag_own = 1;
            f->pend_flag_at = f->brk_t0 + (vb_time_t)sim.cfg.break_threshold_bits * bit_ns();
            vb_ext_at(f->pend_flag_at, fc_ev_hold_rise, f, 0U, f->hold_gen);
        }
    }
    if (((old & LINP_CTL_TXBRKEN) != 0U) && ((v & LINP_CTL_TXBRKEN) == 0U) && f->brk_hold)
    {
        vb_time_t len = now - f->brk_t0;

        f->brk_hold = 0;
        f->hold_gen++;
        f->pend_flag_at = 0ULL;                                   /* a flag not yet due does not come */
        f->last_hold_len = len;
        f->brk_end_at = now;
        if (len >= (vb_time_t)vb_ext_break_bits() * bit_ns())
        {
            if (vb_ext_tx_break((unsigned)f->slot, f->brk_t0) == 0)
            {
                f->n_breaks++;
            }
        }
        else
        {
            f->n_short++;                                         /* held less than a break: no break on any bus */
        }
        f->tx_end = now + (vb_time_t)sim.cfg.break_delim_bits * bit_ns();
        if (f->rxbrk && (sim.cfg.own_break_early != 0U))
        {
            fc_flag_break_edge(f, 0);
        }
    }
    fc_tx_run(f);
    irq_update();
}

static void fc_reset_state(fc_t *f)
{
    unsigned fc = f->fc;
    int used = f->used;
    int slot = f->slot;
    unsigned long long g = f->gen + 1ULL;
    unsigned long n_rx = f->n_rx, n_lost = f->n_lost, n_tx = f->n_tx, n_br = f->n_breaks, n_sh = f->n_short, n_st = f->n_stray, va = f->vreg_access, mx = f->rx_max;

    memset(f, 0, sizeof(*f));
    f->fc = fc;
    f->used = used;
    f->slot = slot;
    f->gen = g;
    f->hold_gen = g;
    f->osr = LINP_OSR_16;
    f->n_rx = n_rx;
    f->n_lost = n_lost;
    f->n_tx = n_tx;
    f->n_breaks = n_br;
    f->n_short = n_sh;
    f->n_stray = n_st;
    f->vreg_access = va;
    f->rx_max = mx;
}

static uint32_t fc_stat_read(const fc_t *f)
{
    if ((f->pend_flag_at != 0ULL) && (vb_now_ns() + sim.poll_adv_ns >= f->pend_flag_at))
    {
        fc_apply_flag_rise((fc_t *)f);                            /* the poll has used up the time: the flag is there */
    }
    uint32_t s = f->stat;
    int idle = (f->txn == 0U) && (f->tx_end <= vb_now_ns()) && !f->brk_hold;

    if (f->rxbrk)
    {
        s |= LINP_STAT_RXBRK;
    }
    if (idle)
    {
        s |= LINP_STAT_TXIDLE;
    }
    if (idle && ((f->ctl & LINP_CTL_TXDIS) != 0U))
    {
        s |= LINP_STAT_TXDISSTAT;
    }
    s |= LINP_STAT_RXIDLE;
    return s;
}

static uint32_t fc_fifostat_read(const fc_t *f)
{
    uint32_t s = 0U;

    if (f->txerr)
    {
        s |= LINP_FIFOSTAT_TXERR;
    }
    if (f->rxerr)
    {
        s |= LINP_FIFOSTAT_RXERR;
    }
    if (f->txn == 0U)
    {
        s |= LINP_FIFOSTAT_TXEMPTY;
    }
    if (f->txn < FIFO_DEPTH)
    {
        s |= LINP_FIFOSTAT_TXNOTFULL;
    }
    if (f->rxn > 0U)
    {
        s |= LINP_FIFOSTAT_RXNOTEMPTY;
    }
    if (f->rxn >= FIFO_DEPTH)
    {
        s |= LINP_FIFOSTAT_RXFULL;
    }
    if (fc_peripheral_irq(f))
    {
        s |= 0x8U;                                                /* PERINT */
    }
    s |= (uint32_t)f->txn << 8;
    s |= (uint32_t)f->rxn << 16;
    return s;
}

static uint32_t fc_fifointstat_read(const fc_t *f)
{
    uint32_t s = 0U;

    if (((f->fifointenset & LINP_FIFOINT_TXERR) != 0U) && f->txerr)
    {
        s |= LINP_FIFOINT_TXERR;
    }
    if (((f->fifointenset & LINP_FIFOINT_RXERR) != 0U) && f->rxerr)
    {
        s |= LINP_FIFOINT_RXERR;
    }
    if (((f->fifointenset & LINP_FIFOINT_RXLVL) != 0U) && fc_rxlvl_flag(f))
    {
        s |= LINP_FIFOINT_RXLVL;
    }
    if (fc_peripheral_irq(f))
    {
        s |= 0x10U;
    }
    return s;
}

static fc_t *fc_checked(unsigned fc, uint32_t off, int is_write)
{
    fc_t *f = &fcs[fc];
    int slot = slot_of_fc(fc);

    (void)is_write;
    if (slot < 0)
    {
        failf("the port touched Flexcomm module %lu, which is not a LIN slot of this build (offset 0x%lX)", fc, off);
    }
    if (((sim.ahbclkctrl1 >> LINP_PART_FC_GATE_BIT(fc)) & 1U) == 0U)
    {
        failf("a bus fault: Flexcomm module %lu was accessed with its clock gate off (offset 0x%lX)", fc, off);
    }
    if (sim.pin_calls[slot] == 0UL)
    {
        failf("Flexcomm module %lu was touched before the board's pin hook ran (offset 0x%lX)", fc, off);
    }
    if ((off < LINP_FC_PSELID) && ((f->pselid & 7U) != LINP_PSELID_USART))
    {
        failf("a USART register of Flexcomm module %lu (offset 0x%lX) was accessed before the USART function was selected in PSELID", fc, off);
    }
    return f;
}

static uint32_t fc_read(unsigned fc, uint32_t off)
{
    fc_t *f = fc_checked(fc, off, 0);

    switch (off)
    {
        case LINP_FC_PSELID: return f->pselid | ((f->pselid & 7U) == LINP_PSELID_USART ? 0x10U : 0U);
        case LINP_FC_PID: return ((f->pselid & 7U) == LINP_PSELID_USART) ? 0xE0102100UL : 0UL;   /* the Flexcomm PID register: RM chapter 41 (Flexcomm) */
        case LINP_FC_CFG: return f->cfg;
        case LINP_FC_CTL: return f->ctl;
        case LINP_FC_STAT: return fc_stat_read(f);
        case LINP_FC_INTENSET: return f->intenset;
        case LINP_FC_BRG: return f->brg;
        case LINP_FC_INTSTAT: return f->intenset & f->stat & LINP_INTEN_ALL;
        case LINP_FC_OSR: return f->osr;
        case LINP_FC_FIFOCFG: return f->fifocfg;
        case LINP_FC_FIFOSTAT: return fc_fifostat_read(f);
        case LINP_FC_FIFOTRIG: return f->fifotrig;
        case LINP_FC_FIFOINTENSET: return f->fifointenset;
        case LINP_FC_FIFOINTSTAT: return fc_fifointstat_read(f);
        case LINP_FC_FIFOSIZE: return FIFO_DEPTH;
        case LINP_FC_FIFORD:
        case LINP_FC_FIFORDNOPOP:
        {
            uint32_t v;
            unsigned i;

            if (f->rxn == 0U)
            {
                failf("Flexcomm module %lu: a read of FIFORD with the receive FIFO empty (the manual does not say what it returns) (offset 0x%lX)", fc, off);
            }
            v = (uint32_t)f->rx[0].data | f->rx[0].flags;
            if (off == LINP_FC_FIFORD)
            {
                for (i = 1U; i < f->rxn; i++)
                {
                    f->rx[i - 1U] = f->rx[i];
                }
                f->rxn--;
                if ((f->refill_left > 0U) && sim.in_isr && (sim.isr_ch == f->slot))
                {
                    f->refill_left--;
                    fc_push(f, 0x55U, 0UL);                       /* the next one is already there (sim_fc_feed) */
                }
                irq_update();
            }
            return v;
        }
        default:
            failf("Flexcomm module %lu: a read of offset 0x%lX, a register the model does not give the port", fc, off);
            return 0U;
    }
}

static void fc_write(unsigned fc, uint32_t off, uint32_t v)
{
    fc_t *f = fc_checked(fc, off, 1);
    uint32_t old;

    switch (off)
    {
        case LINP_FC_PSELID:
            f->pselid = v & 0xFU;                                  /* PERSEL, LOCK */
            break;
        case LINP_FC_CFG:
            old = f->cfg;
            f->cfg = v & 0x00FFFFFFUL;
            if (((old & LINP_CFG_ENABLE) != 0U) && ((v & LINP_CFG_ENABLE) == 0U))
            {
                f->rxbrk = 0;                                      /* ENABLE = 0 resets the state machines and disables the interrupts */
                f->tx_end = vb_now_ns();
                f->brk_hold = 0;
                f->pend_flag_at = 0ULL;
                f->gen++;
                f->hold_gen++;
            }
            if (((old & LINP_CFG_ENABLE) == 0U) && ((v & LINP_CFG_ENABLE) != 0U))
            {
                f->en_at = vb_now_ns();
            }
            if (((old & LINP_CFG_ENABLE) == 0U) && ((v & LINP_CFG_ENABLE) != 0U) && ((v & LINP_CFG_LINMODE) != 0U) && line_held())
            {
                if (sim.cfg.rxbrk_at_enable == 2U)
                {
                    f->rxbrk = 1;                                  /* the detector shows the line's state at once: a break in progress, no change flag */
                }
                else if (sim.cfg.rxbrk_at_enable == 1U)
                {
                    vb_ext_at(vb_now_ns() + (vb_time_t)sim.cfg.break_threshold_bits * bit_ns(), fc_ev_held_at_enable, f, 0U, (unsigned long long)f->en_at);   /* counted from the enable, no start */
                }
                else
                {
                    /* the default: not seen until the line is released */
                }
            }
            irq_update();
            break;
        case LINP_FC_CTL:
            fc_write_ctl(f, v);
            break;
        case LINP_FC_STAT:
            if ((sim.cfg.stat_race != 0U) && ((v & LINP_STAT_DELTARXBRK) != 0U) && f->rxbrk)
            {
                sim.stat_race_hits++;
                f->rxbrk = 0;                                      /* the break ended after software read RXBRK = 1 and before it wrote the clear: the end's DELTARXBRK is wiped by that clear */
                f->gen++;
                f->stat |= LINP_STAT_DELTARXBRK;
            }
            f->stat &= ~(v & (LINP_STAT_DELTARXBRK | LINP_STAT_START | LINP_STAT_FRAMERRINT | LINP_STAT_PARITYERRINT | LINP_STAT_RXNOISEINT | LINP_STAT_ABERR | LINP_STAT_DELTACTS));
            irq_update();
            break;
        case LINP_FC_INTENSET:
            f->intenset |= v & LINP_INTEN_ALL;
            irq_update();
            break;
        case LINP_FC_INTENCLR:
            f->intenset &= ~(v & LINP_INTEN_ALL);
            irq_update();
            break;
        case LINP_FC_BRG:
            f->brg = v & 0xFFFFU;
            break;
        case LINP_FC_OSR:
            f->osr = v & 0xFU;
            break;
        case LINP_FC_FIFOCFG:
            f->fifocfg = v & (LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX);
            if ((v & LINP_FIFOCFG_EMPTYTX) != 0U)
            {
                f->txn = 0U;
            }
            if ((v & LINP_FIFOCFG_EMPTYRX) != 0U)
            {
                f->rxn = 0U;
            }
            irq_update();
            break;
        case LINP_FC_FIFOSTAT:
            if ((v & LINP_FIFOSTAT_RXERR) != 0U)
            {
                f->rxerr = 0;
            }
            if ((v & LINP_FIFOSTAT_TXERR) != 0U)
            {
                f->txerr = 0;
            }
            irq_update();
            break;
        case LINP_FC_FIFOTRIG:
            f->fifotrig = v & 0x000F0F03UL;
            irq_update();
            break;
        case LINP_FC_FIFOINTENSET:
            f->fifointenset |= v & LINP_FIFOINT_ALL;
            irq_update();
            break;
        case LINP_FC_FIFOINTENCLR:
            f->fifointenset &= ~(v & LINP_FIFOINT_ALL);
            irq_update();
            break;
        case LINP_FC_FIFOWR:
            if (f->txn >= FIFO_DEPTH)
            {
                failf("Flexcomm module %lu: a write to FIFOWR with the transmit FIFO full (offset 0x%lX)", fc, off);
            }
            if (tracing())
            {
                printf("[%llu ns] fc%lu FIFOWR %02X (txn %u)\n", (unsigned long long)vb_now_ns(), (unsigned long)fc, (unsigned)(v & 0xFFU), f->txn);
            }
            if ((f->fifocfg & LINP_FIFOCFG_ENABLETX) != 0U)
            {
                f->tx[f->txn].v = (uint8_t)(v & 0xFFU);
                f->tx[f->txn].in_break_window = f->brk_hold;
                f->txn++;
                fc_tx_run(f);
                irq_update();
            }
            break;
        default:
            failf("Flexcomm module %lu: a write to offset 0x%lX, a register the model does not give the port", fc, off);
            break;
    }
}

/* ---- the tick CTIMER ------------------------------------------------------------------------------------------------------------------ */
static void ct_match_event(void *ctx, unsigned n, unsigned long long gen)
{
    (void)ctx;
    if ((gen != sim.ct_gen[n]) || ((sim.ct_tcr & LINP_TCR_CEN) == 0U) || ((sim.ct_mcr & LINP_MCR_I(n)) == 0U))
    {
        return;
    }
    if ((int32_t)(ct_tc_at(vb_now_ns()) - sim.ct_mr[n]) < 0)
    {
        ct_arm(n);                                                 /* the event came a nanosecond before the count (rounding): look again */
        return;
    }
    if (((sim.ct_ir & LINP_IR_MR(n)) != 0U) && (n == 0U))
    {
        sim.tick_hw_merges++;                                      /* the flag was still set: this match merges into it */
    }
    sim.ct_ir |= LINP_IR_MR(n);
    sim.ct_fired[n] = 1;
    sim.ct_fired_mr[n] = sim.ct_mr[n];
    irq_update();                                                  /* (the same compare would match again a whole counter wrap later, 358 s at 12 MHz: not modelled, see ct_arm) */
}

static void ct_arm(unsigned n)
{
    unsigned long long rate = ct_rate();
    unsigned long long dt;

    sim.ct_gen[n]++;
    if (((sim.ct_tcr & LINP_TCR_CEN) == 0U) || ((sim.ct_mcr & LINP_MCR_I(n)) == 0U) || (rate == 0ULL) || sim.ct_missed[n])
    {
        return;                                                    /* (a missed compare matches a counter wrap later: not modelled) */
    }
    dt = (unsigned long long)((uint32_t)(sim.ct_mr[n] - ct_tc_at(vb_now_ns())));
    if ((dt == 0ULL) && sim.ct_fired[n] && (sim.ct_fired_mr[n] == sim.ct_mr[n]))
    {
        return;                                                    /* equal now, and this compare's match has been delivered: the next one is a counter wrap away (358 s at 12 MHz) and the port never leaves a compare alone that long: it is not modelled, and a far-future event per tick would fill the bench's event queue (16384) */
    }
    /* (equal now and not delivered yet: the counter reached the compare at this very instant and the event is still to run: deliver it now, as the part would have set its flag) */
    /* the first nanosecond at which the counter has reached the compare (rounded up, so it never comes early and does not drift) */
    vb_ext_at(vb_now_ns() + (dt * 1000000000ULL + rate - 1ULL) / rate, ct_match_event, NULL, n, sim.ct_gen[n]);
}

static void ct_arm_all(void)
{
    unsigned n;

    for (n = 0U; n < 4U; n++)
    {
        ct_arm(n);
    }
}

static int ct_gate_on(void)
{
    uint32_t reg = (LINP_PART_CT_GATE_SET(LINP_TICK_CTIMER) == LINP_SYSCON_AHBCLKCTRLSET1) ? sim.ahbclkctrl1 : sim.ahbclkctrl2;

    return ((reg >> LINP_PART_CT_GATE_BIT(LINP_TICK_CTIMER)) & 1U) != 0U;
}

static uint32_t ct_read(uint32_t off)
{
    if (!ct_gate_on())
    {
        failf("a bus fault: the tick CTIMER was read with its clock gate off (offset 0x%lX)%.0lu", off, 0UL);
    }
    switch (off)
    {
        case LINP_CT_IR: return sim.ct_ir;
        case LINP_CT_TCR: return sim.ct_tcr;
        case LINP_CT_TC: return ct_tc_at(vb_now_ns() + sim.poll_adv_ns);
        case LINP_CT_PR: return sim.ct_pr;
        case LINP_CT_MCR: return sim.ct_mcr;
        case LINP_CT_MR0:
        case LINP_CT_MR0 + 4U:
        case LINP_CT_MR0 + 8U:
        case LINP_CT_MR0 + 12U: return sim.ct_mr[(off - LINP_CT_MR0) >> 2];
        default:
            failf("a read of the tick CTIMER at offset 0x%lX, a register the model does not give the port%.0lu", off, 0UL);
            return 0U;
    }
}

static void ct_write(uint32_t off, uint32_t v)
{
    if (!ct_gate_on())
    {
        failf("a bus fault: the tick CTIMER was accessed with its clock gate off (offset 0x%lX)%.0lu", off, 0UL);
    }
    switch (off)
    {
        case LINP_CT_IR:
        {
            unsigned n;

            sim.ct_ir &= ~(v & 0xFFU);
            for (n = 0U; (n < 4U) && (sim.cfg.ct_match_level != 0U); n++)
            {
                if (((v & LINP_IR_MR(n)) != 0U) && ((sim.ct_mcr & LINP_MCR_I(n)) != 0U) && ((sim.ct_tcr & LINP_TCR_CEN) != 0U) && (ct_tc_at(vb_now_ns()) == sim.ct_mr[n]))
                {
                    sim.ct_ir |= LINP_IR_MR(n);                    /* the counter still equals the compare: the match condition sets the flag again */
                    sim.ct_reasserts++;
                }
            }
            irq_update();
            break;
        }
        case LINP_CT_TCR:
            ct_rebase();
            if ((v & LINP_TCR_CRST) != 0U)
            {
                sim.ct_tc_base = 0U;
                sim.ct_t0 = vb_now_ns();
            }
            sim.ct_tcr = v & (LINP_TCR_CEN | LINP_TCR_CRST);
            if ((v & LINP_TCR_CRST) != 0U)
            {
                sim.ct_tcr &= ~LINP_TCR_CEN;                      /* held in reset: not counting */
            }
            ct_arm_all();
            irq_update();
            break;
        case LINP_CT_PR:
            ct_rebase();
            sim.ct_pr = v;
            ct_arm_all();
            break;
        case LINP_CT_MCR:
            sim.ct_mcr = v & 0xFFFUL;
            ct_arm_all();
            irq_update();
            break;
        case LINP_CT_MR0:
        case LINP_CT_MR0 + 4U:
        case LINP_CT_MR0 + 8U:
        case LINP_CT_MR0 + 12U:
        {
            unsigned n = (off - LINP_CT_MR0) >> 2;

            sim.ct_mr[n] = v;
            sim.ct_fired[n] = 0;
            sim.ct_missed[n] = 0;
            if ((sim.cfg.ct_mr_late_counts != 0U) && ((sim.ct_tcr & LINP_TCR_CEN) != 0U) && ((uint32_t)(v - ct_tc_at(vb_now_ns())) <= (uint32_t)sim.cfg.ct_mr_late_counts))
            {
                sim.ct_missed[n] = 1;                              /* the counter is there before the new compare takes effect */
                sim.ct_missed_n++;
            }
            ct_arm(n);
            break;
        }
        default:
            failf("a write to the tick CTIMER at offset 0x%lX, a register the model does not give the port%.0lu", off, 0UL);
            break;
    }
}

/* ---- SYSCON, IOCON, NVIC ------------------------------------------------------------------------------------------------------------- */
static int clock_write_lost(void)
{
    if (((sim.cfg.clkunlock_enforced == 1U) && ((sim.clkunlock & 1U) == 0U)) || ((sim.cfg.clkunlock_enforced == 2U) && ((sim.clkunlock & 1U) != 0U)))
    {
        sim.clk_writes_lost++;
        return 1;
    }
    return 0;
}

static uint32_t div_read(uint32_t stored, unsigned idx)
{
    uint32_t v = stored;

    if (sim.div_unstable_left[idx] > 0U)
    {
        v |= LINP_CLKDIV_UNSTABLE;
        if (sim.div_unstable_left[idx] != 0xFFFFU)
        {
            sim.div_unstable_left[idx]--;
        }
    }
    return v;
}

static void div_wrote(unsigned idx)
{
    sim.div_unstable_left[idx] = (unsigned)sim.cfg.clkdiv_unstable_reads;
}

static void fc_hard_reset(unsigned fc)
{
    int slot = slot_of_fc(fc);

    if (slot >= 0)
    {
        fc_reset_state(&fcs[fc]);
        irq_update();
    }
}

static uint32_t syscon_read(uint32_t off)
{
    unsigned n;

    switch (off)
    {
        case LINP_SYSCON_PRESETCTRL1: return sim.presetctrl1;
        case LINP_SYSCON_AHBCLKCTRL1: return sim.ahbclkctrl1;
        case LINP_SYSCON_AHBCLKCTRL2: return sim.ahbclkctrl2;
        case LINP_SYSCON_CLKUNLOCK: return sim.clkunlock;
        default: break;
    }
    if ((off >= LINP_SYSCON_FCCLKSEL0) && (off < LINP_SYSCON_FCCLKSEL0 + 4U * NFC))
    {
        return sim.fcclksel[(off - LINP_SYSCON_FCCLKSEL0) >> 2];
    }
    if ((off >= LINP_SYSCON_CTIMERCLKSEL0) && (off < LINP_SYSCON_CTIMERCLKSEL0 + 20U))
    {
        return sim.ctclksel[(off - LINP_SYSCON_CTIMERCLKSEL0) >> 2];
    }
    if ((off >= LINP_SYSCON_FLEXCOMM0CLKDIV) && (off < LINP_SYSCON_FLEXCOMM0CLKDIV + 4U * NFC))
    {
        n = (off - LINP_SYSCON_FLEXCOMM0CLKDIV) >> 2;
        return div_read(sim.fcclkdiv[n], n);
    }
    if ((off >= LINP_SYSCON_CTIMER0CLKDIV) && (off < LINP_SYSCON_CTIMER0CLKDIV + 20U))
    {
        n = (off - LINP_SYSCON_CTIMER0CLKDIV) >> 2;
        return div_read(sim.ctclkdiv[n], 8U + n);
    }
    failf("a read of SYSCON offset 0x%lX, a register the model does not give the port%.0lu", off, 0UL);
    return 0U;
}

static void syscon_write(uint32_t off, uint32_t v)
{
    unsigned n;

    switch (off)
    {
        case LINP_SYSCON_PRESETCTRLSET1:
            sim.presetctrl1 |= v;
            for (n = 0U; n < NFC; n++)
            {
                if (((v >> LINP_PART_FC_GATE_BIT(n)) & 1U) != 0U)
                {
                    fc_hard_reset(n);
                }
            }
            return;
        case LINP_SYSCON_PRESETCTRLCLR1:
            sim.presetctrl1 &= ~v;
            return;
        case LINP_SYSCON_PRESETCTRLSET2:
            sim.presetctrl2 |= v;                                  /* CTIMER3 and CTIMER4 (RM 8.5.1.9): the model keeps the bits only */
            return;
        case LINP_SYSCON_PRESETCTRLCLR2:
            sim.presetctrl2 &= ~v;
            return;
        case LINP_SYSCON_AHBCLKCTRLSET1:
            sim.ahbclkctrl1 |= v;
            return;
        case LINP_SYSCON_AHBCLKCTRLCLR1:
            sim.ahbclkctrl1 &= ~v;
            return;
        case LINP_SYSCON_AHBCLKCTRLSET2:
            sim.ahbclkctrl2 |= v;
            return;
        case LINP_SYSCON_AHBCLKCTRLCLR2:
            sim.ahbclkctrl2 &= ~v;
            return;
        case LINP_SYSCON_CLKUNLOCK:
            sim.clkunlock = v;
            return;
        default:
            break;
    }
    if ((off >= LINP_SYSCON_FCCLKSEL0) && (off < LINP_SYSCON_FCCLKSEL0 + 4U * NFC))
    {
        if (!clock_write_lost())
        {
            sim.fcclksel[(off - LINP_SYSCON_FCCLKSEL0) >> 2] = v & 7U;
        }
        return;
    }
    if ((off >= LINP_SYSCON_CTIMERCLKSEL0) && (off < LINP_SYSCON_CTIMERCLKSEL0 + 20U))
    {
        if (!clock_write_lost())
        {
            ct_rebase();
            sim.ctclksel[(off - LINP_SYSCON_CTIMERCLKSEL0) >> 2] = v & 7U;
            ct_arm_all();
        }
        return;
    }
    if ((off >= LINP_SYSCON_FLEXCOMM0CLKDIV) && (off < LINP_SYSCON_FLEXCOMM0CLKDIV + 4U * NFC))
    {
        if (!clock_write_lost())
        {
            n = (off - LINP_SYSCON_FLEXCOMM0CLKDIV) >> 2;
            sim.fcclkdiv[n] = v & (LINP_CLKDIV_DIV | LINP_CLKDIV_HALT | LINP_CLKDIV_RESET);
            div_wrote(n);
        }
        return;
    }
    if ((off >= LINP_SYSCON_CTIMER0CLKDIV) && (off < LINP_SYSCON_CTIMER0CLKDIV + 20U))
    {
        if (!clock_write_lost())
        {
            n = (off - LINP_SYSCON_CTIMER0CLKDIV) >> 2;
            ct_rebase();
            sim.ctclkdiv[n] = v & (LINP_CLKDIV_DIV | LINP_CLKDIV_HALT | LINP_CLKDIV_RESET);
            div_wrote(8U + n);
            ct_arm_all();
        }
        return;
    }
    failf("a write to SYSCON offset 0x%lX, a register the model does not give the port%.0lu", off, 0UL);
}

static uint32_t nvic_read(uint32_t addr)
{
    if ((addr >= LINP_NVIC_ISER0) && (addr < LINP_NVIC_ISER0 + 12U))
    {
        return sim.iser[(addr - LINP_NVIC_ISER0) >> 2];
    }
    if ((addr >= LINP_NVIC_IPR0) && (addr < LINP_NVIC_IPR0 + NIRQ))
    {
        unsigned i = (unsigned)(addr - LINP_NVIC_IPR0);

        return (uint32_t)sim.ipr[i] | ((uint32_t)sim.ipr[i + 1U] << 8) | ((uint32_t)sim.ipr[i + 2U] << 16) | ((uint32_t)sim.ipr[i + 3U] << 24);
    }
    failf("a read of the NVIC at 0x%lX, a register the model does not give the port%.0lu", (unsigned long)addr, 0UL);
    return 0U;
}

static void nvic_write(uint32_t addr, uint32_t v)
{
    unsigned irq;

    if ((addr >= LINP_NVIC_ISER0) && (addr < LINP_NVIC_ISER0 + 12U))
    {
        sim.iser[(addr - LINP_NVIC_ISER0) >> 2] |= v;
        irq_update();
        return;
    }
    if ((addr >= LINP_NVIC_ICER0) && (addr < LINP_NVIC_ICER0 + 12U))
    {
        sim.iser[(addr - LINP_NVIC_ICER0) >> 2] &= ~v;
        return;
    }
    if ((addr >= LINP_NVIC_ICPR0) && (addr < LINP_NVIC_ICPR0 + 12U))
    {
        unsigned w = (unsigned)((addr - LINP_NVIC_ICPR0) >> 2);

        for (irq = 0U; irq < 32U; irq++)
        {
            if (((v >> irq) & 1U) != 0U)
            {
                sim.pend[w * 32U + irq] = 0;
            }
        }
        return;
    }
    if ((addr >= LINP_NVIC_IPR0) && (addr < LINP_NVIC_IPR0 + NIRQ))
    {
        unsigned i = (unsigned)(addr - LINP_NVIC_IPR0);

        sim.ipr[i] = (uint8_t)((v & 0xFFU) & 0xE0U);                /* three priority bits are implemented: the low five read as zero */
        sim.ipr[i + 1U] = (uint8_t)(((v >> 8) & 0xFFU) & 0xE0U);
        sim.ipr[i + 2U] = (uint8_t)(((v >> 16) & 0xFFU) & 0xE0U);
        sim.ipr[i + 3U] = (uint8_t)(((v >> 24) & 0xFFU) & 0xE0U);
        irq_update();
        return;
    }
    failf("a write to the NVIC at 0x%lX, a register the model does not give the port%.0lu", (unsigned long)addr, 0UL);
}

/* ---- the register bus -------------------------------------------------------------------------------------------------------------------- */
static int in_range(uint32_t a, uint32_t base, uint32_t size)
{
    return (a >= base) && (a < base + size);
}

uint32_t linp_host_bus_rd32(uint32_t addr)
{
    unsigned fc;

    if ((addr & 3U) != 0U)
    {
        failf("an unaligned register access at 0x%lX: every access is a word%.0lu", (unsigned long)addr, 0UL);
    }
    if (in_range(addr, 0xE000E000UL, 0x1000UL))
    {
        return nvic_read(addr);
    }
    if (in_range(addr, LINP_SYSCON_BASE, 0x1000UL))
    {
        return syscon_read(addr - LINP_SYSCON_BASE);
    }
    if (in_range(addr, LINP_IOCON_BASE, 0x1000UL))
    {
        return (addr - LINP_IOCON_BASE < sizeof(sim.iocon)) ? sim.iocon[(addr - LINP_IOCON_BASE) >> 2] : 0U;
    }
    if (in_range(addr, LINP_CT_BASE, 0x1000UL))
    {
        return ct_read(addr - LINP_CT_BASE);
    }
    for (fc = 0U; fc < NFC; fc++)
    {
        if (in_range(addr, fc_base_tab[fc], 0x1000UL))
        {
            return fc_read(fc, addr - fc_base_tab[fc]);
        }
    }
    failf("a read at 0x%lX: an address the model of the LPC5536 does not decode%.0lu", (unsigned long)addr, 0UL);
    return 0U;
}

void linp_host_bus_wr32(uint32_t addr, uint32_t v)
{
    unsigned fc;

    if ((addr & 3U) != 0U)
    {
        failf("an unaligned register access at 0x%lX: every access is a word%.0lu", (unsigned long)addr, 0UL);
    }
    if (in_range(addr, 0xE000E000UL, 0x1000UL))
    {
        nvic_write(addr, v);
        return;
    }
    if (in_range(addr, LINP_SYSCON_BASE, 0x1000UL))
    {
        syscon_write(addr - LINP_SYSCON_BASE, v);
        return;
    }
    if (in_range(addr, LINP_IOCON_BASE, 0x1000UL))
    {
        if (addr - LINP_IOCON_BASE < sizeof(sim.iocon))
        {
            sim.iocon[(addr - LINP_IOCON_BASE) >> 2] = v;
        }
        return;
    }
    if (in_range(addr, LINP_CT_BASE, 0x1000UL))
    {
        ct_write(addr - LINP_CT_BASE, v);
        return;
    }
    for (fc = 0U; fc < NFC; fc++)
    {
        if (in_range(addr, fc_base_tab[fc], 0x1000UL))
        {
            fc_write(fc, addr - fc_base_tab[fc], v);
            return;
        }
    }
    failf("a write at 0x%lX: an address the model of the LPC5536 does not decode%.0lu", (unsigned long)addr, 0UL);
}

/* ---- the test board's hooks (linp_board.h): pads through IOCON, as a board file would ---------------------------------------------------------- */
void linp_board_lin_pins(unsigned slot)
{
    /* a test board: the slot's TXD and RXD pads are PIO0_(20 + 2 slot) and PIO0_(21 + 2 slot), function 1, digital input on, no pulls */
    if (slot >= NSLOT)
    {
        fail("linp_board_lin_pins called for a slot above 2");
    }
    sim.pin_calls[slot]++;
    linp_host_bus_wr32((uint32_t)LINP_IOCON_PIO(0, 20U + 2U * slot), (uint32_t)(LINP_IOCON_FUNC(1) | LINP_IOCON_DIGIMODE));
    linp_host_bus_wr32((uint32_t)LINP_IOCON_PIO(0, 21U + 2U * slot), (uint32_t)(LINP_IOCON_FUNC(1) | LINP_IOCON_DIGIMODE));
}

#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
void linp_board_lin_phy(unsigned slot, unsigned on)
{
    if (slot < NSLOT)
    {
        if (on != 0U)
        {
            sim.phy_on[slot]++;
        }
        else
        {
            sim.phy_off[slot]++;
        }
    }
}
#endif

unsigned long sim_board_pin_calls(unsigned slot)
{
    return (slot < NSLOT) ? sim.pin_calls[slot] : 0UL;
}

unsigned long sim_board_phy_calls(unsigned slot, int on)
{
    return (slot < NSLOT) ? (on ? sim.phy_on[slot] : sim.phy_off[slot]) : 0UL;
}

void sim_stall_transmitter(unsigned hw, int on)
{
    int slot = (int)hw;
    unsigned fc;

    for (fc = 0U; fc < NFC; fc++)
    {
        if (fcs[fc].used && (fcs[fc].slot == slot))
        {
            fcs[fc].tx_stall = on;
            if (!on)
            {
                fc_tx_run(&fcs[fc]);
                irq_update();
            }
        }
    }
}

unsigned long sim_stat_race_hits(void)
{
    return sim.stat_race_hits;
}

void sim_fc_noise_next(unsigned hw, unsigned n)
{
    if (hw < NSLOT)
    {
        fcs[slot_fc[hw]].noise_left = n;
    }
}

void sim_fc_feed(unsigned hw, unsigned n)
{
    if (hw < NSLOT)
    {
        fcs[slot_fc[hw]].refill_left = n;
        fc_push(&fcs[slot_fc[hw]], 0x55U, 0UL);
    }
}

void sim_fc_fill(unsigned hw, unsigned n)
{
    unsigned i;

    for (i = 0U; (hw < NSLOT) && (i < n); i++)
    {
        fc_push(&fcs[slot_fc[hw]], 0x55U, 0UL);
    }
}

vb_time_t sim_ctimer_time_of_count(uint32_t count)
{
    unsigned long long rate = ct_rate();
    unsigned long long delta = (unsigned long long)(uint32_t)(count - sim.ct_tc_base);

    if (((sim.ct_tcr & LINP_TCR_CEN) == 0U) || (rate == 0ULL))
    {
        return 0ULL;
    }
    return sim.ct_t0 + (delta / rate) * 1000000000ULL + ((delta % rate) * 1000000000ULL + rate - 1ULL) / rate;
}

unsigned long sim_ctimer_missed(void)
{
    return sim.ct_missed_n;
}

unsigned long sim_ctimer_flag_reasserts(void)
{
    return sim.ct_reasserts;
}

vb_time_t sim_fc_last_delimiter_ns(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].last_delim : 0ULL;
}

unsigned long sim_bus_faults(void)
{
    return sim.bus_faults;
}

/* ---- the CPU and the NVIC's dispatch --------------------------------------------------------------------------------------------------- */
static unsigned src_irq(unsigned src)
{
    return (src < NSLOT) ? (unsigned)LINP_PART_FC_IRQ(slot_fc[src]) : (unsigned)LINP_CT_IRQ;
}

static int src_exists(unsigned src)
{
    return (src >= NSLOT) || (slot_on[src] != 0U);
}

static int src_line(unsigned src)
{
    if (src < NSLOT)
    {
        return slot_on[src] && fcs[slot_fc[src]].used && fc_line(&fcs[slot_fc[src]]);
    }
    return ((sim.ct_ir & 0xFU) != 0U);
}

static int src_enabled(unsigned src)
{
    unsigned irq = src_irq(src);

    return ((sim.iser[irq >> 5] >> (irq & 31U)) & 1U) != 0U;
}

static unsigned src_prio(unsigned src)
{
    return (unsigned)(sim.ipr[src_irq(src)] >> 5);
}

typedef struct
{
    unsigned ch;
    void (*isr)(void);
} vector_t;

/* The application's vector table as INTEGRATION.md section 3 gives it: the channel of an interrupt source -> the port's routine. The models reach the port only through it. */
static const vector_t vectors[] = {
#if LINP_SCI0_ENABLED
    { 0U, LINP_isr_fc0 },
#endif
#if LINP_SCI1_ENABLED
    { 1U, LINP_isr_fc1 },
#endif
#if LINP_SCI2_ENABLED
    { 2U, LINP_isr_fc2 },
#endif
    { SIM_CH_TICK, LINP_isr_tick },
};

static const vector_t *vector_of(unsigned ch)
{
    size_t i;

    if ((ch >= NSRC) || sim.unrouted[ch])
    {
        return NULL;
    }
    for (i = 0U; i < sizeof(vectors) / sizeof(vectors[0]); i++)
    {
        if (vectors[i].ch == ch)
        {
            return &vectors[i];
        }
    }
    return NULL;
}

/* when the interrupt of a source can start: its request line rose a while ago (the CPU's entry latency, the Flexcomm's extra latency), and the code that runs now holds it off if it is at an
   equal or more urgent priority than the request (a lower number is more urgent), or masks everything */
static vb_time_t src_earliest(unsigned src)
{
    vb_time_t t = sim.asserted_at[src] + sim.cfg.cpu_latency_ns + ((src < NSLOT) ? sim.cfg.xg_latency_ns : 0ULL);
    int blocked = (vb_now_ns() < sim.busy_until) && (sim.busy_masked || (src_prio(src) >= sim.busy_prio));

    if (blocked && (t < sim.busy_until))
    {
        t = sim.busy_until;
    }
    return t;
}

/* the request the CPU would take now (the most urgent priority, then the lowest interrupt number), or NSRC; and the soonest time one could start (0 when none is pending) */
static unsigned pick(int ready_now, vb_time_t *soonest)
{
    unsigned src;
    unsigned best = NSRC;
    unsigned best_prio = 8U;
    unsigned best_irq = NIRQ;

    *soonest = 0ULL;
    for (src = 0U; src < NSRC; src++)
    {
        vb_time_t t;
        unsigned irq;
        unsigned prio;

        if (!src_exists(src) || !src_enabled(src) || (!src_line(src) && !sim.pend[src_irq(src)]))
        {
            continue;
        }
        if (vector_of(src) == NULL)
        {
            continue;                                           /* counted when it rose */
        }
        irq = src_irq(src);
        prio = src_prio(src);
        t = src_earliest(src);
        if ((*soonest == 0ULL) || (t < *soonest))
        {
            *soonest = t;
        }
        if (ready_now && (t > vb_now_ns()))
        {
            continue;
        }
        if (ready_now && (vb_now_ns() < sim.busy_until) && (sim.busy_masked || (prio >= sim.busy_prio)))
        {
            continue;
        }
        if ((prio < best_prio) || ((prio == best_prio) && (irq < best_irq)))
        {
            best = src;
            best_prio = prio;
            best_irq = irq;
        }
    }
    return best;
}

static void dispatch_now(void)
{
    unsigned long loops = 0UL;

    if (sim.in_isr || sim.irq_off)
    {
        return;                                                 /* PRIMASK is set, or an interrupt routine is running (the model has no preemption of one by another) */
    }
    for (;;)
    {
        vb_time_t soonest;
        unsigned src = pick(1, &soonest);
        const vector_t *v;

        if (src >= NSRC)
        {
            break;
        }
        v = vector_of(src);
        sim.isr_runs[src]++;
        if (getenv("LINP_SIM_TRACE") != NULL)
        {
            printf("[%llu ns] isr ch %u prio %u\n", (unsigned long long)vb_now_ns(), src, src_prio(src));
        }
        sim.pend[src_irq(src)] = 0;
        sim.in_isr = 1;
        sim.isr_ch = (int)src;
        sim.exec_prio = src_prio(src);
        v->isr();
        sim.poll_adv_ns = 0ULL;
        sim.in_isr = 0;
        sim.isr_ch = -1;
        sim.exec_prio = 8U;
        loops++;
        if (loops > 100000UL)
        {
            fail("an interrupt is requested again and again without the request going away (livelock)");
        }
    }
}

static void irq_update(void)
{
    unsigned src;
    vb_time_t soonest;

    for (src = 0U; src < NSRC; src++)
    {
        int line;

        if (!src_exists(src))
        {
            continue;
        }
        line = src_line(src);
        if (line && !sim.line_prev[src])
        {
            sim.asserted_at[src] = vb_now_ns();
            if (src_enabled(src) && (vector_of(src) == NULL))
            {
                sim.unrouted_irq++;
                sim.irq_seen[src]++;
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

        if ((sim.sched_at == 0ULL) || (t < sim.sched_at))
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

void sim_cpu_busy_at_prio(vb_time_t t, unsigned prio)
{
    sim.busy_until = t;
    sim.busy_prio = prio;
    sim.busy_masked = 0;
    irq_update();
}

void sim_cpu_busy_until(vb_time_t t)
{
    sim_cpu_busy_at_prio(t, (unsigned)LINP_NVIC_PRIO);
}

void sim_cpu_busy_masked_until(vb_time_t t)
{
    sim.busy_until = t;
    sim.busy_masked = 1;
    irq_update();
}

/* ---- the bench side ------------------------------------------------------------------------------------------------------------------- */
int linp_host_instance_ok(unsigned sci)
{
    return vb_ext_bus_of(sci) >= 0;
}

void linp_host_bind(unsigned sci, lin_state_t *st)
{
    fc_t *f;

    if ((sci >= NSLOT) || !slot_on[sci])
    {
        return;
    }
    f = &fcs[slot_fc[sci]];
    f->used = 1;
    f->slot = (int)sci;
    f->fc = slot_fc[sci];
    if (vb_ext_bus_of(sci) >= 0)
    {
        vb_ext_register(sci, &fc_ops, f);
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

void linp_host_note_activity(unsigned sci)
{
    vb_ext_note_idle_byte(sci);                                    /* as the built-in driver model counts a byte's event (LP-11.9): apart from count[LIN_NO_EVENT], the timeouts */
}

static unsigned long u32v(const linp_u32 *c)
{
    return ((unsigned long)c->hi << 16) | (unsigned long)c->lo;
}

/* LINP_SIM_DUMP=1: counters, modes and both trace rings of every slot at exit (the first thing to read when a scenario fails) */
static void sim_dump(void)
{
    unsigned s;
    unsigned i;

    if (getenv("LINP_SIM_DUMP") == NULL)
    {
        return;
    }
    for (s = 0U; s < NSLOT; s++)
    {
        linp_inst_t *p = inst_of(s);

        if ((p != NULL) && fcs[slot_fc[s]].used)
        {
            const linp_fc_diag_t *h = linp_fc_diag((linp_u8)s);

            printf("slot%u (Flexcomm %u) mode %u ep %u fseq %u rx_cnt %u | brk %lu fe %u ovr %u nf %u csum %u rdbk %u berr %u hdr %u shrt %u wake %u rx_ok %lu tx_ok %lu evdrop %u stale %u dec_n %lu orphan %u\n",
                   s, slot_fc[s], (unsigned)p->mode, (unsigned)p->ep, (unsigned)p->fseq, (unsigned)p->rx_cnt, u32v(&p->cnt.brk), (unsigned)p->cnt.fe, (unsigned)p->cnt.ovr,
                   (unsigned)p->cnt.nf, (unsigned)p->cnt.csum, (unsigned)p->cnt.rdbk, (unsigned)p->cnt.berr, (unsigned)p->cnt.hdr, (unsigned)p->cnt.shrt,
                   (unsigned)p->cnt.wake, u32v(&p->cnt.rx_ok), u32v(&p->cnt.tx_ok), (unsigned)p->cnt.evdrop, (unsigned)p->cnt.stale, u32v(&p->cnt.dec_n), (unsigned)p->cnt.orphan);
            printf("   HAL: brk_late %u brk_char %u tx_drop %u wd_fire %u brk_clr %u drain_max %u | model: rx %lu lost %lu rx_max %lu tx %lu breaks %lu short %lu stray %lu\n",
                   (unsigned)h->brk_late, (unsigned)h->brk_char, (unsigned)h->tx_drop, (unsigned)h->wd_fire, (unsigned)h->brk_clr, (unsigned)h->drain_max,
                   fcs[slot_fc[s]].n_rx, fcs[slot_fc[s]].n_lost, fcs[slot_fc[s]].rx_max, fcs[slot_fc[s]].n_tx, fcs[slot_fc[s]].n_breaks, fcs[slot_fc[s]].n_short, fcs[slot_fc[s]].n_stray);
        }
    }
    for (s = 0U; s < NSLOT; s++)
    {
        if (slot_on[s] && fcs[slot_fc[s]].used)
        {
            const vb_events_t *ve = vb_events(s);

            printf("slot%u events to the core:", s);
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
#if LINP_TRACE_DEPTH > 0U
    printf("engine trace (oldest first; kind: 1 break 2 sync 3 pid 4 rxdone 5 txdone 6 err 7 mode 8 cmd 9 wake 13 berr):\n");
    for (i = 0U; i < LINP_TRACE_DEPTH; i++)
    {
        const linp_trace_t *t = &linp_glob.xg_trace[(linp_glob.xg_trace_head + i) & (LINP_TRACE_DEPTH - 1U)];

        if (t->kind != 0U)
        {
            printf("  tick %3u tcnt %5u slot%u kind %2u a %3u b %3u\n", (unsigned)t->tick, (unsigned)t->t, (unsigned)(t->kind >> 4), (unsigned)(t->kind & 15U), (unsigned)t->a, (unsigned)t->b);
        }
    }
#endif
}

static void sim_reset_hook(void)
{
    unsigned n;
    unsigned fc;

    memset(&sim, 0, sizeof(sim));
    memset(ev_by_isr, 0, sizeof(ev_by_isr));
    for (fc = 0U; fc < NFC; fc++)
    {
        memset(&fcs[fc], 0, sizeof(fcs[fc]));
        fcs[fc].fc = fc;
        fcs[fc].slot = -1;
        fcs[fc].osr = LINP_OSR_16;
        fcs[fc].gen = 1ULL;
        fcs[fc].hold_gen = 1ULL;
        sim.fcclksel[fc] = 7U;                                   /* reset: no clock (RM 8.5.1.42) */
        sim.fcclkdiv[fc] = LINP_CLKDIV_HALT;                     /* reset: the divider is halted (reset value 0x4000_0000) */
    }
    for (n = 0U; n < 5U; n++)
    {
        sim.ctclksel[n] = 7U;
        sim.ctclkdiv[n] = LINP_CLKDIV_HALT;
    }
    sim.isr_ch = -1;
    sim.exec_prio = 8U;
    sim.busy_prio = (unsigned)LINP_NVIC_PRIO;
    cfg_defaults();
    env_overrides();
    memset(&linp_glob, 0, sizeof(linp_glob));
    linp_cpu_host_reset();
    linp_fc_host_reset();
}

/* The bench's 500 us timer calls lin_lld_timeout_service itself unless an external node's tick hook is installed: here the tick is the models' own (the CTIMER, an interrupt, linp_cpu_tick),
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

unsigned long sim_events_in_isr(int ch)
{
    return ((ch >= 0) && ((unsigned)ch < NSRC)) ? ev_by_isr[(unsigned)ch + 1U] : ev_by_isr[0];
}

unsigned long sim_cpu_isr_runs(unsigned ch)
{
    return (ch < NSRC) ? sim.isr_runs[ch] : 0UL;
}

int sim_isr_channel(void)
{
    return sim.in_isr ? sim.isr_ch : -1;
}

unsigned long sim_cpu_vector_hits(unsigned ch)
{
    return (ch < NSRC) ? sim.irq_seen[ch] : 0UL;
}

unsigned long sim_unrouted_irqs(void)
{
    return sim.unrouted_irq;
}

void sim_unroute(unsigned ch)
{
    if (ch < NSRC)
    {
        sim.unrouted[ch] = 1;
    }
}

unsigned long sim_ownership_checks(void)
{
    return sim.ownership_checks;
}

unsigned long sim_sci_lost_bytes(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].n_lost : 0UL;
}

unsigned long sim_engine_entries_unmasked(void)
{
    return sim.unmasked_entries;
}

unsigned long sim_tick_hw_merges(void)
{
    return sim.tick_hw_merges;
}

unsigned long sim_cpu_register_accesses(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].vreg_access : 0UL;
}

unsigned long sim_sci_regs(unsigned hw, unsigned which)
{
    const fc_t *f;

    if (hw >= NSLOT)
    {
        return 0UL;
    }
    f = &fcs[slot_fc[hw]];
    switch (which)
    {
        case SIM_REG_SBR: return (unsigned long)(f->brg & 0xFFFFU) + 1UL;
        case SIM_REG_CFG: return f->cfg;
        case SIM_REG_CTL: return f->ctl;
        case SIM_REG_STAT: return fc_stat_read(f);
        case SIM_REG_BRG: return f->brg;
        case SIM_REG_OSR: return f->osr;
        case SIM_REG_FIFOCFG: return f->fifocfg;
        case SIM_REG_FIFOSTAT: return fc_fifostat_read(f);
        case SIM_REG_INTENSET: return f->intenset;
        case SIM_REG_FIFOINTENSET: return f->fifointenset;
        case SIM_REG_FIFOTRIG: return f->fifotrig;
        default: return 0UL;
    }
}

void sim_cpu_write_xg_field_for_test(unsigned hw)
{
    linp_inst_t *p = inst_of(hw);

    if (p != NULL)
    {
        p->activity = (linp_u8)(p->activity + 7U);        /* a field the engine owns */
    }
}

unsigned sim_nvic_prio(unsigned irq)
{
    return (irq < NIRQ) ? (unsigned)(sim.ipr[irq] >> 5) : 0U;
}

int sim_nvic_enabled(unsigned irq)
{
    return (irq < NIRQ) && (((sim.iser[irq >> 5] >> (irq & 31U)) & 1U) != 0U);
}

uint32_t sim_syscon_peek(uint32_t off)
{
    unsigned left[16];
    uint32_t v;

    memcpy(left, sim.div_unstable_left, sizeof(left));
    v = syscon_read(off);
    memcpy(sim.div_unstable_left, left, sizeof(left));
    return v;
}

uint32_t sim_ctimer_peek(uint32_t off)
{
    return ct_read(off);
}

uint32_t sim_fc_peek(unsigned hw, uint32_t off)
{
    const fc_t *f;

    if (hw >= NSLOT)
    {
        return 0U;
    }
    f = &fcs[slot_fc[hw]];
    switch (off)
    {
        case LINP_FC_CFG: return f->cfg;
        case LINP_FC_CTL: return f->ctl;
        case LINP_FC_STAT: return fc_stat_read(f);
        case LINP_FC_INTENSET: return f->intenset;
        case LINP_FC_BRG: return f->brg;
        case LINP_FC_OSR: return f->osr;
        case LINP_FC_FIFOCFG: return f->fifocfg;
        case LINP_FC_FIFOSTAT: return fc_fifostat_read(f);
        case LINP_FC_FIFOTRIG: return f->fifotrig;
        case LINP_FC_FIFOINTENSET: return f->fifointenset;
        case LINP_FC_PSELID: return f->pselid;
        default: return 0U;
    }
}

unsigned long sim_fc_rxfifo_max(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].rx_max : 0UL;
}

unsigned long sim_fc_tx_chars(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].n_tx : 0UL;
}

unsigned long sim_fc_tx_breaks(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].n_breaks : 0UL;
}

unsigned long sim_fc_short_breaks(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].n_short : 0UL;
}

unsigned long sim_fc_stray_chars(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].n_stray : 0UL;
}

vb_time_t sim_fc_last_break_len_ns(unsigned hw)
{
    return (hw < NSLOT) ? fcs[slot_fc[hw]].last_hold_len : 0ULL;
}
