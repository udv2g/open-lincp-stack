/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Review probe: a hardware layer with exactly the names docs/PORT-CONTRACT.md at version 0, section 2, lists for a direct-call responder on one interface
   (H1 to H6, H7, H8 0, H9 1 with its two sequences, H10 RELOCK, H11 1, H12, H13, H14), on a made-up register file. Nothing else. */
#ifndef LINP_HAL_H
#define LINP_HAL_H
#define LINP_HAL_IS_S08X 1
extern unsigned char probe_regs[8];
extern unsigned char probe_irq;
/* H1, H6: one instance, registers by constant */
#define LINP_RD(p, off) ((void)(p), probe_regs[(off)])
#define LINP_WR(p, off, v) ((void)(p), probe_regs[(off)] = (unsigned char)(v))
/* H2 */
#define LINP_SCI_SR1 4U
#define LINP_SCI_ASR1 5U
#define LINP_SCI_DRL 7U
/* H3 (no BERRIF: H8 0) */
#define LINP_SR1_RDRF 0x20U
#define LINP_SR1_OR 0x08U
#define LINP_SR1_NF 0x04U
#define LINP_SR1_FE 0x02U
#define LINP_ASR1_BKDIF 0x80U
#define LINP_ASR1_RXEDGIF 0x40U
/* H4 (responder: no SEQ_BREAK) */
#define LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo) LINP_WR(p, 0U, sbr_hi); LINP_WR(p, 1U, sbr_lo)
#define LINP_SCI_SEQ_DEINIT(p, was_on) (void)(was_on); LINP_WR(p, 3U, 0U)
/* H5 */
#define LINP_TIME16() 0U
#define LINP_IRQ_SAVE(sv) ((sv) = probe_irq, probe_irq = 1U)
#define LINP_IRQ_RESTORE(sv) (probe_irq = (sv))
/* H7, H8, H9, H10, H11, H12 */
#define LINP_SCI_ACK(p, flag) LINP_WR(p, LINP_SCI_ASR1, (unsigned char)((flag) | (((p)->mode == LINP_M_IDLE) ? 0x02U : 0x00U)))
#define LINP_HAS_BIT_ERROR 0
#define LINP_HAS_BREAK_WINDOW 1
#define LINP_SCI_SEQ_BREAK_DETECT(p) LINP_WR(p, LINP_SCI_ASR1, 0x02U)
#define LINP_SCI_SEQ_FRAME_WINDOW(p) LINP_WR(p, LINP_SCI_ASR1, 0x80U)
#define LINP_CUT_FRAME LINP_CUT_RELOCK
#define LINP_EDGE_ACTIVITY 1
#define LINP_SCI_SEQ_PUT(p, b) ((void)LINP_RD(p, LINP_SCI_SR1), LINP_WR(p, LINP_SCI_DRL, b))
/* H13, H14 */
#define LINP_SCI_EDGE_TAKE(p) ((LINP_RD(p, LINP_SCI_ASR1) & LINP_ASR1_RXEDGIF) ? (LINP_WR(p, LINP_SCI_ASR1, LINP_ASR1_RXEDGIF), 1U) : 0U)
#define LINP_INIT_REFUSED_HW() 0U
#endif
