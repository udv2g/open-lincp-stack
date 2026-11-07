/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_isr_s12x.c - the CPU's service routines for the XGATE-to-CPU legs of the port's channels (RM 6.4.3.1: a channel interrupt the XGATE raises with SIF
 * arrives at the CPU vector of the same channel, at the level INT_XGPRIO). The application's CPU vector table names them at the vectors of the XET256
 * (INTEGRATION.md section 3): SCI0 0xD6, SCI1 0xD4, SCI2 0x8A (hand-off), PIT0 0x7A (tick), XGATE software trigger 0 0x72 (hand-off after a command).
 * Each clears the channel's XGATE interrupt flag first (so a SIF during the service raises it again), then does its work. All five must run at the same CPU
 * level as the RTI that calls l_sch_tick (the reset level 1): then they, the RTI and the core's callback never preempt each other (DESIGN.md 3.7).
 *
 * The host tests compile this file too, with `interrupt` defined away, and the models call the routines through a CPU vector table of their own (sim.c): a
 * routine that clears the flag of another channel, or runs the wrong leg, is a test failure.
 */
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"

#if defined(LINP_TARGET_HOST)
#include "linp_host.h"
#define interrupt
#else
extern void linp_cpu_handoff(void);
extern void linp_cpu_tick(void);
#endif

#if defined(LINP_TARGET_S12X)
#pragma CODE_SEG __NEAR_SEG NON_BANKED
#endif

#if LINP_SCI0_ENABLED
interrupt void LINP_isr_sci0(void)
{
    LINP_XGIF_CLEAR(LINP_CH_SCI0);
    linp_cpu_handoff();
}
#endif
#if LINP_SCI1_ENABLED
interrupt void LINP_isr_sci1(void)
{
    LINP_XGIF_CLEAR(LINP_CH_SCI1);
    linp_cpu_handoff();
}
#endif
#if LINP_SCI2_ENABLED
interrupt void LINP_isr_sci2(void)
{
    LINP_XGIF_CLEAR(LINP_CH_SCI2);
    linp_cpu_handoff();
}
#endif

interrupt void LINP_isr_swt0(void)
{
    LINP_XGIF_CLEAR(LINP_CH_SWT0);
    linp_cpu_handoff();
}

interrupt void LINP_isr_tick(void)
{
    LINP_XGIF_CLEAR(LINP_CH_PIT0);
    linp_cpu_tick();
}

#if defined(LINP_TARGET_S12X)
#pragma CODE_SEG DEFAULT
#endif
