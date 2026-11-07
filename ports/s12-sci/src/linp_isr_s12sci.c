/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_isr_s12sci.c - the CPU's service routines of the CPU-engine S12 port: one per LIN SCI, one for the 500 us tick, and the doorbell. The firmware's CPU vector table names
 * them at the vectors of the part (include/linp_part_*.h; INTEGRATION.md section 3): XET256 SCI0 0xD6, SCI1 0xD4, SCI2 0x8A, tick (PIT0) 0x7A, doorbell (PIT1) 0x78; G96 SCI0 0xD6,
 * SCI1 0xD4, SCI2 0xC2, tick (TIM channel 0) 0xEE.
 *
 * At the RTI's level (the default, LINP_RAISED 0) an SCI interrupt runs the byte engine and then serves what the engine posted, in the same interrupt: the core's callback (and the
 * decision it makes, which becomes a command that runs at once, inside the callback, so the response starts without leaving the interrupt). The tick interrupt counts the tick in
 * the engine and runs the core's timeout service. None of these can preempt l_sch_tick or one another (equal level on the S12XET256, no nesting without CLI on the S12G96): the
 * single-context assumption of the core (DESIGN.md section 3).
 * Raised above the RTI's level (LINP_RAISED 1, S12XET256 only) the SCI and tick interrupts run ONLY the engine and ring the doorbell; the doorbell, at the RTI's level, serves the events
 * and the tick: the core still runs at one level only.
 *
 * The host tests compile this file too, with `interrupt` defined away; the models call the routines through a vector table of their own (sim.c).
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#if !defined(LINP_HAL_IS_S12SCI)
#error "include path order: ports/s12-sci/include must come before ports/s12x-xgate/include (its linp_hal.h is the XGATE port's)"
#endif

#if defined(LINP_TARGET_HOST)
#define interrupt
#endif

/* Where the compiler is to put each routine's address in the vector table. Empty by default: the firmware's own CPU vector table names the routines (the S12XET256 builds, INTEGRATION.md section 3).
   A project whose vectors come from the routines themselves (CodeWarrior's `interrupt VectorNumber_Vsci0 void f(void)`, which an MC9S12G96 project can use for every interrupt) defines
   these, in its compiler options or in linp_config.h, and includes the derivative's header (it declares the VectorNumber_ constants) before this file. */
#ifndef LINP_VEC_SCI0
#define LINP_VEC_SCI0
#endif
#ifndef LINP_VEC_SCI1
#define LINP_VEC_SCI1
#endif
#ifndef LINP_VEC_SCI2
#define LINP_VEC_SCI2
#endif
#ifndef LINP_VEC_TICK
#define LINP_VEC_TICK
#endif
#ifndef LINP_VEC_DOORBELL
#define LINP_VEC_DOORBELL
#endif
extern void linp_cpu_handoff(void);                 /* linp_cpu.c: serve the events the engine posted, as the core's callbacks */
extern void linp_cpu_tick(void);                    /* linp_cpu.c: the core's timeout service once per tick the engine counted */

#if !defined(LINP_TARGET_HOST)
#pragma CODE_SEG __NEAR_SEG NON_BANKED
#endif

/* What the interrupt that ran the engine does next: serve the core's side now (the RTI's level). Above the RTI's level nothing: the engine rang the doorbell itself when it posted
   an event (LINP_XG_NOTIFY_CPU in linp_hal_s12sciv5.h), and the doorbell serves them. */
#if LINP_RAISED
#define LINP_AFTER_ENGINE() ((void)0)
#else
#define LINP_AFTER_ENGINE() linp_cpu_handoff()
#endif

#if LINP_SCI0_ENABLED
interrupt LINP_VEC_SCI0 void LINP_isr_sci0(void)
{
    LINP_ENGINE_ENTER();
    linp_engine_sci(&linp_sci0);
    LINP_ENGINE_LEAVE();
    LINP_AFTER_ENGINE();
}
#endif
#if LINP_SCI1_ENABLED
interrupt LINP_VEC_SCI1 void LINP_isr_sci1(void)
{
    LINP_ENGINE_ENTER();
    linp_engine_sci(&linp_sci1);
    LINP_ENGINE_LEAVE();
    LINP_AFTER_ENGINE();
}
#endif
#if LINP_SCI2_ENABLED
interrupt LINP_VEC_SCI2 void LINP_isr_sci2(void)
{
    LINP_ENGINE_ENTER();
    linp_engine_sci(&linp_sci2);
    LINP_ENGINE_LEAVE();
    LINP_AFTER_ENGINE();
}
#endif

interrupt LINP_VEC_TICK void LINP_isr_tick(void)
{
    LINP_ENGINE_ENTER();
    linp_engine_tick();                     /* acknowledges the timer, counts the tick, counts merged time-outs (above the RTI's level it also rings the doorbell) */
    LINP_ENGINE_LEAVE();
#if !LINP_RAISED
    linp_cpu_tick();                        /* the core's timeout service, once per tick the engine counted */
#endif
}

#if LINP_RAISED
interrupt LINP_VEC_DOORBELL void LINP_isr_doorbell(void)
{
    linp_hal_doorbell_ack();
    linp_cpu_handoff();
    linp_cpu_tick();
}
#endif

#if !defined(LINP_TARGET_HOST)
#pragma CODE_SEG DEFAULT
#endif
