/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08_hybrid.c (tests/ports/s08pa-sci/c) - the driver of the lite bench in which ONE interface of the lite core, the responder, runs on the S08PA SCI port
 * (ports/s08pa-sci/: the shared engine in direct-call responder-only form, its lite adapter, the port's hardware layer and its two interrupt routines) over the
 * register-level model of the MC9S08PA16 (tests/ports/s08pa-sci/sim/), and every other interface on the bench's seam driver model (tests/lite/lite_uart.c). The
 * lite core and the bench programs are unchanged (tests/ports/s08pa-sci/s08_port_tests.py builds them through lite_support.build_bench(driver=...)).
 *
 * How the model meets the bench's virtual bus (tests/bench/vbus_ext.h), which carries breaks, byte slots and pulses:
 *   time       the model runs in bus clocks and is brought to the bench's time (s08m_run) before every access and every bus event;
 *   receive    a break, byte or pulse the bus delivers to the node is played into the SCI's receiver as RT samples, the stop bit or the delimiter last, at the
 *              moment the bus delivers it (s08m_rx_feed): the RM's receiver (RT sampling, LBKDE hiding bytes, LBKDIF, FE, RXEDGIF, the break character and the
 *              wait for a high line) decides what the port sees; a fault the bus applies for this node is played as it reads (a dominant stop bit, an overrun);
 *   transmit   a byte the port writes to SCIx_D (and the model's transmitter takes) goes on the bus in the next byte slot after the previous one, on the bench's
 *              bit grid, as the S12 SCI model's does; its echo comes back through the bus like any byte, wired-AND with what others sent;
 *   the CPU    one interrupt level (s08_host.c): the SCI's receive vector and Vmtim0 run the port's routines when their request line is up, the I bit is
 *              clear and no routine runs, after a latency (LINP_SIM_XG_LAT_NS for the SCI's, LINP_SIM_CPU_LAT_NS for both);
 *   the tick   MTIM0 counts in the model and its routine (the port's) drives the lite core's timeout service for every interface; until the port has started
 *              MTIM0 (its interface's init), the bench's own tick does.
 */
#include <stdio.h>
#include <stdlib.h>

#include "lite_api.h"
#include "lite_seam.h"
#include "vbus.h"
#include "vbus_ext.h"

#include "s08pa_model.h"
#include "s08_host.h"

#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

#define ENGINE_HW ((unsigned)LINP_S08PA_SCI)
#define NS_PER_S 1000000000ULL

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
void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now));
void hyb_uart_set_reset_hook(void (*fn)(void));
void linp_board_lin_pins(unsigned slot);

static int engine_ifc = -1;          /* the lite core's interface on the port, once its init named the port's SCI */
static lin_state_t engine_st;        /* what the bench's state checks read for an external node */
static int in_event;
static unsigned long engine_events;
static unsigned long board_pins_calls;

static struct
{
    unsigned long bus_hz;
    vb_time_t xg_lat_ns, cpu_lat_ns;
    vb_time_t tx_end;                /* the end of the last byte slot the port's transmitter has on the bus */
    vb_time_t req[S08H_NSRC];        /* when each request line was first seen up (0: not up) */
    int req_up[S08H_NSRC];
    vb_time_t serve_at;              /* a serve event is scheduled for this time (0: none) */
    vb_time_t mtim_at;               /* an MTIM0 overflow event is scheduled for this time (0: none) */
    unsigned long long gen;          /* a reset makes every scheduled event stale */
    unsigned long bench_ticks;       /* bench ticks that served the core because MTIM0 was not counting */
    unsigned long tx_bytes, muted_bytes;
} b;

/* ---- time ---- */
static unsigned long long cycles_of(vb_time_t ns)
{
    return (unsigned long long)ns * b.bus_hz / NS_PER_S;
}

static vb_time_t ns_of(unsigned long long cycles)
{
    return (cycles * NS_PER_S + b.bus_hz - 1ULL) / b.bus_hz;        /* rounded up: the model has reached the cycle at this time */
}

static void schedule_mtim(void);

static void sync(void)
{
    unsigned long long want = cycles_of(vb_now_ns());
    unsigned long long now = s08m_now();

    while (want > now)
    {
        unsigned long long step = want - now;

        if (step > 0x40000000ULL)
        {
            step = 0x40000000ULL;
        }
        s08m_run((unsigned long)step);
        now = s08m_now();
    }
    schedule_mtim();
}

/* ---- the CPU: who runs when ---- */
static void serve_event(void *ctx, unsigned a, unsigned long long g);

static vb_time_t latency_of(unsigned src)
{
    return b.cpu_lat_ns + ((src == S08H_SRC_MTIM0) ? 0ULL : b.xg_lat_ns);
}

static void schedule_serve(vb_time_t t)
{
    if ((b.serve_at != 0ULL) && (b.serve_at <= t))
    {
        return;
    }
    b.serve_at = t;
    vb_ext_at(t, serve_event, NULL, 0U, b.gen);
}

static void serve(void)
{
    unsigned guard;

    for (guard = 0U; guard < 64U; guard++)
    {
        unsigned p = s08h_pending();
        vb_time_t now = vb_now_ns();
        vb_time_t next = 0ULL;
        unsigned src;
        int taken = 0;

        for (src = 0U; src < S08H_NSRC; src++)
        {
            if ((p & (1U << src)) == 0U)
            {
                b.req_up[src] = 0;
                continue;
            }
            if (!b.req_up[src])
            {
                b.req_up[src] = 1;
                b.req[src] = now;
            }
        }
        if (!s08h_can_take())
        {
            return;                                  /* the I bit or a routine holds it off: the kick at the restore comes back here */
        }
        for (src = 0U; src < S08H_NSRC; src++)     /* the highest priority first, among those whose latency has passed */
        {
            if (b.req_up[src])
            {
                vb_time_t due = b.req[src] + latency_of(src);

                if (due <= now)
                {
                    b.req_up[src] = 0;
                    s08h_take(src);
                    taken = 1;
                    break;
                }
                if ((next == 0ULL) || (due < next))
                {
                    next = due;
                }
            }
        }
        if (!taken)
        {
            if (next != 0ULL)
            {
                schedule_serve(next);
            }
            return;
        }
    }
}

static void serve_event(void *ctx, unsigned a, unsigned long long g)
{
    (void)ctx;
    (void)a;
    if (g != b.gen)
    {
        return;
    }
    if (b.serve_at <= vb_now_ns())
    {
        b.serve_at = 0ULL;
    }
    sync();
    serve();
}

static void mtim_event(void *ctx, unsigned a, unsigned long long g)
{
    (void)ctx;
    (void)a;
    if (g != b.gen)
    {
        return;
    }
    if (b.mtim_at <= vb_now_ns())
    {
        b.mtim_at = 0ULL;
    }
    sync();
    serve();
}

static void schedule_mtim(void)
{
    unsigned long c = s08m_mtim_cycles_to_overflow();
    vb_time_t t;

    if (c == 0UL)
    {
        return;
    }
    t = ns_of(s08m_now() + c);
    if (t < vb_now_ns())
    {
        t = vb_now_ns();
    }
    if (t == b.mtim_at)
    {
        return;
    }
    b.mtim_at = t;
    vb_ext_at(t, mtim_event, NULL, 1U, b.gen);
}

static void kick(void)
{
    schedule_serve(vb_now_ns());                     /* after the code that wrote the register or cleared the I bit has gone on: at the next event of now */
}

/* ---- transmit ---- */
static void on_data_write(unsigned sci, unsigned v)
{
    vb_time_t now = vb_now_ns();
    vb_time_t t0 = (b.tx_end > now) ? b.tx_end : now;
    vb_time_t t1 = t0 + 10ULL * vb_ext_bit_ns();

    if (sci != ENGINE_HW)
    {
        return;
    }
    b.tx_end = t1;
    b.tx_bytes++;
    if (vb_ext_tx_byte(ENGINE_HW, t1, (l_u8)v) != 0)
    {
        b.muted_bytes++;                             /* muted: the line stays recessive under the node's bytes; no echo comes (no bit-error flag on this SCI) */
    }
}

/* ---- receive: the bus's events played into the SCI's receiver ---- */
static unsigned long rt_of_ns(vb_time_t ns)
{
    unsigned long br = s08m_rt_cycles(ENGINE_HW);
    vb_time_t rt_ns;

    if (br == 0UL)
    {
        return 0UL;
    }
    rt_ns = ((vb_time_t)br * NS_PER_S) / b.bus_hz;
    return (unsigned long)((ns + rt_ns / 2ULL) / rt_ns);
}

static void feed_char(unsigned v, int stop)
{
    unsigned k;

    s08m_rx_feed(ENGINE_HW, 1, 4UL);                  /* the idle line before the start bit */
    s08m_rx_feed(ENGINE_HW, 0, 16UL);
    for (k = 0U; k < 8U; k++)
    {
        s08m_rx_feed(ENGINE_HW, (int)((v >> k) & 1U), 16UL);
    }
    s08m_rx_feed(ENGINE_HW, stop, 16UL);
    if (!stop)
    {
        s08m_rx_feed(ENGINE_HW, 1, 4UL);              /* the line is high again after a dominant stop bit */
    }
}

static void ext_on_break(void *ctx, vb_time_t t_start, vb_time_t t_end, int own)
{
    (void)ctx;
    (void)t_start;
    (void)t_end;
    (void)own;
    sync();
    s08m_rx_feed(ENGINE_HW, 1, 4UL);
    s08m_rx_feed(ENGINE_HW, 0, 16UL * (unsigned long)vb_ext_break_bits());
    s08m_rx_feed(ENGINE_HW, 1, 16UL);                 /* the delimiter */
    serve();
}

static void ext_on_break_lost(void *ctx, vb_time_t t_start, vb_time_t t_end)
{
    (void)ctx;
    (void)t_start;
    (void)t_end;
    fprintf(stderr, "FAIL: the bench says the responder sent a break\n");
    exit(1);
}

static void ext_on_byte(void *ctx, vb_time_t t_end, l_u8 wire, unsigned flags, l_u8 sent, int own, int idx)
{
    (void)ctx;
    (void)t_end;
    (void)sent;
    (void)own;
    (void)idx;
    sync();
    if ((flags & VB_EXT_DROPPED) != 0U)
    {
        return;                                      /* the node's own byte never reached the bus: the line stayed recessive */
    }
    if ((flags & VB_EXT_OVERRUN) != 0U)
    {
        s08m_rx_force_overrun(ENGINE_HW);
    }
    else
    {
        feed_char(wire, ((flags & VB_EXT_FRAMING) != 0U) ? 0 : 1);
    }
    serve();
}

static void ext_on_pulse(void *ctx, vb_time_t t_end, vb_time_t len_ns)
{
    (void)ctx;
    (void)t_end;
    sync();
    s08m_rx_feed(ENGINE_HW, 1, 4UL);
    s08m_rx_feed(ENGINE_HW, 0, rt_of_ns(len_ns));
    s08m_rx_feed(ENGINE_HW, 1, 32UL);
    serve();
}

static const vb_ext_ops_t ext_ops = { ext_on_break, ext_on_break_lost, ext_on_byte, ext_on_pulse };

/* ---- the hooks ---- */
static void (*uart_reset)(void);

static unsigned fhl(void)
{
    return (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? 1U : 0U;
}

static const s08h_hooks_t host_hooks = { sync, kick, on_data_write, fhl };

static void hyb_reset(void)
{
    const char *v;
    unsigned i;

    b.gen++;
    b.tx_end = 0ULL;
    b.serve_at = 0ULL;
    b.mtim_at = 0ULL;
    for (i = 0U; i < S08H_NSRC; i++)
    {
        b.req_up[i] = 0;
    }
    b.bus_hz = (unsigned long)LINP_BUS_HZ;
    v = getenv("LINP_SIM_XG_LAT_NS");
    b.xg_lat_ns = (v != NULL) ? strtoull(v, NULL, 10) : 0ULL;
    v = getenv("LINP_SIM_CPU_LAT_NS");
    b.cpu_lat_ns = (v != NULL) ? strtoull(v, NULL, 10) : 0ULL;
    s08h_set_hooks(&host_hooks);
    s08h_reset(b.bus_hz);
    s08m_set_rx_external(0U, 1);
    s08m_set_rx_external(1U, 1);
    if (uart_reset != 0)
    {
        uart_reset();
    }
    engine_ifc = -1;
}

static void hyb_tick(vb_time_t now)
{
    (void)now;
    sync();
    if (s08m_mtim_cycles_to_overflow() == 0UL)
    {
        b.bench_ticks++;
        lite_timeout_tick();                         /* the port has not started MTIM0 yet: the bench's tick serves the core */
    }
    serve();
}

static void report(void)
{
    printf("hybrid engine: %lu interrupts, %lu events\n", s08h_runs(S08H_SRC_SCI0_RX) + s08h_runs(S08H_SRC_SCI1_RX), engine_events);
    printf("s08 port: mtim0 %lu, bench ticks %lu, bytes sent %lu (muted %lu), board pins %lu; rules: tx_ignored %lu lost_fe %lu bad %lu gated %lu toie_tof %lu "
           "other_irq %lu unmodelled %u\n", s08h_runs(S08H_SRC_MTIM0), b.bench_ticks, b.tx_bytes, b.muted_bytes, board_pins_calls,
           s08m_tx_writes_ignored(ENGINE_HW), s08m_rx_lost_fe(ENGINE_HW), s08m_bad_accesses(), s08m_gated_accesses(), s08m_toie_with_tof(), s08h_other_requests(),
           s08m_unmodelled(ENGINE_HW));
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

void hyb_uart_set_tick_hook(void (*fn)(vb_time_t now))
{
    (void)fn;                                        /* the model's calls lite_timeout_tick(): MTIM0's routine does, or the bench tick above */
    install();
}

void hyb_uart_set_reset_hook(void (*fn)(void))
{
    uart_reset = fn;
    install();
}

/* the application's board hook: nothing to route on the bench (the transceiver's enable is tied high) */
void linp_board_lin_pins(unsigned slot)
{
    (void)slot;
    board_pins_calls++;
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
    if (!s08h_in_isr())
    {
        fprintf(stderr, "FAIL: event %u delivered outside the port's interrupt routines\n", (unsigned)ev);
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

        if (vb_ext_bus_of(ENGINE_HW) < 0)
        {
            return 1U;
        }
        vb_ext_register(ENGINE_HW, &ext_ops, NULL);
        vb_ext_bind_state(ENGINE_HW, &engine_st);
        vb_ext_bind_callback(ENGINE_HW, engine_injected);
        sync();
        r = dc_port_init(0U, hw, baud, role);
        if (r == 0U)
        {
            engine_ifc = ifc;
        }
        serve();
        return r;
    }
    return uart_port_init(ifc, hw, baud, role);
}

#define ROUTE0(name)                                                                                                \
    l_u8 lite_port_##name(l_u8 ifc)                                                                                 \
    {                                                                                                               \
        if (ENGINE(ifc))                                                                                            \
        {                                                                                                           \
            l_u8 r;                                                                                                 \
            sync();                                                                                                 \
            r = dc_port_##name(0U);                                                                                 \
            return r;                                                                                               \
        }                                                                                                           \
        return uart_port_##name(ifc);                                                                               \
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

/* one critical section for the whole node: the model's balance count, and the port's own (the I bit), as the adapter has it */
static l_u8 irq_saved;
l_u8 lite_cs_enter(void)
{
    l_u8 depth = uart_cs_enter();

    if (depth == 0U)
    {
        irq_saved = dc_cs_enter();
    }
    return depth;
}

void lite_cs_leave(l_u8 saved)
{
    uart_cs_leave(saved);
    if (saved == 0U)
    {
        dc_cs_leave(irq_saved);
    }
}
