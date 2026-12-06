/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_flexcomm_config.h - build-time configuration of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/): the byte engine of ports/common (engine/src/linp_engine.c) run from CPU
 * interrupts over a virtual SCI view of the FLEXCOMM USART (DESIGN.md section 2). Every source of this port that includes shared code is a one-line wrapper (src/linp_*_flexcomm.c)
 * that includes THIS file first, so that the macros below are in force before ports/common/engine/include/linp_config.h gives its defaults (those use #ifndef).
 * The application (or the board file) sets, with -D or before the wrapper is compiled:
 *
 *   LINP_NVIC_PRIO                       the one NVIC priority (0 to 7, a lower number is a higher priority) of every context that calls the core: no default (DESIGN.md section 3)
 *   LINP_SCI0_ENABLED .. LINP_SCI2_ENABLED   which LIN slots exist (default: slot 0 only); the generator's `hardware` key is the slot number
 *   LINP_SLOT0_FLEXCOMM .. LINP_SLOT2_FLEXCOMM   the Flexcomm module (0 to 7) of each enabled slot: no default
 *   LINP_FC_HZ, LINP_FC_CLKSEL, LINP_FC_CLKDIV   the function clock (default 12 MHz: FCCLKSEL = 2, the 12 MHz FRO, divider 1); LINP_FC_HZ is what that gives
 *   LINP_TICK_CTIMER, LINP_CTIMER_CLKSEL, LINP_CTIMER_CLKDIV, LINP_CTIMER_HZ   the tick's CTIMER (default CTIMER2 from the main clock, 12 MHz after reset); LINP_CTIMER_HZ is its function clock
 *
 * and may set any other macro of linp_config.h (LINP_FIRST_HEADER_LOST, LINP_TRACE_DEPTH, ...) as in the other ports. The board's pins and transceiver are linp_board.h.
 */
#ifndef LINP_FLEXCOMM_CONFIG_H
#define LINP_FLEXCOMM_CONFIG_H

/* This file gives its macros before ports/common/engine/include/linp_config.h gives its #ifndef defaults, so it must be included FIRST (the wrappers of src/ do): after it, the shared defaults
   (a 48 MHz bus clock, three SCIs, the engine on the XGATE) are already in force and cannot be taken back. */
#ifdef LINP_CONFIG_H
#error "linp_flexcomm_config.h must be included before linp_config.h: the shared header has already given its defaults (include this port's configuration first, as the wrappers in src/ do)"
#endif

/* The engine runs on the CPU: the XGATE hand-off of the XGATE port becomes function calls (SCI-DESIGN section 3). */
#ifdef LINP_ENGINE_ON_XGATE
#undef LINP_ENGINE_ON_XGATE
#endif
#define LINP_ENGINE_ON_XGATE 0

/* Slots. The shared blocks are named SCI0 to SCI2; each enabled slot costs one block of the shared data and needs a Flexcomm module of its own. Default: slot 0 only. */
#ifndef LINP_SCI0_ENABLED
#define LINP_SCI0_ENABLED 1
#endif
#ifndef LINP_SCI1_ENABLED
#define LINP_SCI1_ENABLED 0
#endif
#ifndef LINP_SCI2_ENABLED
#define LINP_SCI2_ENABLED 0
#endif
#if LINP_SCI0_ENABLED && !defined(LINP_SLOT0_FLEXCOMM)
#error "LINP_SCI0_ENABLED: define LINP_SLOT0_FLEXCOMM, the Flexcomm module (0 to 7) of LIN slot 0"
#endif
#if LINP_SCI1_ENABLED && !defined(LINP_SLOT1_FLEXCOMM)
#error "LINP_SCI1_ENABLED: define LINP_SLOT1_FLEXCOMM, the Flexcomm module (0 to 7) of LIN slot 1"
#endif
#if LINP_SCI2_ENABLED && !defined(LINP_SLOT2_FLEXCOMM)
#error "LINP_SCI2_ENABLED: define LINP_SLOT2_FLEXCOMM, the Flexcomm module (0 to 7) of LIN slot 2"
#endif
#ifndef LINP_SLOT0_FLEXCOMM
#define LINP_SLOT0_FLEXCOMM 0
#endif
#ifndef LINP_SLOT1_FLEXCOMM
#define LINP_SLOT1_FLEXCOMM 0
#endif
#ifndef LINP_SLOT2_FLEXCOMM
#define LINP_SLOT2_FLEXCOMM 0
#endif
#if (LINP_SLOT0_FLEXCOMM > 7) || (LINP_SLOT1_FLEXCOMM > 7) || (LINP_SLOT2_FLEXCOMM > 7)
#error "a Flexcomm module of a LIN slot is 0 to 7 (module 8 is a high-speed SPI and has no USART)"
#endif
#if (LINP_SCI0_ENABLED && LINP_SCI1_ENABLED && (LINP_SLOT0_FLEXCOMM == LINP_SLOT1_FLEXCOMM)) || (LINP_SCI0_ENABLED && LINP_SCI2_ENABLED && (LINP_SLOT0_FLEXCOMM == LINP_SLOT2_FLEXCOMM)) || \
    (LINP_SCI1_ENABLED && LINP_SCI2_ENABLED && (LINP_SLOT1_FLEXCOMM == LINP_SLOT2_FLEXCOMM))
#error "two LIN slots name the same Flexcomm module"
#endif
/* the Flexcomm module of slot s (s is 0, 1 or 2) */
#define LINP_SLOT_FLEXCOMM_OF(s) (((s) == 0U) ? (LINP_SLOT0_FLEXCOMM) : (((s) == 1U) ? (LINP_SLOT1_FLEXCOMM) : (LINP_SLOT2_FLEXCOMM)))

/* The NVIC priority of the core's contexts. There is no default: the application's own choice, and the one level every caller of the core runs at. */
#if !defined(LINP_NVIC_PRIO)
#if defined(LINP_TARGET_HOST)
#define LINP_NVIC_PRIO 2
#else
#error "define LINP_NVIC_PRIO (0 to 7): the NVIC priority of the LIN interrupts and of every other context that calls the core (ports/lpc55-flexcomm/DESIGN.md section 3)"
#endif
#endif
#if (LINP_NVIC_PRIO < 0) || (LINP_NVIC_PRIO > 7)
#error "LINP_NVIC_PRIO is 0 to 7: the part implements three priority bits (RM 5.1.1)"
#endif
/* A LIN interrupt above the application's level (the S12 port's raised build and its doorbell) is not offered: the receive FIFO makes it unnecessary (DESIGN.md section 3). */
#if defined(LINP_RAISED) && LINP_RAISED
#error "this port has no raised interrupt level and no doorbell: every context of the core runs at LINP_NVIC_PRIO (DESIGN.md section 3)"
#endif

/* The Flexcomm function clock. FCCLKSEL = 2 is the 12 MHz FRO, which the main-clock choice of the application cannot move; the divider after it is DIV + 1 (RM 8.5.1.42, .123). LINP_FC_HZ is the
   result and is the one number the divisor is computed from (LINP_BUS_HZ of the shared sources is defined from it). Not above 48 MHz (RM 41.3.4). */
#ifndef LINP_FC_CLKSEL
#define LINP_FC_CLKSEL 2
#endif
#ifndef LINP_FC_CLKDIV
#define LINP_FC_CLKDIV 0
#endif
#ifndef LINP_FC_HZ
#define LINP_FC_HZ 12000000UL
#endif
#if (LINP_FC_CLKSEL < 0) || (LINP_FC_CLKSEL > 7) || (LINP_FC_CLKSEL == 1) || (LINP_FC_CLKSEL == 7) || (LINP_FC_CLKDIV < 0) || (LINP_FC_CLKDIV > 255)
#error "LINP_FC_CLKSEL is 0 or 2 to 6 (1 is documented two ways, DESIGN.md O-6; 7 is no clock) and LINP_FC_CLKDIV 0 to 255"
#endif
#if LINP_FC_HZ > 48000000UL
#error "the Flexcomm function clock is not above 48 MHz (RM 41.3.4)"
#endif
#ifdef LINP_BUS_HZ
#if LINP_BUS_HZ != LINP_FC_HZ
#error "LINP_BUS_HZ is defined by this port from LINP_FC_HZ: define LINP_FC_HZ, not LINP_BUS_HZ"
#endif
#else
#define LINP_BUS_HZ LINP_FC_HZ
#endif

/* The tick's CTIMER: free-running, one match for the tick (MR0) and one one-shot per slot (MR1 to MR3). Its function clock is LINP_CTIMER_HZ after CTIMERCLKSEL and the divider; after reset the
   main clock is the 12 MHz FRO (DESIGN.md section 5.6). The count rate is brought to 24 MHz or to a whole fraction of it (linp_hal_flexcomm.h). */
#ifndef LINP_TICK_CTIMER
#define LINP_TICK_CTIMER 2
#endif
#ifndef LINP_CTIMER_CLKSEL
#define LINP_CTIMER_CLKSEL 0
#endif
#ifndef LINP_CTIMER_CLKDIV
#define LINP_CTIMER_CLKDIV 0
#endif
#ifndef LINP_CTIMER_HZ
#define LINP_CTIMER_HZ 12000000UL
#endif
#if (LINP_TICK_CTIMER < 0) || (LINP_TICK_CTIMER > 4)
#error "LINP_TICK_CTIMER is 0 to 4"
#endif
#if (LINP_CTIMER_CLKSEL < 0) || (LINP_CTIMER_CLKSEL > 6) || (LINP_CTIMER_CLKDIV < 0) || (LINP_CTIMER_CLKDIV > 255)
#error "LINP_CTIMER_CLKSEL is 0 to 6 (7 is no clock) and LINP_CTIMER_CLKDIV 0 to 255"
#endif

/* The board's transceiver hook (linp_board.h) is optional: 1 = the application implements linp_board_lin_phy. */
#ifndef LINP_BOARD_HAS_PHY_HOOK
#define LINP_BOARD_HAS_PHY_HOOK 0
#endif

/* SYSCON.CLKUNLOCK (DESIGN.md O-5). 0 (the default): the port never writes it. The manual says 1 = "update all clock configuration" and 0 = "all hardware clock configuration are freeze", with a reset value of 0, which
   would mean that no clock could be configured from reset; NXP's SDK never writes it. The first run on the part (stage 5) showed that raising it as the manual says freezes the CTIMER's divider halted: the tick
   timer then never receives a clock and the first access that needs it stops the bus. 1: the port raises it to 1 around its clock writes and puts it back (the manual's reading), for a part that needs it. */
#ifndef LINP_FC_CLKUNLOCK
#define LINP_FC_CLKUNLOCK 0
#endif

/* A bring-up aid: 0 (the default) keeps no trace. A depth above 0 keeps the first `depth` USART events after linp_fc_trace_arm() with the CTIMER's counter at each: every read of STAT and of the receive FIFO
   (the entry and its flags), every byte written to the transmit FIFO and the start of a break. It is how the order of a received break's flag and its character is measured on a part (DESIGN.md O-1). */
#ifndef LINP_FC_TRACE_DEPTH
#define LINP_FC_TRACE_DEPTH 0
#endif

/* Bounded waits and the port's own limits (every wait of the port has a bound, DESIGN.md 5.4). */
#ifndef LINP_FC_DRAIN_MAX
#define LINP_FC_DRAIN_MAX 4          /* times an interrupt routine calls the engine again while the FIFO holds an entry or a break is pending (6 passes each) */
#endif
#ifndef LINP_FC_ECHO_TICKS
#define LINP_FC_ECHO_TICKS 6         /* ticks without an echo before the virtual bit error: 2.5 to 3 ms at the 500 us tick */
#endif
#ifndef LINP_FC_BREAK_MODE
#define LINP_FC_BREAK_MODE 0         /* 0 = LIN-mode break (DESIGN.md 5.2), 1 = software-timed break */
#endif
#ifndef LINP_FC_BREAK_BITS
#define LINP_FC_BREAK_BITS 14        /* mode 0: bit times after which the HAL clears TXBRKEN if the receiver never reported the end of the break */
#endif
#ifndef LINP_FC_BREAK_CHAR
#define LINP_FC_BREAK_CHAR 1         /* 1 = discard the 0x00 + framing-error entry that a break leaves in the receive FIFO (measured on the part: it is there, DESIGN.md O-1); 0 for a part that pushes none */
#endif
#ifndef LINP_FC_BREAK_WAIT_BITS
#define LINP_FC_BREAK_WAIT_BITS 4    /* LINP_FC_BREAK_CHAR: bit times the HAL waits for the flag of a break after its character (measured: the character there by 10.25 bit times into the break, the flag at about 11) */
#endif
#ifndef LINP_FC_POLL_MAX
#define LINP_FC_POLL_MAX 64          /* reads of a status bit in a bounded poll (TXDISSTAT) */
#endif
#ifndef LINP_FC_CLK_WAIT
#define LINP_FC_CLK_WAIT 4000        /* reads of a clock divider's status before the port goes on (it never waits for ever) */
#endif
#if (LINP_FC_BREAK_MODE != 0) && (LINP_FC_BREAK_MODE != 1)
#error "LINP_FC_BREAK_MODE is 0 or 1"
#endif
#if (LINP_FC_ECHO_TICKS < 2) || (LINP_FC_ECHO_TICKS > 255)
#error "LINP_FC_ECHO_TICKS is 2 to 255 (a legitimate echo takes up to 0.68 ms: fewer than 2 ticks would fire inside it)"
#endif
#if (LINP_FC_DRAIN_MAX < 1) || (LINP_FC_DRAIN_MAX > 64)
#error "LINP_FC_DRAIN_MAX is 1 to 64"
#endif

#endif /* LINP_FLEXCOMM_CONFIG_H */
