/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_s12sci_config.h - build-time configuration of the S12 SCI-only port (ports/s12-sci/): the byte engine of ports/common (engine/src/linp_engine.c) run from CPU
 * interrupts. Every source of this port that includes shared code is a one-line wrapper (src/linp_*_s12sci.c) that includes THIS file first, so that the macros below are
 * in force before ports/common/engine/include/linp_config.h gives its defaults (those use #ifndef). The firmware sets, with -D or before the wrapper is compiled:
 *
 *   LINP_PART_XET256 | LINP_PART_G96     the part (exactly one; ports/s12-sci/DESIGN.md section 1.3)
 *   LINP_BUS_HZ                          the bus clock (one definition: the firmware's MCU_BUS_FREQ); the divisor is computed from it. Required on a G96
 *                                        (#error); an XET256 build that leaves it out gets the engine's 48 MHz
 *   LINP_SCI0_ENABLED .. LINP_SCI2_ENABLED   which SCIs carry a LIN interface (the generator's `hardware` index is the SCI number)
 *   LINP_SCI_IRQ_LEVEL, LINP_TICK_IRQ_LEVEL  CPU interrupt level of the LIN SCIs and of the timeout tick (S12XET256 only; default 1 = the RTI's)
 *
 * and may set any other macro of linp_config.h (LINP_FIRST_HEADER_LOST, LINP_BERRM, LINP_TRACE_DEPTH, ...) as in the XGATE port.
 */
#ifndef LINP_S12SCI_CONFIG_H
#define LINP_S12SCI_CONFIG_H

/* The engine runs on the CPU: the XGATE hand-off of rung 1 becomes function calls (DESIGN.md section 3). */
#ifdef LINP_ENGINE_ON_XGATE
#undef LINP_ENGINE_ON_XGATE
#endif
#define LINP_ENGINE_ON_XGATE 0

/* The bus clock. A G96 build gives no default: a default that is not the board's clock is a wrong baud rate that no build stops (docs/PORT-CONTRACT.md K4), and the
   engine's 48 MHz is above the G96's bus limit. The application names the clock it sets up, for example 24000000UL (a 24 MHz bus from the PLL on a 12 MHz crystal).
   An XET256 build keeps the engine's 48 MHz default (ports/common/engine/include/linp_config.h). */
#if defined(LINP_PART_G96) && !defined(LINP_BUS_HZ)
#error "LINP_BUS_HZ: name the G96's bus clock the application sets up (for example 24000000UL); a G96 build gives no default"
#endif

/* The SCI block version of the part's HAL (linp_hal.h): 5 = S12SCIV5. */
#ifndef LINP_SCI_VERSION
#define LINP_SCI_VERSION 5
#endif

/* CPU interrupt priority of the LIN SCI and of the timeout tick, as the part's interrupt module gives it (S12XINTV2: seven levels, S12SINTV1: none, fixed by vector address).
   1 is the RTI's reset level: the pure comparison (INTEGRATION.md section 4). Anything above the RTI's level makes the engine preempt l_sch_tick;
   the port then defers the core's callbacks and the timeout service to a doorbell at the RTI's level (linp_hal_s12sci.c, DESIGN.md section 5): INTEGRATION.md says what it costs. */
#ifndef LINP_SCI_IRQ_LEVEL
#define LINP_SCI_IRQ_LEVEL 1
#endif
#ifndef LINP_TICK_IRQ_LEVEL
#define LINP_TICK_IRQ_LEVEL 1
#endif
/* the application's RTI level (where l_sch_tick runs): the level the doorbell and everything that calls the core run at. Reset value 1 on the S12XE. */
#ifndef LINP_RTI_IRQ_LEVEL
#define LINP_RTI_IRQ_LEVEL 1
#endif

/* The commander's break, in bit times: 13 (default) or 14 (ports/common/hal/linp_sci_v5.h; DESIGN.md section 1.4). 13 is the standard's minimum, sent exactly: a responder that
   counts bits of a slower nominal rate sees it short by the divisor's error. 14 gives one bit of margin (728 us at 19 231 bit/s), inside LIN's limits. */
#ifndef LINP_BREAK_BITS
#define LINP_BREAK_BITS 13
#endif
#if (LINP_BREAK_BITS != 13) && (LINP_BREAK_BITS != 14)
#error "LINP_BREAK_BITS: the S12SCIV5 sends a break of 13 or 14 bit times"
#endif

#endif /* LINP_S12SCI_CONFIG_H */
