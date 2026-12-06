# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Seeded mutants of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/), written by the reviewer, in addition to the port's own 46 (MUTATIONS in tests/ports/lpc55-flexcomm/fc_port_mutations.py).

Family S: one-place edits placed by hand on the behaviours the port's catalogue has no mutation for (the area is in `area`): receive error paths, break and sync, sleep and wake,
the interrupt priority, the clock and time constants, and the rest of the HAL's timer and drain code. Each is applied to a copy, exactly once (`old` must occur exactly once).
Family R: mechanical operator mutants at sites of linp_hal_flexcomm.c and linp_isr_flexcomm.c that the default host build compiles, drawn with random.Random(SEED) (run_mutants.py).

Every mutant here is a plausible bring-up or refactoring slip, never a change to the models (sim/) and never a change the build is meant to refuse."""

HAL = "src/linp_hal_flexcomm.c"
ISR = "src/linp_isr_flexcomm.c"
CFG = "include/linp_flexcomm_config.h"
HDR = "include/linp_hal_flexcomm.h"

SEED = 20261201
RANDOM_N = 30


def S(id_, area, name, file, old, new):
    return dict(id=id_, area=area, name=name, file=file, old=old, new=new)


SEEDED = [
    # ---- receive error paths ----
    S("S01", "rx-error", "noise flag of the head entry not reported (NF)", HAL, "r = (linp_u8)(r | LINP_SR1_NF);", "r = (linp_u8)(r | 0U);"),
    S("S02", "rx-error", "framing-error flag of the head entry not reported (FE)", HAL, "r = (linp_u8)(r | LINP_SR1_FE);", "r = (linp_u8)(r | 0U);"),
    S("S03", "rx-error", "FIFO overflow not reported as OR", HAL, "r = (linp_u8)(r | LINP_SR1_OR);", "r = (linp_u8)(r | 0U);"),
    S("S04", "rx-error", "the overflow flag is not cleared with the data read", HAL,
      "            FCW(base, LINP_FC_FIFOSTAT, LINP_FIFOSTAT_RXERR);                    /* write 1 to clear, only this bit */\n", ""),
    S("S05", "rx-error", "the receive-error FIFO interrupt is not enabled", HAL,
      "FCW(base, LINP_FC_FIFOINTENSET, LINP_FIFOINT_RXLVL | LINP_FIFOINT_RXERR);", "FCW(base, LINP_FC_FIFOINTENSET, LINP_FIFOINT_RXLVL);"),
    S("S06", "rx-error", "NF is taken from the framing-error bit", HAL, "if ((v & LINP_FIFORD_RXNOISE) != 0UL)", "if ((v & LINP_FIFORD_FRAMERR) != 0UL)"),
    S("S07", "rx-error", "a received byte does not disarm the echo watchdog", HAL,
      "            st->echo_wait = 0U;                                                  /* something came back */\n", ""),
    S("S08", "rx-error", "the receive FIFO is not emptied after the divisor is set", HAL,
      "    FCW(base, LINP_FC_FIFOCFG, LINP_FIFOCFG_ENABLETX | LINP_FIFOCFG_ENABLERX | LINP_FIFOCFG_EMPTYTX | LINP_FIFOCFG_EMPTYRX);   /* the receiver ran for a moment at the reset divisor */\n", ""),
    # ---- break and sync ----
    S("S09", "break", "DELTARXBRK is not cleared after it is read", HAL,
      "                FCW(base, LINP_FC_STAT, LINP_STAT_DELTARXBRK);                   /* write 1 to clear, only this bit */\n", ""),
    S("S10", "break", "a break whose start was missed (only its end seen) is not reported", HAL,
      " || ((d != 0U) && (rb == 0U) && (st->in_break == 0U))", ""),
    S("S11", "break", "a new break while the detector still reads 'in break' is not reported", HAL,
      "((rb != 0U) && ((st->in_break == 0U) || (d != 0U)))", "((rb != 0U) && (st->in_break == 0U))"),
    S("S12", "break", "a line held dominant at INIT is taken for a break event", HAL,
      "st->in_break = ((FCR(base, LINP_FC_STAT) & LINP_STAT_RXBRK) != 0UL) ? 1U : 0U;", "st->in_break = 0U;"),
    S("S13", "break", "the break's own 0x00 character is not removed from the FIFO", HAL,
      "                (void)FCR(base, LINP_FC_FIFORD);", "                (void)base;"),
    S("S14", "break", "a reported break does not disarm the echo watchdog", HAL,
      "                st->echo_wait = 0U;                                              /* a reported break is an answer */\n", ""),
    S("S15", "break", "the late-break note is not re-armed by the next break", HAL,
      "                st->late_noted = 0U;\n", ""),
    S("S16", "break", "mode 0: the receiver's report of the own break is never noted (TXBRKEN released only by the backstop)", HAL,
      "st->txbrk_seen = 1U;", "st->txbrk_seen = 0U;"),
    S("S17", "break", "mode 0: the backstop releases TXBRKEN after 11 bit times, not 14", CFG,
      "#define LINP_FC_BREAK_BITS 14 ", "#define LINP_FC_BREAK_BITS 11 "),
    S("S18", "break", "mode 0: only one byte is kept behind TXBRKEN", HAL, "if (fcs[slot].hold_n < 2U)", "if (fcs[slot].hold_n < 1U)"),
    S("S19", "break", "mode 0: the kept bytes are dropped when TXBRKEN is released", HAL,
      "            FCW(base, LINP_FC_FIFOWR, (uint32_t)st->hold[i]);", "            (void)st->hold[i];"),
    S("S20", "break", "mode 1: the delimiter is half a bit, not one and a half", HAL,
      "oneshot_arm(slot, (TPB * 3UL) / 2UL, 2U);", "oneshot_arm(slot, (TPB * 1UL) / 2UL, 2U);"),
    S("S21", "break", "mode 1: the break is 10.5 bit times, not 13.5", HAL,
      "oneshot_arm(slot, (TPB * 27UL) / 2UL, 1U);", "oneshot_arm(slot, (TPB * 21UL) / 2UL, 1U);"),
    S("S22", "break", "the wait for a break's flag after its character is an eighth of a bit", HAL,
      "if (dt >= (TPB * (uint32_t)LINP_FC_BREAK_WAIT_BITS))", "if (dt >= (TPB / 8UL))"),
    # ---- sleep and wake (DEINIT, INIT from sleep) ----
    S("S23", "sleep-wake", "DEINIT leaves the USART enabled", HAL,
      "        FCW(base, LINP_FC_CFG, 0UL);                                               /* ENABLE = 0: silent until the next INIT */\n", ""),
    S("S24", "sleep-wake", "DEINIT leaves the module's interrupts enabled", HAL,
      "        FCW(base, LINP_FC_INTENCLR, LINP_INTEN_ALL);\n        FCW(base, LINP_FC_FIFOINTENCLR, LINP_FIFOINT_ALL);\n        FCW(base, LINP_FC_CTL, 0UL);",
      "        FCW(base, LINP_FC_CTL, 0UL);"),
    S("S25", "sleep-wake", "DEINIT leaves a break held (CTL not cleared)", HAL,
      "        FCW(base, LINP_FC_CTL, 0UL);                                               /* no break held, the transmitter free */\n", ""),
    S("S26", "sleep-wake", "DEINIT does not cancel the slot's one-shot", HAL,
      "    oneshot_cancel(slot);\n    st->echo_wait = 0U;\n    st->berr_pend = 0U;", "    st->echo_wait = 0U;\n    st->berr_pend = 0U;"),
    S("S27", "sleep-wake", "INIT does not clear the stale STAT flags", HAL, "    FCW(base, LINP_FC_STAT, LINP_STAT_CLEAR_ALL);", ""),
    S("S28", "sleep-wake", "DEINIT keeps a pending virtual bit error", HAL,
      "    st->echo_wait = 0U;\n    st->berr_pend = 0U;\n    st->txbrk_on = 0U;", "    st->echo_wait = 0U;\n    st->txbrk_on = 0U;"),
    # ---- the interrupt priority ----
    S("S29", "priority", "the priority read back is not shifted out of the implemented bits", HAL,
      "return (linp_u8)((v & 0xFFU) >> (8U - LINP_NVIC_PRIO_BITS));", "return (linp_u8)(v & 0xFFU);"),
    S("S30", "priority", "the tick's interrupt runs at priority 0, above the LIN interrupts", HAL,
      "nvic_set_priority((unsigned)LINP_CT_IRQ, (unsigned)LINP_NVIC_PRIO);", "nvic_set_priority((unsigned)LINP_CT_IRQ, 0U);"),
    S("S31", "priority", "the LIN interrupts run one level below the core's priority", HAL,
      "nvic_set_priority(irq, (unsigned)LINP_NVIC_PRIO);", "nvic_set_priority(irq, (unsigned)LINP_NVIC_PRIO + 1U);"),
    S("S32", "priority", "a stale pending request is not cleared before the enable", HAL,
      "    LINP_W32(LINP_NVIC_ICPR0 + (uint32_t)(4U * (irq >> 5)), bit);     /* a stale pending request must not fire the moment it is enabled */\n", ""),
    S("S33", "priority", "the priority word's address is not aligned to the word", HAL,
      "addr = LINP_NVIC_IPR0 + (unsigned long)(irq & ~3U);", "addr = LINP_NVIC_IPR0 + (unsigned long)(irq);"),
    S("S34", "priority", "the tick's priority is never written", HAL,
      "    nvic_set_priority((unsigned)LINP_CT_IRQ, (unsigned)LINP_NVIC_PRIO);      /* the tick's priority, once; it is enabled when the timer starts */\n", ""),
    # ---- the clock and time constants ----
    S("S35", "clock", "the bit time is taken at 20 000 bit/s, not 19 200", HDR, "#define LINP_TC_PER_BIT (LINP_TC_HZ / 19200UL)", "#define LINP_TC_PER_BIT (LINP_TC_HZ / 20000UL)"),
    S("S36", "clock", "the Flexcomm function clock is declared 12.5 MHz (the divisor computed from it)", CFG, "#define LINP_FC_HZ 12000000UL", "#define LINP_FC_HZ 12500000UL"),
    S("S37", "clock", "the tick is 550 us of counter counts, not 500", HDR,
      "#define LINP_TC_PER_TICK ((LINP_TC_HZ / 1000000UL) * (unsigned long)LINP_TICK_US)", "#define LINP_TC_PER_TICK ((LINP_TC_HZ / 1000000UL) * ((unsigned long)LINP_TICK_US + 50UL))"),
    S("S38", "clock", "the time-stamp scale of a 12 MHz timer is 1, not 2", HDR,
      "#define LINP_TC_SCALE (24000000UL / LINP_CTIMER_HZ)", "#define LINP_TC_SCALE (12000000UL / LINP_CTIMER_HZ)"),
    S("S39", "clock", "the echo watchdog runs out after one tick", CFG, "#define LINP_FC_ECHO_TICKS 6 ", "#define LINP_FC_ECHO_TICKS 1 "),
    S("S40", "clock", "the Flexcomm divider's register is the CTIMER's", HAL,
      "ok = set_divider((uint32_t)(LINP_SYSCON_FLEXCOMM0CLKDIV + (4UL * fc)), (uint32_t)LINP_FC_CLKDIV);",
      "ok = set_divider((uint32_t)(LINP_SYSCON_CTIMER0CLKDIV + (4UL * fc)), (uint32_t)LINP_FC_CLKDIV);"),
    S("S41", "clock", "the Flexcomm is never released from reset", HAL,
      "    FCW(LINP_SYSCON_BASE, LINP_SYSCON_PRESETCTRLCLR1, (uint32_t)1U << LINP_PART_FC_GATE_BIT(fc));       /* ... and release it (RM 41.3.4) */\n", ""),
    S("S42", "clock", "the divisor's high byte is shifted by 7", HAL,
      "sbr = ((uint32_t)sbr_hi << 8) | (uint32_t)sbr_lo;", "sbr = ((uint32_t)sbr_hi << 7) | (uint32_t)sbr_lo;"),
    # ---- the tick, the one-shots, the drain, the watchdog ----
    S("S43", "tick", "a late tick is not caught up (no whole-period skip)", HAL, "for (n = 0U; n < 5U; n++)", "for (n = 0U; n > 5U; n++)"),
    S("S44", "tick", "the catch-up margin is zero counts, not two", HAL, "if (((int32_t)(mr - tc)) > 1)", "if (((int32_t)(mr - tc)) > 0)"),
    S("S45", "tick", "the tick flag is cleared before MR0 moves on", HAL,
      "    FCW(LINP_CT_BASE, LINP_CT_MR0, mr);\n    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));\n    for",
      "    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(0UL));\n    FCW(LINP_CT_BASE, LINP_CT_MR0, mr);\n    for"),
    S("S46", "tick", "a one-shot's stale flag is not cleared when it is armed", HAL,
      "    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(n));                               /* a stale flag cleared (write 1) */\n", ""),
    S("S47", "tick", "a cancelled one-shot keeps its flag", HAL,
      "    FCW(LINP_CT_BASE, LINP_CT_IR, LINP_IR_MR(n));\n    fcs[slot].brk_phase = 0U;", "    fcs[slot].brk_phase = 0U;"),
    S("S48", "tick", "the core's timeout service is not run from the tick", ISR, "        linp_cpu_tick();", "        (void)0;"),
    S("S49", "drain", "the drain bound is 2 passes, not 4", CFG, "#define LINP_FC_DRAIN_MAX 4 ", "#define LINP_FC_DRAIN_MAX 2 "),
    S("S50", "drain", "a pending virtual bit error does not keep the interrupt serving", HAL,
      "    if (fcs[slot_of(p)].berr_pend != 0U)\n    {\n        return 1U;\n    }\n", ""),
    S("S51", "watchdog", "the watchdog fires although the echo is waiting in the module", HAL,
      "if (((FCR(base, LINP_FC_FIFOSTAT) & LINP_FIFOSTAT_RXNOTEMPTY) != 0UL) || ((FCR(base, LINP_FC_STAT) & LINP_STAT_DELTARXBRK) != 0UL))",
      "if ((FCR(base, LINP_FC_FIFOSTAT) & 0UL) != 0UL)"),
    S("S52", "watchdog", "a byte sent does not arm the echo watchdog", HAL,
      "            fcs[slot].echo_wait = (linp_u8)LINP_FC_ECHO_TICKS;                   /* it must come back */\n", ""),
    S("S53", "drain", "the second LIN interrupt notes its drain on slot 0", ISR, "    serve(&linp_sci1, 1U);", "    serve(&linp_sci1, 0U);"),
    S("S54", "watchdog", "a held byte does not arm the echo watchdog", HAL,
      "                fcs[slot].echo_wait = (linp_u8)LINP_FC_ECHO_TICKS;\n", ""),
]
