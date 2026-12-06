/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s12_names.h - the names of the S12 SCI and of the XGATE that the XGATE port's scenario file (tests/ports/s12x-xgate/c/port_bench.c) mentions in scenarios that this port does not run
 * (they test an S12 register, the XGATE, or the S12's interrupt module). The file is included whole, so the names must exist for it to compile; they have the S12's values and no meaning
 * here: a scenario that uses one is in the table of port_bench_fc.c's "not run" list, and each of them has a FLEXCOMM counterpart in that file or is not applicable.
 */
#ifndef S12_NAMES_H
#define S12_NAMES_H

#define LINP_SCI_BDH 0x00U
#define LINP_SCI_BDL 0x01U
#define LINP_SCI_CR1 0x02U
#define LINP_SCI_ACR1 0x01U
#define LINP_SCI_ACR2 0x02U
#define LINP_SCI_CR2 0x03U
#define LINP_SCI_SR2 0x05U
#define LINP_SCI_DRH 0x06U
#define LINP_CR2_TIE 0x80U
#define LINP_CR2_TCIE 0x40U
#define LINP_CR2_RIE 0x20U
#define LINP_CR2_ILIE 0x10U
#define LINP_CR2_TE 0x08U
#define LINP_CR2_RE 0x04U
#define LINP_CR2_RWU 0x02U
#define LINP_CR2_SBK 0x01U
#define LINP_SR1_TDRE 0x80U
#define LINP_SR1_TC 0x40U
#define LINP_SR1_IDLE 0x10U
#define LINP_SR1_PF 0x01U
#define LINP_SR2_AMAP 0x80U
#define LINP_SR2_BRK13 0x04U
#define LINP_ASR1_BERRV 0x04U
#define LINP_ACR1_BERRIE 0x02U
#define LINP_ACR1_BKDIE 0x01U
#define LINP_ACR2_BKDFE 0x01U
#define LINP_BERRM 2
#define LINP_CH_PIT0 0x3DU
#define LINP_CH_SWT0 0x39U
#define SIM_REG_CR2 100U
#define SIM_REG_SR2 101U
#define SIM_REG_ACR1 102U
#define SIM_REG_ACR2 103U

#endif /* S12_NAMES_H */
