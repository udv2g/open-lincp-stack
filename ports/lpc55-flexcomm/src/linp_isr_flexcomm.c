/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_isr_flexcomm.c - the CPU's service routines of the FLEXCOMM port: one per enabled LIN slot, and one for the tick's CTIMER. The application's vector table names them at the vectors
 * of the part (INTEGRATION.md section 3): the Flexcomm module n at FLEXCOMM<n>_IRQ (IRQ 14 + n), the tick CTIMER at CTIMER<m>_IRQ (CTIMER2: IRQ 36).
 *
 * All of them run at one NVIC priority, LINP_NVIC_PRIO, the level of every context that calls the core: none preempts another or l_sch_tick (DESIGN.md sections 3 and 4). A LIN interrupt runs
 * the byte engine and then serves what the engine posted, in the same interrupt: the core's callback, and the decision it makes, which becomes a command that runs at once inside the
 * callback, so a response starts without leaving the interrupt. It repeats while the module still holds an entry or a break to serve, at most LINP_FC_DRAIN_MAX times: whether the
 * FIFO-level interrupt comes again by itself is not known (DESIGN.md O-3), and nothing may depend on it. The tick interrupt serves the break one-shots first (they are timed to a bit),
 * then counts the tick, runs the echo watchdog, and runs the core's timeout service.
 *
 * The host tests compile this file too; the models call the routines through a vector table of their own (sim.c).
 */
#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#if !defined(LINP_HAL_IS_FLEXCOMM)
#error "include path order: ports/lpc55-flexcomm/include must come first (the linp_hal.h found is another port's, the XGATE port's)"
#endif

#define LINP_ONESHOTS (LINP_IR_MR(1UL) | LINP_IR_MR(2UL) | LINP_IR_MR(3UL))

/* One LIN interrupt: the engine, the hand-off, and again while there is more. */
static void serve(linp_inst_t *p, linp_u8 slot)
{
    linp_u8 n;

    n = 0U;
    do
    {
        LINP_ENGINE_ENTER();
        linp_engine_sci(p);
        LINP_ENGINE_LEAVE();
        linp_cpu_handoff();
        n++;
    } while ((linp_hal_fc_pending(p) != 0U) && (n < (linp_u8)LINP_FC_DRAIN_MAX));
    linp_hal_note_drain(slot, n);
}

#if LINP_SCI0_ENABLED
void LINP_isr_fc0(void)
{
    serve(&linp_sci0, 0U);
}
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_fc1(void)
{
    serve(&linp_sci1, 1U);
}
#endif
#if LINP_SCI2_ENABLED
void LINP_isr_fc2(void)
{
    serve(&linp_sci2, 2U);
}
#endif

/* The echo watchdog of one slot: when its bound has run out the HAL has cleaned up and the engine runs once to see the virtual bit error; its event is served now. */
static void watchdog(linp_inst_t *p, linp_u8 slot)
{
    if (linp_hal_echo_tick(slot) != 0U)
    {
        LINP_ENGINE_ENTER();
        linp_engine_sci(p);
        LINP_ENGINE_LEAVE();
        linp_cpu_handoff();
    }
}

void LINP_isr_tick(void)
{
    uint32_t ir;

    ir = linp_hal_tick_flags();
    if ((ir & LINP_ONESHOTS) != 0UL)
    {
        linp_hal_oneshot_service(ir);                    /* the end of a break, before anything that could take a bit time */
    }
    if ((ir & LINP_TICKF_TICK) != 0UL)
    {
        LINP_ENGINE_ENTER();
        linp_engine_tick();                              /* acknowledges the timer, counts the tick, counts merged ticks */
        LINP_ENGINE_LEAVE();
#if LINP_SCI0_ENABLED
        watchdog(&linp_sci0, 0U);
#endif
#if LINP_SCI1_ENABLED
        watchdog(&linp_sci1, 1U);
#endif
#if LINP_SCI2_ENABLED
        watchdog(&linp_sci2, 2U);
#endif
        linp_cpu_tick();                                 /* the core's timeout service, once per tick the engine counted */
    }
}
