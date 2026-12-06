/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * seam_vbus.c - this review's own adapter of the lite seam over the virtual bus: a byte-level engine for each lite interface, sitting on
 * tests/bench/vbus.c as an external node (vbus_ext.h), implementing the operations of lite/include/lite_seam.h and delivering its events.
 * Written from lite_seam.h and spec/lite-core.md section 5 (and, for what the bus does, vbus.h, vbus_ext.h and the bench's own driver model in
 * vbus.c, so that both cores sit on driver models that behave alike on the wire). Independent of tests/lite (not read while this was written).
 * Review harness only (the lite core's review).
 *
 * Rules kept (spec section 5):
 *  - events in bus order, delivered at once from the bus callback (an engine on the same CPU); nothing predates an operation that forced the mode;
 *  - an operation never delivers an event; lite_event is never re-entered (checked: a recursive delivery ends the run with exit 3);
 *  - ACTIVITY: once per driver tick in which a byte, a break or a pulse edge was seen, in every mode but sleep, before that tick's lite_timeout_tick();
 *  - rx_count: data bytes received of the response asked for, at most n, 0 when none is awaited;
 *  - header() refused while a frame, the node's own wake-up pulse or anything scheduled on the bus is in progress; from sleep it works and the own break
 *    gives WAKEUP then BREAK_OK; a woken listener under the "lost" first-header model gets WAKEUP alone.
 * Where the spec leaves the engine's behaviour open the bench's built-in model is mirrored (a muted node's header and response are "accepted" and nothing
 * is sent; a break during the node's own response cuts it with no event; a byte does not wake a sleeping node; a pulse wakes it above VB_WAKE_DETECT_NS).
 *
 * Harness-check mutants ("deliberately wrong lite" adapters): -DHC_FLIP (first data byte of every response the node sends has bit 0 flipped),
 * -DHC_FLAG_LATE (RX_COMPLETED delivered at the next driver tick instead of at once), -DHC_TICK_EARLY (one extra lite_timeout_tick() every 64 ticks).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "vbus.h"
#include "vbus_ext.h"
#include "lite_seam.h"
#include "lite_api.h"

const l_ifc_handle g_lin_hardware_ifc[HARDWARE_INSTANCE_COUNT];
void lin_lld_timeout_service(l_ifc_handle ifc)
{
    (void)ifc;   /* never called: the tick hook below is registered */
}

enum { M_OFF = 0, M_SLEEP, M_IDLE, M_HDR, M_RX, M_TX, M_IGN };

typedef struct
{
    int used;
    unsigned ifc;
    unsigned hw;
    unsigned bus;
    l_u8 role;
    int mode;
    int hstage;          /* M_HDR: 0 the sync byte is next, 1 the PID */
    int hdr_tx;          /* this node is sending a header (its own bytes are read back) */
    l_u8 hdr_id;
    l_u8 id;             /* the frame after a good PID */
    l_u8 pid;
    vb_time_t t_pid_end;
    l_u8 n;              /* M_RX: data bytes expected */
    l_u8 got;            /* M_RX: data bytes received (at most n) */
    l_u8 rx[9];
    l_u8 tx[9];
    l_u8 txn;            /* M_TX: data bytes */
    l_u8 txsent;
    int act;             /* a byte or edge since the last driver tick */
    vb_time_t pulse_until;
#ifdef HC_FLAG_LATE
    int late;
    l_u8 late_id;
    l_u8 late_n;
    l_u8 late_d[8];
#endif
} node_t;

static node_t nodes[2];
static int in_event;
static unsigned long ticks;

static void deliver(node_t *nd, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    if (in_event)
    {
        printf("FAIL: lite_event re-entered (seam rule)\n");
        exit(3);
    }
    in_event = 1;
    lite_event((l_u8)nd->ifc, ev, id, n, data);
    in_event = 0;
}

static vb_time_t bt(unsigned n)
{
    return (vb_time_t)n * vb_ext_bit_ns();
}

static l_u8 pid_of(l_u8 id)
{
    l_u8 p0 = (l_u8)(((id >> 0) ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U);
    l_u8 p1 = (l_u8)((~((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5))) & 1U);
    return (l_u8)((id & 0x3FU) | (l_u8)(p0 << 6) | (l_u8)(p1 << 7));
}

static l_u8 cksum(const l_u8 *d, unsigned n, l_u8 pid)
{
    unsigned s = (((pid & 0x3FU) == 60U) || ((pid & 0x3FU) == 61U)) ? 0U : pid;
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        s += d[i];
        if (s > 255U)
        {
            s -= 255U;
        }
    }
    return (l_u8)(~s & 0xFFU);
}

static node_t *node_of(l_u8 ifc)
{
    return ((ifc < 2U) && nodes[ifc].used) ? &nodes[ifc] : (node_t *)0;
}

/* ---- the bus side ---------------------------------------------------------------------------------------------- */
static void on_break(void *ctx, vb_time_t t_start, vb_time_t t_end, int own)
{
    node_t *nd = (node_t *)ctx;

    (void)t_start;
    (void)t_end;
    if (nd->mode == M_OFF)
    {
        return;
    }
    if (nd->mode == M_SLEEP)
    {
        nd->mode = M_IDLE;
        nd->act = 1;
        deliver(nd, LITE_EV_WAKEUP, LITE_ID_NONE, 0U, 0);
        if (!own && (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST))
        {
            nd->mode = M_IGN;          /* woken by this break; its sync and PID are not delivered */
            return;
        }
    }
    nd->act = 1;
    if ((nd->mode == M_RX) && (nd->got > 0U))
    {
        nd->mode = M_IDLE;
        deliver(nd, LITE_EV_SHORT_RESPONSE, nd->id, 0U, 0);
    }
    if ((nd->mode == M_TX) && !own)
    {
        vb_ext_tx_cancel(nd->hw);     /* a new break cuts the node's own response (as the bench's model does: no event) */
    }
    if (!own)
    {
        nd->hdr_tx = 0;
    }
    nd->mode = M_HDR;
    nd->hstage = 0;
    deliver(nd, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, 0);
}

static void on_break_lost(void *ctx, vb_time_t t_start, vb_time_t t_end)
{
    node_t *nd = (node_t *)ctx;

    (void)t_start;
    (void)t_end;
    if ((nd->mode == M_OFF) || !nd->hdr_tx)
    {
        return;
    }
    vb_ext_tx_cancel(nd->hw);
    nd->hdr_tx = 0;
    if (nd->mode != M_SLEEP)
    {
        nd->mode = M_IDLE;
    }
    nd->act = 1;
    deliver(nd, LITE_EV_READBACK_ERROR, nd->hdr_id, 0U, 0);
}

static void header_byte(node_t *nd, vb_time_t t_end, l_u8 wire, int idx)
{
    if ((nd->hstage == 0) && (idx == 0))
    {
        if (wire == 0x55U)
        {
            nd->hstage = 1;
            deliver(nd, LITE_EV_SYNC_OK, LITE_ID_NONE, 0U, 0);
        }
        else
        {
            nd->mode = M_IDLE;
            deliver(nd, LITE_EV_SYNC_ERROR, LITE_ID_NONE, 0U, 0);
        }
    }
    else if ((nd->hstage == 1) && (idx == 1))
    {
        if (pid_of((l_u8)(wire & 0x3FU)) != wire)
        {
            nd->mode = M_IDLE;
            deliver(nd, LITE_EV_PID_ERROR, LITE_ID_NONE, 0U, 0);
        }
        else
        {
            nd->id = (l_u8)(wire & 0x3FU);
            nd->pid = wire;
            nd->t_pid_end = t_end;
            nd->mode = M_IGN;          /* no decision: the response is not this node's */
            deliver(nd, LITE_EV_PID_OK, nd->id, 0U, 0);
        }
    }
}

static void on_byte(void *ctx, vb_time_t t_end, l_u8 wire, unsigned flags, l_u8 sent, int own, int idx)
{
    node_t *nd = (node_t *)ctx;

    if ((nd->mode == M_OFF) || (nd->mode == M_SLEEP))
    {
        return;
    }
    nd->act = 1;
    if (own)
    {
        if (((flags & VB_EXT_DROPPED) != 0U) || (wire != sent))
        {
            l_u8 id = nd->hdr_tx ? nd->hdr_id : nd->id;

            vb_ext_tx_cancel(nd->hw);
            nd->hdr_tx = 0;
            nd->mode = M_IDLE;
            deliver(nd, LITE_EV_READBACK_ERROR, id, 0U, 0);
            return;
        }
        if (nd->hdr_tx && (idx <= 1))
        {
            if (idx == 1)
            {
                nd->hdr_tx = 0;
            }
            if (nd->mode == M_HDR)
            {
                header_byte(nd, t_end, wire, idx);
            }
            return;
        }
        if ((nd->mode == M_TX) && (idx >= 2))
        {
            nd->txsent++;
            if (nd->txsent == (l_u8)(nd->txn + 1U))
            {
                nd->mode = M_IDLE;
                deliver(nd, LITE_EV_TX_COMPLETED, nd->id, 0U, 0);
            }
        }
        return;
    }
    if ((flags & VB_EXT_FRAMING) != 0U)
    {
        if ((nd->mode == M_HDR) || (nd->mode == M_RX))
        {
            l_u8 id = (nd->mode == M_RX) ? nd->id : LITE_ID_NONE;

            nd->mode = M_IDLE;
            deliver(nd, LITE_EV_FRAME_ERROR, id, 0U, 0);
        }
        return;
    }
    if ((flags & VB_EXT_OVERRUN) != 0U)
    {
        if ((nd->mode == M_HDR) || (nd->mode == M_RX))
        {
            deliver(nd, LITE_EV_RX_OVERRUN, (nd->mode == M_RX) ? nd->id : LITE_ID_NONE, 0U, 0);   /* the byte is lost; the frame goes on */
        }
        return;
    }
    switch (nd->mode)
    {
        case M_HDR:
            header_byte(nd, t_end, wire, idx);
            break;
        case M_RX:
            if (idx < 2)
            {
                break;
            }
            if (nd->got < nd->n)
            {
                nd->rx[nd->got] = wire;
                nd->got++;
            }
            else
            {
                l_u8 want = cksum(nd->rx, nd->n, nd->pid);

                nd->mode = M_IDLE;
                if (wire == want)
                {
#ifdef HC_FLAG_LATE
                    nd->late = 1;
                    nd->late_id = nd->id;
                    nd->late_n = nd->n;
                    memcpy(nd->late_d, nd->rx, 8U);
#else
                    deliver(nd, LITE_EV_RX_COMPLETED, nd->id, nd->n, nd->rx);
#endif
                }
                else
                {
                    deliver(nd, LITE_EV_CHECKSUM_ERROR, nd->id, 0U, 0);
                }
            }
            break;
        default:
            break;    /* idle, ignoring, sending: activity only */
    }
}

static void on_pulse(void *ctx, vb_time_t t_end, vb_time_t len_ns)
{
    node_t *nd = (node_t *)ctx;

    (void)t_end;
    if (nd->mode == M_OFF)
    {
        return;
    }
    if (nd->mode == M_SLEEP)
    {
        if (len_ns > VB_WAKE_DETECT_NS)
        {
            nd->mode = M_IDLE;
            nd->act = 1;
            deliver(nd, LITE_EV_WAKEUP, LITE_ID_NONE, 0U, 0);
        }
        return;
    }
    nd->act = 1;
}

static void tick_hook(vb_time_t now)
{
    unsigned i;

    (void)now;
    ticks++;
    for (i = 0U; i < 2U; i++)
    {
        node_t *nd = &nodes[i];

        if (!nd->used || (nd->mode == M_OFF))
        {
            continue;
        }
#ifdef HC_FLAG_LATE
        if (nd->late)
        {
            nd->late = 0;
            deliver(nd, LITE_EV_RX_COMPLETED, nd->late_id, nd->late_n, nd->late_d);
        }
#endif
        if ((nd->mode != M_SLEEP) && nd->act)
        {
            deliver(nd, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, 0);
        }
        nd->act = 0;
    }
    lite_timeout_tick();
#ifdef HC_TICK_EARLY
    if ((ticks % 64UL) == 0UL)
    {
        lite_timeout_tick();
    }
#endif
}

static const vb_ext_ops_t ops = { on_break, on_break_lost, on_byte, on_pulse };

/* ---- the operations ---------------------------------------------------------------------------------------------- */
l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
    node_t *nd;
    int bus;

    if ((ifc >= 2U) || (baud != 19200U))
    {
        return 1U;
    }
    bus = vb_ext_bus_of(hw);
    if (bus < 0)
    {
        return 1U;
    }
    nd = &nodes[ifc];
    if (nd->used && (nd->hw == hw))
    {
        vb_ext_tx_cancel(hw);
    }
    memset(nd, 0, sizeof(*nd));
    nd->used = 1;
    nd->ifc = ifc;
    nd->hw = hw;
    nd->bus = (unsigned)bus;
    nd->role = role;
    nd->mode = M_IDLE;
    vb_ext_register(hw, &ops, nd);
    vb_ext_set_tick_hook(tick_hook);
    return 0U;
}

l_u8 lite_port_deinit(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    if (nd == 0)
    {
        return 1U;
    }
    vb_ext_tx_cancel(nd->hw);
    nd->mode = M_OFF;
    return 0U;
}

l_u8 lite_port_header(l_u8 ifc, l_u8 id)
{
    node_t *nd = node_of(ifc);
    vb_time_t now = vb_now_ns();
    unsigned brk;

    if ((nd == 0) || ((nd->mode != M_IDLE) && (nd->mode != M_SLEEP) && (nd->mode != M_IGN)) || nd->hdr_tx)
    {
        return 1U;
    }
    if ((now < vb_ext_busy_until_ns(nd->bus)) || (now < nd->pulse_until))
    {
        return 1U;
    }
    if (vb_ext_is_muted(nd->hw))
    {
        return 0U;                   /* as the bench's model: accepted, nothing on the bus */
    }
    brk = vb_ext_break_bits() + 1U;
    nd->hdr_tx = 1;
    nd->hdr_id = (l_u8)(id & 0x3FU);
    if (nd->mode == M_IGN)
    {
        nd->mode = M_IDLE;
    }
    (void)vb_ext_tx_break(nd->hw, now);
    (void)vb_ext_tx_byte(nd->hw, now + bt(brk + 10U), 0x55U);
    (void)vb_ext_tx_byte(nd->hw, now + bt(brk + 20U), pid_of(nd->hdr_id));
    return 0U;
}

l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    node_t *nd = node_of(ifc);
    unsigned k;
    unsigned sp;

    if ((nd == 0) || (n < 1U) || (n > 8U) || (data == 0))
    {
        return 1U;
    }
    memcpy(nd->tx, data, n);
#ifdef HC_FLIP
    nd->tx[0] = (l_u8)(nd->tx[0] ^ 1U);
#endif
    nd->tx[n] = cksum(nd->tx, n, nd->pid);
    nd->txn = n;
    nd->txsent = 0U;
    if (vb_ext_is_muted(nd->hw))
    {
        nd->mode = M_IDLE;           /* as the bench's model: accepted, nothing sent, no completion */
        return 0U;
    }
    nd->mode = M_TX;
    sp = vb_ext_response_space_bits();
    for (k = 0U; k <= n; k++)
    {
        (void)vb_ext_tx_byte(nd->hw, nd->t_pid_end + bt(sp + (10U * (k + 1U))), nd->tx[k]);
    }
    return 0U;
}

l_u8 lite_port_receive(l_u8 ifc, l_u8 n)
{
    node_t *nd = node_of(ifc);

    if ((nd == 0) || (n < 1U) || (n > 8U))
    {
        return 1U;
    }
    nd->mode = M_RX;
    nd->n = n;
    nd->got = 0U;
    return 0U;
}

l_u8 lite_port_ignore(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    if (nd == 0)
    {
        return 1U;
    }
    nd->mode = M_IGN;
    return 0U;
}

static l_u8 to_idle(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    if (nd == 0)
    {
        return 1U;
    }
    if (nd->mode != M_SLEEP)
    {
        vb_ext_tx_cancel(nd->hw);
        nd->hdr_tx = 0;
        nd->mode = M_IDLE;
    }
    return 0U;
}

l_u8 lite_port_abort(l_u8 ifc)
{
    return to_idle(ifc);
}

l_u8 lite_port_idle(l_u8 ifc)
{
    return to_idle(ifc);
}

l_u8 lite_port_sleep(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    if (nd == 0)
    {
        return 1U;
    }
    vb_ext_tx_cancel(nd->hw);
    nd->hdr_tx = 0;
    nd->mode = M_SLEEP;
    nd->act = 0;
    return 0U;
}

l_u8 lite_port_wake_pulse(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    if (nd == 0)
    {
        return 1U;
    }
    if (vb_ext_tx_pulse(nd->hw, VB_WAKE_SEND_NS) == 0)
    {
        nd->pulse_until = vb_now_ns() + VB_WAKE_SEND_NS;
    }
    if (nd->mode == M_SLEEP)
    {
        nd->mode = M_IDLE;
    }
    return 0U;
}

l_u8 lite_port_rx_count(l_u8 ifc)
{
    node_t *nd = node_of(ifc);

    return ((nd != 0) && (nd->mode == M_RX)) ? nd->got : 0U;
}

l_u8 lite_cs_enter(void)
{
    return 0U;       /* the host has no interrupts: the three contexts are serialised by the bus model's event loop */
}

void lite_cs_leave(l_u8 saved)
{
    (void)saved;
}

/* the executor's observation of the adapter (not part of the seam) */
int seam_vbus_mode(unsigned ifc)
{
    return (ifc < 2U) ? nodes[ifc].mode : -1;
}
