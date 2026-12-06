/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_s12sciv5.h - the hardware layer for an S12SCIV5 byte engine that runs from CPU interrupts: the SCI register model (the offsets and flags below, the same numbers as the XGATE port's
 * linp_hal.h; the three register sequences are ports/common/hal/linp_sci_v5.h), the part table (linp_part_xet256.h, linp_part_g96.h), and the macros the shared sources use, defined in terms of
 *   - register access (a part-independent byte access at base + offset),
 *   - six functions of src/linp_hal_s12sci.c (the tick timer, the interrupt module, the time stamp is a volatile read),
 *   - the CPU's interrupt mask for the critical section.
 * The host build (LINP_TARGET_HOST) maps the same macros onto the register-level models of tests/ports/s12-sci/sim/ (linp_host.h); the engine and the CPU side see no difference.
 */
#ifndef LINP_HAL_S12SCIV5_H
#define LINP_HAL_S12SCIV5_H

/* ---- S12SCIV5 register offsets (RM-XE and RM-G chapter 20.3.2, Figure 20-2; the same in both). With SCISR2.AMAP = 1 the three registers at 0x00..0x02 are the alternate set; the
   engine sets AMAP once at INIT and keeps it, so it never needs SCIBDH/BDL/CR1 again. ---- */
#define LINP_SCI_BDH 0x00U      /* AMAP = 0 */
#define LINP_SCI_BDL 0x01U
#define LINP_SCI_CR1 0x02U
#define LINP_SCI_ASR1 0x00U     /* AMAP = 1 */
#define LINP_SCI_ACR1 0x01U
#define LINP_SCI_ACR2 0x02U
#define LINP_SCI_CR2 0x03U
#define LINP_SCI_SR1 0x04U
#define LINP_SCI_SR2 0x05U
#define LINP_SCI_DRH 0x06U
#define LINP_SCI_DRL 0x07U

/* SCICR1 (Table 20-4): M, the 9-bit frame (used for the 14-bit break only, linp_sci_v5.h) */
#define LINP_CR1_M 0x10U
/* SCICR2 (Table 20-10) */
#define LINP_CR2_TIE 0x80U
#define LINP_CR2_TCIE 0x40U
#define LINP_CR2_RIE 0x20U
#define LINP_CR2_ILIE 0x10U
#define LINP_CR2_TE 0x08U
#define LINP_CR2_RE 0x04U
#define LINP_CR2_RWU 0x02U
#define LINP_CR2_SBK 0x01U
/* SCISR1 (Table 20-11) */
#define LINP_SR1_TDRE 0x80U
#define LINP_SR1_TC 0x40U
#define LINP_SR1_RDRF 0x20U
#define LINP_SR1_IDLE 0x10U
#define LINP_SR1_OR 0x08U
#define LINP_SR1_NF 0x04U
#define LINP_SR1_FE 0x02U
#define LINP_SR1_PF 0x01U
/* SCISR2 (Table 20-12) */
#define LINP_SR2_AMAP 0x80U
#define LINP_SR2_BRK13 0x04U
/* SCIASR1 (Table 20-6), SCIACR1 (20-7), SCIACR2 (20-8, 20-9) */
#define LINP_ASR1_RXEDGIF 0x80U
#define LINP_ASR1_BERRV 0x04U
#define LINP_ASR1_BERRIF 0x02U
#define LINP_ASR1_BKDIF 0x01U
#define LINP_ACR1_BERRIE 0x02U
#define LINP_ACR1_BKDIE 0x01U
#define LINP_ACR2_BKDFE 0x01U

/* The three register sequences of the engine, written in the names above (shared with the XGATE port). */
#include "linp_sci_v5.h"

/* ---- the part ---- */
#if defined(LINP_PART_XET256) && defined(LINP_PART_G96)
#error "LINP_PART_XET256 and LINP_PART_G96 are both defined: exactly one part per build"
#endif
#if defined(LINP_PART_XET256)
#include "linp_part_xet256.h"
#elif defined(LINP_PART_G96)
#include "linp_part_g96.h"
#else
#error "define LINP_PART_XET256 or LINP_PART_G96 (the part table of the build, ports/s12-sci/DESIGN.md section 1.3)"
#endif

#if LINP_BUS_HZ > LINP_PART_MAX_BUS_HZ
#error "LINP_BUS_HZ is above the part's bus clock limit"
#endif
#if (LINP_SCI_IRQ_LEVEL < 1) || (LINP_SCI_IRQ_LEVEL > 7) || (LINP_TICK_IRQ_LEVEL < 1) || (LINP_TICK_IRQ_LEVEL > 7) || (LINP_RTI_IRQ_LEVEL < 1) || (LINP_RTI_IRQ_LEVEL > 7)
#error "interrupt levels are 1 to 7"
#endif
/* Anything above the RTI's level preempts l_sch_tick and, with it, the core: only a part with priority levels can do it, and then the core's callbacks wait for the doorbell. */
#if (LINP_SCI_IRQ_LEVEL > LINP_RTI_IRQ_LEVEL) || (LINP_TICK_IRQ_LEVEL > LINP_RTI_IRQ_LEVEL)
#define LINP_RAISED 1
#else
#define LINP_RAISED 0
#endif
#if LINP_RAISED && !LINP_PART_HAS_INT_LEVELS
#error "this part has no interrupt priority levels (S12SINTV1): the LIN interrupts cannot be raised above the RTI's; they are served in vector order and never nest unless an ISR clears the I bit"
#endif
#if (LINP_SCI_IRQ_LEVEL < LINP_RTI_IRQ_LEVEL) || (LINP_TICK_IRQ_LEVEL < LINP_RTI_IRQ_LEVEL)
#error "a LIN interrupt below the RTI's level is held off by every RTI pass: not supported"
#endif

#define LINP_INIT_REFUSED_ENGINE(c) (((c)->sh == (linp_inst_t *)0))      /* no XGATE in the loop: LIN_DRV_Init refuses an instance that is not in the build, nothing else ... */
#define LINP_INIT_REFUSED_BLOCKS() (shared_even == 0U)                    /* (shared_even is 1 without the alignment rule) */
#define LINP_XGIE_SET() 1                             /* ... and the diagnostics' `xgie` reads 1: the CPU interrupts are the engine's */
#define LINP_NEED_EVEN_BLOCKS 0                       /* the CPU's word accesses have no alignment rule */
#define LINP_ADDR_SKEW 0UL
#define LINP_CPU_TRIGGER_XGATE() ((void)0)            /* the commands run now: LINP_CMD_KICK, inside the critical section */
#define LINP_XG_SWT_CLEAR() ((void)0)
#define LINP_CMD_WAIT() ((void)0)                     /* the ring is empty again when cmd_post returns: it can never be found full */

/* The SCI register blocks, one per instance of the part (the part table gives the base). */
#define LINP_SCI_BASE_OF_INSTANCE(s) LINP_SCI_BASE_OF(s)

/* In a build whose LIN interrupts are above the RTI's, the engine's events and the tick are handed to the core by the doorbell (an interrupt at the RTI's level that
   the engine rings): the core's callback never runs on top of l_sch_tick. At the RTI's own level the hand-off is a direct call from the interrupt that ran the engine. */
#if LINP_RAISED
#define LINP_XG_NOTIFY_CPU(ch) linp_hal_doorbell_ring()
#else
#define LINP_XG_NOTIFY_CPU(ch) ((void)0)              /* the interrupt that ran the engine serves the events itself, right after it (linp_isr_s12sci.c) */
#endif

/* the functions of src/linp_hal_s12sci.c: the only register code outside the SCI sequences (the host tests compile it too, over a register bus model) */
void linp_hal_tick_start(linp_u16 load);               /* start the 500 us tick (PIT0 / TIM channel); `load` = bus cycles per tick - 1 */
void linp_hal_tick_ack(void);                          /* acknowledge the tick interrupt and arm the next one */
void linp_hal_irq_route_setup(void);                   /* CPU level of the tick (and of the doorbell) */
void linp_hal_irq_route_sci(linp_u8 ch);               /* CPU level of an SCI's vector (a channel number: vector / 2) */
linp_u8 linp_hal_irq_level(linp_u8 sci);               /* the level of an SCI instance's vector as the hardware has it (0: the part has no levels) */
void linp_hal_doorbell_ring(void);                     /* request the doorbell interrupt (only a build with LINP_RAISED uses it) */
void linp_hal_doorbell_ack(void);
#define LINP_PIT0_SETUP(load) linp_hal_tick_start((linp_u16)(load))
#define LINP_XG_PIT_ACK() linp_hal_tick_ack()
#define LINP_IRQ_ROUTE_SETUP() linp_hal_irq_route_setup()
#define LINP_IRQ_ROUTE_SCI(ch) linp_hal_irq_route_sci((linp_u8)(ch))
#define LINP_IRQ_LEVEL_OF(sci) linp_hal_irq_level((linp_u8)(sci))

#if defined(LINP_TARGET_HOST)
/* ---- host models: the SCI, the CPU's interrupt mask, the engine's entry (tests/ports/s12-sci/sim/) ---- */
#include "linp_host.h"
#define LINP_RD(p, off) linp_host_rd8((p)->base, (off))
#define LINP_WR(p, off, v) linp_host_wr8((p)->base, (off), (linp_u8)(v))
#define LINP_TIME16() linp_host_time16()
#define LINP_IRQ_SAVE(sv) ((sv) = linp_host_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_host_irq_restore(sv)
#define LINP_TESTPOINT(n) linp_host_testpoint(n)
#define LINP_CMD_KICK() linp_host_engine_cmd()        /* the model marks the engine as running, checks ownership at its boundaries, and calls linp_engine_cmd() */
#define LINP_FHL() linp_host_fhl()                    /* first header after a wake-up break lost: a run-time switch on the host, so both settings are tested */
#define LINP_TEST_INSTANCE_OK(sci) linp_host_instance_ok(sci)
#define LINP_TEST_BIND(sci, st) linp_host_bind((sci), (st))
#define LINP_TEST_BIND_CB(sci, cb) linp_host_bind_cb((sci), (cb))
#define LINP_TEST_NOTE_EVENT(sci, ev) linp_host_note_event((sci), (ev))
#define LINP_ENGINE_ENTER() linp_host_engine_enter()
#define LINP_ENGINE_LEAVE() linp_host_engine_leave()
#else
/* ---- the part ---- */
#define LINP_RD(p, off) (*(volatile linp_u8 *)((p)->base + (off)))
#define LINP_WR(p, off, v) (*(volatile linp_u8 *)((p)->base + (off)) = (linp_u8)(v))
#define LINP_TIME16() (*(volatile linp_u16 *)LINP_TCNT_ADDR)
/* CPU interrupt mask save/restore: the critical section around the one place the producers of a ring can interleave, which now also holds the engine (DESIGN.md section 4). */
#define LINP_IRQ_SAVE(sv) { asm tpa; asm staa sv; asm sei; }
#define LINP_IRQ_RESTORE(sv) { asm ldaa sv; asm tap; }
#define LINP_TESTPOINT(n) ((void)0)
#define LINP_CMD_KICK() linp_engine_cmd()
#define LINP_TEST_BIND(sci, st) ((void)0)
#define LINP_TEST_BIND_CB(sci, cb) ((void)0)
#define LINP_TEST_NOTE_EVENT(sci, ev) ((void)0)
#define LINP_ENGINE_ENTER() ((void)0)
#define LINP_ENGINE_LEAVE() ((void)0)
#endif

#endif /* LINP_HAL_S12SCIV5_H */
