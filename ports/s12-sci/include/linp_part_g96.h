/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_part_g96.h - the MC9S12G96 as this port needs it. Sources: MC9S12G Family Reference Manual Rev. 1.28 (cited as RM): device overview 1
 * (table 1-1: the S12G96 has three SCIs, an 8-channel timer TIM16B8C, 8 KB RAM, no PIT and no XGATE; memory map table 1-3; vector table 1-35), INT 6 (S12SINTV1), SCI 20, TIM 23.
 * The bus clock is typically 24 MHz (the limit is 25 MHz, RM table 1-1); the RAM budget is in ports/s12-sci/RAM-STRATEGY.md. An application on this part may keep SCI1 and SCI2 for
 * its own UARTs and some TIM channels for its own timers: the LIN tick is TIM channel 0 unless LINP_TICK_TIM_CH names another.
 *
 * Constants only here (they are the part table and are also what the host models read); the register code that uses them is src/linp_hal_s12sci.c.
 */
#ifndef LINP_PART_G96_H
#define LINP_PART_G96_H

#define LINP_PART_NAME "MC9S12G96"
#define LINP_PART_HAS_INT_LEVELS 0            /* S12SINTV1: "each I bit maskable interrupt request is assigned to a fixed priority level" by vector address (RM 6.1, 6.4.2), no priority registers */
#define LINP_PART_MAX_BUS_HZ 25000000UL        /* RM table 1-1: execution speed static to 25 MHz; a 24 MHz bus is typical */

/* SCI register block bases (RM table 1-3: SCI0 0x00C8, SCI1 0x00D0, SCI2 0x00E8, 8 bytes each) and vectors (RM table 1-35: SCI0 0xD6, SCI1 0xD4, SCI2 0xC2): SCI2's base AND vector differ from the XE's. */
#define LINP_SCI0_BASE 0x00C8U
#define LINP_SCI1_BASE 0x00D0U
#define LINP_SCI2_BASE 0x00E8U
#define LINP_SCI0_VECTOR 0x00D6U
#define LINP_SCI1_VECTOR 0x00D4U
#define LINP_SCI2_VECTOR 0x00C2U
#define LINP_CH_SCI0 0x6BU
#define LINP_CH_SCI1 0x6AU
#define LINP_CH_SCI2 0x61U

/* The 500 us tick: TIM channel LINP_TICK_TIM_CH as an output compare (the part has no PIT): vector 0xEE - 2 * channel (RM table 1-35: channel 0 is 0xEE, channel 7 0xE0), compare register
   TCn at 0x0050 + 2n (RM-G Figure 23-5: 0x0010 + 2n from the module base 0x0040), flag CnF in TFLG1 (write 1 to clear), enable CnI in TIE, pin disconnected by OCPD (0x006C).
   Free-running time stamp: TIM TCNT at 0x0044, 24 MHz when TSCR2.PR = 0 on the 24 MHz bus (the port leaves the prescaler and the other channels to the application). */
#ifndef LINP_TICK_TIM_CH
#define LINP_TICK_TIM_CH 0U
#endif
#define LINP_TICK_VECTOR (0x00EEU - (2U * LINP_TICK_TIM_CH))
#define LINP_CH_PIT0 (LINP_TICK_VECTOR / 2U)   /* the name the engine uses for "the tick's channel": here a TIM channel */
#define LINP_TCNT_ADDR 0x0044U
#define LINP_TIM_BASE 0x0040U                 /* TIOS 0, CFORC 1, TCNT 4..5, TSCR1 6, TIE 0xC, TSCR2 0xD, TFLG1 0xE, TCn 0x10 + 2n, OCPD 0x2C (RM 23.3.2, appendix E) */

#define LINP_SCI_VECTOR_OF(s) (((s) == 0U) ? LINP_SCI0_VECTOR : (((s) == 1U) ? LINP_SCI1_VECTOR : LINP_SCI2_VECTOR))
#define LINP_SCI_BASE_OF(s) (((s) == 0U) ? LINP_SCI0_BASE : (((s) == 1U) ? LINP_SCI1_BASE : LINP_SCI2_BASE))

#endif /* LINP_PART_G96_H */
