/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal.h (ports/s08pa-sci) - the hardware layer of the S08PA SCI port under the shared name (docs/PORT-CONTRACT.md section 2, version 2): the one SCI of the build
 * and MTIM0 of the MC9S08PA16, with the bits of the register facts of DESIGN.md section 2 (MC9S08PA16 Reference Manual, Rev. 3: "RM").
 *
 *   the SCI          SCIx_S1 is the engine's status register (LINP_SCI_SR1) and SCIx_S2 its alternate one (LINP_SCI_ASR1: LBKDIF is the break flag, RXEDGIF the
 *                    edge flag); there is no bit-error flag (LINP_HAS_BIT_ERROR 0: the read-back is the engine's echo compare);
 *   break window     LBKDE hides every byte while it is set, so the engine switches it at each mode change (LINP_HAS_BREAK_WINDOW 1): on in idle, off in the
 *                    frame window, in sleep and for the wake-up pulse; a 0x00 with a framing error in the window is a cut frame (LINP_CUT_FRAME);
 *   SCIx_S2 writes   the register holds the two write-1-to-clear flags and control bits (LBKDE, BRK13, RXINV): every write keeps BRK13 set, LBKDE as the mode
 *                    needs and RXINV as the board left it (LINP_SCI_ACK);
 *   SCIx_D writes    a byte is sent only if SCIx_S1 was read with TDRE set first (RM 15.4.2): LINP_SCI_SEQ_PUT reads it;
 *   the tick         MTIM0 in modulo mode at LINP_TICK_US, started at the interface's init (linp_hal_s08pa.c); its routine acknowledges TOF and calls the adapter's tick;
 *   the clock gates  read at init (LINP_INIT_REFUSED_HW), never written: they are the application's.
 *
 * On the part every register is the one the project's derivative header names (derivative.h, which includes the toolchain's header of the part, used in
 * place): the project selects the part there, and an SCI or timer the part does not have stops the build. On the host (LINP_TARGET_HOST) the registers
 * are those of the register-level model of tests/ports/s08pa-sci/sim/, reached by the addresses of DESIGN.md section 2 through linp_host_s08pa.h.
 */
#ifndef LINP_HAL_H
#define LINP_HAL_H

#define LINP_HAL_IS_S08PA 1

#include "linp_board.h"

#if LINP_ROLE_SET != LINP_ROLES_RESPONDER
#error "the S08PA port is a responder only (DESIGN.md section 1): LINP_ROLE_SET is LINP_ROLES_RESPONDER"
#endif
#if LINP_BUS_HZ > 20000000UL
#error "LINP_BUS_HZ: the S08PA's bus clock is at most 20 MHz"
#endif

/* ---- the registers (RM 15.3, 13.6, 8.7; DESIGN.md section 2): our own table, the host model's, and what a target build checks the part's header against ---- */
#define LINP_S08_SCI_BASE ((LINP_S08PA_SCI == 0) ? 0x3080U : 0x3088U)
#define LINP_S08_BDH 0U
#define LINP_S08_BDL 1U
#define LINP_S08_C1 2U
#define LINP_S08_C2 3U
#define LINP_S08_S1 4U
#define LINP_S08_S2 5U
#define LINP_S08_C3 6U
#define LINP_S08_D 7U

#define LINP_S08_BDH_LBKDIE 0x80U   /* the break flag's interrupt (on the receive vector) */
#define LINP_S08_BDH_SBR 0x1FU      /* SBR12..8 */
#define LINP_S08_C2_TE 0x08U
#define LINP_S08_C2_RE 0x04U
#define LINP_S08_C2_RIE 0x20U
#define LINP_S08_S1_TDRE 0x80U
#define LINP_S08_S1_TC 0x40U
#define LINP_S08_S2_LBKDIF 0x80U
#define LINP_S08_S2_RXEDGIF 0x40U
#define LINP_S08_S2_RXINV 0x10U
#define LINP_S08_S2_BRK13 0x04U
#define LINP_S08_S2_LBKDE 0x02U
#define LINP_S08_C3_TXINV 0x10U

#define LINP_S08_MTIM0_SC 0x0018U
#define LINP_S08_MTIM0_CLK 0x0019U
#define LINP_S08_MTIM0_MOD 0x001BU
#define LINP_S08_MTIM_SC_TOF 0x80U
#define LINP_S08_MTIM_SC_TOIE 0x40U
#define LINP_S08_MTIM_SC_TSTP 0x10U
#define LINP_S08_SCG_C1 0x300CU
#define LINP_S08_SCG_C3 0x300EU
#define LINP_S08_SCG_C1_MTIM0 0x02U
#define LINP_S08_SCG_C3_SCI ((LINP_S08PA_SCI == 0) ? 0x10U : 0x20U)

/* ---- register access by name (contract H1, H6). LINP_S08_R_<reg> is one register of the build's SCI, of MTIM0 or a clock gate:
   on the part, the register as the project's derivative header names it (derivative.h, which includes the toolchain's header of the part, used in place):
   the part the project selects decides which instances exist; on the host, its address in the model (the table above). ---- */
#if defined(LINP_TARGET_HOST)
#include "linp_host_s08pa.h"
#if LINP_S08PA_SCI == 2
#error "LINP_S08PA_SCI 2: the host model of the MC9S08PA16 has SCI0 and SCI1 only"
#endif
#define LINP_S08_RD(r) linp_host_s08_rd8((unsigned)(r))
#define LINP_S08_WR(r, v) linp_host_s08_wr8((unsigned)(r), (unsigned)(v))
#define LINP_S08_R_BDH (LINP_S08_SCI_BASE + LINP_S08_BDH)
#define LINP_S08_R_BDL (LINP_S08_SCI_BASE + LINP_S08_BDL)
#define LINP_S08_R_C1 (LINP_S08_SCI_BASE + LINP_S08_C1)
#define LINP_S08_R_C2 (LINP_S08_SCI_BASE + LINP_S08_C2)
#define LINP_S08_R_S1 (LINP_S08_SCI_BASE + LINP_S08_S1)
#define LINP_S08_R_S2 (LINP_S08_SCI_BASE + LINP_S08_S2)
#define LINP_S08_R_C3 (LINP_S08_SCI_BASE + LINP_S08_C3)
#define LINP_S08_R_D (LINP_S08_SCI_BASE + LINP_S08_D)
#define LINP_S08_R_MTIM_SC LINP_S08_MTIM0_SC
#define LINP_S08_R_MTIM_CLK LINP_S08_MTIM0_CLK
#define LINP_S08_R_MTIM_MOD LINP_S08_MTIM0_MOD
#define LINP_S08_R_SCG_C1 LINP_S08_SCG_C1
#define LINP_S08_R_SCG_C3 LINP_S08_SCG_C3
#else
#include "derivative.h"
#if LINP_S08PA_SCI == 0
#if !defined(SCI0_BDH)
#error "LINP_S08PA_SCI 0: SCI0 is not on the part that derivative.h selects (its header names no SCI0_BDH)"
#endif
#define LINP_S08_SCI_REG(r) SCI0_##r
#elif LINP_S08PA_SCI == 1
#if !defined(SCI1_BDH)
#error "LINP_S08PA_SCI 1: SCI1 is not on the part that derivative.h selects (its header names no SCI1_BDH)"
#endif
#define LINP_S08_SCI_REG(r) SCI1_##r
#else
#if !defined(SCI2_BDH)
#error "LINP_S08PA_SCI 2: SCI2 is not on the part that derivative.h selects (its header names no SCI2_BDH); the MC9S08PA16 has SCI0 and SCI1"
#else
#error "LINP_S08PA_SCI 2: this part has an SCI2, but the port has no facts for it yet (its clock-gate bit and vector are not in DESIGN.md section 2)"
#endif
#endif
#if !defined(MTIM0_SC) || !defined(MTIM0_CLK) || !defined(MTIM0_MOD)
#error "MTIM0, the port's tick, is not on the part that derivative.h selects (its header names no MTIM0_SC, MTIM0_CLK or MTIM0_MOD)"
#endif
#if !defined(SCG_C1) || !defined(SCG_C3)
#error "the clock-gate registers SCG_C1 and SCG_C3 are not on the part that derivative.h selects"
#endif
#define LINP_S08_RD(r) ((unsigned char)(r))
#define LINP_S08_WR(r, v) ((r) = (unsigned char)(v))
#define LINP_S08_R_BDH LINP_S08_SCI_REG(BDH)
#define LINP_S08_R_BDL LINP_S08_SCI_REG(BDL)
#define LINP_S08_R_C1 LINP_S08_SCI_REG(C1)
#define LINP_S08_R_C2 LINP_S08_SCI_REG(C2)
#define LINP_S08_R_S1 LINP_S08_SCI_REG(S1)
#define LINP_S08_R_S2 LINP_S08_SCI_REG(S2)
#define LINP_S08_R_C3 LINP_S08_SCI_REG(C3)
#define LINP_S08_R_D LINP_S08_SCI_REG(D)
#define LINP_S08_R_MTIM_SC MTIM0_SC
#define LINP_S08_R_MTIM_CLK MTIM0_CLK
#define LINP_S08_R_MTIM_MOD MTIM0_MOD
#define LINP_S08_R_SCG_C1 SCG_C1
#define LINP_S08_R_SCG_C3 SCG_C3
#endif

/* The engine's register names (LINP_SCI_SR1, LINP_SCI_ASR1, LINP_SCI_DRL) and the layer's own (LINP_S08_<reg>) map to a register by name: LINP_RD and LINP_WR
   paste the name they are given (never an expression), so every access is to a named register of the build's SCI. */
#define LINP_S08_N_LINP_SCI_SR1 LINP_S08_R_S1
#define LINP_S08_N_LINP_SCI_ASR1 LINP_S08_R_S2
#define LINP_S08_N_LINP_SCI_DRL LINP_S08_R_D
#define LINP_S08_N_LINP_S08_BDH LINP_S08_R_BDH
#define LINP_S08_N_LINP_S08_BDL LINP_S08_R_BDL
#define LINP_S08_N_LINP_S08_C1 LINP_S08_R_C1
#define LINP_S08_N_LINP_S08_C2 LINP_S08_R_C2
#define LINP_S08_N_LINP_S08_S1 LINP_S08_R_S1
#define LINP_S08_N_LINP_S08_S2 LINP_S08_R_S2
#define LINP_S08_N_LINP_S08_C3 LINP_S08_R_C3
#define LINP_S08_N_LINP_S08_D LINP_S08_R_D
#define LINP_RD(p, off) ((void)(p), LINP_S08_RD(LINP_S08_N_##off))
#define LINP_WR(p, off, v) ((void)(p), LINP_S08_WR(LINP_S08_N_##off, (v)))

/* ---- the engine's names (contract H2, H3) ---- */
#define LINP_SCI_SR1 LINP_S08_S1
#define LINP_SCI_ASR1 LINP_S08_S2
#define LINP_SCI_DRL LINP_S08_D
#define LINP_SR1_RDRF 0x20U
#define LINP_SR1_OR 0x08U
#define LINP_SR1_NF 0x04U
#define LINP_SR1_FE 0x02U

#if !defined(LINP_TARGET_HOST)
/* The port's bits against the part header's masks (<register>_<bit>_MASK, preprocessor constants), wherever the header names one: a header of another part,
   or a mistyped fact, stops the build here. (Addresses are compared in the link map: the header places its registers as objects.) */
#if LINP_S08PA_SCI == 0
#if (defined(SCI0_BDH_LBKDIE_MASK) && (SCI0_BDH_LBKDIE_MASK != LINP_S08_BDH_LBKDIE)) || (defined(SCI0_C2_TE_MASK) && (SCI0_C2_TE_MASK != LINP_S08_C2_TE)) || (defined(SCI0_C2_RE_MASK) && (SCI0_C2_RE_MASK != LINP_S08_C2_RE)) \
    || (defined(SCI0_C2_RIE_MASK) && (SCI0_C2_RIE_MASK != LINP_S08_C2_RIE)) || (defined(SCI0_S1_TDRE_MASK) && (SCI0_S1_TDRE_MASK != LINP_S08_S1_TDRE)) || (defined(SCI0_S1_TC_MASK) && (SCI0_S1_TC_MASK != LINP_S08_S1_TC)) || (defined(SCI0_S1_RDRF_MASK) && (SCI0_S1_RDRF_MASK != LINP_SR1_RDRF)) \
    || (defined(SCI0_S1_OR_MASK) && (SCI0_S1_OR_MASK != LINP_SR1_OR)) || (defined(SCI0_S1_NF_MASK) && (SCI0_S1_NF_MASK != LINP_SR1_NF)) || (defined(SCI0_S1_FE_MASK) && (SCI0_S1_FE_MASK != LINP_SR1_FE)) \
    || (defined(SCI0_S2_LBKDIF_MASK) && (SCI0_S2_LBKDIF_MASK != LINP_S08_S2_LBKDIF)) || (defined(SCI0_S2_RXEDGIF_MASK) && (SCI0_S2_RXEDGIF_MASK != LINP_S08_S2_RXEDGIF)) || (defined(SCI0_S2_RXINV_MASK) && (SCI0_S2_RXINV_MASK != LINP_S08_S2_RXINV)) \
    || (defined(SCI0_S2_BRK13_MASK) && (SCI0_S2_BRK13_MASK != LINP_S08_S2_BRK13)) || (defined(SCI0_S2_LBKDE_MASK) && (SCI0_S2_LBKDE_MASK != LINP_S08_S2_LBKDE)) || (defined(SCI0_C3_TXINV_MASK) && (SCI0_C3_TXINV_MASK != LINP_S08_C3_TXINV)) \
    || (defined(SCG_C3_SCI0_MASK) && (SCG_C3_SCI0_MASK != LINP_S08_SCG_C3_SCI))
#error "the bit masks of SCI0 in the part header that derivative.h selects differ from the port's own table (DESIGN.md section 2)"
#endif
#elif LINP_S08PA_SCI == 1
#if (defined(SCI1_BDH_LBKDIE_MASK) && (SCI1_BDH_LBKDIE_MASK != LINP_S08_BDH_LBKDIE)) || (defined(SCI1_C2_TE_MASK) && (SCI1_C2_TE_MASK != LINP_S08_C2_TE)) || (defined(SCI1_C2_RE_MASK) && (SCI1_C2_RE_MASK != LINP_S08_C2_RE)) \
    || (defined(SCI1_C2_RIE_MASK) && (SCI1_C2_RIE_MASK != LINP_S08_C2_RIE)) || (defined(SCI1_S1_TDRE_MASK) && (SCI1_S1_TDRE_MASK != LINP_S08_S1_TDRE)) || (defined(SCI1_S1_TC_MASK) && (SCI1_S1_TC_MASK != LINP_S08_S1_TC)) || (defined(SCI1_S1_RDRF_MASK) && (SCI1_S1_RDRF_MASK != LINP_SR1_RDRF)) \
    || (defined(SCI1_S1_OR_MASK) && (SCI1_S1_OR_MASK != LINP_SR1_OR)) || (defined(SCI1_S1_NF_MASK) && (SCI1_S1_NF_MASK != LINP_SR1_NF)) || (defined(SCI1_S1_FE_MASK) && (SCI1_S1_FE_MASK != LINP_SR1_FE)) \
    || (defined(SCI1_S2_LBKDIF_MASK) && (SCI1_S2_LBKDIF_MASK != LINP_S08_S2_LBKDIF)) || (defined(SCI1_S2_RXEDGIF_MASK) && (SCI1_S2_RXEDGIF_MASK != LINP_S08_S2_RXEDGIF)) || (defined(SCI1_S2_RXINV_MASK) && (SCI1_S2_RXINV_MASK != LINP_S08_S2_RXINV)) \
    || (defined(SCI1_S2_BRK13_MASK) && (SCI1_S2_BRK13_MASK != LINP_S08_S2_BRK13)) || (defined(SCI1_S2_LBKDE_MASK) && (SCI1_S2_LBKDE_MASK != LINP_S08_S2_LBKDE)) || (defined(SCI1_C3_TXINV_MASK) && (SCI1_C3_TXINV_MASK != LINP_S08_C3_TXINV)) \
    || (defined(SCG_C3_SCI1_MASK) && (SCG_C3_SCI1_MASK != LINP_S08_SCG_C3_SCI))
#error "the bit masks of SCI1 in the part header that derivative.h selects differ from the port's own table (DESIGN.md section 2)"
#endif
#endif
#if (defined(MTIM0_SC_TOF_MASK) && (MTIM0_SC_TOF_MASK != LINP_S08_MTIM_SC_TOF)) || (defined(MTIM0_SC_TOIE_MASK) && (MTIM0_SC_TOIE_MASK != LINP_S08_MTIM_SC_TOIE)) || (defined(MTIM0_SC_TSTP_MASK) && (MTIM0_SC_TSTP_MASK != LINP_S08_MTIM_SC_TSTP)) \
    || (defined(SCG_C1_MTIM0_MASK) && (SCG_C1_MTIM0_MASK != LINP_S08_SCG_C1_MTIM0))
#error "the bit masks of MTIM0 or SCG_C1 in the part header that derivative.h selects differ from the port's own table (DESIGN.md section 2)"
#endif
#endif
#define LINP_ASR1_BKDIF LINP_S08_S2_LBKDIF
#define LINP_ASR1_RXEDGIF LINP_S08_S2_RXEDGIF

/* ---- the hardware layer's switches (contract H8 to H11) ---- */
#define LINP_HAS_BIT_ERROR 0
#define LINP_HAS_BREAK_WINDOW 1
#define LINP_EDGE_ACTIVITY 1
#ifndef LINP_CUT_FRAME
#define LINP_CUT_FRAME LINP_CUT_RELOCK
#endif
#if (LINP_CUT_FRAME == LINP_CUT_FE00) && !LINP_S08PA_CRYSTAL
#error "LINP_CUT_FRAME LINP_CUT_FE00 takes a low shorter than 11 bit times for a break: only with a crystal clock (LINP_S08PA_CRYSTAL 1, DESIGN.md section 3.3)"
#endif
#if LINP_CUT_FRAME == LINP_CUT_DETECTOR
#error "LINP_CUT_FRAME: the S08PA's detector hides bytes, so a break inside the frame window is a cut frame (LINP_CUT_RELOCK or LINP_CUT_FE00)"
#endif

/* ---- SCIx_S2: the control bits every write carries (contract H7) ---- */
#define LINP_S08_S2_KEEP(p) ((unsigned)LINP_RD(p, LINP_S08_S2) & LINP_S08_S2_RXINV)
#define LINP_S08_S2_CTL(p) (LINP_S08_S2_BRK13 | ((((p)->mode == LINP_M_IDLE) || ((p)->mode == LINP_M_WK)) ? LINP_S08_S2_LBKDE : 0U) | LINP_S08_S2_KEEP(p))
#define LINP_SCI_ACK(p, flag) LINP_WR(p, LINP_S08_S2, (unsigned)(flag) | LINP_S08_S2_CTL(p))

/* ---- the sequences (contract H4, H9, H12): statement lists ---- */
#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
#define LINP_S08_PHY(on) linp_board_lin_phy(0U, (on))
#else
#define LINP_S08_PHY(on) ((void)0)
#endif

/* init: the board's pins first, the SCI off, the divisor (BDH before BDL: BDL latches SBR12..8), 8N1 with the error interrupts off and TXINV as the board left it,
   SCIx_S2 with LBKDE and BRK13 (the flags cleared), the stale receive flags read away, then the transmitter, the receiver and the receive interrupt; the tick last */
#define LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo)                                                                                       \
    linp_board_lin_pins(0U);                                                                                                      \
    LINP_WR(p, LINP_S08_C2, 0U);                                                                                                   \
    LINP_WR(p, LINP_S08_BDH, LINP_S08_BDH_LBKDIE | ((unsigned)(sbr_hi) & LINP_S08_BDH_SBR));                                       \
    LINP_WR(p, LINP_S08_BDL, (sbr_lo));                                                                                            \
    LINP_WR(p, LINP_S08_C1, 0U);                                                                                                   \
    LINP_WR(p, LINP_S08_C3, (unsigned)LINP_RD(p, LINP_S08_C3) & LINP_S08_C3_TXINV);                                                \
    LINP_WR(p, LINP_S08_S2, LINP_S08_S2_LBKDIF | LINP_S08_S2_RXEDGIF | LINP_S08_S2_BRK13 | LINP_S08_S2_LBKDE | LINP_S08_S2_KEEP(p)); \
    (void)LINP_S08_RD(LINP_S08_R_S1);                                                                                               \
    (void)LINP_S08_RD(LINP_S08_R_D);                                                                                                \
    LINP_WR(p, LINP_S08_C2, LINP_S08_C2_TE | LINP_S08_C2_RE | LINP_S08_C2_RIE);                                                    \
    linp_hal_tick_start();                                                                                                        \
    LINP_S08_PHY(1U)

/* deinit: transmitter, receiver and the receive interrupt off, the break interrupt off (SBR kept), the detector off and the flags cleared; the tick keeps running
   (the core's timeout service of an interface that is off does nothing) */
#define LINP_SCI_SEQ_DEINIT(p, was_on)                                                                                             \
    LINP_WR(p, LINP_S08_C2, 0U);                                                                                                   \
    LINP_WR(p, LINP_S08_BDH, (unsigned)LINP_RD(p, LINP_S08_BDH) & LINP_S08_BDH_SBR);                                               \
    LINP_WR(p, LINP_S08_S2, LINP_S08_S2_LBKDIF | LINP_S08_S2_RXEDGIF | LINP_S08_S2_BRK13 | LINP_S08_S2_KEEP(p));                   \
    if ((was_on) != 0)                                                                                                            \
    {                                                                                                                             \
        LINP_S08_PHY(0U);                                                                                                         \
    }

/* the break detector on (idle: a header is looked for), and off for the frame window (LBKDIF cleared in the same write) */
#define LINP_SCI_SEQ_BREAK_DETECT(p) LINP_WR(p, LINP_S08_S2, LINP_S08_S2_BRK13 | LINP_S08_S2_LBKDE | LINP_S08_S2_KEEP(p))
#define LINP_SCI_SEQ_FRAME_WINDOW(p) LINP_WR(p, LINP_S08_S2, LINP_S08_S2_LBKDIF | LINP_S08_S2_BRK13 | LINP_S08_S2_KEEP(p))

/* one byte to the transmitter: SCIx_S1 read first (RM 15.4.2). The engine writes a byte only after the previous one's echo was compared, so TDRE is set. */
#define LINP_SCI_SEQ_PUT(p, b)                                                                                                     \
    (void)LINP_S08_RD(LINP_S08_R_S1);                                                                                               \
    LINP_WR(p, LINP_S08_D, (b))

/* ---- the adapter's hooks (contract H13 to H15) ---- */
#define LINP_SCI_EDGE_TAKE(p) linp_hal_edge_take((p)->mode)
#define LINP_SCI_TX_DONE(p) (LINP_RD(p, LINP_S08_S1) & LINP_S08_S1_TC)   /* the wake-up pulse is out (WK ends in the tick, contract H15) */
#define LINP_INIT_REFUSED_HW() linp_hal_init_refused()

/* ---- time and the critical section (contract H5) ---- */
/* No free-running counter is the port's (MTIM0 is the tick, 8 bits): the time stamp is 0, so the timing counters of LINP_COUNTERS 2 stay 0. */
#define LINP_TIME16() ((unsigned short)0U)
#if defined(LINP_TARGET_HOST)
#define LINP_IRQ_SAVE(sv) ((sv) = linp_host_s08_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_host_s08_irq_restore(sv)
#define LINP_FHL() linp_host_s08_fhl()
#else
#define LINP_IRQ_SAVE(sv) ((sv) = linp_hal_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_hal_irq_restore(sv)
#endif

/* ---- linp_hal_s08pa.c ---- */
void linp_hal_tick_start(void);                    /* MTIM0: bus clock, prescaler and modulo for LINP_TICK_US, TOF clear, TOIE on, counting */
void linp_hal_tick_ack(void);                      /* the tick routine's acknowledge: read SC with TOF set, write it with TOF 0 */
unsigned char linp_hal_edge_take(unsigned char mode);   /* read and clear RXEDGIF: 1 if an edge came since the last take */
unsigned char linp_hal_init_refused(void);         /* 1 if the gate of MTIM0 or of the SCI is off */
#if !defined(LINP_TARGET_HOST)
unsigned char linp_hal_irq_save(void);             /* the CCR, then SEI */
void linp_hal_irq_restore(unsigned char ccr);      /* CLI if the saved I bit was clear */
#endif

#endif /* LINP_HAL_H */
