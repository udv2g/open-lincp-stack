/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_sci_v5.h - the three register SEQUENCES the byte engine performs on an S12SCIV5 (initialise, send a break, switch off), written in the register names and flags of the HAL that
 * includes this file (the offsets and bit masks of S12SCIV5: LINP_SCI_*, LINP_CR2_*, LINP_SR1_*, LINP_SR2_*, LINP_ASR1_*, LINP_ACR1_*, LINP_ACR2_*, from the MC9S12XE and MC9S12G
 * reference manuals chapter 20, revision 05.05 in both: the two chapters are word for word the same, ports/s12-sci/DESIGN.md section 1). The engine (linp_engine.c) names these
 * sequences and the flags it reads and nothing else about the SCI. The XGATE port's linp_hal.h and the CPU-engine port's linp_hal_s12sciv5.h each define the names (the same numbers,
 * compared by tests/ports/s12-sci/sci_port_checks.py); another SCI block version is another such file that defines the same sequences; the contract is ports/s12-sci/DESIGN.md
 * section 1.4. Moved here from linp_engine.c in the S12 SCI-only port round: no change of the statements or of the generated code.
 */
#ifndef LINP_SCI_V5_H
#define LINP_SCI_V5_H


/* The receiver/transmitter/receive-interrupt state of a running engine (TE, RE, RIE; no TDRE, TC or idle interrupt: transmission is echo-driven, DESIGN.md 3.9). */
#define LINP_CR2_RUN ((linp_u8)(LINP_CR2_TE | LINP_CR2_RE | LINP_CR2_RIE))

/* ---- the three sequences. Statement lists (no braces, no do-while: the XGATE compiler reports a constant loop condition) used as `LINP_SCI_SEQ_x(...);`. They use the
   engine's register access macros LINP_RD(p, off) and LINP_WR(p, off, v) of the HAL that includes this file. ---- */

/* Initialise: transmitter, receiver and all enables off, divisor SBR[12:0] (takes effect with the write to SCIBDL), 8 data bits no parity (SCICR1 = 0), alternate registers
   visible from now on (AMAP) with the 13-bit break character (BRK13), break detect (BKDFE) and bit-error detect at sample point LINP_BERRM (BERRM[1:0]) with their interrupts,
   stale break/bit-error/rx-edge flags cleared (write 1), receiver on, and a status-then-data read that clears a stale RDRF/OR/FE/NF (RM 20.3.2.1 to 20.3.2.8, 20.4.5.3, 20.4.5.5). */
#define LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo)                                                                      \
    LINP_WR(p, LINP_SCI_CR2, 0U);                                         /* transmitter, receiver and all enables off */  \
    LINP_WR(p, LINP_SCI_SR2, 0U);                                         /* AMAP = 0: SCIBDH/BDL/CR1 visible */          \
    LINP_WR(p, LINP_SCI_BDH, (linp_u8)((sbr_hi) & 0x1FU));                /* SBR[12:8] (IREN = 0); takes effect with the next write to SCIBDL */ \
    LINP_WR(p, LINP_SCI_BDL, (sbr_lo));                                                                            \
    LINP_WR(p, LINP_SCI_CR1, 0U);                                         /* 8 data bits, no parity, no loop, idle-line wake-up (unused) */ \
    LINP_WR(p, LINP_SCI_SR2, (linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13));  /* alternate registers from now on; break character of 13 bit times */ \
    LINP_WR(p, LINP_SCI_ACR2, (linp_u8)(LINP_ACR2_BKDFE | (LINP_BERRM << 1)));   /* break detect, bit-error (collision) detect */ \
    LINP_WR(p, LINP_SCI_ACR1, (linp_u8)(LINP_ACR1_BKDIE | LINP_ACR1_BERRIE));                                       \
    LINP_WR(p, LINP_SCI_ASR1, (linp_u8)(LINP_ASR1_RXEDGIF | LINP_ASR1_BERRIF | LINP_ASR1_BKDIF)); /* write 1 clears */ \
    LINP_WR(p, LINP_SCI_CR2, LINP_CR2_RUN);                                                                        \
    (void)LINP_RD(p, LINP_SCI_SR1);                                       /* status, then data: clears a stale RDRF/OR/FE/NF */ \
    (void)LINP_RD(p, LINP_SCI_DRL)

/* The break's length, LINP_BREAK_BITS: 13 (the default, and what a port that does not set it gets) or 14. The S12SCIV5 sends a break character of 13 bit times with
   SCISR2.BRK13 and an 8-bit frame, and of 14 with BRK13 and the 9-bit frame (SCICR1.M = 1) (RM 20.3.2.7, 20.4.5.3). A 14-bit break sets M for the break character only:
   LINP_SCI_SEQ_BREAK sets it before SBK is toggled, and every byte written to the transmitter clears it first (LINP_SCI_SEQ_PUT), so the sync byte, which the engine
   writes when its own break has come back, and every later byte go out as 8 data bits. Both reach SCICR1 through AMAP = 0 for three writes and leave AMAP = 1 and
   BRK13 as INIT set them; they read-modify-write SCICR1 so its other bits (the loop bits an application may set) stay. Nothing else may use this SCI's alternate
   registers in that time. In the engine's interrupt that holds, since another engine operation cannot run inside it (one interrupt level, or the engine's own level:
   ports/s12-sci/DESIGN.md section 1.4). From the main loop it holds because the caller masks: the lite adapter runs the wake-up op, whose byte is a
   LINP_SCI_SEQ_PUT, with interrupts masked in a 14-bit build (linp_adapt_lite.c, lite_port_wake_pulse). INIT also hides the alternate registers and runs from
   the main loop unmasked, in every build: its caller keeps that interface's headers out of it (the lite core's l_ifc_init makes the interface UNINIT first, and
   its scheduler sends nothing then: ports/s12-sci/LITE.md section 4).
   The port's configuration header sets the default and refuses another length; with 13, the sequences and the generated code are the 13-bit build's.
   (Nested #if: the HC12 compiler's preprocessor evaluates both sides of `defined(X) && X`.) */
#define LINP_SCI_BREAK_14 0
#if defined(LINP_BREAK_BITS)
#if LINP_BREAK_BITS == 14
#undef LINP_SCI_BREAK_14
#define LINP_SCI_BREAK_14 1
#endif
#endif

#if LINP_SCI_BREAK_14
/* A break character of 14 bit times: M set (AMAP = 0 for SCICR1), then SBK toggled as below; then at least one recessive bit (RM 20.4.5.3). */
#define LINP_SCI_SEQ_BREAK(p)                                                                                       \
    LINP_WR(p, LINP_SCI_SR2, LINP_SR2_BRK13);                             /* AMAP = 0: SCICR1 visible */                  \
    LINP_WR(p, LINP_SCI_CR1, (linp_u8)(LINP_RD(p, LINP_SCI_CR1) | LINP_CR1_M));       /* 9-bit frame: the break character is 14 bit times */ \
    LINP_WR(p, LINP_SCI_SR2, (linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13));  /* alternate registers again */                 \
    LINP_WR(p, LINP_SCI_CR2, (linp_u8)(LINP_CR2_RUN | LINP_CR2_SBK));                                              \
    LINP_WR(p, LINP_SCI_CR2, LINP_CR2_RUN)
/* One byte to the transmitter, as an 8-bit frame: M cleared first (a no-op write but for the byte after a break). */
#define LINP_SCI_SEQ_PUT(p, b)                                                                                      \
    LINP_WR(p, LINP_SCI_SR2, LINP_SR2_BRK13);                                                                      \
    LINP_WR(p, LINP_SCI_CR1, (linp_u8)(LINP_RD(p, LINP_SCI_CR1) & (0xFFU ^ LINP_CR1_M)));                           \
    LINP_WR(p, LINP_SCI_SR2, (linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13));                                           \
    LINP_WR(p, LINP_SCI_DRL, (b))
#else
/* A break character: toggle SBK, one break of 13 bit times (SCISR2.BRK13) then at least one recessive bit (RM 20.4.5.3); the register is written whole, never read-modified. */
#define LINP_SCI_SEQ_BREAK(p)                                                                                       \
    LINP_WR(p, LINP_SCI_CR2, (linp_u8)(LINP_CR2_RUN | LINP_CR2_SBK));                                              \
    LINP_WR(p, LINP_SCI_CR2, LINP_CR2_RUN)
#endif

/* Switch off: transmitter, receiver and the receive interrupt; and, when the SCI was programmed by an INIT (`was_on`), the break and bit-error detectors with their interrupts
   (an unprogrammed SCI's alternate registers are not visible and are left alone). The SCI is silent until the next INIT. */
#define LINP_SCI_SEQ_DEINIT(p, was_on)                                                                              \
    LINP_WR(p, LINP_SCI_CR2, 0U);                                                                                  \
    if (was_on)                                                                                                    \
    {                                                                                                              \
        LINP_WR(p, LINP_SCI_ACR2, 0U);                                                                             \
        LINP_WR(p, LINP_SCI_ACR1, 0U);                                                                             \
    }

#endif /* LINP_SCI_V5_H */
