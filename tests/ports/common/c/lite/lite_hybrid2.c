/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_hybrid2.c - the driver of the lite bench in which BOTH interfaces of the lite core run on the shared byte engine through ONE lite adapter built with
 * LINP_LITE_INTERFACES 2 (ports/common/engine/src/linp_adapt_lite.c), over the S12 SCI register model (tests/ports/s12-sci/sim/): each interface on the SCI its
 * lite_port_init names (tests/fixtures/bench_pair.toml: LI0, the commander, on hardware instance 2; LI1, the responder, on instance 1). No seam model is linked.
 * The lite core and the bench programs are unchanged (tests/ports/common/lite_two.py builds them through lite_support.build_bench(driver=...)).
 *
 * The adapter is compiled with lite_port_init, lite_event and its critical section renamed (dc_*); its other seam functions are the core's port as they are.
 * The bench's seam driver model (tests/lite/lite_uart.c) is linked with its seam functions renamed uart_* for its helpers and its critical-section count; no
 * interface is on it.
 *   lite_port_init   binds the model's SCI to the bus and the bench's state record, then the adapter's init;
 *   lite_event       from the adapter: the bench counts it as a driver would (vb_ext_note_event) and passes it on with the adapter's interface number;
 *   the bench tick   the adapter's tick (each bound interface's activity, then lite_timeout_tick once);
 *   LINP_isr_sci1/2  the engine's SCI interrupts, as a port's routine runs them.
 */
#include <stdio.h>
#include <stdlib.h>

#include "lite_api.h"
#include "lite_seam.h"
#include "vbus.h"
#include "vbus_ext.h"

#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#if !LINP_SCI1_ENABLED || !LINP_SCI2_ENABLED || LINP_SCI0_ENABLED
#error "this bench puts the two interfaces on SCI1 and SCI2 (tests/fixtures/bench_pair.toml: hardware instances 1 and 2)"
#endif

l_u8 dc_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role);
l_u8 uart_cs_enter(void);
void uart_cs_leave(l_u8 saved);
void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_uart_set_reset_hook(void (*fn)(void));
void dc_lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data);
void linp_adapt_lite_tick(void);
void hyb_sim_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_sim_set_reset_hook(void (*fn)(void));
void LINP_isr_sci1(void);
void LINP_isr_sci2(void);
void LINP_isr_tick(void);

static int hw_of_ifc[2] = { -1, -1 };   /* the SCI each interface's accepted init named */
static lin_state_t st[3];               /* what the bench's state checks read for an external node, by SCI */
static int in_event;
static unsigned long isrs[3];
static unsigned long events[2];

static void report(void)
{
    printf("hybrid engine: %lu interrupts, %lu events\n", isrs[1] + isrs[2], events[0] + events[1]);
    printf("hybrid2: interface 0 %lu events, interface 1 %lu events; SCI1 %lu interrupts, SCI2 %lu interrupts\n", events[0], events[1], isrs[1], isrs[2]);
}

static void (*sim_reset)(void);
static void (*uart_reset)(void);

static void hyb_reset(void)
{
    if (sim_reset != 0)
    {
        sim_reset();
    }
    if (uart_reset != 0)
    {
        uart_reset();
    }
    hw_of_ifc[0] = -1;
    hw_of_ifc[1] = -1;
}

static void hyb_tick(vb_time_t now)
{
    (void)now;
    linp_adapt_lite_tick();
}

static void install(void)
{
    static int once;

    if (!once)
    {
        once = 1;
        atexit(report);
    }
    vb_ext_set_reset_hook(hyb_reset);
    vb_ext_set_tick_hook(hyb_tick);
}

void hyb_sim_set_tick_hook(void (*fn)(vb_time_t now))
{
    (void)fn;
    install();
}
void hyb_sim_set_reset_hook(void (*fn)(void))
{
    sim_reset = fn;
    install();
}

void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now))
{
    (void)fn;                          /* the model's calls lite_timeout_tick(): the adapter's tick does, once */
    install();
}
void hyb_uart_set_reset_hook(void (*fn)(void))
{
    uart_reset = fn;
    install();
}

/* one critical section for the node: the model's balance count (the bench reads it), and the register model's interrupt mask */
static linp_u8 irq_saved;
l_u8 lite_cs_enter(void)
{
    l_u8 depth = uart_cs_enter();

    if (depth == 0U)
    {
        irq_saved = linp_host_irq_save();
    }
    return depth;
}

void lite_cs_leave(l_u8 saved)
{
    uart_cs_leave(saved);
    if (saved == 0U)
    {
        linp_host_irq_restore(irq_saved);
    }
}

void LINP_isr_sci1(void)
{
    isrs[1]++;
    linp_engine_sci(&linp_sci1);
}

void LINP_isr_sci2(void)
{
    isrs[2]++;
    linp_engine_sci(&linp_sci2);
}

void LINP_isr_tick(void)
{
    /* the model's tick timer is never started here: the bench's own tick is the adapter's */
}

void dc_lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    if ((ifc > 1U) || (hw_of_ifc[ifc] < 0))
    {
        fprintf(stderr, "FAIL: the adapter delivered an event for interface %u, which has no accepted init (lite_seam.h rule 5)\n", (unsigned)ifc);
        exit(1);
    }
    if (in_event != 0)
    {
        fprintf(stderr, "FAIL: an event was delivered from within an event (lite_seam.h rule 2)\n");
        exit(1);
    }
    if (ev != LITE_EV_ACTIVITY)
    {
        vb_ext_note_event((unsigned)hw_of_ifc[ifc], (lin_event_id_t)ev);
    }
    events[ifc]++;
    in_event = 1;
    lite_event(ifc, ev, id, n, data);
    in_event = 0;
}

static void injected(unsigned hw, lin_state_t *s)
{
    int i;

    for (i = 0; i < 2; i++)
    {
        if ((hw_of_ifc[i] == (int)hw) && (s->currentEventId != LIN_BAUDRATE_ADJUSTED))
        {
            lite_event((l_u8)i, (l_u8)s->currentEventId, s->currentId, s->rxSize, (const l_u8 *)0);
        }
    }
}

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
    l_u8 r;

    if (hw > 2U)
    {
        return 1U;
    }
    linp_host_bind(hw, &st[hw]);
    vb_ext_bind_callback(hw, injected);
    r = dc_port_init(ifc, hw, baud, role);
    if ((r == 0U) && (ifc < 2U))
    {
        hw_of_ifc[ifc] = (int)hw;
    }
    return r;
}
