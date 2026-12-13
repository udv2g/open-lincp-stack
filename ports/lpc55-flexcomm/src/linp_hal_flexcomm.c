/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_flexcomm.c - the register code of the LPC55 FLEXCOMM port: the engine's three virtual registers and three sequences made of FLEXCOMM USART operations (DESIGN.md section 2),
 * the break out and in (5.2, 5.3), the echo watchdog (5.4), the tick timer (5.6), the NVIC (5.7), the clocks and the critical section. Everything the shared engine and CPU side
 * know about the hardware is a macro of linp_hal_flexcomm.h that ends in one of the functions below.
 *
 * Written from the LPC553x Reference Manual Rev. 4 (chapter 41 Flexcomm, 8 SYSCON, 33 CTIMER, 5 interrupts) and the Arm architecture's NVIC; NXP's SDK was read to cross-check the clock tree
 * and the order of the USART set-up (DESIGN.md, introduction). On the part every access is a plain volatile 32-bit access; on the host (LINP_TARGET_HOST) the same
 * words go through the register models of tests/ports/lpc55-flexcomm/sim/, which refuse a register the part does not have and a byte or halfword access. A flag that clears by writing 1
 * is written with only its own bit, never with a read-modify-write: that would clear every other flag that is set.
 *
 * Every wait in this file is bounded (LINP_FC_POLL_MAX, LINP_FC_CLK_WAIT): a line held dominant, a clock that does not come, a register that does not change never holds the CPU.
 * The functions here run in the contexts of the engine (a LIN interrupt, the tick interrupt, the command producer's critical section): never two at once (DESIGN.md section 4).
 */
#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_shared.h"

#include "linp_hal.h"

#if !defined(LINP_HAL_IS_FLEXCOMM)
#error "include path order: ports/lpc55-flexcomm/include must come first (the linp_hal.h found is another port's, the XGATE port's)"
#endif

#define LINP_NSLOTS 3U

/* ---- the HAL's state, one per slot: what the virtual view needs to remember (DESIGN.md 5.3, 5.4) ---- */
typedef struct
{
    linp_u8 in_break;       /* the break detector's state at the last virtual ASR1 read */
    linp_u8 late_noted;     /* the late break was counted once */
    linp_u8 berr_pend;      /* the echo watchdog ran out: the next virtual ASR1 read reports BERRIF */
    linp_u8 echo_wait;      /* ticks left of the echo watchdog, 0 = not armed */
    linp_u8 txbrk_on;       /* a break is being sent (TXBRKEN set by this HAL) */
    linp_u8 txbrk_seen;     /* mode 0: the receiver has reported the break, so its end releases TXBRKEN */
    linp_u8 brk_phase;      /* the slot's CTIMER one-shot: 0 not armed, 1 first compare, 2 delimiter (mode 1) */
    linp_u8 hold_n;         /* mode 0: bytes the engine wrote while TXBRKEN was still set, kept here until it is released (at most two) */
    linp_u8 hold[2];
} linp_fc_t;

static linp_fc_t fcs[LINP_NSLOTS];
static linp_fc_diag_t diagc[LINP_NSLOTS];
static const uint32_t fc_bases[LINP_PART_NFC] = LINP_FC_BASES;

#if !defined(LINP_TARGET_HOST)
/* PH3 (docs/PORT-CONTRACT.md 2.3): the part table (the host models' facts, written from the manual) against the SDK's device header, at compile time, wherever both have the fact: every
   Flexcomm module's base and interrupt number, the tick CTIMER's, SYSCON's and IOCON's bases, the NVIC's priority bits. A secure build, whose header gives the
   secure aliases (0x5xxx_xxxx), is refused here: the port is written for the non-secure addresses. */
typedef char linp_chk_fc0[LINP_FC_AGREE(0, LINP_FC_SDK_BASE0, LINP_FC_SDK_IRQ0) ? 1 : -1];
typedef char linp_chk_fc1[LINP_FC_AGREE(1, LINP_FC_SDK_BASE1, LINP_FC_SDK_IRQ1) ? 1 : -1];
typedef char linp_chk_fc2[LINP_FC_AGREE(2, LINP_FC_SDK_BASE2, LINP_FC_SDK_IRQ2) ? 1 : -1];
typedef char linp_chk_fc3[LINP_FC_AGREE(3, LINP_FC_SDK_BASE3, LINP_FC_SDK_IRQ3) ? 1 : -1];
typedef char linp_chk_fc4[LINP_FC_AGREE(4, LINP_FC_SDK_BASE4, LINP_FC_SDK_IRQ4) ? 1 : -1];
typedef char linp_chk_fc5[LINP_FC_AGREE(5, LINP_FC_SDK_BASE5, LINP_FC_SDK_IRQ5) ? 1 : -1];
typedef char linp_chk_fc6[LINP_FC_AGREE(6, LINP_FC_SDK_BASE6, LINP_FC_SDK_IRQ6) ? 1 : -1];
typedef char linp_chk_fc7[LINP_FC_AGREE(7, LINP_FC_SDK_BASE7, LINP_FC_SDK_IRQ7) ? 1 : -1];
typedef char linp_chk_ct[((LINP_CT_BASE == LINP_PART_CT_BASE(LINP_TICK_CTIMER)) && (LINP_CT_IRQ == (unsigned)LINP_PART_CT_IRQ(LINP_TICK_CTIMER))) ? 1 : -1];
typedef char linp_chk_syscon[((LINP_SYSCON_BASE == LINP_PART_SYSCON_BASE) && (LINP_IOCON_BASE == LINP_PART_IOCON_BASE)) ? 1 : -1];
typedef char linp_chk_prio[(__NVIC_PRIO_BITS == LINP_NVIC_PRIO_BITS) ? 1 : -1];
#endif

#if LINP_FC_TRACE_DEPTH > 0
static linp_fc_trace_t trc[LINP_FC_TRACE_DEPTH];
static linp_u16 trc_n;
static linp_u8 trc_on;

static void trc_rec(linp_u8 slot, linp_u8 kind, uint32_t val)
{
    if ((trc_on != 0U) && (trc_n < (linp_u16)LINP_FC_TRACE_DEPTH))
    {
        trc[trc_n].tc = LINP_R32(LINP_CT_BASE + LINP_CT_TC);
        trc[trc_n].val = val;
        trc[trc_n].kind = kind;
        trc[trc_n].slot = slot;
        trc_n = (linp_u16)(trc_n + 1U);
    }
}

void linp_fc_trace_arm(void)
{
    trc_on = 0U;
    trc_n = 0U;
    trc_on = 1U;
}

const linp_fc_trace_t *linp_fc_trace(linp_u16 *count)
{
    *count = trc_n;
    return trc;
}
#define TRC(slot, kind, val) trc_rec((slot), (kind), (val))
#else
#define TRC(slot, kind, val) ((void)0)
#endif

#define TPT ((uint32_t)LINP_TC_PER_TICK)
#define TPB ((uint32_t)LINP_TC_PER_BIT)

/* ---- small helpers ----------------------------------------------------------------------------------------------------------------------- */
static uint32_t fc_base_of(const linp_inst_t *p)
{
    return fc_bases[(unsigned)(p->base) & 7U];                 /* `base` holds the Flexcomm module number (LINP_SCI_BASE_OF) */
}

static linp_u8 slot_of(const linp_inst_t *p)
{
    return (p->sci < LINP_NSLOTS) ? p->sci : 0U;
}

static uint32_t slot_base(linp_u8 slot)
{
    return fc_bases[(unsigned)(LINP_SLOT_FLEXCOMM_OF(slot)) & 7U];
}

#define FCR(base, off) LINP_R32((base) + (off))
#define FCW(base, off, v) LINP_W32((base) + (off), (v))

/* a bounded read of a status word until `(word & mask) == want`: returns 1 if it was reached, 0 if the bound ran out (the caller goes on: nothing may wait for ever) */
static linp_u8 poll_bits(unsigned long addr, uint32_t mask, uint32_t want, unsigned bound)
{
    unsigned i;

    for (i = 0U; i < bound; i++)
    {
        if ((LINP_R32(addr) & mask) == want)
        {
            return 1U;
        }
    }
    return 0U;
}

/* ---- the critical section ------------------------------------------------------------------------------------------------------------------ */
#if defined(LINP_TARGET_HOST)
uint8_t linp_hal_irq_save(void)
{
    return (uint8_t)linp_host_irq_save();
}

void linp_hal_irq_restore(uint8_t saved)
{
    linp_host_irq_restore(saved);
}
#elif defined(LINP_FC_NO_ASM)
/* A build that only has to be parsed on a machine that is not an ARM (a syntax check of the target sources): no assembly, and these two do nothing. Never part of a firmware. */
uint8_t linp_hal_irq_save(void)
{
    return 0U;
}

void linp_hal_irq_restore(uint8_t saved)
{
    (void)saved;
}
#else
#if !defined(__arm__)
#error "the critical section is Arm assembly (PRIMASK): build for an Arm target, or define LINP_FC_NO_ASM for a syntax check on another machine"
#endif
/* PRIMASK: read it, set it (CPSID I); put back as found (the one place with inline assembly) */
uint8_t linp_hal_irq_save(void)
{
    uint32_t pm;

    __asm__ volatile("mrs %0, primask\n\tcpsid i" : "=r"(pm) : : "memory");
    return (uint8_t)(pm & 1U);
}

void linp_hal_irq_restore(uint8_t saved)
{
    if (saved == 0U)
    {
        __asm__ volatile("cpsie i" : : : "memory");
    }
}
#endif

/* ---- the NVIC [ARM] ---------------------------------------------------------------------------------------------------------------------- */
static void nvic_set_priority(unsigned irq, unsigned prio)
{
    unsigned long addr;
    uint32_t shift;
    uint32_t v;

    addr = LINP_NVIC_IPR0 + (unsigned long)(irq & ~3U);          /* the word that holds the interrupt's byte; the caller holds the critical section */
    shift = (uint32_t)(irq & 3U) * 8U;
    v = LINP_R32(addr);
    v &= ~((uint32_t)0xFFU << shift);
    v |= ((uint32_t)((prio << (8U - LINP_NVIC_PRIO_BITS)) & 0xFFU)) << shift;
    LINP_W32(addr, v);
}

static void nvic_enable(unsigned irq)
{
    uint32_t bit;

    bit = (uint32_t)1U << (irq & 31U);
    LINP_W32(LINP_NVIC_ICPR0 + (uint32_t)(4U * (irq >> 5)), bit);     /* a stale pending request must not fire the moment it is enabled */
    LINP_W32(LINP_NVIC_ISER0 + (uint32_t)(4U * (irq >> 5)), bit);
}

linp_u8 linp_hal_irq_level(linp_u8 slot)
{
    unsigned irq;
    uint32_t v;

    irq = (unsigned)LINP_FC_IRQ(LINP_SLOT_FLEXCOMM_OF(slot));
    v = LINP_R32(LINP_NVIC_IPR0 + (uint32_t)(irq & ~3U));
    v >>= (uint32_t)(irq & 3U) * 8U;
    return (linp_u8)((v & 0xFFU) >> (8U - LINP_NVIC_PRIO_BITS));
}

/* ---- the clocks (DESIGN.md 5.1) ---------------------------------------------------------------------------------------------------------- */
/* A divider register: DIV set, HALT clear (it resets halted), then a bounded wait for the divided clock to be stable. Returns 1 when the register reads back as written (DIV as asked, HALT clear): a write that was
   lost (the clock configuration frozen, or CLKUNLOCK the wrong way: DESIGN.md O-5) leaves it halted, and the module behind it has no clock. */
static uint32_t set_divider(uint32_t reg, uint32_t div)
{
    FCW(LINP_SYSCON_BASE, reg, div & LINP_CLKDIV_DIV);
    (void)poll_bits(LINP_SYSCON_BASE + reg, LINP_CLKDIV_UNSTABLE, 0UL, LINP_FC_CLK_WAIT);
    return ((FCR(LINP_SYSCON_BASE, reg) & (LINP_CLKDIV_DIV | LINP_CLKDIV_HALT)) == (div & LINP_CLKDIV_DIV)) ? 1UL : 0UL;
}

static void clk_fail_note(linp_u8 slot)
{
    if (diagc[slot].clk_fail < 255U)
    {
        diagc[slot].clk_fail = (linp_u8)(diagc[slot].clk_fail + 1U);
    }
}

/* The module's function clock. CLKUNLOCK is raised for the writes and put back as found when LINP_FC_CLKUNLOCK asks for it. Returns 1 when the divider took. */
static uint32_t fc_clock(unsigned fc)
{
    uint32_t ok;

#if LINP_FC_CLKUNLOCK
    uint32_t unlock;

    unlock = FCR(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK);
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK, 1UL);
#endif
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_FCCLKSEL0 + (4UL * fc), (uint32_t)LINP_FC_CLKSEL);
    ok = set_divider((uint32_t)(LINP_SYSCON_FLEXCOMM0CLKDIV + (4UL * fc)), (uint32_t)LINP_FC_CLKDIV);
#if LINP_FC_CLKUNLOCK
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK, unlock);
#endif
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_AHBCLKCTRLSET1, (uint32_t)1U << LINP_PART_FC_GATE_BIT(fc));       /* the module's clock on */
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_PRESETCTRLSET1, (uint32_t)1U << LINP_PART_FC_GATE_BIT(fc));       /* reset it ... */
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_PRESETCTRLCLR1, (uint32_t)1U << LINP_PART_FC_GATE_BIT(fc));       /* ... and release it (RM 41.3.4) */
    return ok;
}

/* The tick CTIMER's function clock; returns 1 when the divider took. */
static uint32_t ctimer_clock(void)
{
    uint32_t ok;

#if LINP_FC_CLKUNLOCK
    uint32_t unlock;

    unlock = FCR(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK);
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK, 1UL);
#endif
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_CTIMERCLKSEL0 + (4UL * LINP_TICK_CTIMER), (uint32_t)LINP_CTIMER_CLKSEL);
    ok = set_divider((uint32_t)(LINP_SYSCON_CTIMER0CLKDIV + (4UL * LINP_TICK_CTIMER)), (uint32_t)LINP_CTIMER_CLKDIV);
#if LINP_FC_CLKUNLOCK
    FCW(LINP_SYSCON_BASE, LINP_SYSCON_CLKUNLOCK, unlock);
#endif
    FCW(LINP_SYSCON_BASE, LINP_PART_CT_GATE_SET(LINP_TICK_CTIMER), (uint32_t)1U << LINP_PART_CT_GATE_BIT(LINP_TICK_CTIMER));
    FCW(LINP_SYSCON_BASE, LINP_PART_CT_RST_SET(LINP_TICK_CTIMER), (uint32_t)1U << LINP_PART_CT_GATE_BIT(LINP_TICK_CTIMER));     /* reset it and release it (RM 33.1.2: "Clear the CTIMER peripheral reset"): */
    FCW(LINP_SYSCON_BASE, LINP_PART_CT_RST_CLR(LINP_TICK_CTIMER), (uint32_t)1U << LINP_PART_CT_GATE_BIT(LINP_TICK_CTIMER));     /* what the boot ROM left is not known */
    return ok;
}

/* ---- the CTIMER: the tick (MR0) and one one-shot per slot (MR1 to MR3) ----------------------------------------------------------------------- */
void linp_hal_irq_route_setup(void)
{
    nvic_set_priority((unsigned)LINP_CT_IRQ, (unsigned)LINP_NVIC_PRIO);      /* the tick's priority, once; it is enabled when the timer starts */
}

void linp_hal_tick_start(linp_u16 load)
{
    linp_u8 s;

    (void)load;                                                                  /* the period is in counter counts (LINP_TC_PER_TICK), not function-clock cycles */
    if (ctimer_clock() == 0UL)
    {
        /* The divider did not take: the CTIMER has no clock, and on the part the first access to a CTIMER register without one stops the bus (stage 5). It is not touched, no tick runs, and the
           failure is counted on every slot (linp_fc_diag(slot)->clk_fail), which is all that can be said from here. */
        for (s = 0U; s < LINP_NSLOTS; s++)
        {
            clk_fail_note(s);
        }
        return;
    }
    FCW(LINP_CT_BASE, LINP_CT_TCR, LINP_TCR_CRST);                              /* stop and reset the counters */
    FCW(LINP_CT_BASE, LINP_CT_TCR, 0UL);
    FCW(LINP_CT_BASE, LINP_CT_PR, (uint32_t)LINP_TC_PR);
    FCW(LINP_CT_BASE, LINP_CT_MCR, LINP_MCR_I(0UL));                            /* an interrupt on MR0 only, and no reset of TC: the counter free-runs for the time stamp */
    FCW(LINP_CT_BASE, LINP_CT_IR, 0xFFUL);                                      /* every flag cleared (write 1) */
    FCW(LINP_CT_BASE, LINP_CT_MR0, TPT);
    FCW(LINP_CT_BASE, LINP_CT_TCR, LINP_TCR_CEN);
    nvic_enable((unsigned)LINP_CT_IRQ);
}

/* The tick is acknowledged by moving MR0 on by one period FROM ITS OWN LAST VALUE (so the average rate is exact however late an interrupt runs) and then clearing the flag; if that
   leaves the compare in the past (the interrupt ran more than a period late), by whole periods, at most five more, so the tick keeps its place. The ticks that this skips are what
   linp_engine_tick counts as merged. If the compare is still in the past after that (the interrupt ran six periods or more late), it is set one period after the counter: the tick
   loses its place and comes back a period later, never a 32-bit counter wrap later (179 s at 24 MHz, 71.6 min at 1 MHz); the engine then counts one merged tick, not the periods it skipped.
   A margin of two counts: a compare the counter is about to reach may be missed by the hardware. */
void linp_hal_tick_ack(void)
{
    uint32_t mr;
    uint32_t tc;
    unsigned n;

    mr = FCR(LINP_CT_BASE, LINP_CT_MR0) + TPT;
    FCW(LINP_CT_BASE, LINP_CT_MR0, mr);
    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));
    for (n = 0U; n < 6U; n++)
    {
        tc = FCR(LINP_CT_BASE, LINP_CT_TC);
        if (((int32_t)(mr - tc)) > 1)
        {
            break;
        }
        mr = (n < 5U) ? (mr + TPT) : (tc + TPT);                                /* past the bound: one period after the counter */
        FCW(LINP_CT_BASE, LINP_CT_MR0, mr);
        FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));
    }
}

uint32_t linp_hal_tick_flags(void)
{
    return FCR(LINP_CT_BASE, LINP_CT_IR);
}

/* A one-shot of slot `slot` on MR(1 + slot): armed `counts` counter counts from now, with its own interrupt; cancelled by clearing the interrupt enable and the flag. */
static void oneshot_arm(linp_u8 slot, uint32_t counts, linp_u8 phase)
{
    uint32_t n;
    uint32_t tc;

    n = 1UL + (uint32_t)slot;
    tc = FCR(LINP_CT_BASE, LINP_CT_TC);
    FCW(LINP_CT_BASE, LINP_CT_MR0 + (4UL * n), tc + counts);
    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(n));                               /* a stale flag cleared (write 1) */
    FCW(LINP_CT_BASE, LINP_CT_MCR, FCR(LINP_CT_BASE, LINP_CT_MCR) | LINP_MCR_I(n));
    fcs[slot].brk_phase = phase;
}

static void oneshot_cancel(linp_u8 slot)
{
    uint32_t n;

    n = 1UL + (uint32_t)slot;
    FCW(LINP_CT_BASE, LINP_CT_MCR, FCR(LINP_CT_BASE, LINP_CT_MCR) & ~LINP_MCR_I(n));
    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(n));
    fcs[slot].brk_phase = 0U;
}

#if LINP_FC_BREAK_MODE == 0
/* TXBRKEN released: the bytes the engine wrote meanwhile (its sync byte follows the report of the break) go to the transmit FIFO now. A character that reaches the transmitter while TXBRKEN is
   still set is sent as another break in the reading where TXBRKEN does not clear itself, and the interrupt that releases it can be late by more than the delimiter's bit time (DESIGN.md 5.2). */
static void txbrk_release(linp_u8 slot, uint32_t base)
{
    linp_fc_t *st;
    linp_u8 i;

    st = &fcs[slot];
    FCW(base, LINP_FC_CTL, 0UL);
    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX);   /* the dummy character, if the part kept it behind a break that ran on until now */
    st->txbrk_on = 0U;
    st->txbrk_seen = 0U;
    for (i = 0U; i < st->hold_n; i++)
    {
        if ((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXNOTFULL) != 0UL)
        {
            FCW(base, LINP_FC_FIFOWR, (uint32_t)st->hold[i]);
        }
        else
        {
            diagc[slot].tx_drop = (linp_u16)(diagc[slot].tx_drop + 1U);
        }
    }
    st->hold_n = 0U;
}
#endif

/* ---- the break out (DESIGN.md 5.2): ONE function with two implementations ------------------------------------------------------------------ */
void linp_fc_break(const linp_inst_t *p)
{
    uint32_t base;
    linp_u8 slot;
    linp_fc_t *st;

    LINP_TEST_VREG(p);
    base = fc_base_of(p);
    slot = slot_of(p);
    st = &fcs[slot];
    TRC(slot, 5U, 0UL);
#if LINP_FC_BREAK_MODE == 0
    /* LIN mode as the manual's LIN section words it (RM 41.3.2.5): TXBRKEN, then a dummy character. TXBRKEN is cleared when the receiver reports the end of the break (linp_fc_rd8, ASR1)
       or, if it never does, by the one-shot after LINP_FC_BREAK_BITS bit times: the line is not held dominant by a bit that does not clear itself. */
    FCW(base, LINP_FC_CTL, LINP_CTL_TXBRKEN);
    if ((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXNOTFULL) != 0UL)
    {
        FCW(base, LINP_FC_FIFOWR, 0UL);
    }
    st->txbrk_on = 1U;
    st->txbrk_seen = 0U;
    st->hold_n = 0U;
    oneshot_arm(slot, TPB * (uint32_t)LINP_FC_BREAK_BITS, 1U);
#else
    /* The generic procedure (RM 41.3.2.4), timed in software: the transmitter gated, a bounded wait until it is idle, TXBRKEN for 13.5 bit times, then released after the delimiter
       (linp_hal_oneshot_service). The sync byte the engine queues when the break comes back waits in the FIFO behind the gate. */
    FCW(base, LINP_FC_CTL, LINP_CTL_TXDIS);
    (void)poll_bits(base + LINP_FC_STAT, LINP_STAT_TXDISSTAT, LINP_STAT_TXDISSTAT, LINP_FC_POLL_MAX);
    FCW(base, LINP_FC_CTL, LINP_CTL_TXDIS | LINP_CTL_TXBRKEN);
    st->txbrk_on = 1U;
    st->txbrk_seen = 0U;
    oneshot_arm(slot, (TPB * 27UL) / 2UL, 1U);
#endif
    st->echo_wait = (linp_u8)LINP_FC_ECHO_TICKS;                                 /* the break must come back */
}

/* What a one-shot does when it runs out (the tick interrupt calls this with the CTIMER's flags). Mode 0: the backstop of the break. Mode 1: the end of the break, then the end of the delimiter. */
void linp_hal_oneshot_service(uint32_t ir)
{
    linp_u8 slot;
    uint32_t base;
    linp_fc_t *st;

    for (slot = 0U; slot < LINP_NSLOTS; slot++)
    {
        if ((ir & LINP_IR_MR(1UL + (uint32_t)slot)) == 0UL)
        {
            continue;
        }
        st = &fcs[slot];
        base = slot_base(slot);
        oneshot_cancel(slot);                                                    /* the interrupt enable and the flag, first */
#if LINP_FC_BREAK_MODE == 0
        if (st->txbrk_on != 0U)
        {
            txbrk_release(slot, base);                                           /* the receiver never reported the end: TXBRKEN is released here */
            diagc[slot].brk_clr = (linp_u16)(diagc[slot].brk_clr + 1U);
        }
#else
        if (st->txbrk_on == 1U)
        {
            /* the break has lasted 13.5 bit times: TXBRKEN off, the transmitter still gated for the delimiter; the second compare releases it */
            FCW(base, LINP_FC_CTL, LINP_CTL_TXDIS);
            oneshot_arm(slot, (TPB * 3UL) / 2UL, 2U);
            st->txbrk_on = 2U;
        }
        else if (st->txbrk_on == 2U)
        {
            /* the delimiter is over: the transmitter is released and the sync byte the engine queued goes out */
            FCW(base, LINP_FC_CTL, 0UL);
            st->txbrk_on = 0U;
        }
        else
        {
            /* a one-shot that finds no break in progress was left over from a switch-off */
        }
#endif
    }
}

#if LINP_FC_BREAK_CHAR
/* The wait of the paragraph above: up to LINP_FC_BREAK_WAIT_BITS bit times by the CTIMER's counter and at most LINP_FC_POLL_MAX * 32 reads of STAT, whichever ends first; returns the last STAT read.
   The longest wait that found its flag (in counter counts) and the number of waits that ended without one are kept for the diagnostics. */
static uint32_t break_flag_wait(linp_u8 slot, uint32_t base, uint32_t stat)
{
    uint32_t t0;
    uint32_t dt;
    unsigned i;

    t0 = LINP_R32(LINP_CT_BASE + LINP_CT_TC);
    for (i = 0U; i < ((unsigned)LINP_FC_POLL_MAX * 32U); i++)
    {
        LINP_SPIN(1500U);                                                       /* host: one pass of this loop is about 1.5 us */
        stat = FCR(base, LINP_FC_STAT);
        dt = LINP_R32(LINP_CT_BASE + LINP_CT_TC) - t0;
        if ((stat & (LINP_STAT_DELTARXBRK | LINP_STAT_RXBRK)) != 0UL)
        {
            if (dt > (uint32_t)diagc[slot].brk_wait_max)
            {
                diagc[slot].brk_wait_max = (dt > 65535UL) ? (linp_u16)65535U : (linp_u16)dt;
            }
            return stat;
        }
        if (dt >= (TPB * (uint32_t)LINP_FC_BREAK_WAIT_BITS))
        {
            break;
        }
    }
    diagc[slot].brk_wait_miss = (linp_u16)(diagc[slot].brk_wait_miss + 1U);
    return stat;
}
#endif

/* ---- the engine's registers (DESIGN.md section 2) ------------------------------------------------------------------------------------------ */
linp_u8 linp_fc_rd8(const linp_inst_t *p, linp_u8 off)
{
    uint32_t base;
    linp_fc_t *st;
    uint32_t fstat;
    uint32_t stat;
    uint32_t v;
    linp_u8 r;
    linp_u8 d;
    linp_u8 rb;
    linp_u8 bk;
    linp_u8 slot;

    LINP_TEST_VREG(p);
    base = fc_base_of(p);
    slot = slot_of(p);
    st = &fcs[slot];
    r = 0U;
    if (off == LINP_SCI_SR1)
    {
        /* RDRF, and NF / FE of the entry at the head (FIFORDNOPOP shows it without removing it), OR from the FIFO's overflow flag */
        fstat = FCR(base, LINP_FC_FIFOSTAT);
#if LINP_FC_BREAK_CHAR
        if ((fstat & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL)
        {
            v = FCR(base, LINP_FC_FIFORDNOPOP);
            stat = FCR(base, LINP_FC_STAT);
            TRC(slot, 2U, v);
            TRC(slot, 1U, stat);
            if (((v & LINP_FIFORD_FRAMERR) != 0UL) && ((v & LINP_FIFORD_DATA) == 0UL) && ((stat & (LINP_STAT_DELTARXBRK | LINP_STAT_RXBRK)) == 0UL))
            {
                /* A zero character with a framing error and no break flag yet. On the part the character of a break is in the FIFO by 10.25 bit times into it and the flag follows, at about 11 bit times
                   (measured on the first bench run, DESIGN.md O-1 and 13): the flag of the break whose character this is comes after it, so the character is not yet known to be one. Wait for the
                   flag, bounded in time and in reads; a zero character that no flag follows is a framing error and goes to the engine as one. */
                stat = break_flag_wait(slot, base, stat);
            }
            if (((v & LINP_FIFORD_FRAMERR) != 0UL) && ((v & LINP_FIFORD_DATA) == 0UL) && ((stat & (LINP_STAT_DELTARXBRK | LINP_STAT_RXBRK)) != 0UL))
            {
                (void)FCR(base, LINP_FC_FIFORD);                                  /* the break's own character: the engine would take it for a frame error */
                TRC(slot, 6U, v);
                diagc[slot].brk_char = (linp_u16)(diagc[slot].brk_char + 1U);
                fstat = FCR(base, LINP_FC_FIFOSTAT);
            }
        }
#endif
        if ((fstat & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL)
        {
            v = FCR(base, LINP_FC_FIFORDNOPOP);
            TRC(slot, 2U, v);
            r = (linp_u8)(r | LINP_SR1_RDRF);
            if ((v & LINP_FIFORD_RXNOISE) != 0UL)
            {
                r = (linp_u8)(r | LINP_SR1_NF);
            }
            if ((v & LINP_FIFORD_FRAMERR) != 0UL)
            {
                r = (linp_u8)(r | LINP_SR1_FE);
            }
        }
        if ((fstat & LINP_FIFOSTAT_RXERR) != 0UL)
        {
            r = (linp_u8)(r | LINP_SR1_OR);
        }
    }
    else if (off == LINP_SCI_DRL)
    {
        /* one entry out of the FIFO, and the overflow flag cleared with it: the S12 SCI's "status, then data" rule */
        fstat = FCR(base, LINP_FC_FIFOSTAT);
        if ((fstat & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL)
        {
            v = FCR(base, LINP_FC_FIFORD);
            TRC(slot, 3U, v);
            r = (linp_u8)(v & LINP_FIFORD_DATA);
            st->echo_wait = 0U;                                                  /* something came back */
        }
        if ((fstat & LINP_FIFOSTAT_RXERR) != 0UL)
        {
            FCW(base, LINP_FC_FIFOSTAT, LINP_FIFOSTAT_RXERR);                    /* write 1 to clear, only this bit */
        }
    }
    else if (off == LINP_SCI_ASR1)
    {
        /* one read of STAT gives the detector's change (d) and its state (rb) together (DESIGN.md 5.3) */
        stat = FCR(base, LINP_FC_STAT);
        TRC(slot, 1U, stat);
        d = ((stat & LINP_STAT_DELTARXBRK) != 0UL) ? 1U : 0U;
        rb = ((stat & LINP_STAT_RXBRK) != 0UL) ? 1U : 0U;
#if LINP_FC_BREAK_MODE == 0
        if (st->txbrk_on != 0U)
        {
            /* the end of our own break, as the receiver sees it: TXBRKEN is released (the break has been seen, then it is over) */
            if (rb != 0U)
            {
                st->txbrk_seen = 1U;
            }
            else if (st->txbrk_seen != 0U)
            {
                oneshot_cancel(slot);
                txbrk_release(slot, base);
            }
            else
            {
                /* not seen yet */
            }
        }
#endif
        fstat = FCR(base, LINP_FC_FIFOSTAT);
        if ((fstat & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL)
        {
            /* bytes received before the break are served first: nothing is consumed now. A break that is already over while bytes are still here may have bytes behind it: counted. */
            if ((d != 0U) && (rb == 0U) && (st->late_noted == 0U))
            {
                diagc[slot].brk_late = (linp_u16)(diagc[slot].brk_late + 1U);
                st->late_noted = 1U;
            }
        }
        else
        {
            bk = (linp_u8)((((rb != 0U) && ((st->in_break == 0U) || (d != 0U))) || ((d != 0U) && (rb == 0U) && (st->in_break == 0U))) ? 1U : 0U);
            if ((stat & LINP_STAT_START) == 0UL)
            {
                /* no start since INIT cleared START: the line has been dominant since the receiver was enabled. The part flags such a line the threshold after the enable (DESIGN.md
                   5.8), which is no break event; a break the line enters later sets START before its flag. */
                bk = 0U;
            }
            st->in_break = rb;
            if (d != 0U)
            {
                FCW(base, LINP_FC_STAT, LINP_STAT_DELTARXBRK);                   /* write 1 to clear, only this bit */
            }
            if (bk != 0U)
            {
                r = (linp_u8)(r | LINP_ASR1_BKDIF);
                st->late_noted = 0U;
                st->echo_wait = 0U;                                              /* a reported break is an answer */
            }
        }
        if (st->berr_pend != 0U)
        {
            r = (linp_u8)(r | LINP_ASR1_BERRIF);
            st->berr_pend = 0U;
        }
    }
    else
    {
        /* RXEDGIF and every other offset: nothing */
    }
    return r;
}

void linp_fc_wr8(const linp_inst_t *p, linp_u8 off, linp_u8 v)
{
    uint32_t base;
    linp_u8 slot;

    LINP_TEST_VREG(p);
    base = fc_base_of(p);
    slot = slot_of(p);
    if (off == LINP_SCI_DRL)
    {
#if LINP_FC_BREAK_MODE == 0
        if (fcs[slot].txbrk_on != 0U)
        {
            /* TXBRKEN may still be set: the byte waits here until it is released (txbrk_release) */
            if (fcs[slot].hold_n < 2U)
            {
                fcs[slot].hold[fcs[slot].hold_n] = v;
                fcs[slot].hold_n = (linp_u8)(fcs[slot].hold_n + 1U);
                fcs[slot].echo_wait = (linp_u8)LINP_FC_ECHO_TICKS;
            }
            else
            {
                diagc[slot].tx_drop = (linp_u16)(diagc[slot].tx_drop + 1U);
            }
            return;
        }
#endif
        /* one byte to the transmit FIFO; the engine sends at most two ahead of an echo, so it is never full; if it were, the byte is dropped and counted, not waited for */
        if ((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_TXNOTFULL) != 0UL)
        {
            FCW(base, LINP_FC_FIFOWR, (uint32_t)v);
            TRC(slot, 4U, (uint32_t)v);
            fcs[slot].echo_wait = (linp_u8)LINP_FC_ECHO_TICKS;                   /* it must come back */
        }
        else
        {
            diagc[slot].tx_drop = (linp_u16)(diagc[slot].tx_drop + 1U);
        }
    }
    else
    {
        /* a write of BKDIF, RXEDGIF or BERRIF: the flags were consumed in the read of ASR1, so the write has nothing left to clear (and must not clear a break that came since) */
        (void)v;
    }
}

/* ---- the sequences ------------------------------------------------------------------------------------------------------------------------- */
void linp_fc_init(const linp_inst_t *p, linp_u8 sbr_hi, linp_u8 sbr_lo)
{
    uint32_t base;
    uint32_t sbr;
    linp_u8 slot;
    linp_fc_t *st;

    LINP_TEST_VREG(p);
    base = fc_base_of(p);
    slot = slot_of(p);
    st = &fcs[slot];
    sbr = ((uint32_t)sbr_hi << 8) | (uint32_t)sbr_lo;                              /* the divisor of the shared CPU side: 1 to 0x1FFF */
    oneshot_cancel(slot);
    FCW(base, LINP_FC_INTENCLR, LINP_INTEN_ALL);
    FCW(base, LINP_FC_FIFOINTENCLR, LINP_FIFOINT_ALL);
    FCW(base, LINP_FC_CFG, 0UL);                                                   /* ENABLE = 0: the state machines are reset */
    FCW(base, LINP_FC_CTL, 0UL);
    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX | LINP_FIFOCFG_EMPTYRX);
    FCW(base, LINP_FC_FIFOTRIG, LINP_FIFOTRIG_RXLVLENA);                           /* RXLVL = 0: the trigger is one entry */
    FCW(base, LINP_FC_CFG, LINP_CFG_LINMODE | LINP_CFG_DATALEN_8 | LINP_CFG_ENABLE);   /* NXP's driver writes the baud rate after the enable, which this follows (DESIGN.md 5.8) */
    FCW(base, LINP_FC_OSR, LINP_OSR_16);
    FCW(base, LINP_FC_BRG, (sbr > 0UL) ? (sbr - 1UL) : 0UL);
    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX | LINP_FIFOCFG_EMPTYRX);   /* the receiver ran for a moment at the reset divisor */
    FCW(base, LINP_FC_STAT, LINP_STAT_CLEAR_ALL);                                  /* write 1: the flags the port does not use as events */
    FCW(base, LINP_FC_FIFOSTAT, LINP_FIFOSTAT_RXERR | LINP_FIFOSTAT_TXERR);
    st->in_break = ((FCR(base, LINP_FC_STAT) & LINP_STAT_RXBRK) != 0UL) ? 1U : 0U;    /* a line held dominant at INIT is not a break event */
    st->late_noted = 0U;
    st->berr_pend = 0U;
    st->echo_wait = 0U;
    st->txbrk_on = 0U;
    st->txbrk_seen = 0U;
    st->hold_n = 0U;
    FCW(base, LINP_FC_INTENSET, LINP_INTEN_DELTARXBRK);
    FCW(base, LINP_FC_FIFOINTENSET, LINP_FIFOINT_RXLVL | LINP_FIFOINT_RXERR);
#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
    linp_board_lin_phy((unsigned)slot, 1U);
#endif
}

void linp_fc_deinit(const linp_inst_t *p, linp_u8 was_on)
{
    uint32_t base;
    linp_u8 slot;
    linp_fc_t *st;

    LINP_TEST_VREG(p);
    slot = slot_of(p);
    st = &fcs[slot];
    if (was_on != 0U)
    {
        base = fc_base_of(p);
        FCW(base, LINP_FC_INTENCLR, LINP_INTEN_ALL);
        FCW(base, LINP_FC_FIFOINTENCLR, LINP_FIFOINT_ALL);
        FCW(base, LINP_FC_CTL, 0UL);                                               /* no break held, the transmitter free */
        FCW(base, LINP_FC_CFG, 0UL);                                               /* ENABLE = 0: silent until the next INIT */
#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
        linp_board_lin_phy((unsigned)slot, 0U);
#endif
    }
    oneshot_cancel(slot);
    st->echo_wait = 0U;
    st->berr_pend = 0U;
    st->txbrk_on = 0U;
    st->txbrk_seen = 0U;
    st->hold_n = 0U;
}

/* ---- one-time set-up of a slot, at LIN_DRV_Init, before the INIT command (in the critical section) -------------------------------------------- */
void linp_hal_irq_route_sci(linp_u8 slot)
{
    unsigned fc;
    uint32_t base;
    unsigned irq;

    fc = (unsigned)LINP_SLOT_FLEXCOMM_OF(slot) & 7U;
    base = fc_bases[fc];
    irq = (unsigned)LINP_FC_IRQ(fc);
    linp_board_lin_pins((unsigned)slot);                                          /* the pads (the board's) */
    if ((fc_clock(fc) == 0UL) && (slot < LINP_NSLOTS))                             /* source, divider, gate on, reset pulse */
    {
        clk_fail_note(slot);
    }
    FCW(base, LINP_FC_PSELID, LINP_PSELID_USART);                                  /* the USART function (LOCK left clear) */
    nvic_set_priority(irq, (unsigned)LINP_NVIC_PRIO);
    nvic_enable(irq);
    if (slot < LINP_NSLOTS)
    {
        fcs[slot].in_break = 0U;
        fcs[slot].late_noted = 0U;
        fcs[slot].berr_pend = 0U;
        fcs[slot].echo_wait = 0U;
        fcs[slot].txbrk_on = 0U;
        fcs[slot].txbrk_seen = 0U;
        fcs[slot].hold_n = 0U;
        fcs[slot].brk_phase = 0U;
    }
}

/* ---- for the interrupt routines ------------------------------------------------------------------------------------------------------------ */
linp_u8 linp_hal_echo_tick(linp_u8 slot)
{
    linp_fc_t *st;
    uint32_t base;

    if (slot >= LINP_NSLOTS)
    {
        return 0U;
    }
    st = &fcs[slot];
    if (st->echo_wait == 0U)
    {
        return 0U;
    }
    st->echo_wait = (linp_u8)(st->echo_wait - 1U);
    if (st->echo_wait != 0U)
    {
        return 0U;
    }
    base = slot_base(slot);
    /* The bound has run out, but if the module holds an entry or a break change that the engine has not served, the echo HAS come back (the tick can be served before a Flexcomm interrupt
       that is pending at the same priority, if its IRQ number is lower): look again at the next tick; the engine's read of the entry disarms the watchdog. */
    if (((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL) || ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL))
    {
        st->echo_wait = 1U;
        return 0U;
    }
    /* nothing came back in LINP_FC_ECHO_TICKS ticks: release a break that is held, empty the transmit FIFO (a queued byte must not leave later), and raise the bit error */
    oneshot_cancel(slot);
    st->txbrk_on = 0U;
    st->txbrk_seen = 0U;
    st->hold_n = 0U;                                                             /* a byte kept behind a break goes nowhere either */
    FCW(base, LINP_FC_CTL, 0UL);
    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX);
    st->berr_pend = 1U;
    diagc[slot].wd_fire = (linp_u16)(diagc[slot].wd_fire + 1U);
    return 1U;
}

linp_u8 linp_hal_fc_pending(const linp_inst_t *p)
{
    uint32_t base;

    if (p->mode == LINP_M_OFF)
    {
        return 0U;
    }
    if (fcs[slot_of(p)].berr_pend != 0U)
    {
        return 1U;
    }
    base = fc_base_of(p);
    if ((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL)
    {
        return 1U;
    }
    return ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL) ? 1U : 0U;
}

void linp_hal_note_drain(linp_u8 slot, linp_u8 n)
{
    if ((slot < LINP_NSLOTS) && (n > diagc[slot].drain_max))
    {
        diagc[slot].drain_max = n;
    }
}

const linp_fc_diag_t *linp_fc_diag(linp_u8 slot)
{
    return &diagc[(slot < LINP_NSLOTS) ? slot : 0U];
}

#if defined(LINP_TARGET_HOST)
/* The host build's vb_reset(): the HAL keeps per-slot state and diagnostics in statics, which a firmware gets from the start-up code's zeroing and the host gets from here. */
void linp_fc_host_reset(void)
{
    static const linp_fc_t zero_state = { 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, { 0U, 0U } };
    static const linp_fc_diag_t zero_diag = { 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U };
    unsigned i;

    for (i = 0U; i < LINP_NSLOTS; i++)
    {
        fcs[i] = zero_state;
        diagc[i] = zero_diag;
    }
}
#endif
