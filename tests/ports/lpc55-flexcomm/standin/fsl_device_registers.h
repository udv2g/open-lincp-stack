/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * fsl_device_registers.h - a stand-in of our own for the HOST compiles of the LPC55 FLEXCOMM port's target branch (tests/ports/lpc55-flexcomm/fc_port_checks.py:
 * test_a_part_without_a_module_the_build_uses and test_a_header_that_disagrees_with_the_part_table_is_refused) and for target_build.py when no SDK is named (LINTOOLS_LPC55_SDK_DEVICE): the names a target build takes from the SDK's device header, each with the value
 * the LPC553x reference manual gives (table 340, 33.6.1.1, 8.5.1.1, 7.6.1.1, table 13, 5.1.1). It is not NXP's header; tools/check_part_header.py compares the
 * port's part table with the real one. A test removes a line marked STANDIN-<name> to stand for a part without that module.
 */
#ifndef LINP_STANDIN_FSL_DEVICE_REGISTERS_H
#define LINP_STANDIN_FSL_DEVICE_REGISTERS_H

#define SYSCON_BASE (0x40000000u)
#define IOCON_BASE (0x40001000u)
#define __NVIC_PRIO_BITS 3U

#define FLEXCOMM0_BASE (0x40086000u)   /* STANDIN-FLEXCOMM0 */
#define FLEXCOMM1_BASE (0x40087000u)   /* STANDIN-FLEXCOMM1 */
#define FLEXCOMM2_BASE (0x40088000u)   /* STANDIN-FLEXCOMM2 */
#define FLEXCOMM3_BASE (0x40089000u)   /* STANDIN-FLEXCOMM3 */
#define FLEXCOMM4_BASE (0x4008A000u)   /* STANDIN-FLEXCOMM4 */
#define FLEXCOMM5_BASE (0x40096000u)   /* STANDIN-FLEXCOMM5 */
#define FLEXCOMM6_BASE (0x40097000u)   /* STANDIN-FLEXCOMM6 */
#define FLEXCOMM7_BASE (0x40098000u)   /* STANDIN-FLEXCOMM7 */
#define CTIMER0_BASE (0x40008000u)   /* STANDIN-CTIMER0 */
#define CTIMER1_BASE (0x40009000u)   /* STANDIN-CTIMER1 */
#define CTIMER2_BASE (0x40028000u)   /* STANDIN-CTIMER2 */
#define CTIMER3_BASE (0x40029000u)   /* STANDIN-CTIMER3 */
#define CTIMER4_BASE (0x4002A000u)   /* STANDIN-CTIMER4 */
typedef enum
{
    CTIMER0_IRQn = 10,
    CTIMER1_IRQn = 11,
    CTIMER3_IRQn = 13,
    FLEXCOMM0_IRQn = 14,
    FLEXCOMM1_IRQn = 15,
    FLEXCOMM2_IRQn = 16,
    FLEXCOMM3_IRQn = 17,
    FLEXCOMM4_IRQn = 18,
    FLEXCOMM5_IRQn = 19,
    FLEXCOMM6_IRQn = 20,
    FLEXCOMM7_IRQn = 21,
    CTIMER2_IRQn = 36,
    CTIMER4_IRQn = 37
} linp_standin_irqn_t;

#endif /* LINP_STANDIN_FSL_DEVICE_REGISTERS_H */
