/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * tport_hal.h - the hardware layer of the template port, for an IMAGINARY UART (three instances, one data register, a status register, a control register and a 16-bit baud
 * divisor). Everything that touches hardware is behind the macros of this file; tport_port.c, which defines the 19 symbols the core needs (docs/BENCH.md, "The LIN_DRV_*
 * contract"), contains no register access. A real port replaces the register map and the bodies of the hooks below, in the order of the TODO numbers; the file compiles as it
 * stands (C90: `-std=c90 -pedantic -Wall -Wextra -Werror`), so every step can be checked by building.
 *
 * Default build: the "registers" are a RAM array (tport_regs), so the template compiles, links and can be called on a host, with a UART that never reports anything. Define
 * TPORT_MMIO (TODO 2) to switch to memory-mapped registers.
 *
 * The hooks (TODO number: macro): 1 TPORT_INSTANCES, TPORT_CLOCK_HZ; 2 TPORT_UART_BASE, TPORT_REG_RD, TPORT_REG_WR and the register map; 3 TPORT_BAUD_DIVISOR, TPORT_UART_INIT;
 * 4 TPORT_BREAK_SEND, TPORT_WAKE_PULSE; 5 TPORT_BREAK_DETECTED, TPORT_BREAK_CLEAR; 6 TPORT_IRQ_ENABLE, TPORT_IRQ_DISABLE, TPORT_CRITICAL_ENTER, TPORT_CRITICAL_EXIT,
 * TPORT_COUNTER_READ.
 */
#ifndef TPORT_HAL_H
#define TPORT_HAL_H

/* Fixed-width types for a C90 compiler that may have no <stdint.h>. The core's own headers use <stdint.h> names; these are for this port's internals. */
typedef unsigned char tport_u8;
typedef unsigned short tport_u16;
typedef unsigned long tport_u32;

/* ---- TODO 1: what this build serves ---------------------------------------------------------------------------------------------------------------------------------------- */

/* The number of UARTs this port can drive. The `hardware` number of every interface in your generated configuration (the TOML file's `hardware = N`) must be below it. */
#define TPORT_INSTANCES 3U

/* TODO 1: the clock that feeds the UART's baud-rate generator, in Hz. The application defines it (its clock set-up is its own); the port gives no default,
   because a default that is not the board's clock is a wrong baud rate no build stops (docs/PORT-CONTRACT.md, K4). */
#ifndef TPORT_CLOCK_HZ
#error "TPORT_CLOCK_HZ: define the UART's clock in Hz (the port gives no default)"
#endif

/* ---- TODO 2: the register map ----------------------------------------------------------------------------------------------------------------------------------------------- */

/* Offsets from the base address of an instance (TODO 2: from your UART's reference manual; cite the table or figure next to each definition). */
#define TPORT_REG_DATA 0U   /* read: received byte (clears RXNE); write: byte to send */
#define TPORT_REG_STATUS 1U /* flags: see TPORT_ST_* */
#define TPORT_REG_CTRL 2U   /* enables: see TPORT_CT_* */
#define TPORT_REG_BAUDL 3U  /* baud divisor, low byte */
#define TPORT_REG_BAUDH 4U  /* baud divisor, high byte */
#define TPORT_REG_COUNT 5U

#define TPORT_ST_TXE 0x01U  /* the transmit register is empty: a byte can be written */
#define TPORT_ST_RXNE 0x02U /* a received byte is waiting in DATA */
#define TPORT_ST_FE 0x04U   /* framing error on the byte in DATA */
#define TPORT_ST_OVR 0x08U  /* a received byte was lost: DATA was not read in time */
#define TPORT_ST_BRK 0x10U  /* the break detector fired (see TODO 5); cleared by TPORT_BREAK_CLEAR */

#define TPORT_CT_TXEN 0x01U /* transmitter on */
#define TPORT_CT_RXEN 0x02U /* receiver on */
#define TPORT_CT_RXIE 0x04U /* interrupt on a received byte (and on an error flag) */
#define TPORT_CT_BRKIE 0x08U /* interrupt on a detected break */
#define TPORT_CT_SBRK 0x10U /* send one break (13 bit times dominant, then the delimiter); the bit clears itself when the break is out */

#if defined(TPORT_MMIO)
/* TODO 2: the register block of each instance. Written as an expression so that a part with irregular spacing needs no table. */
#define TPORT_UART_BASE(inst) (0x40001000UL + ((tport_u32)(inst) * 0x1000UL))
#define TPORT_REG_RD(inst, reg) (*(volatile tport_u8 *)(TPORT_UART_BASE(inst) + (tport_u32)(reg)))
#define TPORT_REG_WR(inst, reg, value) (*(volatile tport_u8 *)(TPORT_UART_BASE(inst) + (tport_u32)(reg)) = (tport_u8)(value))
#else
/* The default: a register file in RAM, defined in tport_port.c. Nothing ever sets a status flag in it. */
extern volatile tport_u8 tport_regs[TPORT_INSTANCES][TPORT_REG_COUNT];
#define TPORT_REG_RD(inst, reg) (tport_regs[(inst)][(reg)])
#define TPORT_REG_WR(inst, reg, value) (tport_regs[(inst)][(reg)] = (tport_u8)(value))
#endif

/* What the port code uses instead of raw register access. */
#define TPORT_STATUS(inst) TPORT_REG_RD((inst), TPORT_REG_STATUS)
#define TPORT_RX_GET(inst) TPORT_REG_RD((inst), TPORT_REG_DATA)   /* reading DATA also clears RXNE on this UART */
#define TPORT_TX_PUT(inst, byte) TPORT_REG_WR((inst), TPORT_REG_DATA, (byte))
#define TPORT_CTRL_SET(inst, bits) TPORT_REG_WR((inst), TPORT_REG_CTRL, TPORT_REG_RD((inst), TPORT_REG_CTRL) | (bits))
#define TPORT_CTRL_CLEAR(inst, bits) TPORT_REG_WR((inst), TPORT_REG_CTRL, TPORT_REG_RD((inst), TPORT_REG_CTRL) & (tport_u8)~(bits))

/* ---- TODO 3: 19200 baud ------------------------------------------------------------------------------------------------------------------------------------------------------- */

#define TPORT_BAUD 19200UL /* the profile has one bit rate, fixed (spec/lincp-profile.md LP-2.1); the port refuses any other in LIN_DRV_Init */

/* TODO 3: your UART's divisor formula. Here: 16x oversampling, divisor = clock / (16 * baud), rounded to nearest. From 48 MHz that is 156, which is 19230.8 bit/s, +0.16 %: state the
   error of your own divisor next to this line. The profile asks for a bit rate within 0.5 % of nominal for a commander and within 1.5 % for a responder (LP-2.1), and the S12 ports refuse an
   instance that misses by more than that. */
#define TPORT_BAUD_DIVISOR ((TPORT_CLOCK_HZ + (8UL * TPORT_BAUD)) / (16UL * TPORT_BAUD))

/* TODO 3: reset the UART and bring it to 19200 baud, 8 data bits, no parity, one stop bit, transmitter and receiver on, interrupt sources on. The interrupt MASK of the instance (what
   LIN_DRV_EnableIRQ and LIN_DRV_DisableIRQ switch, TODO 6) is a separate thing: this leaves the sources enabled in the peripheral. */
#define TPORT_UART_INIT(inst)                                                                                           \
    do                                                                                                                  \
    {                                                                                                                   \
        TPORT_REG_WR((inst), TPORT_REG_CTRL, 0U);                                                                       \
        TPORT_REG_WR((inst), TPORT_REG_BAUDL, (TPORT_BAUD_DIVISOR) & 0xFFUL);                                           \
        TPORT_REG_WR((inst), TPORT_REG_BAUDH, ((TPORT_BAUD_DIVISOR) >> 8) & 0xFFUL);                                    \
        TPORT_REG_WR((inst), TPORT_REG_CTRL, TPORT_CT_TXEN | TPORT_CT_RXEN | TPORT_CT_RXIE | TPORT_CT_BRKIE);          \
    } while (0)

/* ---- TODO 4: what the node puts on the bus: a break, a wake-up pulse -------------------------------------------------------------------------------------------------------- */

/* TODO 4a: send a break: dominant for at least 13 nominal bit times (677 us at 19200 baud) and at most 26.6, then a recessive delimiter of at least one bit (LP-2.3). The imaginary UART
   has a break generator (SBRK). Without one, send the byte 0x00 at 12800 baud: start bit plus eight data bits are 9 bit times of 78.1 us, 703 us, 13.5 nominal bit times (switch the divisor
   for that byte and back afterwards). The UART reads the commander's own break back (a single wire), so the break detector (TODO 5) fires on the node that sent it. */
#define TPORT_BREAK_SEND(inst) TPORT_CTRL_SET((inst), TPORT_CT_SBRK)

/* TODO 4b: send the wake-up pulse: dominant for at least 250 us and at most 5 ms (LP-8.5). Here: one 0x00 byte at 19200 baud, 9 dominant bit times, 469 us. */
#define TPORT_WAKE_PULSE(inst) TPORT_TX_PUT((inst), 0x00U)

/* ---- TODO 5: what the node sees on the bus: a break ------------------------------------------------------------------------------------------------------------------------- */

/* TODO 5: has the break detector fired? A responder must recognise a break of 13 nominal bit times or more, and must NOT take a dominant stretch shorter than its threshold for one: a data
   byte 0x00 is 9 dominant bit times (LP-2.3: the threshold is 11 bit times of the node's own clock, 9.5 where the clock is accurate enough). A UART with a break detector uses it. One
   without: a framing error on a byte 0x00 is the candidate; time how long RX stayed dominant with TPORT_COUNTER_READ (input capture on the RX pin, or the counter read at the falling edge and
   again at the first byte after it) and call it a break at 11 bit times or more. */
#define TPORT_BREAK_DETECTED(inst) ((TPORT_STATUS(inst) & TPORT_ST_BRK) != 0U)
#define TPORT_BREAK_CLEAR(inst) TPORT_REG_WR((inst), TPORT_REG_STATUS, TPORT_ST_BRK) /* write-1-to-clear on this UART; yours may clear by reading STATUS then DATA */

/* ---- TODO 6: interrupts, critical sections, a time base -------------------------------------------------------------------------------------------------------------------- */

/* TODO 6a: mask and unmask the interrupt of ONE instance. The LIN API calls these for the application's critical regions (l_sys_irq_disable, l_sys_irq_restore), so they must be quick and repeatable;
   a pending request must be served after the unmask, not lost. On most parts this is the interrupt controller's mask for the vector, not the peripheral's enable bits. */
#define TPORT_IRQ_ENABLE(inst) TPORT_CTRL_SET((inst), TPORT_CT_RXIE | TPORT_CT_BRKIE)
#define TPORT_IRQ_DISABLE(inst) TPORT_CTRL_CLEAR((inst), TPORT_CT_RXIE | TPORT_CT_BRKIE)

/* TODO 6b: a critical section against the UART interrupt AND the periodic tick (the tick calls lin_lld_timeout_service, which calls LIN_DRV_TimeoutService). It must save and restore
   the interrupt state, not enable on exit, because the core calls the port from inside the callback (an interrupt) and from the main loop. The default does nothing: this build has no
   interrupts. On a part with a mask bit, save it, set it, and restore the saved value. */
typedef tport_u8 tport_irq_state;
#define TPORT_CRITICAL_ENTER(saved) ((saved) = 0U)
#define TPORT_CRITICAL_EXIT(saved) ((void)(saved))

/* TODO 6c: a free-running counter and its rate, for timing a dominant stretch on RX (TODO 5) or checking the wake-up pulse length. 16 bits at 1 MHz here (wraps every 65 ms: subtract
   modulo 2^16 and compare only short intervals). Not used by the template's own code; the S12 ports use the same kind of counter for their timeouts. */
#define TPORT_COUNTER_HZ 1000000UL
#define TPORT_COUNTER_READ() ((tport_u16)0U)
#define TPORT_ELAPSED_US(since) ((tport_u32)((tport_u16)(TPORT_COUNTER_READ() - (tport_u16)(since))) * 1000000UL / TPORT_COUNTER_HZ)

/* ---- TODO 8: what the port exports besides the 19 symbols ------------------------------------------------------------------------------------------------------------------- */

/* The byte engine's entry: call it from the interrupt vector of the instance, e.g. `void UART1_IRQHandler(void) { tport_uart_isr(1U); }` (tport_port.c). */
void tport_uart_isr(tport_u8 instance);

#endif /* TPORT_HAL_H */
