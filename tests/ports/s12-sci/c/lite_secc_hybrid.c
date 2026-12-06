/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_secc_hybrid.c - the driver of the lite bench in which the interfaces of the lite core that the S12 SCI lite build serves (ports/s12-sci/lite/: the shared engine
 * in direct-call form, the shared lite adapter for two interfaces) run on the S12 SCI register model of tests/ports/s12-sci/sim/ (an
 * MC9S12G96), and every other interface on the bench's seam driver model (tests/lite/lite_uart.c). The lite core and the bench programs are unchanged
 * (tests/ports/s12-sci/sci_lite_tests.py builds them through lite_support.build_bench(driver=...)). The same form as tests/ports/common/c/lite/lite_hybrid.c, which
 * has one interface on the engine; here the adapter binds each interface to the SCI its init names.
 *
 * The two drivers are compiled with their seam functions renamed (-D): the port's lite_port_* and lite_cs_* as dc_port_*, dc_cs_*, its lite_event as dc_lite_event;
 * the model's as uart_port_*; and each one's vb_ext_set_tick_hook / vb_ext_set_reset_hook as the capture functions below. This file is the lite core's port:
 *   lite_port_*      by interface: one whose lite_port_init named an SCI the build enables goes to the port, the others to the model;
 *   lite_event       from the port: the bench counts the event as the model's driver would (vb_ext_note_event) and hands it to the core;
 *   the bench tick   HYB_BENCH_TICK 1: the bench's 500 us timer calls the adapter's linp_adapt_lite_tick() (the port's tick timer is not started); 0: the register model's TIM
 *                    channel is the tick, through the port's own routine LINP_isr_tick (linp_hal_tick_ack, then linp_adapt_lite_tick), and the bench's timer does nothing;
 *   the bench reset  both models' resets;
 *   the tick's order the adapter's linp_adapt_lite_tick() runs inside hyb_s12l_tick() (the bench tick calls it; the port's tick routine is compiled with
 *                    -Dlinp_adapt_lite_tick=hyb_s12l_tick), and the adapter's lite_timeout_tick() is hyb_timeout_tick() (-D): each tick must give the SCIs'
 *                    activity events first and the core's timeout service once, after them (ports/s12-sci/LITE.md section 3). The activity events of each
 *                    interface are counted and printed at exit.
 * The port's interrupt routines (ports/s12-sci/lite/src/linp_isr_s12l.c) are the register model's vectors.
 */
#include <stdio.h>
#include <stdlib.h>

#include "lite_api.h"
#include "lite_seam.h"
#include "vbus.h"
#include "vbus_ext.h"

#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"
#include "sim.h"

#ifndef HYB_BENCH_TICK
#define HYB_BENCH_TICK 1
#endif
/* the hardware instances whose init goes to the port: the build's SCIs, and HYB_EXTRA_PORT_HW (an instance the port must refuse: LiteFailedInitOnThePort) */
#ifndef HYB_EXTRA_PORT_HW
#define HYB_EXTRA_PORT_HW 0xFFU
#endif
#define ENGINE_HW_OK(hw) ((((hw) == 0U) && LINP_SCI0_ENABLED) || (((hw) == 1U) && LINP_SCI1_ENABLED) || (((hw) == 2U) && LINP_SCI2_ENABLED) || \
                          ((hw) == HYB_EXTRA_PORT_HW))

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
l_u8 dc_cs_enter(void);
void dc_cs_leave(l_u8 saved);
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
void hyb_s12l_tick(void);
void hyb_timeout_tick(void);
void hyb_sim_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_sim_set_reset_hook(void (*fn)(void));
void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_uart_set_reset_hook(void (*fn)(void));

static int engine_hw[2] = { -1, -1 };    /* the SCI of each lite interface that runs on the port, once its init was accepted */
static lin_state_t engine_st[3];         /* what the bench's state checks read for an external node, per SCI */
static int in_event;
static unsigned long engine_events[2];   /* events the port delivered, per interface: printed at exit, so the test sees which interfaces ran on the port */
static unsigned long engine_activity[2]; /* of them, the tick's activity events */
static int in_tick;                      /* inside the port's tick */
static unsigned tick_timeouts;           /* the core's timeout service, called in this tick */

static void report(void)
{
    printf("hybrid port: ifc0 sci %d events %lu, ifc1 sci %d events %lu, activity %lu %lu\n", engine_hw[0], engine_events[0], engine_hw[1], engine_events[1],
           engine_activity[0], engine_activity[1]);
    {
        /* what each SCI on the port sent: breaks by length and 9-bit bytes (the break option, LINP_BREAK_BITS), and SCICR1 at the end */
        int i;

        for (i = 0; i < 2; i++)
        {
            if (engine_hw[i] >= 0)
            {
                unsigned sci = (unsigned)engine_hw[i];

                printf("hybrid sci %u: breaks 13 %lu 14 %lu other %lu, 9-bit bytes %lu, cr1 %02lX\n", sci, sim_sci_regs(sci, SIM_REG_BRK13), sim_sci_regs(sci, SIM_REG_BRK14),
                       sim_sci_regs(sci, SIM_REG_BRK_OTHER), sim_sci_regs(sci, SIM_REG_TX9), sim_sci_regs(sci, SIM_REG_CR1));
            }
        }
    }
}

/* the port's tick, through the order check */
void hyb_s12l_tick(void)
{
    in_tick = 1;
    tick_timeouts = 0U;
    linp_adapt_lite_tick();
    in_tick = 0;
    if (tick_timeouts != 1U)
    {
        fprintf(stderr, "FAIL: the port's tick called the core's timeout service %u times (once per tick)\n", tick_timeouts);
        exit(1);
    }
}

void hyb_timeout_tick(void)
{
    tick_timeouts++;
    lite_timeout_tick();
}

/* ---- the hooks ---- */
static void (*sim_reset)(void);
static void (*uart_reset)(void);
static void (*sim_tick)(vb_time_t now);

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
    engine_hw[0] = -1;
    engine_hw[1] = -1;
}

static void hyb_tick(vb_time_t now)
{
#if HYB_BENCH_TICK
    (void)now;
    hyb_s12l_tick();                   /* every SCI's activity, then the core's timeout service for every interface */
#else
    if (sim_tick != 0)
    {
        sim_tick(now);                 /* the register model's: nothing (the TIM channel's interrupt is the tick) */
    }
#endif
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
    sim_tick = fn;
    install();
}
void hyb_sim_set_reset_hook(void (*fn)(void))
{
    sim_reset = fn;
    install();
}
void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now))
{
    (void)fn;                          /* the model's calls lite_timeout_tick(): the port's tick does, once */
    install();
}
void hyb_uart_set_reset_hook(void (*fn)(void))
{
    uart_reset = fn;
    install();
}

/* ---- events up ---- */
void dc_lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    if ((ifc > 1U) || (engine_hw[ifc] < 0))
    {
        fprintf(stderr, "FAIL: the port delivered an event for interface %u before its init was accepted (lite_seam.h rule 5)\n", (unsigned)ifc);
        exit(1);
    }
    if (in_event != 0)
    {
        fprintf(stderr, "FAIL: an event was delivered from within an event (lite_seam.h rule 2)\n");
        exit(1);
    }
    if (ev != LITE_EV_ACTIVITY)
    {
        vb_ext_note_event((unsigned)engine_hw[ifc], (lin_event_id_t)ev);
    }
    else
    {
        if ((in_tick != 0) && (tick_timeouts != 0U))
        {
            fprintf(stderr, "FAIL: an activity event came after the core's timeout service in the same tick (the activity first)\n");
            exit(1);
        }
        engine_activity[ifc]++;
    }
    engine_events[ifc]++;
    in_event = 1;
    lite_event(ifc, ev, id, n, data);
    in_event = 0;
}

static void engine_injected(unsigned hw, lin_state_t *st)
{
    /* vb_inject_event: an event as a driver would raise it, for an interface on the port as the model does for its own */
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        if ((engine_hw[i] == (int)hw) && (st->currentEventId != LIN_BAUDRATE_ADJUSTED))
        {
            lite_event((l_u8)i, (l_u8)st->currentEventId, st->currentId, st->rxSize, (const l_u8 *)0);
        }
    }
}

/* ---- the seam, by interface ---- */
#define ENGINE(ifc) (((ifc) < 2U) && (engine_hw[(ifc)] >= 0))

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
    if (ENGINE_HW_OK(hw))
    {
        l_u8 r;

        if (hw < 3U)
        {
            linp_host_bind(hw, &engine_st[hw]);              /* the model's SCI on the bus */
            vb_ext_bind_callback(hw, engine_injected);
        }
        r = dc_port_init(ifc, hw, baud, role);
        if ((r == 0U) && (ifc < 2U))
        {
            engine_hw[ifc] = (int)hw;
            if ((hw < 3U) && (getenv("HYB_CR1_AFTER_INIT") != NULL))
            {
                /* the application sets SCICR1 bits of its own after init (the loop bits of a bench image's loop-mode SCI): the port's sequences must keep them */
                sim_sci_cr1_set_for_test(hw, (unsigned)strtoul(getenv("HYB_CR1_AFTER_INIT"), NULL, 0));
            }
        }
        return r;
    }
    return uart_port_init(ifc, hw, baud, role);
}

#define ROUTE0(name)                                                                                                \
    l_u8 lite_port_##name(l_u8 ifc)                                                                                 \
    {                                                                                                               \
        return ENGINE(ifc) ? dc_port_##name(ifc) : uart_port_##name(ifc);                                           \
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
    return ENGINE(ifc) ? dc_port_header(ifc, id) : uart_port_header(ifc, id);
}

l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    return ENGINE(ifc) ? dc_port_send(ifc, n, data) : uart_port_send(ifc, n, data);
}

l_u8 lite_port_receive(l_u8 ifc, l_u8 n)
{
    return ENGINE(ifc) ? dc_port_receive(ifc, n) : uart_port_receive(ifc, n);
}

/* one critical section for the whole node: the model's balance count, and the port's (the register model's interrupt mask) */
static l_u8 port_saved;
l_u8 lite_cs_enter(void)
{
    l_u8 depth = uart_cs_enter();

    if (depth == 0U)
    {
        port_saved = dc_cs_enter();
    }
    return depth;
}

void lite_cs_leave(l_u8 saved)
{
    uart_cs_leave(saved);
    if (saved == 0U)
    {
        dc_cs_leave(port_saved);
    }
}
