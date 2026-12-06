/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_isr_s08pa.c - the S08PA SCI port's two interrupt routines (DESIGN.md sections 3.1 and 4). The application's vector table names them: the receive vector of
 * the build's SCI (Vsci0rxd or Vsci1rxd) and Vmtim0. They touch no register themselves (docs/PORT-CONTRACT.md L3): the engine serves the SCI's flags, and the
 * hardware layer acknowledges the timer. Neither clears the I bit, so they never nest: the engine, the lite core's events and its timeout service run at one level.
 */
#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#if !defined(LINP_HAL_IS_S08PA)
#error "include path order: ports/s08pa-sci/include must come first (the linp_hal.h found is another port's)"
#endif

#if defined(LINP_TARGET_HOST)
#define interrupt
#if LINP_SCI0_ENABLED
void LINP_isr_sci0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_sci1(void);
#endif
#if LINP_SCI2_ENABLED
void LINP_isr_sci2(void);
#endif
void LINP_isr_mtim0(void);
#endif

/* The SCI's receive vector: RDRF and LBKDIF (RIE, LBKDIE). The engine reads SCIx_S1, SCIx_S2 and SCIx_D, delivers its events to the lite core and returns with
   its latch empty (direct-call mode). */
#if LINP_SCI0_ENABLED
interrupt void LINP_isr_sci0(void)
{
    linp_engine_sci(&linp_sci0);
}
#endif
#if LINP_SCI1_ENABLED
interrupt void LINP_isr_sci1(void)
{
    linp_engine_sci(&linp_sci1);
}
#endif
#if LINP_SCI2_ENABLED
interrupt void LINP_isr_sci2(void)
{
    linp_engine_sci(&linp_sci2);
}
#endif

/* MTIM0's overflow, every LINP_TICK_US: TOF acknowledged first (an overflow that comes before the acknowledge ends keeps TOF set, so a late routine runs once
   more rather than losing a tick), then the activity event and the lite core's timeout service. */
interrupt void LINP_isr_mtim0(void)
{
    linp_hal_tick_ack();
    linp_adapt_lite_tick();
}
