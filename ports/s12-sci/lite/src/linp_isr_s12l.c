/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_isr_s12l.c - the S12 SCI lite build's interrupt routines (ports/s12-sci/LITE.md section 4): one per enabled SCI and the tick's (a TIM output compare,
 * channel LINP_TICK_TIM_CH). They touch no register themselves (docs/PORT-CONTRACT.md L3): the engine serves the SCI's flags and delivers its events to the lite core
 * before it returns (direct-call mode), the hardware layer acknowledges the timer. None clears the I bit, so they never nest (the G96's interrupt module has no levels):
 * the engine, the lite core's events and its timeout service run at one level.
 *
 * Where the vector table gets the routines: empty by default (the firmware's vector table names them); a project whose vectors come from the routines themselves
 * (`interrupt VectorNumber_Vsci0 void f(void)`) defines LINP_VEC_SCI0 .. LINP_VEC_TICK, as for the open-core build (ports/s12-sci/INTEGRATION.md section 3).
 */
#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#if !defined(LINP_HAL_IS_S12SCI_LITE)
#error "include path order: ports/s12-sci/lite/include must come first, then ports/s12-sci/include (the linp_hal.h found is not the lite build's)"
#endif

#if defined(LINP_TARGET_HOST)
#define interrupt
#endif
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

#if !defined(LINP_TARGET_HOST)
#pragma CODE_SEG __NEAR_SEG NON_BANKED
#endif

/* declared inside the routines' segment (the HC12 compiler warns about a declaration in another segment than the definition's) */
#if LINP_SCI0_ENABLED
void LINP_isr_sci0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_sci1(void);
#endif
#if LINP_SCI2_ENABLED
void LINP_isr_sci2(void);
#endif
void LINP_isr_tick(void);

#if LINP_SCI0_ENABLED
interrupt LINP_VEC_SCI0 void LINP_isr_sci0(void)
{
    linp_engine_sci(&linp_sci0);
}
#endif
#if LINP_SCI1_ENABLED
interrupt LINP_VEC_SCI1 void LINP_isr_sci1(void)
{
    linp_engine_sci(&linp_sci1);
}
#endif
#if LINP_SCI2_ENABLED
interrupt LINP_VEC_SCI2 void LINP_isr_sci2(void)
{
    linp_engine_sci(&linp_sci2);
}
#endif

/* the TIM channel's compare: acknowledged and re-armed first (the compare advances from its own last value), then the shared adapter's tick: each bound
   interface's activity event, then the lite core's timeout service once */
interrupt LINP_VEC_TICK void LINP_isr_tick(void)
{
    linp_hal_tick_ack();
    linp_adapt_lite_tick();
}

#if !defined(LINP_TARGET_HOST)
#pragma CODE_SEG DEFAULT
#endif
