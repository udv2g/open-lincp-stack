/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_part_lpc5536.h - the LPC5536 (the LPC553x family; NXP's SDK names it LPC55S36) as this port needs it: which Flexcomm modules there are and where, their interrupt numbers,
 * the CTIMERs that can count the tick, the limit of the Flexcomm function clock, the NVIC's priority bits. Sources: LPC553x Reference Manual Rev. 4 (RM): 41.1.1 and table 340
 * (Flexcomm modules and bases), table 13 (interrupt numbers), 33.6.1.1 (CTIMER bases), 41.3.4 (the 48 MHz limit), 5.1.1 (priority bits); Data Sheet Rev. 5.0.
 * Constants only: the host models' facts. A target build takes the bases and interrupt numbers from the SDK's device header by name and checks at compile time that they agree with
 * these (linp_hal_flexcomm.h, src/linp_hal_flexcomm.c; the part-header rule, docs/PORT-CONTRACT.md 2.3). The register code that uses them is src/linp_hal_flexcomm.c. The port claims only the
 * parts it has been run on: the LPC5536 (README.md; records under tests/results/lpc55-flexcomm/); another part of the family is another header of this shape, and another row of the validation ladder.
 */
#ifndef LINP_PART_LPC5536_H
#define LINP_PART_LPC5536_H

#define LINP_PART_NAME "LPC5536"
#define LINP_PART_FC_MAX_HZ 48000000UL    /* "The Flexcomm clock frequency should not be above 48 MHz" (RM 41.3.4) */

/* Flexcomm modules 0 to 7 can be a USART; module 8 is a high-speed SPI only (RM 41.1.1). Base addresses (RM table 340). */
#define LINP_PART_NFC 8U
#define LINP_PART_FC_BASES                                                                                   \
    {                                                                                                         \
        0x40086000UL, 0x40087000UL, 0x40088000UL, 0x40089000UL, 0x4008A000UL, 0x40096000UL, 0x40097000UL, 0x40098000UL \
    }
#define LINP_PART_FC_BASE(n) (((n) < 5) ? (0x40086000UL + (0x1000UL * (unsigned long)(n))) : (0x40096000UL + (0x1000UL * ((unsigned long)(n) - 5UL))))   /* the same, by number */
/* SYSCON and IOCON (RM 8.5.1.1, 7.6.1.1) */
#define LINP_PART_SYSCON_BASE 0x40000000UL
#define LINP_PART_IOCON_BASE 0x40001000UL
/* The interrupt number of module n is 14 + n (FLEXCOMM0_IRQ is IRQ 14, vector 30; RM table 13). */
#define LINP_PART_FC_IRQ(n) (14U + (n))

/* CTIMER n: base (RM 33.6.1.1) and interrupt number (RM table 13: CTIMER0 10, CTIMER1 11, CTIMER2 36, CTIMER3 13, CTIMER4 37), and the SYSCON bit that gates its clock:
   AHBCLKCTRL1 bit 26, 27, 22 for CTIMER0, 1, 2; AHBCLKCTRL2 bit 21, 22 for CTIMER3, 4 (RM 8.5.1.19, .20). */
#define LINP_PART_NCTIMER 5U
/* constant expressions of the CTIMER's number (the port uses one CTIMER, chosen at build time, and reads its counter in every engine entry) */
#define LINP_PART_CT_BASE(n) (((n) == 0) ? 0x40008000UL : (((n) == 1) ? 0x40009000UL : (((n) == 2) ? 0x40028000UL : (((n) == 3) ? 0x40029000UL : 0x4002A000UL))))
#define LINP_PART_CT_IRQ(n) (((n) == 0) ? 10U : (((n) == 1) ? 11U : (((n) == 2) ? 36U : (((n) == 3) ? 13U : 37U))))
#define LINP_PART_CT_GATE_SET(n) (((n) <= 2) ? LINP_SYSCON_AHBCLKCTRLSET1 : LINP_SYSCON_AHBCLKCTRLSET2)   /* the SET register that gates its clock */
#define LINP_PART_CT_RST_SET(n) (((n) <= 2) ? LINP_SYSCON_PRESETCTRLSET1 : LINP_SYSCON_PRESETCTRLSET2)   /* the SET and CLR registers of the reset that has the same bit as the gate */
#define LINP_PART_CT_RST_CLR(n) (((n) <= 2) ? LINP_SYSCON_PRESETCTRLCLR1 : LINP_SYSCON_PRESETCTRLCLR2)
#define LINP_PART_CT_GATE_BIT(n) (((n) == 0) ? 26U : (((n) == 1) ? 27U : (((n) == 2) ? 22U : (((n) == 3) ? 21U : 22U))))

/* The Flexcomm module n's clock gate is AHBCLKCTRL1 bit 11 + n and its reset is PRESETCTRL1 bit 11 + n (RM 8.5.1.8, .19). */
#define LINP_PART_FC_GATE_BIT(n) (11U + (n))

#endif /* LINP_PART_LPC5536_H */
