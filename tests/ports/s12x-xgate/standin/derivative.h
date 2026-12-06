/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * derivative.h - a stand-in of our own for the HOST compiles of the S12X/XGATE port's target branch (tests/ports/s12x-xgate/port_checks.py: its
 * PortTargetPartHeader class and the register-address tests; check_xgate_subset.py): the register names a target build takes from the project's derivative
 * header, each defined as a plain access at the address the MC9S12XE reference manual gives (appendix E), and the bits the port uses. It is not the toolchain's header and is never on
 * a target build's include path; tools/check_part_header.py and the port's part-header record compare these facts with the real header.
 * A test removes a group of lines to stand for a part without that module (STANDIN-<group> markers).
 */
#ifndef LINP_STANDIN_DERIVATIVE_H
#define LINP_STANDIN_DERIVATIVE_H

/* STANDIN-SCI0 */
#define SCI0BDH (*(volatile linp_u8 *)0x00C8U)   /* STANDIN-SCI0 */
#define SCI0BDL (*(volatile linp_u8 *)0x00C9U)   /* STANDIN-SCI0 */
#define SCI0CR1 (*(volatile linp_u8 *)0x00CAU)   /* STANDIN-SCI0 */
#define SCI0ASR1 (*(volatile linp_u8 *)0x00C8U)   /* STANDIN-SCI0 */
#define SCI0ACR1 (*(volatile linp_u8 *)0x00C9U)   /* STANDIN-SCI0 */
#define SCI0ACR2 (*(volatile linp_u8 *)0x00CAU)   /* STANDIN-SCI0 */
#define SCI0CR2 (*(volatile linp_u8 *)0x00CBU)   /* STANDIN-SCI0 */
#define SCI0SR1 (*(volatile linp_u8 *)0x00CCU)   /* STANDIN-SCI0 */
#define SCI0SR2 (*(volatile linp_u8 *)0x00CDU)   /* STANDIN-SCI0 */
#define SCI0DRH (*(volatile linp_u8 *)0x00CEU)   /* STANDIN-SCI0 */
#define SCI0DRL (*(volatile linp_u8 *)0x00CFU)   /* STANDIN-SCI0 */
/* STANDIN-SCI1 */
#define SCI1BDH (*(volatile linp_u8 *)0x00D0U)   /* STANDIN-SCI1 */
#define SCI1BDL (*(volatile linp_u8 *)0x00D1U)   /* STANDIN-SCI1 */
#define SCI1CR1 (*(volatile linp_u8 *)0x00D2U)   /* STANDIN-SCI1 */
#define SCI1ASR1 (*(volatile linp_u8 *)0x00D0U)   /* STANDIN-SCI1 */
#define SCI1ACR1 (*(volatile linp_u8 *)0x00D1U)   /* STANDIN-SCI1 */
#define SCI1ACR2 (*(volatile linp_u8 *)0x00D2U)   /* STANDIN-SCI1 */
#define SCI1CR2 (*(volatile linp_u8 *)0x00D3U)   /* STANDIN-SCI1 */
#define SCI1SR1 (*(volatile linp_u8 *)0x00D4U)   /* STANDIN-SCI1 */
#define SCI1SR2 (*(volatile linp_u8 *)0x00D5U)   /* STANDIN-SCI1 */
#define SCI1DRH (*(volatile linp_u8 *)0x00D6U)   /* STANDIN-SCI1 */
#define SCI1DRL (*(volatile linp_u8 *)0x00D7U)   /* STANDIN-SCI1 */
/* STANDIN-SCI2 */
#define SCI2BDH (*(volatile linp_u8 *)0x00B8U)   /* STANDIN-SCI2 */
#define SCI2BDL (*(volatile linp_u8 *)0x00B9U)   /* STANDIN-SCI2 */
#define SCI2CR1 (*(volatile linp_u8 *)0x00BAU)   /* STANDIN-SCI2 */
#define SCI2ASR1 (*(volatile linp_u8 *)0x00B8U)   /* STANDIN-SCI2 */
#define SCI2ACR1 (*(volatile linp_u8 *)0x00B9U)   /* STANDIN-SCI2 */
#define SCI2ACR2 (*(volatile linp_u8 *)0x00BAU)   /* STANDIN-SCI2 */
#define SCI2CR2 (*(volatile linp_u8 *)0x00BBU)   /* STANDIN-SCI2 */
#define SCI2SR1 (*(volatile linp_u8 *)0x00BCU)   /* STANDIN-SCI2 */
#define SCI2SR2 (*(volatile linp_u8 *)0x00BDU)   /* STANDIN-SCI2 */
#define SCI2DRH (*(volatile linp_u8 *)0x00BEU)   /* STANDIN-SCI2 */
#define SCI2DRL (*(volatile linp_u8 *)0x00BFU)   /* STANDIN-SCI2 */
/* STANDIN-XGATE */
#define XGMCTL (*(volatile linp_u16 *)0x0380U)   /* STANDIN-XGATE */
#define XGSWT (*(volatile linp_u16 *)0x0398U)   /* STANDIN-XGATE */
#define XGIF_0F_00 (*(volatile linp_u16 *)0x0396U)   /* STANDIN-XGATE */
#define XGIF_1F_10 (*(volatile linp_u16 *)0x0394U)   /* STANDIN-XGATE */
#define XGIF_2F_20 (*(volatile linp_u16 *)0x0392U)   /* STANDIN-XGATE */
#define XGIF_3F_30 (*(volatile linp_u16 *)0x0390U)   /* STANDIN-XGATE */
#define XGIF_4F_40 (*(volatile linp_u16 *)0x038EU)   /* STANDIN-XGATE */
#define XGIF_5F_50 (*(volatile linp_u16 *)0x038CU)   /* STANDIN-XGATE */
#define XGIF_6F_60 (*(volatile linp_u16 *)0x038AU)   /* STANDIN-XGATE */
#define XGIF_7F_70 (*(volatile linp_u16 *)0x0388U)   /* STANDIN-XGATE */
#define XGMCTL_XGE_MASK 0x0080U   /* STANDIN-XGATE */
#define XGMCTL_XGIE_MASK 0x0001U   /* STANDIN-XGATE */
/* STANDIN-PIT */
#define PITCFLMT (*(volatile linp_u8 *)0x0340U)   /* STANDIN-PIT */
#define PITFLT (*(volatile linp_u8 *)0x0341U)   /* STANDIN-PIT */
#define PITCE (*(volatile linp_u8 *)0x0342U)   /* STANDIN-PIT */
#define PITMUX (*(volatile linp_u8 *)0x0343U)   /* STANDIN-PIT */
#define PITINTE (*(volatile linp_u8 *)0x0344U)   /* STANDIN-PIT */
#define PITTF (*(volatile linp_u8 *)0x0345U)   /* STANDIN-PIT */
#define PITMTLD0 (*(volatile linp_u8 *)0x0346U)   /* STANDIN-PIT */
#define PITMTLD1 (*(volatile linp_u8 *)0x0347U)   /* STANDIN-PIT */
#define PITLD0 (*(volatile linp_u16 *)0x0348U)   /* STANDIN-PIT */
#define PITCFLMT_PITE_MASK 0x80U   /* STANDIN-PIT */
#define PITCE_PCE0_MASK 0x01U   /* STANDIN-PIT */
#define PITINTE_PINTE0_MASK 0x01U   /* STANDIN-PIT */
#define PITTF_PTF0_MASK 0x01U   /* STANDIN-PIT */
/* STANDIN-ECT */
#define ECT_TCNT (*(volatile linp_u16 *)0x0044U)   /* STANDIN-ECT */
/* STANDIN-INT */
#define INT_XGPRIO (*(volatile linp_u8 *)0x0126U)   /* STANDIN-INT */
#define INT_CFADDR (*(volatile linp_u8 *)0x0127U)   /* STANDIN-INT */
#define INT_CFDATA0 (*(volatile linp_u8 *)0x0128U)   /* STANDIN-INT */
#define INT_CFDATA1 (*(volatile linp_u8 *)0x0129U)   /* STANDIN-INT */
#define INT_CFDATA2 (*(volatile linp_u8 *)0x012AU)   /* STANDIN-INT */
#define INT_CFDATA3 (*(volatile linp_u8 *)0x012BU)   /* STANDIN-INT */
#define INT_CFDATA4 (*(volatile linp_u8 *)0x012CU)   /* STANDIN-INT */
#define INT_CFDATA5 (*(volatile linp_u8 *)0x012DU)   /* STANDIN-INT */
#define INT_CFDATA6 (*(volatile linp_u8 *)0x012EU)   /* STANDIN-INT */
#define INT_CFDATA7 (*(volatile linp_u8 *)0x012FU)   /* STANDIN-INT */

#endif /* LINP_STANDIN_DERIVATIVE_H */
