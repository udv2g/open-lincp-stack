/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_s08pa_config.h - the configuration of the S08PA SCI port (ports/s08pa-sci/DESIGN.md), included first by every file of the port. It fixes the shared engine's
 * form for this part (docs/PORT-CONTRACT.md section 3; ports/common/DESIGN.md section 8): the engine on the CPU, direct-call mode for the lite core, one responder
 * interface, no trace. What an application chooses is below, each with its default; set it with -D or in a header included before this one.
 */
#ifndef LINP_S08PA_CONFIG_H
#define LINP_S08PA_CONFIG_H

/* ---- the application's choices ---- */

/* The SCI the LIN interface is on: 0 (SCI0) or 1 (SCI1), or 2 on a part that has an SCI2 (the port has no facts for it yet, so a build says so). The part is the
   one the project's derivative.h selects: an SCI it does not have stops the build. The `hardware` key of the lite configuration must be the same number
   (lite_port_init refuses another). The pins of the SCI are a board fact: the application's linp_board_lin_pins() routes them (linp_board.h). */
#ifndef LINP_S08PA_SCI
#define LINP_S08PA_SCI 1
#endif

/* The bus clock (BUSCLK) in Hz, as the application sets up the internal clock source before the LIN interface is initialised. The port never writes the clock
   registers; the baud divisor and the tick timer's prescaler and modulo are constants of this number. Required: a wrong number is a wrong bit rate. */
#ifndef LINP_BUS_HZ
#error "LINP_BUS_HZ: define the bus clock in Hz (for example 8000000UL, the clock out of reset with a 16 MHz FLL); the port never writes the clock registers"
#endif

/* 1: the bus clock comes from a crystal or resonator (better than the 1.5 % a responder may be off). Only then may LINP_CUT_FRAME be LINP_CUT_FE00
   (DESIGN.md section 3.3); the default RELOCK needs no crystal. */
#ifndef LINP_S08PA_CRYSTAL
#define LINP_S08PA_CRYSTAL 0
#endif

/* The engine's counters: 0 none (the field build, 22 bytes of engine block), 1 the common set (28 bytes more: breaks, frames, eight error counters), 2 the full block. */
#ifndef LINP_COUNTERS
#define LINP_COUNTERS 0
#endif

/* The transceiver's enable hook (linp_board.h): 1 when the board has an enable under software control. Its default 0 is spelled out so that a
   preprocessor that warns about an undefined macro in #if (the HC08 compiler's C4443) has nothing to warn about. */
#ifndef LINP_BOARD_HAS_PHY_HOOK
#define LINP_BOARD_HAS_PHY_HOOK 0
#endif

/* ---- fixed by the port ---- */
#if defined(LINP_SCI0_ENABLED) || defined(LINP_SCI1_ENABLED) || defined(LINP_SCI2_ENABLED)
#error "the S08PA port selects its SCI with LINP_S08PA_SCI (0, 1 or 2); do not set LINP_SCIn_ENABLED"
#endif
#if (LINP_S08PA_SCI != 0) && (LINP_S08PA_SCI != 1) && (LINP_S08PA_SCI != 2)
#error "LINP_S08PA_SCI is 0 (SCI0), 1 (SCI1) or 2 (SCI2)"
#endif
#if LINP_S08PA_SCI == 0
#define LINP_SCI0_ENABLED 1
#define LINP_SCI1_ENABLED 0
#define LINP_SCI2_ENABLED 0
#elif LINP_S08PA_SCI == 1
#define LINP_SCI0_ENABLED 0
#define LINP_SCI1_ENABLED 1
#define LINP_SCI2_ENABLED 0
#else
#define LINP_SCI0_ENABLED 0
#define LINP_SCI1_ENABLED 0
#define LINP_SCI2_ENABLED 1
#endif

#define LINP_ENGINE_ON_XGATE 0                      /* the engine runs in the CPU's interrupts */
#define LINP_DIRECT_CALL 1                          /* the lite core decides inside the event */
#define LINP_ROLE_SET LINP_ROLES_RESPONDER          /* one responder: the commander's modes and fields are compiled out */
#define LINP_ONE_INSTANCE 1                         /* one interface: the block has no base, sci or slot */
#define LINP_TRACE_DEPTH 0U                         /* no trace ring: no linp_glob */
#define LINP_XG_TRACE 0
#define LINP_TICK_US 500UL                          /* the lite core's timeout unit (LP-11.4) */
#define LINP_RAISED 0                               /* one interrupt level: no raised engine and no doorbell (the HCS08 has one level) */

#endif /* LINP_S08PA_CONFIG_H */
