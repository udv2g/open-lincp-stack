/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_config.h - build-time configuration of the S12X port (ports/s12x-xgate/). Everything an application may need to set is here, with
 * the defaults for an MC9S12XET256 on a 48 MHz bus. Override with -D or by defining a macro before this header is included
 * (a project's own configuration header can include this file after its own definitions). Written from the MC9S12XE reference manual
 * (SCI chapter 20, PIT chapter 17, XGATE chapter 10, INT chapter 6) and the repository's spec; see DESIGN.md.
 */
#ifndef LINP_CONFIG_H
#define LINP_CONFIG_H

/* Which SCI numbers carry a LIN interface (the `hardware` key of the generator configuration is the SCI number). The port supports
   SCI0, SCI1 and SCI2 of the XET256; enable the ones that carry a LIN interface (SCI2 and SCI0 for two interfaces, say) and leave an SCI that the application uses for something
   else, such as a console, disabled. Each enabled SCI costs one block of the shared data and one XGATE vector. */
#ifndef LINP_SCI0_ENABLED
#define LINP_SCI0_ENABLED 1
#endif
#ifndef LINP_SCI1_ENABLED
#define LINP_SCI1_ENABLED 1
#endif
#ifndef LINP_SCI2_ENABLED
#define LINP_SCI2_ENABLED 1
#endif

/* Bus clock in Hz. The LIN baud divisor is derived from it (48 MHz: divisor 156; 24 MHz would give 78). The
   application must define it from the one place that sets the clock: a second, different number is a wrong baud rate.
   The default, 48 MHz, is for the S12XE/XET256 builds (the XGATE port and the S12 SCI port on the XET256): the part can run a 48 MHz bus. An application
   that runs its S12X at another bus clock (24 MHz, say) must define LINP_BUS_HZ: with this default it builds, and every bit is off by the ratio. The other
   ports never take this default: the S12 SCI port's G96 builds (full and lite) and the S08PA stop with an #error that names the clock, and the LPC55
   defines it from LINP_FC_HZ (12 MHz by default, the clock it selects itself) (docs/PORT-CONTRACT.md K4). */
#ifndef LINP_BUS_HZ
#define LINP_BUS_HZ 48000000UL
#endif

/* The tick that LIN_DRV_TimeoutService counts in: TIME_OUT_UNIT_US of the generated configuration (500 us, which the port checks at compile time). The PIT0
   load is derived from it. */
#ifndef LINP_TICK_US
#define LINP_TICK_US 500UL
#endif

/* ECT TCNT counts per tick: TCNT is assumed to run at 24 MHz (the application sets the prescaler), so a tick of LINP_TICK_US is LINP_TICK_US * 24 counts (checked at compile time in linp_cpu.c). The engine
   compares it with the time between two runs of its tick thread to count the PIT time-outs that merged into one flag (linp_engine_tick). */
#ifndef LINP_TCNT_PER_TICK
#define LINP_TCNT_PER_TICK 12000U
#endif

/* SCI bit-error detect point (SCIACR2.BERRM, RM table 20-9): 1 = 9th time tick of the transmitted bit, 2 = 13th. 13th gives a slow transceiver
   edge the most time and is the default; to be confirmed on a scope against the transceiver in use (INTEGRATION.md section 2). */
#ifndef LINP_BERRM
#define LINP_BERRM 2
#endif

/* What a sleeping node does with the header that follows the break that woke it (ISO 17987-2 5.3.2 allows both; spec LP-8.5): 0 = the header is
   processed (default: it costs the commander nothing), 1 = it is lost (the first sync byte finds the node idle, as the bench's strict model). */
#ifndef LINP_FIRST_HEADER_LOST
#define LINP_FIRST_HEADER_LOST 0
#endif

/* Ring depths (powers of two). Commands: CPU to XGATE, one ring per SCI. Events: XGATE to CPU, one ring per SCI. */
#ifndef LINP_CMD_DEPTH
#define LINP_CMD_DEPTH 8U
#endif

/* A command that finds its ring full waits for the engine to take one, at most this many passes of a polling loop, then gives up with an error: the XGATE is normally back
   within the tens of microseconds a thread takes. The wait runs with the CPU's I bit set (the producer side of the ring is a critical section), so the worst case holds
   every CPU interrupt off for about a millisecond at a 48 MHz bus clock (an estimate, not measured). */
#ifndef LINP_CMD_SPIN
#define LINP_CMD_SPIN 4096U
#endif
#ifndef LINP_EVT_DEPTH
#define LINP_EVT_DEPTH 8U
#endif

/* Trace ring entries of the engine (XGATE) and of the CPU side (powers of two); 0 turns the trace off (and saves 6 bytes per entry). */
#ifndef LINP_TRACE_DEPTH
#define LINP_TRACE_DEPTH 16U
#endif

/* The engine's own trace ring (XGATE side): 1 = on (the default: the bring-up instrument), 0 = the engine writes no trace entries and its code is that much smaller
   (the CPU side's trace is separate). The XGATE code lives in RAM_FC, 3840 bytes shared with the vector table and any other XGATE code of the application: if it does not fit, this is the first thing to turn off (INTEGRATION.md). */
#ifndef LINP_XG_TRACE
#define LINP_XG_TRACE 1
#endif

/* Most ticks the CPU side replays in one interrupt when the CPU was held off (a lost tick would stretch every core timeout). */
#ifndef LINP_TICK_REPLAY_MAX
#define LINP_TICK_REPLAY_MAX 16U
#endif

/* Where the engine runs: 1 = XGATE threads, 0 = the same engine called from CPU interrupts (ports/s12-sci/, which sets it). */
#ifndef LINP_ENGINE_ON_XGATE
#define LINP_ENGINE_ON_XGATE 1
#endif

/* Target: LINP_TARGET_S12X (registers of the MC9S12XE) or LINP_TARGET_HOST (the register-level models under tests/ports/s12x-xgate/). */
#if !defined(LINP_TARGET_S12X) && !defined(LINP_TARGET_HOST)
#define LINP_TARGET_S12X 1
#endif

/* ---- the switches of the shared engine (ports/common/DESIGN.md section 3, docs/PORT-CONTRACT.md). Each default is the behaviour of the ports that existed before
   them; a build that leaves them alone compiles to the same tokens. The hardware layer's switches and hooks (LINP_HAS_BIT_ERROR, LINP_HAS_BREAK_WINDOW, LINP_CUT_FRAME,
   LINP_EDGE_ACTIVITY, LINP_SCI_ACK, LINP_SCI_SEQ_PUT, LINP_IRQ_MODEL) get their defaults in linp_engine.c, after linp_hal.h, so that a hardware layer may define them. ---- */
#define LINP_ROLES_RESPONDER 1
#define LINP_ROLES_BOTH 3
#define LINP_CUT_DETECTOR 0
#define LINP_CUT_RELOCK 1
#define LINP_CUT_FE00 2
#define LINP_IRQ_ONE_LEVEL 1
#define LINP_IRQ_RAISED_DOORBELL 2

/* 1: direct-call mode. No rings, no epochs, no frame sequence: the engine hands each event to the adapter (LINP_DC_DELIVER) at the end of the SCI-flag handler that
   posted it, and a command is a call (linp_engine_op). For a one-level CPU whose core decides inside the event (the lite core). */
#ifndef LINP_DIRECT_CALL
#define LINP_DIRECT_CALL 0
#endif
/* LINP_ROLES_RESPONDER: the commander's modes, fields and command are compiled out. */
#ifndef LINP_ROLE_SET
#define LINP_ROLE_SET LINP_ROLES_BOTH
#endif
/* 1: one interface; the block has no base, sci or slot (the hardware layer uses constants). Direct-call mode only. */
#ifndef LINP_ONE_INSTANCE
#define LINP_ONE_INSTANCE 0
#endif
/* The engine's counters: 0 none, 1 the common set (breaks, frames, eight error counters: 28 bytes), 2 the full block of linp_xgcnt_t (46 bytes). */
#ifndef LINP_COUNTERS
#define LINP_COUNTERS 2
#endif
/* The id the engine puts on an event of the header phase that names no frame (a framing error in the header, a sync error). The lite adapter, the only adapter of
   direct-call mode, needs LITE_ID_NONE (0xFF) there and checks it at compile time. */
#ifndef LINP_NO_ID
#if LINP_DIRECT_CALL
#define LINP_NO_ID 0xFFU
#else
#define LINP_NO_ID 0U
#endif
#endif

/* ---- combinations the engine refuses (each has a host test that the build stops) ---- */
#if (LINP_DIRECT_CALL != 0) && (LINP_DIRECT_CALL != 1)
#error "LINP_DIRECT_CALL is 0 or 1"
#endif
#if (LINP_ROLE_SET != LINP_ROLES_BOTH) && (LINP_ROLE_SET != LINP_ROLES_RESPONDER)
#error "LINP_ROLE_SET is LINP_ROLES_BOTH or LINP_ROLES_RESPONDER"
#endif
#if (LINP_COUNTERS != 0) && (LINP_COUNTERS != 1) && (LINP_COUNTERS != 2)
#error "LINP_COUNTERS is 0, 1 or 2"
#endif
#if (LINP_ONE_INSTANCE != 0) && (LINP_ONE_INSTANCE != 1)
#error "LINP_ONE_INSTANCE is 0 or 1"
#endif
#if LINP_DIRECT_CALL && LINP_ENGINE_ON_XGATE
#error "LINP_DIRECT_CALL needs the engine on the CPU: the XGATE cannot call the CPU"
#endif
#if LINP_ONE_INSTANCE && !LINP_DIRECT_CALL
#error "LINP_ONE_INSTANCE needs LINP_DIRECT_CALL 1"
#endif
#if LINP_ONE_INSTANCE && ((LINP_SCI0_ENABLED + LINP_SCI1_ENABLED + LINP_SCI2_ENABLED) != 1)
#error "LINP_ONE_INSTANCE needs exactly one LINP_SCIn_ENABLED"
#endif
#if (LINP_COUNTERS < 2) && !LINP_DIRECT_CALL
#error "LINP_COUNTERS below 2 needs LINP_DIRECT_CALL 1: the open-core adapter's diagnostics read the full counter block"
#endif

#endif /* LINP_CONFIG_H */
