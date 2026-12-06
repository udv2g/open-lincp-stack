/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_hybrid.c - the driver of the lite bench in which ONE interface of the lite core, the responder, runs on the shared byte engine in direct-call form with its
 * lite adapter, over the S12 SCI register model (tests/ports/s12-sci/sim/), and every other interface on the bench's seam driver model (tests/lite/lite_uart.c).
 * The lite core and the bench programs are unchanged (tests/ports/common/lite_dc.py builds them through lite_support.build_bench(driver=...)).
 *
 * The two drivers are compiled with their seam functions renamed (-D): the adapter's lite_port_* as dc_port_*, its lite_event as dc_lite_event; the model's as
 * uart_port_*; and each one's vb_ext_set_tick_hook / vb_ext_set_reset_hook as the capture functions below. This file is the lite core's port:
 *   lite_port_*      by interface: the engine's (the one whose lite_port_init named the engine's SCI) goes to the adapter as its interface 0, the others to the model;
 *   lite_event       from the adapter: interface 0 becomes the engine's interface, and the bench counts the event as the model's driver would (vb_ext_note_event);
 *   the bench tick   the adapter's tick (its activity event, then lite_timeout_tick once for the whole core): what the port's timer interrupt calls;
 *   the bench reset  both models' resets;
 *   LINP_isr_sci1    the engine's SCI interrupt as a port's routine is: linp_engine_sci() on its block, nothing after it (direct-call mode delivers inside).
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

#if !LINP_SCI1_ENABLED || LINP_SCI0_ENABLED || LINP_SCI2_ENABLED
#error "the hybrid bench puts the engine on SCI1 only (tests/fixtures/bench_pair.toml: LI1, the responder, on hardware instance 1)"
#endif
#define ENGINE_HW 1U

#define D(name) l_u8 dc_##name
D(port_init)(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role);
D(port_deinit)(l_u8 ifc);
D(port_header)(l_u8 ifc, l_u8 id);
D(port_send)(l_u8 ifc, l_u8 n, const l_u8 *data);
D(port_receive)(l_u8 ifc, l_u8 n);
D(port_ignore)(l_u8 ifc);
D(port_abort)(l_u8 ifc);
D(port_idle)(l_u8 ifc);
D(port_sleep)(l_u8 ifc);
D(port_wake_pulse)(l_u8 ifc);
D(port_rx_count)(l_u8 ifc);
#define U(name) l_u8 uart_##name
U(port_init)(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role);
U(port_deinit)(l_u8 ifc);
U(port_header)(l_u8 ifc, l_u8 id);
U(port_send)(l_u8 ifc, l_u8 n, const l_u8 *data);
U(port_receive)(l_u8 ifc, l_u8 n);
U(port_ignore)(l_u8 ifc);
U(port_abort)(l_u8 ifc);
U(port_idle)(l_u8 ifc);
U(port_sleep)(l_u8 ifc);
U(port_wake_pulse)(l_u8 ifc);
U(port_rx_count)(l_u8 ifc);
l_u8 uart_cs_enter(void);
void uart_cs_leave(l_u8 saved);
void dc_lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data);
void linp_adapt_lite_tick(void);
void hyb_sim_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_sim_set_reset_hook(void (*fn)(void));
void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_uart_set_reset_hook(void (*fn)(void));
void LINP_isr_sci1(void);
void LINP_isr_tick(void);

static int engine_ifc = -1;          /* the lite core's interface on the engine, once its init named the engine's SCI */
static lin_state_t engine_st;        /* what the bench's state checks read for an external node */
static int in_event;
static unsigned long engine_isrs;    /* the engine's interrupts and the events its adapter delivered: printed at exit, so the test sees the responder ran on the engine */
static unsigned long engine_events;

static void report(void)
{
    printf("hybrid engine: %lu interrupts, %lu events\n", engine_isrs, engine_events);
}

/* ---- the hooks ---- */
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
    engine_ifc = -1;
}

static void hyb_tick(vb_time_t now)
{
    (void)now;
    linp_adapt_lite_tick();            /* the engine's activity, then the core's timeout service for every interface */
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
    (void)fn;                          /* the model's own: it does nothing (the tick is the engine's timer, here the bench's) */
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

/* ---- the engine's interrupt, as the port's routine (ports/s12-sci/src/linp_isr_s12sci.c) runs it, less the open core's hand-off ---- */
void LINP_isr_sci1(void)
{
    engine_isrs++;
    linp_engine_sci(&linp_sci1);
}

void LINP_isr_tick(void)
{
    /* the S12 SCI model's tick timer is never started in this bench: the bench's own tick is the adapter's */
}

/* ---- events up ---- */
void dc_lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    if ((ifc != 0U) || (engine_ifc < 0))
    {
        fprintf(stderr, "FAIL: the adapter delivered an event for interface %u before its init was accepted (lite_seam.h rule 5)\n", (unsigned)ifc);
        exit(1);
    }
    if (in_event != 0)
    {
        fprintf(stderr, "FAIL: an event was delivered from within an event (lite_seam.h rule 2)\n");
        exit(1);
    }
    if (ev != LITE_EV_ACTIVITY)
    {
        vb_ext_note_event(ENGINE_HW, (lin_event_id_t)ev);
    }
    engine_events++;
    in_event = 1;
    lite_event((l_u8)engine_ifc, ev, id, n, data);
    in_event = 0;
}

static void engine_injected(unsigned hw, lin_state_t *st)
{
    /* vb_inject_event: an event as a driver would raise it, for the engine's interface as the model does for its own */
    (void)hw;
    if ((engine_ifc >= 0) && (st->currentEventId != LIN_BAUDRATE_ADJUSTED))
    {
        lite_event((l_u8)engine_ifc, (l_u8)st->currentEventId, st->currentId, st->rxSize, (const l_u8 *)0);
    }
}

/* ---- the seam, by interface ---- */
#define ENGINE(ifc) ((engine_ifc >= 0) && ((int)(ifc) == engine_ifc))

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
    if (hw == ENGINE_HW)
    {
        l_u8 r;

        linp_host_bind(ENGINE_HW, &engine_st);           /* the model's SCI1 on the bus */
        vb_ext_bind_callback(ENGINE_HW, engine_injected);
        r = dc_port_init(0U, hw, baud, role);
        if (r == 0U)
        {
            engine_ifc = ifc;
        }
        return r;
    }
    return uart_port_init(ifc, hw, baud, role);
}

#define ROUTE0(name)                                                                                                \
    l_u8 lite_port_##name(l_u8 ifc)                                                                                 \
    {                                                                                                               \
        return ENGINE(ifc) ? dc_port_##name(0U) : uart_port_##name(ifc);                                            \
    }
ROUTE0(deinit)
ROUTE0(ignore)
ROUTE0(abort)
ROUTE0(idle)
ROUTE0(sleep)
ROUTE0(wake_pulse)
ROUTE0(rx_count)

l_u8 lite_port_header(l_u8 ifc, l_u8 id)
{
    return ENGINE(ifc) ? dc_port_header(0U, id) : uart_port_header(ifc, id);
}

l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    return ENGINE(ifc) ? dc_port_send(0U, n, data) : uart_port_send(ifc, n, data);
}

l_u8 lite_port_receive(l_u8 ifc, l_u8 n)
{
    return ENGINE(ifc) ? dc_port_receive(0U, n) : uart_port_receive(ifc, n);
}

/* one critical section for the whole node: the model's balance count, and the register model's interrupt mask (the engine's interrupt) */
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
