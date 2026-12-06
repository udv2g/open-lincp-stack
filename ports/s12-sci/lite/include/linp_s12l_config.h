/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_s12l_config.h - build-time configuration of the S12 SCI port's lite build (ports/s12-sci/lite/): the lite core's commanders (or responders) on the SCIs of an
 * MC9S12G96, the shared byte engine of ports/common in direct-call form, the shared lite adapter for two interfaces (ports/s12-sci/LITE.md). Every source of this
 * build includes THIS file first, so that the macros below are in force before ports/common/engine/include/linp_config.h gives its defaults (those use #ifndef).
 * The firmware sets, with -D or before the wrapper is compiled:
 *
 *   LINP_PART_G96                        the part table of the host model (this build is written for the MC9S12G96 only; a target build also includes the project's
 *                                        derivative.h, which selects the part and gives every register's address: linp_hal.h)
 *   LINP_BUS_HZ                          the bus clock the application sets up (no default: a build that does not name it stops); the divisor is computed
 *                                        from it, and so is the tick's TCNT count per 500 us (LINP_BUS_HZ / 2000, TCNT at the bus clock: LITE.md section 10)
 *   LINP_TCNT_PER_TICK                   the tick's TCNT counts per 500 us, when TCNT does not run at the bus clock (the TCNT rate / 2000)
 *   LINP_BREAK_BITS                      the commander's break: 13 bit times (default) or 14 (LITE.md section 4)
 *   LINP_SCI0_ENABLED .. LINP_SCI2_ENABLED   which SCIs carry a LIN interface (the generator's `hardware` index is the SCI number); default SCI0 and SCI1
 *   LINP_TICK_TIM_CH                     the TIM channel of the 500 us tick (default 0)
 *   LINP_COUNTERS                        the engine's counters: 1 the common set (default), 0 none, 2 the full block
 */
#ifndef LINP_S12L_CONFIG_H
#define LINP_S12L_CONFIG_H

#define LINP_S12L_BUILD 1

/* The engine runs on the CPU, in the SCI interrupts and inside the lite core's operations (one interrupt level: the G96's interrupt module has none to raise). */
#ifdef LINP_ENGINE_ON_XGATE
#undef LINP_ENGINE_ON_XGATE
#endif
#define LINP_ENGINE_ON_XGATE 0
#ifndef LINP_SCI_VERSION
#define LINP_SCI_VERSION 5
#endif

/* The lite core's form of the engine: events handed on at the end of each SCI-flag handler, commands as a call, both roles (the EVSE side's commanders). */
#ifdef LINP_DIRECT_CALL
#undef LINP_DIRECT_CALL
#endif
#define LINP_DIRECT_CALL 1
#ifndef LINP_ROLE_SET
#define LINP_ROLE_SET LINP_ROLES_BOTH
#endif
#ifndef LINP_COUNTERS
#define LINP_COUNTERS 1
#endif
#ifndef LINP_TRACE_DEPTH
#define LINP_TRACE_DEPTH 0U
#endif

/* The lite core's two interfaces, each on the SCI its init names (the shared lite adapter's binding: ports/common/engine/src/linp_adapt_lite.c). */
#ifndef LINP_LITE_INTERFACES
#define LINP_LITE_INTERFACES 2
#endif

/* The EVSE side's two interfaces: SCI0 and SCI1 unless the firmware says otherwise. */
#ifndef LINP_SCI0_ENABLED
#define LINP_SCI0_ENABLED 1
#endif
#ifndef LINP_SCI1_ENABLED
#define LINP_SCI1_ENABLED 1
#endif
#ifndef LINP_SCI2_ENABLED
#define LINP_SCI2_ENABLED 0
#endif
#if (LINP_SCI0_ENABLED + LINP_SCI1_ENABLED + LINP_SCI2_ENABLED) < 1
#error "the S12 SCI lite build needs at least one LINP_SCIn_ENABLED"
#endif

/* SCI3 and up are not served (the engine has blocks for SCI0 to SCI2); a target build says whether the part has them (linp_hal.h), the host build refuses here.
   (Nested #if: the HC12 compiler's preprocessor evaluates both sides of `defined(X) && X` and warns about an undefined X.) */
#if defined(LINP_TARGET_HOST)
#if defined(LINP_SCI3_ENABLED)
#if LINP_SCI3_ENABLED
#error "SCI3: this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#if defined(LINP_SCI4_ENABLED)
#if LINP_SCI4_ENABLED
#error "SCI4: this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#if defined(LINP_SCI5_ENABLED)
#if LINP_SCI5_ENABLED
#error "SCI5: this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#if defined(LINP_SCI6_ENABLED)
#if LINP_SCI6_ENABLED
#error "SCI6: this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#if defined(LINP_SCI7_ENABLED)
#if LINP_SCI7_ENABLED
#error "SCI7: this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif

/* No default bus clock: a default that is not the board's clock is a wrong baud rate that no build stops (docs/PORT-CONTRACT.md K4). The application names
   the clock it sets up, for example 24000000UL for a 24 MHz bus from the PLL on a 12 MHz crystal (LITE.md section 10). */
#ifndef LINP_BUS_HZ
#error "LINP_BUS_HZ: name the bus clock the application sets up (for example 24000000UL); the lite build gives no default"
#endif

/* The tick's TCNT counts per 500 us follow the bus clock: TCNT runs at the bus clock (the timer's prescaler at 1, the application's TSCR2.PR 0: LITE.md
   section 10), so 12000 at 24 MHz. An application whose TCNT runs at another rate names LINP_TCNT_PER_TICK itself (its TCNT rate / 2000). Without this,
   the shared default (12000, linp_config.h) would keep a 24 MHz tick under another bus clock. */
#ifndef LINP_TCNT_PER_TICK
#if (LINP_BUS_HZ % 2000UL) != 0UL
#error "LINP_TCNT_PER_TICK: LINP_BUS_HZ is not a whole number of TCNT counts per 500 us; name LINP_TCNT_PER_TICK (the TCNT rate / 2000)"
#endif
#if (LINP_BUS_HZ / 2000UL) > 65535UL
#error "LINP_TCNT_PER_TICK: LINP_BUS_HZ / 2000 does not fit the 16-bit timer; name LINP_TCNT_PER_TICK (the TCNT rate / 2000, with the prescaler set)"
#endif
#define LINP_TCNT_PER_TICK ((linp_u16)(LINP_BUS_HZ / 2000UL))
#endif

/* One interrupt level: the S12SINTV1 of the G96 has no priority registers, so the LIN interrupts, the lite core's events, its timeout service and the
   application's scheduler tick never preempt one another (lite_seam.h rule 3). */
#ifndef LINP_SCI_IRQ_LEVEL
#define LINP_SCI_IRQ_LEVEL 1
#endif
#ifndef LINP_TICK_IRQ_LEVEL
#define LINP_TICK_IRQ_LEVEL 1
#endif
#ifndef LINP_RTI_IRQ_LEVEL
#define LINP_RTI_IRQ_LEVEL 1
#endif

/* The commander's break, in bit times: 13 (default) or 14 (ports/common/hal/linp_sci_v5.h; LITE.md section 4). 13 is the standard's minimum, sent exactly: a responder that
   counts bits of a slower nominal rate sees it short by the divisor's error. 14 gives one bit of margin (728 us at 19 231 bit/s), inside LIN's limits. */
#ifndef LINP_BREAK_BITS
#define LINP_BREAK_BITS 13
#endif
#if (LINP_BREAK_BITS != 13) && (LINP_BREAK_BITS != 14)
#error "LINP_BREAK_BITS: the S12SCIV5 sends a break of 13 or 14 bit times"
#endif

#if !defined(LINP_PART_G96)
#error "the S12 SCI lite build is written for the MC9S12G96: define LINP_PART_G96 (the XET256 has the open-core build of ports/s12-sci)"
#endif

#endif /* LINP_S12L_CONFIG_H */
