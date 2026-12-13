/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_uart.c - the bench's driver model for the SEAM of spec/lite-core.md section 5 (lite/include/lite_seam.h): the operations the lin-cp-lite core calls and the events
 * it is given, over the same virtual bus as the open core's model (tests/bench/vbus.c, compiled with -DVB_EXTERNAL_DRIVER, through the external-node hook of
 * vbus_ext.h). The bus, the faults, the frame log, the scripted nodes and virtual time are vbus.c's and unchanged; what this file adds is a byte engine in the role
 * the port's engine has: break, sync, PID with read-back, the response with read-back, the wake-up pulse, sleep, and an event for every byte it sees (LP-11.9).
 * Its behaviour follows the built-in model of vbus.c rule by rule (deliver_break, deliver_byte, listener_byte there), so the same scenarios mean the same here.
 * Ours, written from the seam header and from vbus.c.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lite_api.h"
#include "lite_seam.h"
#include "vbus.h"
#include "vbus_ext.h"

#define MAX_UARTS 4U
#define BAD 0xFFU

typedef enum { U_OFF, U_IDLE, U_SLEEP, U_SYNC, U_PID, U_AWAIT, U_RXRESP, U_TXRESP } uphase_t;

typedef struct
{
    int used;
    unsigned hw;
    l_u8 ifc;
    uphase_t ph;
    l_u8 id;
    l_u8 pid;
    int hdr_active;
    l_u8 hdr_id;
    l_u8 rxsize;
    l_u8 rxcnt;
    l_u8 rx_total;
    l_u8 rxbuf[9];
    l_u8 txbytes[9];
    l_u8 txsize;
    l_u8 txsent;
    lin_state_t st;               /* what vb_inject_event fills for an external node */
} uart_t;

static uart_t uart[MAX_UARTS];
static l_u8 hw_of_ifc[2];
static int hw_known[2];
const l_ifc_handle g_lin_hardware_ifc[HARDWARE_INSTANCE_COUNT];
static unsigned long cs_enters;

void lin_lld_timeout_service(l_ifc_handle ifc)
{
    (void)ifc;     /* the lite core's tick is lite_timeout_tick(), called through the external tick hook */
}

/* ---- the bus pieces the model shares with vbus.c's built-in one ---- */
static vb_time_t bits(unsigned n)
{
    return (vb_time_t)n * VB_BIT_NS;
}

static l_u8 parity_pid(l_u8 id)
{
    l_u8 p0 = (l_u8)(((id >> 0) ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U);
    l_u8 p1 = (l_u8)((~((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5))) & 1U);

    return (l_u8)((id & 0x3FU) | (l_u8)(p0 << 6) | (l_u8)(p1 << 7));
}

static l_u8 checksum(const l_u8 *data, unsigned n, l_u8 pid)
{
    unsigned sum = (((pid & 0x3FU) == 60U) || ((pid & 0x3FU) == 61U)) ? 0U : pid;
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        sum += data[i];
        if (sum > 255U)
        {
            sum -= 255U;
        }
    }
    return (l_u8)(~sum & 0xFFU);
}

/* the model's own checksum and parity, exported for the bench's vector scenarios (checksum_vectors, parity_vectors): they check the model, as they do for the open core's */
l_u8 lu_checksum(const l_u8 *data, l_u8 n, l_u8 pid)
{
    return checksum(data, n, pid);
}

l_u8 lu_parity(l_u8 x, l_u8 type_action)
{
    l_u8 made = parity_pid(x);

    if (type_action == 1U)
    {
        return (made == x) ? (l_u8)(x & 0x3FU) : (l_u8)0xFFU;
    }
    return made;
}

/* ---- events up: the core is called, and the bench's counters count what the driver reported ---- */
static void trace(const char *what, uart_t *u, unsigned a, unsigned b)
{
    static int on = -1;

    if (on < 0)
    {
        on = (getenv("LU_TRACE") != NULL) ? 1 : 0;
    }
    if (on != 0)
    {
        fprintf(stderr, "LU t=%llu hw=%u %s %u %u\n", (unsigned long long)vb_now_ns(), u->hw, what, a, b);
    }
}

/* the seam's rule (lite-core.md section 5): the port never calls event() recursively, the events an operation causes are queued until event() returns. The model's operations raise their
   events from the bus (later in time), so the rule holds if no delivery happens inside a delivery; a violation fails the run */
static int in_event;

static void deliver(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    if (in_event != 0)
    {
        fprintf(stderr, "FAIL: the model called event() from within event() (lite-core.md section 5)\n");
        exit(1);
    }
    in_event = 1;
    lite_event(ifc, ev, id, n, data);
    in_event = 0;
}

static void emit(uart_t *u, lin_event_id_t ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    trace("event", u, (unsigned)ev, id);
    vb_ext_note_event(u->hw, ev);
    if (ev == LIN_BAUDRATE_ADJUSTED)
    {
        return;                    /* an autobaud driver's event: the seam has none */
    }
    deliver(u->ifc, (l_u8)ev, id, n, data);
    trace("  node state after", u, lin_lld_get_state(u->ifc), 0U);
}

static void emit_idle_byte(uart_t *u, l_u8 id)
{
    vb_ext_note_idle_byte(u->hw);   /* LP-11.9: every byte received while idle is an event, counted apart as the built-in model does */
    deliver(u->ifc, LITE_EV_ACTIVITY, id, 0U, (const l_u8 *)0);
}

static void cut(uart_t *u)
{
    vb_ext_tx_cancel(u->hw);        /* withdraw whatever this node has scheduled and not yet put on the bus */
}

static void listener_byte(uart_t *u, l_u8 v, int idx)
{
    switch (u->ph)
    {
        case U_SYNC:
            /* U_SYNC and U_PID: the first byte received after the break is the sync field, the next the PID, whatever their place in the frame on the wire
               (a UART has nothing else to go by; the built-in driver model of tests/bench/vbus.c does the same, RV-LC-40). */
            if (v == 0x55U)
            {
                u->ph = U_PID;
                emit(u, LIN_SYNC_OK, LITE_ID_NONE, 0U, (const l_u8 *)0);
                if (vb_ext_baudrate_adjusted_events())
                {
                    emit(u, LIN_BAUDRATE_ADJUSTED, LITE_ID_NONE, 0U, (const l_u8 *)0);
                }
            }
            else
            {
                u->ph = U_IDLE;
                emit(u, LIN_SYNC_ERROR, LITE_ID_NONE, 0U, (const l_u8 *)0);
            }
            break;
        case U_PID:
            if (parity_pid((l_u8)(v & 0x3FU)) != v)
            {
                u->ph = U_IDLE;
                emit(u, LIN_PID_ERROR, LITE_ID_NONE, 0U, (const l_u8 *)0);
            }
            else
            {
                u->id = (l_u8)(v & 0x3FU);
                u->pid = v;
                u->ph = U_AWAIT;
                emit(u, LIN_PID_OK, u->id, 0U, (const l_u8 *)0);
                if (u->ph == U_AWAIT)
                {
                    u->ph = U_IDLE;   /* the core made no call: no response expected */
                }
            }
            break;
        case U_RXRESP:
            if (idx >= 2)
            {
                u->rx_total++;
                if (u->rxcnt < u->rxsize)
                {
                    u->rxbuf[u->rxcnt] = v;
                    u->rxcnt++;
                    emit_idle_byte(u, u->id);   /* LP-11.9, RV-B-15: every data byte of a response the node receives is an event too (the checksum has LIN_RX_COMPLETED); same as vbus.c */
                }
                else
                {
                    l_u8 want = checksum(u->rxbuf, u->rxsize, u->pid);
                    l_u8 id = u->id;
                    l_u8 n = u->rxsize;
                    l_u8 data[8];

                    memcpy(data, u->rxbuf, n);
                    u->ph = U_IDLE;
                    if (v == want)
                    {
                        emit(u, LIN_RX_COMPLETED, id, n, data);
                    }
                    else
                    {
                        emit(u, LIN_CHECKSUM_ERROR, id, 0U, (const l_u8 *)0);
                    }
                }
            }
            break;
        case U_IDLE:
            emit_idle_byte(u, u->id);
            break;
        case U_SLEEP:
        case U_AWAIT:
        case U_TXRESP:
        case U_OFF:
        default:
            break;
    }
}

/* ---- what the bus calls (vbus_ext.h) ---- */
static void ext_on_break(void *ctx, vb_time_t t_start, vb_time_t t_end, int own)
{
    uart_t *u = (uart_t *)ctx;

    (void)t_start;
    (void)t_end;
    if (u->ph == U_OFF)
    {
        return;
    }
    if (u->ph == U_SLEEP)
    {
        u->ph = U_IDLE;
        emit(u, LIN_WAKEUP_SIGNAL, LITE_ID_NONE, 0U, (const l_u8 *)0);
        if (!own && (vb_first_header_after_wake() != VB_FIRST_HEADER_PROCESSED))
        {
            return;   /* woken by this break, but the header is lost (ISO 17987-2 5.3.2 allows it); sync and PID find it idle */
        }
    }
    if ((u->ph == U_RXRESP) && (u->rx_total > 0U))
    {
        l_u8 short_id = u->id;

        u->ph = U_IDLE;
        emit(u, LIN_LAST_RESPONSE_SHORT_ERROR, short_id, 0U, (const l_u8 *)0);
    }
    if ((u->ph == U_TXRESP) || (u->ph == U_RXRESP))
    {
        cut(u);   /* a new break cuts any transfer short */
    }
    u->ph = U_SYNC;
    emit(u, LIN_RECV_BREAK_FIELD_OK, LITE_ID_NONE, 0U, (const l_u8 *)0);
}

static void ext_on_break_lost(void *ctx, vb_time_t t_start, vb_time_t t_end)
{
    uart_t *u = (uart_t *)ctx;

    (void)t_start;
    (void)t_end;
    /* the node sent a break and the bus did not carry it: its bit-error detector reports it, naming the frame it was about to start (as the built-in model does) */
    cut(u);
    u->hdr_active = 0;
    if (u->ph == U_SLEEP)
    {
        u->ph = U_IDLE;      /* a node that tried to send is awake: the built-in model leaves sleep here, so the core is told */
        emit(u, LIN_WAKEUP_SIGNAL, LITE_ID_NONE, 0U, (const l_u8 *)0);
    }
    u->ph = U_IDLE;
    emit(u, LIN_READBACK_ERROR, u->hdr_id, 0U, (const l_u8 *)0);
}

static void ext_on_byte(void *ctx, vb_time_t t_end, l_u8 wire, unsigned flags, l_u8 sent, int own, int idx)
{
    uart_t *u = (uart_t *)ctx;

    (void)t_end;
    if (u->ph == U_OFF)
    {
        return;
    }
    if (own)
    {
        if (((flags & VB_EXT_DROPPED) != 0U) || (wire != sent))
        {
            /* read-back mismatch: stop driving the bus and tell the core, naming the frame (the header's id while the header is on the wire) */
            l_u8 id = u->hdr_active ? u->hdr_id : u->id;

            cut(u);
            u->hdr_active = 0;
            u->ph = U_IDLE;
            emit(u, LIN_READBACK_ERROR, id, 0U, (const l_u8 *)0);
            return;
        }
        if (!u->hdr_active)
        {
            u->txsent++;
            if (u->txsent == (l_u8)(u->txsize + 1U))
            {
                u->ph = U_IDLE;
                emit(u, LIN_TX_COMPLETED, u->id, 0U, (const l_u8 *)0);
            }
            return;
        }
        if (idx == 1)
        {
            u->hdr_active = 0;
        }
    }
    if (!own && ((flags & (VB_EXT_FRAMING | VB_EXT_OVERRUN)) != 0U))
    {
        l_u8 eid = (idx >= 2) ? u->id : LITE_ID_NONE;   /* a header byte names no frame */

        if ((flags & VB_EXT_FRAMING) != 0U)
        {
            if ((u->ph != U_SLEEP) && (u->ph != U_IDLE))
            {
                u->ph = U_IDLE;       /* a bad stop bit: the frame is abandoned */
            }
            emit(u, LIN_FRAME_ERROR, eid, 0U, (const l_u8 *)0);
        }
        else
        {
            emit(u, LIN_RX_OVERRUN, eid, 0U, (const l_u8 *)0);   /* the byte is lost, the frame goes on without it */
        }
        return;
    }
    listener_byte(u, wire, idx);
}

static void ext_on_pulse(void *ctx, vb_time_t t_end, vb_time_t len_ns)
{
    uart_t *u = (uart_t *)ctx;

    (void)t_end;
    if ((u->ph == U_SLEEP) && (len_ns > VB_WAKE_DETECT_NS))
    {
        u->ph = U_IDLE;
        emit(u, LIN_WAKEUP_SIGNAL, LITE_ID_NONE, 0U, (const l_u8 *)0);
    }
}

static const vb_ext_ops_t ops = { ext_on_break, ext_on_break_lost, ext_on_byte, ext_on_pulse };

static void st_callback(unsigned hw, lin_state_t *st)
{
    /* vb_inject_event: an event as a driver would raise it (the state record carries it) */
    uart_t *u = &uart[hw];

    if (u->used && (u->ph != U_OFF) && (st->currentEventId != LIN_BAUDRATE_ADJUSTED))
    {
        deliver(u->ifc, (l_u8)st->currentEventId, st->currentId, st->rxSize, (const l_u8 *)0);
    }
}

static void tick_hook(vb_time_t now)
{
    (void)now;
    lite_timeout_tick();
}

static void reset_hook(void)
{
    memset(uart, 0, sizeof(uart));
    memset(hw_known, 0, sizeof(hw_known));
    cs_enters = 0UL;
}

void lu_install(void)
{
    vb_ext_set_tick_hook(tick_hook);
    vb_ext_set_reset_hook(reset_hook);
}

/* installed before main(), so the bench programs (written for the open core's model) need no change */
static void lu_auto(void) __attribute__((constructor));
static void lu_auto(void)
{
    lu_install();
}

unsigned long lu_cs_enters(void)
{
    return cs_enters;
}

/* ---- the operations down ---- */
static uart_t *of(l_u8 ifc)
{
    return ((ifc < 2U) && hw_known[ifc]) ? &uart[hw_of_ifc[ifc]] : (uart_t *)0;
}

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
    uart_t *u;

    (void)role;
    if ((ifc >= 2U) || (hw >= MAX_UARTS) || (vb_ext_bus_of(hw) < 0) || (baud != 19200U))
    {
        return 1U;           /* no such hardware instance in the model: LP-11.10 */
    }
    u = &uart[hw];
    u->used = 1;
    u->hw = hw;
    u->ifc = ifc;
    hw_of_ifc[ifc] = hw;
    hw_known[ifc] = 1;
    vb_ext_register(hw, &ops, u);
    vb_ext_bind_state(hw, &u->st);
    vb_ext_bind_callback(hw, st_callback);
    cut(u);
    u->hdr_active = 0;
    u->ph = U_IDLE;
    return 0U;
}

l_u8 lite_port_deinit(l_u8 ifc)
{
    uart_t *u = of(ifc);

    if (u != (uart_t *)0)
    {
        cut(u);
        u->ph = U_OFF;
    }
    return 0U;
}

l_u8 lite_port_header(l_u8 ifc, l_u8 id)
{
    uart_t *u = of(ifc);
    unsigned bus;
    unsigned brk = vb_ext_break_bits() + 1U;       /* break and delimiter, in bit times */
    vb_time_t t0 = vb_now_ns();

    if ((u == (uart_t *)0) || (u->ph == U_OFF))
    {
        return 1U;
    }
    bus = (unsigned)vb_ext_bus_of(u->hw);
    trace("header", u, id, (unsigned)u->ph);
    if (vb_ext_is_muted(u->hw) != 0)
    {
        return 0U;           /* a muted node: the driver accepts the header (as the built-in model does, before it looks at the bus) and nothing reaches the bus */
    }
    /* LP-11.6: a commander can send a header while its bus state is sleep: its own break wakes it */
    if ((t0 < vb_ext_busy_until_ns(bus)) || ((u->ph != U_IDLE) && (u->ph != U_SLEEP)))
    {
        return 2U;           /* a frame is still on the bus */
    }
    cut(u);
    u->hdr_active = 1;
    u->hdr_id = (l_u8)(id & 0x3FU);
    if (vb_ext_tx_break(u->hw, t0) != 0)
    {
        u->hdr_active = 0;   /* a muted node: the driver accepts the header, nothing reaches the bus */
        return 0U;
    }
    (void)vb_ext_tx_byte(u->hw, t0 + bits(brk + 10U), 0x55U);
    (void)vb_ext_tx_byte(u->hw, t0 + bits(brk + 20U), parity_pid((l_u8)(id & 0x3FU)));
    return 0U;
}

l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    uart_t *u = of(ifc);
    unsigned k;
    vb_time_t t0 = vb_now_ns();

    if ((u == (uart_t *)0) || (n == 0U) || (n > 8U))
    {
        return 1U;
    }
    trace("send", u, n, data[0]);
    cut(u);
    memcpy(u->txbytes, data, n);
    u->txbytes[n] = checksum(data, n, u->pid);
    u->txsize = n;
    u->txsent = 0U;
    u->ph = U_TXRESP;
    for (k = 0U; k <= n; k++)
    {
        if (vb_ext_tx_byte(u->hw, t0 + bits(vb_ext_response_space_bits() + (10U * (k + 1U))), u->txbytes[k]) != 0)
        {
            u->ph = U_IDLE;      /* a muted node sends nothing */
            return 0U;
        }
    }
    return 0U;
}

l_u8 lite_port_receive(l_u8 ifc, l_u8 n)
{
    uart_t *u = of(ifc);

    if (u != (uart_t *)0)
    {
        trace("receive", u, n, 0U);
    }

    if ((u == (uart_t *)0) || (n == 0U) || (n > 8U))
    {
        return 1U;
    }
    u->rxsize = n;
    u->rxcnt = 0U;
    u->rx_total = 0U;
    u->ph = U_RXRESP;
    return 0U;
}

l_u8 lite_port_abort(l_u8 ifc)
{
    uart_t *u = of(ifc);

    if (u != (uart_t *)0)
    {
        trace("abort", u, (unsigned)u->ph, 0U);
    }

    if ((u != (uart_t *)0) && (u->ph != U_SLEEP) && (u->ph != U_OFF))
    {
        cut(u);
        u->ph = U_IDLE;
    }
    return 0U;
}

l_u8 lite_port_ignore(l_u8 ifc)
{
    return lite_port_abort(ifc);
}

l_u8 lite_port_idle(l_u8 ifc)
{
    uart_t *u = of(ifc);

    if ((u != (uart_t *)0) && (u->ph != U_SLEEP) && (u->ph != U_OFF))
    {
        cut(u);
        u->hdr_active = 0;
        u->ph = U_IDLE;
    }
    return 0U;
}

l_u8 lite_port_sleep(l_u8 ifc)
{
    uart_t *u = of(ifc);

    if ((u != (uart_t *)0) && (u->ph != U_OFF))
    {
        cut(u);
        u->hdr_active = 0;
        u->ph = U_SLEEP;
    }
    return 0U;
}

l_u8 lite_port_wake_pulse(l_u8 ifc)
{
    uart_t *u = of(ifc);

    if ((u == (uart_t *)0) || (u->ph == U_OFF))
    {
        return 1U;
    }
    if (vb_ext_tx_pulse(u->hw, VB_WAKE_SEND_NS) != 0)
    {
        return 1U;           /* a muted node sends no pulse and does not leave sleep (as the built-in model's driver) */
    }
    if (u->ph == U_SLEEP)
    {
        u->ph = U_IDLE;
    }
    return 0U;
}

l_u8 lite_port_rx_count(l_u8 ifc)
{
    uart_t *u = of(ifc);

    /* data bytes received of the response asked for, at most n (the checksum is not counted: lite-core.md section 5) */
    return ((u != (uart_t *)0) && (u->ph == U_RXRESP)) ? ((u->rx_total > u->rxsize) ? u->rxsize : u->rx_total) : 0U;
}

/* ---- the critical-section pair: single-threaded model, so only the balance is kept (and counted) ---- */
static unsigned cs_depth;

l_u8 lite_cs_enter(void)
{
    cs_enters++;
    return (l_u8)(cs_depth++);
}

void lite_cs_leave(l_u8 saved)
{
    if (saved >= cs_depth)
    {
        printf("FAIL: unbalanced critical section\n");
    }
    cs_depth = saved;
}
