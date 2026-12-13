/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * vbus.c - virtual LIN bus and LIN_DRV_* driver model; see vbus.h.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lin_common_api.h"
#include "vbus.h"
#include "vbus_ext.h"

#define MAX_PORTS 4U
#define PSEUDO_PORT 7
#define MAX_EVENTS 16384U
#define MAX_FAULTS VB_MAX_FAULTS
#define MAX_SCRIPTS 16U
#define VB_OK ((lin_status_t)STATUS_SUCCESS) /* the SDK's success value; lin.c compares against STATUS_SUCCESS */
#define INF_NS (~0ULL)

typedef enum { EV_BREAK, EV_BYTE, EV_WAKE, EV_EXT } ev_type_t;

typedef struct
{
    vb_time_t t;
    unsigned long seq;
    ev_type_t type;
    unsigned bus;
    int port;
    l_u8 val;
    unsigned gen;
    int alive;
    int hdr_byte; /* a header byte sent by a commander (read-back applies) */
    vb_time_t len_ns; /* EV_WAKE: how long the dominant pulse lasted (it is delivered at its rising edge) */
    vb_ext_fn fn;     /* EV_EXT: a callback of an external node (vbus_ext.h) */
    void *ctx;
    unsigned xa;
    unsigned long long xb;
} ev_t;

typedef enum { PH_IDLE, PH_SLEEP, PH_SYNC, PH_PID, PH_AWAIT, PH_RXRESP, PH_TXRESP } phase_t;

typedef struct
{
    int attached;
    unsigned bus;
    lin_state_t *st;
    lin_user_config_t *cfg;
    lin_user_config_t cfg_at_init; /* LP-11.12: the configuration as LIN_DRV_Init got it; a write through the pointer is a failure (cfg_unchanged) */
    lin_callback_t cb;
    int mute;
    int armed;           /* a timeout counter has been set for the transfer in progress */
    phase_t phase;
    l_u8 id;
    l_u8 pid;
    int hdr_active;      /* this node is sending a header and reads its bytes back */
    l_u8 hdr_id;
    l_u8 *rxbuf;
    l_u8 rxsize;
    l_u8 rxcnt;          /* data bytes received */
    l_u8 rx_total;       /* data + checksum bytes received */
    l_u8 txbytes[9];
    l_u8 txsize;         /* data bytes */
    l_u8 txsent;         /* bytes whose slot has ended */
    unsigned gen;
    vb_events_t ev;
    const vb_ext_ops_t *ext; /* an external node (a UART model with a port's engine on top) sits on this instance: the bus calls it instead of the driver model below */
    void *ext_ctx;
} vport_t;

typedef struct
{
    vb_time_t busy_until;         /* end of the latest header, response or pulse scheduled so far (a cancelled transmission still counts: the bus-busy rule) */
    vb_time_t last_edge;          /* end of the last byte, break or pulse that was delivered on this bus (vb_last_transition_ns) */
    unsigned long frame_no;       /* breaks seen so far */
    unsigned long cur_fno;
    int in_frame;
    int byte_idx;                 /* wire bytes since the break */
    int id_known;
    l_u8 cur_id;
    long cur_log;
} vbus_t;

typedef struct
{
    int used;
    unsigned bus;
    l_u8 id;
    l_u8 len;
    l_u8 data[8];
} script_t;

static ev_t events[MAX_EVENTS];
static unsigned long ev_seq;
static vport_t ports[MAX_PORTS];
static vbus_t buses[VB_MAX_BUSES];
static vb_fault_t faults[MAX_FAULTS];
static script_t scripts[MAX_SCRIPTS];
static vb_frame_t flog[VB_MAX_FRAMES_LOG];
static unsigned long flog_n;
static vb_time_t now_ns;
static unsigned response_space_bits = VB_RESPONSE_SPACE_BITS;
static unsigned break_bits = 13U;    /* dominant bits of the break (13 in the standard); the delimiter adds one */
static int baud_adjust_events;       /* raise LIN_BAUDRATE_ADJUSTED after every sync byte (an autobaud driver does) */
static unsigned long fault_hits[MAX_FAULTS];
static int first_header_processed;   /* a node woken by a break takes (1) or loses (0, the default) that header */
static vb_time_t next_timeout_ns;
static unsigned ev_hi;               /* events[] above this index are all dead: the scans stop here (a speed-up only) */
static void (*ext_tick_hook)(vb_time_t now);
static void (*ext_reset_hook)(void);
static struct
{
    int used;
    l_ifc_handle ifc;
    vb_time_t period_ns;
    vb_time_t next_ns;
} sch[2];

/* ---- helpers ------------------------------------------------------------------------------------------------- */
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

/* Enhanced checksum (PID included) for ids 0..59, classic for the diagnostic ids 60 and 61 (LIN 2.2A 2.3.1.5). Ids 62 and 63 are reserved
   (LIN 2.2A 2.3.3.5): nothing in the model sends a response with them, so no rule for them is needed. */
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

#ifndef VB_EXTERNAL_DRIVER
l_u8 LIN_ProcessParity(l_u8 PID, l_u8 typeAction)
{
    l_u8 made = parity_pid(PID);

    if (typeAction == CHECK_PARITY)
    {
        return (made == PID) ? (l_u8)(PID & 0x3FU) : (l_u8)0xFFU;
    }
    return made;
}

l_u8 LIN_MakeChecksumByte(const l_u8 *buffer, l_u8 sizeBuffer, l_u8 PID)
{
    return checksum(buffer, sizeBuffer, PID);
}
#endif /* VB_EXTERNAL_DRIVER */

static void set_phase(vport_t *p, phase_t ph)
{
    p->phase = ph;
    if (p->st == NULL)
    {
        return;
    }
    switch (ph)
    {
        case PH_SLEEP: p->st->currentNodeState = LIN_NODE_STATE_SLEEP_MODE; break;
        case PH_SYNC: p->st->currentNodeState = LIN_NODE_STATE_RECV_SYNC; break;
        case PH_PID:
        case PH_AWAIT: p->st->currentNodeState = LIN_NODE_STATE_RECV_PID; break;
        case PH_RXRESP: p->st->currentNodeState = LIN_NODE_STATE_RECV_DATA; break;
        case PH_TXRESP: p->st->currentNodeState = LIN_NODE_STATE_SEND_DATA; break;
        case PH_IDLE:
        default: p->st->currentNodeState = LIN_NODE_STATE_IDLE; break;
    }
}

/* A byte received while the node is idle (LP-11.9): LIN_NO_EVENT without the timeout flag, the event "nothing to do but restart the idle count" (the core
   does nothing else with it; a commander does not count it as bus activity, patch 0006; the S12X port raises the same event, once per tick that saw a byte).
   It is counted apart (vb_events_t.idle_bytes), so that count[LIN_NO_EVENT] keeps meaning what the scenarios use it for: the timer service's timeouts. */
static void emit_idle_byte(unsigned hw, l_u8 id)
{
    vport_t *p = &ports[hw];

    p->ev.idle_bytes++;
    p->ev.idle_byte_last_ns = now_ns;
    if ((p->st != NULL) && (p->cb != NULL))
    {
        p->st->timeoutCounterFlag = false;
        p->st->currentEventId = LIN_NO_EVENT;
        p->st->currentId = id;
        p->cb(hw, p->st);
    }
}

static void emit(unsigned hw, lin_event_id_t ev, l_u8 id)
{
    vport_t *p = &ports[hw];

    p->ev.count[ev]++;
    p->ev.last_ns[ev] = now_ns;
    if ((p->st != NULL) && (p->cb != NULL))
    {
        p->st->currentEventId = ev;
        p->st->currentId = id;
        p->cb(hw, p->st);
    }
}

static void push(ev_type_t type, unsigned bus, int port, l_u8 val, vb_time_t t, unsigned gen, int hdr)
{
    unsigned i;

    for (i = 0U; i < MAX_EVENTS; i++)
    {
        if (!events[i].alive)
        {
            events[i].alive = 1;
            events[i].type = type;
            events[i].bus = bus;
            events[i].port = port;
            events[i].val = val;
            events[i].t = t;
            events[i].seq = ev_seq++;
            events[i].gen = gen;
            events[i].hdr_byte = hdr;
            events[i].len_ns = 0ULL;
            events[i].fn = NULL;
            events[i].ctx = NULL;
            events[i].xa = 0U;
            events[i].xb = 0ULL;
            if (i + 1U > ev_hi)
            {
                ev_hi = i + 1U;
            }
            return;
        }
    }
}

/* A dominant pulse of len_ns ending (rising edge) at t_end. */
static void push_pulse(unsigned bus, int port, vb_time_t t_end, vb_time_t len_ns)
{
    unsigned i;

    push(EV_WAKE, bus, port, 0U, t_end, 0U, 0);
    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive && (events[i].type == EV_WAKE) && (events[i].seq == ev_seq - 1UL))
        {
            events[i].len_ns = len_ns;
            return;
        }
    }
}

static int pop_next(ev_t *out, vb_time_t *when)
{
    unsigned best = MAX_EVENTS;
    unsigned i;

    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive &&
            ((best == MAX_EVENTS) || (events[i].t < events[best].t) ||
             ((events[i].t == events[best].t) && (events[i].seq < events[best].seq))))
        {
            best = i;
        }
    }
    if (best == MAX_EVENTS)
    {
        return 0;
    }
    *out = events[best];
    *when = events[best].t;
    events[best].alive = 0;
    while ((ev_hi > 0U) && !events[ev_hi - 1U].alive)
    {
        ev_hi--;
    }
    return 1;
}

static vb_time_t peek_next(void)
{
    vb_time_t t = INF_NS;
    unsigned i;

    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive && (events[i].t < t))
        {
            t = events[i].t;
        }
    }
    return t;
}

/* ---- faults -------------------------------------------------------------------------------------------------- */
static int fault_matches(const vb_fault_t *f, unsigned bus, unsigned long fno, int id_known, l_u8 id, int idx)
{
    if (f->remaining == 0)
    {
        return 0;
    }
    if ((unsigned)f->bus != bus)
    {
        return 0;
    }
    if ((f->frame_no >= 0) && ((unsigned long)f->frame_no != fno))
    {
        return 0;
    }
    if ((f->id >= 0) && (!id_known || ((l_u8)f->id != id)))
    {
        return 0;
    }
    return f->byte_index == idx;
}

static int fault_hits_listener(const vb_fault_t *f, int hw)
{
    return (f->listeners == 0xFFFFFFFFU) || ((hw >= 0) && ((f->listeners >> hw) & 1U));
}

/* ---- log ----------------------------------------------------------------------------------------------------- */
static void log_begin(unsigned bus, unsigned long fno, vb_time_t t_break)
{
    vbus_t *b = &buses[bus];

    b->cur_log = -1;
    if (flog_n < VB_MAX_FRAMES_LOG)
    {
        vb_frame_t *e = &flog[flog_n];
        memset(e, 0, sizeof(*e));
        e->bus = bus;
        e->frame_no = fno;
        e->break_start_ns = t_break;
        e->id = 0xFFU;
        b->cur_log = (long)flog_n;
        flog_n++;
    }
}

static void log_byte(unsigned bus, int idx, l_u8 wire)
{
    vbus_t *b = &buses[bus];

    if (b->cur_log < 0)
    {
        return;
    }
    if (idx == 1)
    {
        flog[b->cur_log].pid = wire;
        if (parity_pid((l_u8)(wire & 0x3FU)) == wire)
        {
            flog[b->cur_log].id = (l_u8)(wire & 0x3FU);
        }
    }
    else if ((idx >= 2) && ((idx - 2) < 9))
    {
        flog[b->cur_log].bytes[idx - 2] = wire;
        flog[b->cur_log].nbytes = (l_u8)(idx - 1);
    }
}

/* ---- transmit scheduling ------------------------------------------------------------------------------------- */
static void schedule_response(unsigned bus, int port, unsigned gen, vb_time_t t_pid_end, const l_u8 *bytes, unsigned n)
{
    unsigned k;

    for (k = 0U; k < n; k++)
    {
        push(EV_BYTE, bus, port, bytes[k], t_pid_end + bits(response_space_bits + (10U * (k + 1U))), gen, 0);
    }
    if (buses[bus].busy_until < t_pid_end + bits(response_space_bits + (10U * n)))
    {
        buses[bus].busy_until = t_pid_end + bits(response_space_bits + (10U * n));
    }
}

static void schedule_header(unsigned bus, int port, unsigned gen, vb_time_t t0, l_u8 id)
{
    unsigned brk = break_bits + 1U;                       /* break and delimiter, in bit times */

    push(EV_BREAK, bus, port, 0, t0 + bits(brk), gen, 1);
    push(EV_BYTE, bus, port, 0x55U, t0 + bits(brk + 10U), gen, 1);
    push(EV_BYTE, bus, port, parity_pid(id), t0 + bits(brk + 20U), gen, 1);
    if (buses[bus].busy_until < t0 + bits(brk + 20U))
    {
        buses[bus].busy_until = t0 + bits(brk + 20U);
    }
}

void vb_script_responder(unsigned bus, l_u8 id, const l_u8 *data, l_u8 len)
{
    unsigned i;

    for (i = 0U; i < MAX_SCRIPTS; i++)
    {
        if (!scripts[i].used)
        {
            scripts[i].used = 1;
            scripts[i].bus = bus;
            scripts[i].id = id;
            scripts[i].len = len;
            memcpy(scripts[i].data, data, len);
            return;
        }
    }
}

void vb_script_frame(unsigned bus, unsigned long after_us, l_u8 id, const l_u8 *data, l_u8 len)
{
    vb_time_t t0 = now_ns + ((vb_time_t)after_us * 1000ULL);
    l_u8 bytes[9];

    schedule_header(bus, PSEUDO_PORT, 0U, t0, id);
    if (len)
    {
        memcpy(bytes, data, len);
        bytes[len] = checksum(data, len, parity_pid(id));
        schedule_response(bus, PSEUDO_PORT, 0U, t0 + bits(break_bits + 21U), bytes, (unsigned)len + 1U);
    }
}

/* ---- delivery ------------------------------------------------------------------------------------------------ */
static void listener_byte(unsigned hw, l_u8 v, int idx)
{
    vport_t *p = &ports[hw];

    /* PH_SYNC and PH_PID: a UART-based driver takes the first byte it receives after the break as the sync field, and the next as the PID, whatever their place in
       the frame on the wire (RV-LC-40, RV-LC-38). Before, a node whose sync or PID was lost waited for byte 0 or 1 of a frame for ever, ignoring every byte that came:
       no event for them, and a commander stuck there refused every header after it. */
    switch (p->phase)
    {
        case PH_SYNC:
            if (v == 0x55U)
            {
                set_phase(p, PH_PID);
                emit(hw, LIN_SYNC_OK, 0U);
                if (baud_adjust_events)
                {
                    emit(hw, LIN_BAUDRATE_ADJUSTED, 0U);
                }
            }
            else
            {
                set_phase(p, PH_IDLE);
                emit(hw, LIN_SYNC_ERROR, 0U);
            }
            break;
        case PH_PID:
            if (parity_pid((l_u8)(v & 0x3FU)) != v)
            {
                set_phase(p, PH_IDLE);
                emit(hw, LIN_PID_ERROR, (l_u8)(v & 0x3FU));
            }
            else
            {
                p->id = (l_u8)(v & 0x3FU);
                p->pid = v;
                set_phase(p, PH_AWAIT);
                emit(hw, LIN_PID_OK, p->id);
                if (p->phase == PH_AWAIT)
                {
                    set_phase(p, PH_IDLE); /* the core made no call: no response expected */
                }
            }
            break;
        case PH_RXRESP:
            if (idx >= 2)
            {
                p->rx_total++;
                if (p->rxcnt < p->rxsize)
                {
                    p->rxbuf[p->rxcnt] = v;
                    p->rxcnt++;
                    /* LP-11.9, RV-B-15: every data byte of a response the node receives is an event too, the same one as for a byte received while idle (counted
                       in idle_bytes). The last byte, the checksum, is reported by its own event below. Before RV-B-15 only that last event existed: the core's
                       response timeout hid the gap by restarting the idle count after the last byte, and with core patch 0008 (a timeout no longer restarts it) a
                       responder whose frame was cut off after some data bytes slept a few milliseconds short of 4 s from the last transition. */
                    emit_idle_byte(hw, p->id);
                }
                else
                {
                    l_u8 want = checksum(p->rxbuf, p->rxsize, p->pid);
                    set_phase(p, PH_IDLE);
                    emit(hw, (v == want) ? LIN_RX_COMPLETED : LIN_CHECKSUM_ERROR, p->id);
                }
            }
            break;
        case PH_IDLE:
            /* LP-11.9 (the profile's rule for every port): while the node is awake and idle, EVERY byte it receives is an event, so that the core's idle
               count restarts at the last transition of the bus: the response bytes of a frame the core answered IGNORE for (the node takes no part in it),
               the rest of a frame abandoned after an error. RV-F-29: until then the model reported nothing after an ignored PID, and a responder
               slept up to the length of that response before 4 s from the last transition. */
            emit_idle_byte(hw, p->id);
            break;
        case PH_SLEEP:
        case PH_AWAIT:
        case PH_TXRESP:
        default:
            break;
    }
}

static void do_script_responses(unsigned bus, l_u8 id, vb_time_t t_pid_end)
{
    unsigned i;
    l_u8 bytes[9];

    for (i = 0U; i < MAX_SCRIPTS; i++)
    {
        if (scripts[i].used && (scripts[i].bus == bus) && (scripts[i].id == id))
        {
            memcpy(bytes, scripts[i].data, scripts[i].len);
            bytes[scripts[i].len] = checksum(scripts[i].data, scripts[i].len, parity_pid(id));
            schedule_response(bus, PSEUDO_PORT, 0U, t_pid_end, bytes, (unsigned)scripts[i].len + 1U);
            return;
        }
    }
}

static void deliver_break(const ev_t *e)
{
    vbus_t *b = &buses[e->bus];
    unsigned long fno = b->frame_no;
    int suppressed = 0;
    unsigned i;
    unsigned hw;

    for (i = 0U; i < MAX_FAULTS; i++)
    {
        if (faults[i].remaining != 0 && fault_matches(&faults[i], e->bus, fno, 0, 0U, -1))
        {
            suppressed = 1;
            if (faults[i].remaining > 0)
            {
                faults[i].remaining--;
            }
        }
    }
    if (e->t > b->last_edge)
    {
        b->last_edge = e->t;
    }
    b->frame_no++;
    b->cur_fno = fno;
    b->in_frame = 1;
    b->byte_idx = 0;
    b->id_known = 0;
    log_begin(e->bus, fno, e->t - bits(break_bits + 1U));
    if (suppressed && (e->port >= 0) && (e->port < (int)MAX_PORTS) && (ports[e->port].ext != NULL) && (ports[e->port].gen == e->gen))
    {
        /* an external node sent this break and the bus did not carry it: its bit-error detector reports it */
        ports[e->port].ext->on_break_lost(ports[e->port].ext_ctx, e->t - bits(break_bits + 1U), e->t);
        b->in_frame = 0;
        return;
    }
    if (suppressed)
    {
        b->in_frame = 0;
        if ((e->port >= 0) && (e->port < (int)MAX_PORTS) && ports[e->port].hdr_active && (ports[e->port].gen == e->gen))
        {
            vport_t *tx = &ports[e->port];
            tx->gen++;
            tx->hdr_active = 0;
            set_phase(tx, PH_IDLE);
            emit((unsigned)e->port, LIN_READBACK_ERROR, tx->hdr_id);
        }
        return;
    }
    for (hw = 0U; hw < MAX_PORTS; hw++)
    {
        vport_t *p = &ports[hw];
        if (p->attached && (p->bus == e->bus) && (p->ext != NULL))
        {
            p->ext->on_break(p->ext_ctx, e->t - bits(break_bits + 1U), e->t, ((int)hw == e->port) && (p->gen == e->gen));
            continue;
        }
        if (!p->attached || (p->bus != e->bus) || (p->st == NULL))
        {
            continue;
        }
        if (p->phase == PH_SLEEP)
        {
            /* the sender of this very header is not a listener that missed it: it is sending (LP-11.6) */
            int own = ((int)hw == e->port) && p->hdr_active;

            set_phase(p, PH_IDLE);
            emit(hw, LIN_WAKEUP_SIGNAL, 0U);
            if (!own && !first_header_processed)
            {
                continue; /* woken by this break, but the header is lost (ISO 17987-2 5.3.2 allows it); sync and PID find it idle */
            }
        }
        if ((p->phase == PH_RXRESP) && (p->rx_total > 0U))
        {
            /* a new header while a response was only partly received: the last response was too short (ISO 17987-3 5.4.3.3) */
            l_u8 short_id = p->id;

            set_phase(p, PH_IDLE);
            emit(hw, LIN_LAST_RESPONSE_SHORT_ERROR, short_id);
        }
        if ((p->phase == PH_TXRESP) || (p->phase == PH_RXRESP))
        {
            p->gen++; /* a new break cuts any transfer short */
        }
        set_phase(p, PH_SYNC);
        emit(hw, LIN_RECV_BREAK_FIELD_OK, 0U);
    }
}

static void deliver_byte(unsigned bus, vb_time_t t, l_u8 wire, const ev_t *txs, unsigned ntx)
{
    vbus_t *b = &buses[bus];
    int idx = b->byte_idx++;
    unsigned hw;
    unsigned i;
    int fault_used[MAX_FAULTS];

    memset(fault_used, 0, sizeof(fault_used));
    log_byte(bus, idx, wire);
    if (t > b->last_edge)
    {
        b->last_edge = t;
    }
    if ((idx == 1) && (parity_pid((l_u8)(wire & 0x3FU)) == wire))
    {
        b->cur_id = (l_u8)(wire & 0x3FU);
        b->id_known = 1;
    }
    for (hw = 0U; hw < MAX_PORTS; hw++)
    {
        vport_t *p = &ports[hw];
        l_u8 seen = wire;
        int dropped = 0;
        int is_tx = 0;
        int framing = 0;
        int overrun = 0;
        l_u8 sent = 0U;

        if (!p->attached || (p->bus != bus) || ((p->st == NULL) && (p->ext == NULL)))
        {
            continue;
        }
        for (i = 0U; i < MAX_FAULTS; i++)
        {
            if (fault_matches(&faults[i], bus, b->cur_fno, b->id_known, b->cur_id, idx) &&
                fault_hits_listener(&faults[i], (int)hw))
            {
                seen = (l_u8)((seen ^ faults[i].xor_mask) & faults[i].and_mask);
                if (faults[i].drop == VB_FAULT_FRAMING)
                {
                    framing = 1;
                }
                else if (faults[i].drop == VB_FAULT_OVERRUN)
                {
                    overrun = 1;
                }
                else if (faults[i].drop)
                {
                    dropped = 1;
                }
                fault_used[i] = 1;
                fault_hits[i]++;
            }
        }
        for (i = 0U; i < ntx; i++)
        {
            if (txs[i].port == (int)hw)
            {
                is_tx = 1;
                sent = txs[i].val;
            }
        }
        if (p->ext != NULL)
        {
            /* an external node (a UART model): what the bus delivered, the faults applied for it, and what it sent in this slot */
            unsigned xf = (framing ? VB_EXT_FRAMING : 0U) | (overrun ? VB_EXT_OVERRUN : 0U) | ((dropped && is_tx) ? VB_EXT_DROPPED : 0U);

            if (!(dropped && !is_tx))
            {
                p->ext->on_byte(p->ext_ctx, t, seen, xf, sent, is_tx, idx);
            }
            continue;
        }
        if (is_tx)
        {
            if (dropped || (seen != sent))
            {
                /* read-back mismatch: stop driving the bus and tell the core */
                l_u8 id = (p->hdr_active) ? p->hdr_id : p->id;
                p->gen++;
                p->hdr_active = 0;
                set_phase(p, PH_IDLE);
                emit(hw, LIN_READBACK_ERROR, id);
                continue;
            }
            if (!p->hdr_active)
            {
                /* response byte of a publisher: progress, nothing to receive */
                p->txsent++;
                if (p->txsent == (l_u8)(p->txsize + 1U))
                {
                    set_phase(p, PH_IDLE);
                    emit(hw, LIN_TX_COMPLETED, p->id);
                }
                continue;
            }
            if (idx == 1)
            {
                p->hdr_active = 0;
            }
        }
        if (!is_tx && (framing || overrun))
        {
            l_u8 eid = (idx >= 2) ? p->id : 0U;

            if (framing)
            {
                /* a bad stop bit: the UART reports a framing error and the driver abandons the frame */
                if ((p->phase != PH_SLEEP) && (p->phase != PH_IDLE))
                {
                    set_phase(p, PH_IDLE);
                }
                emit(hw, LIN_FRAME_ERROR, eid);
            }
            else
            {
                emit(hw, LIN_RX_OVERRUN, eid);           /* the byte is lost, the frame goes on without it */
            }
            continue;
        }
        if (!dropped)
        {
            listener_byte(hw, seen, idx);
        }
    }
    for (i = 0U; i < MAX_FAULTS; i++)
    {
        if (fault_used[i] && (faults[i].remaining > 0))
        {
            faults[i].remaining--;
        }
    }
    if (idx == 1)
    {
        if (b->id_known)
        {
            do_script_responses(bus, b->cur_id, t);
        }
    }
}

static void process_event(const ev_t *first, vb_time_t t)
{
    ev_t group[MAX_PORTS + 2U];
    unsigned n = 0U;
    unsigned i;
    l_u8 wire = 0xFFU;

    if (first->type == EV_BREAK)
    {
        if ((first->port < 0) || (first->port >= (int)MAX_PORTS) || (ports[first->port].gen == first->gen) ||
            (first->port == PSEUDO_PORT))
        {
            deliver_break(first);
        }
        return;
    }
    if (first->type == EV_EXT)
    {
        first->fn(first->ctx, first->xa, first->xb);
        return;
    }
    if (first->type == EV_WAKE)
    {
        unsigned hw;

        if (t > buses[first->bus].last_edge)
        {
            buses[first->bus].last_edge = t;
        }
        for (hw = 0U; hw < MAX_PORTS; hw++)
        {
            vport_t *p = &ports[hw];
            if (p->attached && (p->bus == first->bus) && (p->ext != NULL))
            {
                p->ext->on_pulse(p->ext_ctx, t, first->len_ns);
                continue;
            }
            if ((first->len_ns > VB_WAKE_DETECT_NS) && p->attached && (p->bus == first->bus) && (p->st != NULL) &&
                (p->phase == PH_SLEEP))
            {
                set_phase(p, PH_IDLE);
                emit(hw, LIN_WAKEUP_SIGNAL, 0U);
            }
        }
        return;
    }
    /* EV_BYTE: gather every driver sending in this slot on this bus (wired AND) */
    if ((first->port == PSEUDO_PORT) || (first->port < 0) || (first->port >= (int)MAX_PORTS) ||
        (ports[first->port].gen == first->gen))
    {
        group[n++] = *first;
    }
    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive && (events[i].type == EV_BYTE) && (events[i].bus == first->bus) && (events[i].t == t))
        {
            if ((events[i].port == PSEUDO_PORT) || (events[i].port < 0) || (events[i].port >= (int)MAX_PORTS) ||
                (ports[events[i].port].gen == events[i].gen))
            {
                if (n < MAX_PORTS + 2U)
                {
                    group[n++] = events[i];
                }
            }
            events[i].alive = 0;
        }
    }
    if (n == 0U)
    {
        return;
    }
    for (i = 0U; i < n; i++)
    {
        wire = (l_u8)(wire & group[i].val);
    }
    deliver_byte(first->bus, t, wire, group, n);
}

/* ---- public control ------------------------------------------------------------------------------------------ */
void vb_reset(void)
{
    memset(events, 0, sizeof(events));
    ev_hi = 0U;
    memset(ports, 0, sizeof(ports));
    memset(buses, 0, sizeof(buses));
    memset(faults, 0, sizeof(faults));
    memset(scripts, 0, sizeof(scripts));
    memset(flog, 0, sizeof(flog));
    memset(sch, 0, sizeof(sch));
    flog_n = 0UL;
    ev_seq = 0UL;
    now_ns = 0ULL;
    response_space_bits = VB_RESPONSE_SPACE_BITS;
    first_header_processed = 0;
    break_bits = 13U;
    {
        const char *bb = getenv("VB_BREAK_BITS");          /* the bus's break length for a whole run (a node that sends a longer break: the S12 SCI's 14-bit option) */

        if ((bb != NULL) && (bb[0] != '\0'))
        {
            vb_set_break_bits((unsigned)strtoul(bb, NULL, 10));
        }
    }
    baud_adjust_events = 0;
    memset(fault_hits, 0, sizeof(fault_hits));
    {
        const char *mode = getenv("VB_FIRST_HEADER");

        if ((mode != NULL) && (mode[0] != '\0'))
        {
            if (strcmp(mode, "processed") == 0)
            {
                first_header_processed = 1;
            }
            else if (strcmp(mode, "lost") != 0)
            {
                printf("VB_FIRST_HEADER must be 'processed' or 'lost', not '%s'\n", mode);
                exit(2);
            }
        }
    }
    next_timeout_ns = (vb_time_t)TIME_OUT_UNIT_US * 1000ULL;
    if (ext_reset_hook != NULL)
    {
        ext_reset_hook();
    }
}

void vb_set_first_header_after_wake(int mode)
{
    first_header_processed = (mode == VB_FIRST_HEADER_PROCESSED) ? 1 : 0;
}

int vb_first_header_after_wake(void)
{
    return first_header_processed ? VB_FIRST_HEADER_PROCESSED : VB_FIRST_HEADER_LOST;
}

/* Whether a scheduled byte or break will still reach the bus: the same test process_event applies when the event comes due (a transmission that a read-back
   error, a new break or an abort has cancelled has a newer generation than its events, and they die unseen). */
static int ev_is_live(const ev_t *e)
{
    return (e->port == PSEUDO_PORT) || (e->port < 0) || (e->port >= (int)MAX_PORTS) || (ports[e->port].gen == e->gen);
}

/* The last transition of the bus signal (RV-B-15 follow-up): the end of the last byte, break or pulse that was delivered, or that is still to be and that
   nothing has cancelled. busy_until is not that: it is the end of everything ever scheduled, so a response that a node started and a read-back error cut short (the
   other node's bytes, a fault dropped at the transmitter too) left the "last transition" up to the length of the bytes that were never sent too late, and an idle
   window measured from it came out short by as much (idle_cut.c, the cut frame at 4000 ms: 2.1 to 2.6 ms). */
vb_time_t vb_last_transition_ns(unsigned bus)
{
    vb_time_t t;
    unsigned i;

    if (bus >= VB_MAX_BUSES)
    {
        return 0ULL;
    }
    t = buses[bus].last_edge;
    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive && (events[i].bus == bus) && (events[i].t > t) &&
            ((events[i].type == EV_BYTE) || (events[i].type == EV_BREAK) || (events[i].type == EV_WAKE)) && ev_is_live(&events[i]))
        {
            t = events[i].t;
        }
    }
    return t;
}

void vb_inject_pulse(unsigned bus, unsigned long after_us, unsigned long length_us)
{
    vb_time_t t_end = now_ns + ((vb_time_t)after_us * 1000ULL) + ((vb_time_t)length_us * 1000ULL);

    push_pulse(bus, PSEUDO_PORT, t_end, (vb_time_t)length_us * 1000ULL);
    if (buses[bus].busy_until < t_end)
    {
        buses[bus].busy_until = t_end;
    }
}

void vb_set_response_space_bits(unsigned bits)
{
    response_space_bits = bits;
}

void vb_set_timer_phase_ns(vb_time_t ns)
{
    next_timeout_ns = now_ns + ns;
}

void vb_attach(unsigned hw, unsigned bus)
{
    ports[hw].attached = 1;
    ports[hw].bus = bus;
}

void vb_set_sch_tick(l_ifc_handle ifc, unsigned long period_us)
{
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        if (!sch[i].used)
        {
            sch[i].used = 1;
            sch[i].ifc = ifc;
            sch[i].period_ns = (vb_time_t)period_us * 1000ULL;
            sch[i].next_ns = now_ns + sch[i].period_ns;
            return;
        }
    }
}

vb_time_t vb_now_ns(void)
{
    return now_ns;
}

int vb_add_fault(const vb_fault_t *f)
{
    unsigned i;

    for (i = 0U; i < MAX_FAULTS; i++)
    {
        if (faults[i].remaining == 0)
        {
            faults[i] = *f;
            if (faults[i].remaining == 0)
            {
                faults[i].remaining = 1;
            }
            fault_hits[i] = 0UL;
            return (int)i;
        }
    }
    return -1;                                            /* all VB_MAX_FAULTS slots are in use: the fault was NOT added */
}

unsigned long vb_fault_hits(int index)
{
    return ((index >= 0) && ((unsigned)index < MAX_FAULTS)) ? fault_hits[index] : 0UL;
}

void vb_set_break_bits(unsigned bits_of_break)
{
    break_bits = (bits_of_break < 1U) ? 1U : ((bits_of_break > 40U) ? 40U : bits_of_break);
}

void vb_set_baudrate_adjusted_events(int on)
{
    baud_adjust_events = on ? 1 : 0;
}

void vb_inject_event(unsigned hw, lin_event_id_t ev, l_u8 id, int timeout_flag, l_u8 rx_size)
{
    vport_t *p = &ports[hw];
    bool saved_flag;
    l_u8 saved_size;

    if (p->st == NULL)
    {
        return;
    }
    saved_flag = p->st->timeoutCounterFlag;
    saved_size = p->st->rxSize;
    p->st->timeoutCounterFlag = timeout_flag ? true : false;
    p->st->rxSize = rx_size;
    emit(hw, ev, id);
    p->st->timeoutCounterFlag = saved_flag;
    p->st->rxSize = saved_size;
}

void vb_clear_faults(void)
{
    memset(faults, 0, sizeof(faults));
}

void vb_set_mute(unsigned hw, int mute)
{
    ports[hw].mute = mute;
}

/* LP-11.12: a port must not write the driver configuration it gets in LIN_DRV_Init (the generated one is const under const_tables).
 * Checked every time the model returns control to the scenario; a write ends the process with a failure. */
static void cfg_unchanged(void)
{
#ifndef VB_EXTERNAL_DRIVER
    unsigned hw;

    for (hw = 0U; hw < MAX_PORTS; hw++)
    {
        if (ports[hw].attached && (ports[hw].cfg != NULL) && (memcmp(ports[hw].cfg, &ports[hw].cfg_at_init, sizeof(lin_user_config_t)) != 0))
        {
            printf("FAIL: the driver configuration of hardware instance %u was written after LIN_DRV_Init (LP-11.12)\n", hw);
            exit(1);
        }
    }
#endif
}

void vb_run_for_us(unsigned long us)
{
    vb_time_t target = now_ns + ((vb_time_t)us * 1000ULL);

    for (;;)
    {
        vb_time_t te = peek_next();
        vb_time_t tt = next_timeout_ns;
        vb_time_t ts = INF_NS;
        unsigned i;
        unsigned hw;
        vb_time_t t;

        for (i = 0U; i < 2U; i++)
        {
            if (sch[i].used && (sch[i].next_ns < ts))
            {
                ts = sch[i].next_ns;
            }
        }
        t = te;
        if (tt < t)
        {
            t = tt;
        }
        if (ts < t)
        {
            t = ts;
        }
        if (t > target)
        {
            now_ns = target;
            cfg_unchanged();
            return;
        }
        now_ns = t;
        if (te == t)
        {
            ev_t e;
            vb_time_t when;
            if (pop_next(&e, &when))
            {
                process_event(&e, when);
            }
        }
        else if (tt == t)
        {
            next_timeout_ns += (vb_time_t)TIME_OUT_UNIT_US * 1000ULL;
            if (ext_tick_hook != NULL)
            {
                ext_tick_hook(now_ns);                 /* the PIT model of an external node: it decides what the tick does */
            }
            else
            {
                for (hw = 0U; hw < MAX_PORTS; hw++)
                {
                    if (ports[hw].attached && (ports[hw].st != NULL))
                    {
                        lin_lld_timeout_service(g_lin_hardware_ifc[hw]);
                    }
                }
            }
        }
        else
        {
            for (i = 0U; i < 2U; i++)
            {
                if (sch[i].used && (sch[i].next_ns == t))
                {
                    sch[i].next_ns += sch[i].period_ns;
#if (SUPPORT_MASTER_MODE == 1U)
                    (void)l_sch_tick(sch[i].ifc);
#endif
                }
            }
        }
    }
}

/* ---- observation --------------------------------------------------------------------------------------------- */
unsigned long vb_frame_count(unsigned bus)
{
    return buses[bus].frame_no;
}

const vb_frame_t *vb_frame(unsigned bus, unsigned long n)
{
    unsigned long i;

    for (i = 0UL; i < flog_n; i++)
    {
        if ((flog[i].bus == bus) && (flog[i].frame_no == n))
        {
            return &flog[i];
        }
    }
    return NULL;
}

unsigned long vb_log_count(void)
{
    return flog_n;
}

const vb_frame_t *vb_log_entry(unsigned long n)
{
    return (n < flog_n) ? &flog[n] : NULL;
}

const vb_events_t *vb_events(unsigned hw)
{
    return &ports[hw].ev;
}

/* ---- LIN_DRV_* : the driver model under the upstream lowlevel/lin.c ------------------------------------------ */
#ifndef VB_EXTERNAL_DRIVER
lin_status_t LIN_DRV_Init(uint32_t instance, lin_user_config_t *linUserConfig, lin_state_t *linCurrentState)
{
    vport_t *p;

    if ((instance >= MAX_PORTS) || !ports[instance].attached)
    {
        return LIN_ERROR;
    }
    p = &ports[instance];
    p->st = linCurrentState;
    cfg_unchanged();                   /* what the previous initialisation saw is still intact */
    p->cfg = linUserConfig;
    memcpy(&p->cfg_at_init, linUserConfig, sizeof(lin_user_config_t));
    p->gen++;
    p->hdr_active = 0;
    p->armed = 0;
    linCurrentState->timeoutCounter = 0U;
    linCurrentState->timeoutCounterFlag = false;
    set_phase(p, PH_IDLE);
    return VB_OK;
}

lin_status_t LIN_DRV_Deinit(uint32_t instance)
{
    ports[instance].st = NULL;
    return VB_OK;
}

lin_callback_t LIN_DRV_InstallCallback(uint32_t instance, lin_callback_t function)
{
    lin_callback_t old = ports[instance].cb;

    ports[instance].cb = function;
    return old;
}

lin_status_t LIN_DRV_EnableIRQ(uint32_t instance)
{
    (void)instance;
    return VB_OK;
}

lin_status_t LIN_DRV_DisableIRQ(uint32_t instance)
{
    (void)instance;
    return VB_OK;
}

lin_status_t LIN_DRV_MasterSendHeader(uint32_t instance, uint8_t id)
{
    vport_t *p = &ports[instance];
    vbus_t *b = &buses[p->bus];

    /* LP-11.6: a commander MUST be able to send a header while its bus state is sleep: the break is itself a wake-up signal
       (ISO 17987-2 5.3.2). The node wakes when its own break is delivered (deliver_break), like the nodes that listen. */
    if (p->mute)
    {
        return VB_OK;
    }
    if ((now_ns < b->busy_until) || ((p->phase != PH_IDLE) && (p->phase != PH_SLEEP)))
    {
        return LIN_BUS_BUSY;
    }
    p->gen++;
    p->hdr_active = 1;
    p->hdr_id = (l_u8)(id & 0x3FU);
    p->st->currentNodeState = LIN_NODE_STATE_SEND_BREAK_FIELD;
    p->st->currentId = (l_u8)(id & 0x3FU);
    schedule_header(p->bus, (int)instance, p->gen, now_ns, (l_u8)(id & 0x3FU));
    return VB_OK;
}

lin_status_t LIN_DRV_SendFrameData(uint32_t instance, const uint8_t *txBuff, uint8_t txSize)
{
    vport_t *p = &ports[instance];

    if ((txSize == 0U) || (txSize > 8U))
    {
        return LIN_ERROR;
    }
    if (p->mute)
    {
        set_phase(p, PH_IDLE);
        return VB_OK;
    }
    p->gen++;
    memcpy(p->txbytes, txBuff, txSize);
    p->txbytes[txSize] = checksum(txBuff, txSize, p->pid);
    p->txsize = txSize;
    p->txsent = 0U;
    set_phase(p, PH_TXRESP);
    schedule_response(p->bus, (int)instance, p->gen, now_ns, p->txbytes, (unsigned)txSize + 1U);
    return VB_OK;
}

lin_status_t LIN_DRV_ReceiveFrameData(uint32_t instance, uint8_t *rxBuff, uint8_t rxSize)
{
    vport_t *p = &ports[instance];

    if ((rxSize == 0U) || (rxSize > 8U))
    {
        return LIN_ERROR;
    }
    p->rxbuf = rxBuff;
    p->rxsize = rxSize;
    p->rxcnt = 0U;
    p->rx_total = 0U;
    p->st->rxSize = rxSize;
    p->st->timeoutCounterFlag = false;
    set_phase(p, PH_RXRESP);
    return VB_OK;
}

lin_status_t LIN_DRV_AbortTransferData(uint32_t instance)
{
    vport_t *p = &ports[instance];

    if (p->phase != PH_SLEEP)
    {
        p->gen++;
        set_phase(p, PH_IDLE);
    }
    return VB_OK;
}

lin_status_t LIN_DRV_GetReceiveStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    vport_t *p = &ports[instance];

    *bytesRemaining = (l_u8)(p->rxsize - p->rxcnt);
    return VB_OK;
}

lin_status_t LIN_DRV_GetTransmitStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    vport_t *p = &ports[instance];

    *bytesRemaining = (l_u8)((p->txsize + 1U) - p->txsent);
    return VB_OK;
}

lin_status_t LIN_DRV_GoToSleepMode(uint32_t instance)
{
    vport_t *p = &ports[instance];

    p->gen++;
    p->hdr_active = 0;
    set_phase(p, PH_SLEEP);
    return VB_OK;
}

lin_status_t LIN_DRV_GotoIdleState(uint32_t instance)
{
    vport_t *p = &ports[instance];

    if (p->phase != PH_SLEEP)
    {
        p->gen++;
        p->hdr_active = 0;
        set_phase(p, PH_IDLE);
    }
    return VB_OK;
}

lin_status_t LIN_DRV_SendWakeupSignal(uint32_t instance)
{
    vport_t *p = &ports[instance];

    if (p->mute)
    {
        return VB_OK;
    }
    push_pulse(p->bus, (int)instance, now_ns + VB_WAKE_SEND_NS, VB_WAKE_SEND_NS);
    if (p->phase == PH_SLEEP)
    {
        set_phase(p, PH_IDLE);
    }
    return VB_OK;
}

lin_node_state_t LIN_DRV_GetCurrentNodeState(uint32_t instance)
{
    return ports[instance].st->currentNodeState;
}

void LIN_SetTimeoutCounter(uint32_t instance, uint32_t timeoutValue)
{
    vport_t *p = &ports[instance];

    p->st->timeoutCounter = timeoutValue;
    p->st->timeoutCounterFlag = false;
    p->armed = 1;
}

void LIN_DRV_TimeoutService(uint32_t instance)
{
    vport_t *p = &ports[instance];

    /* Same convention as the core's own counters in lowlevel/lin.c ("cnt-- > 0" before expiry): a counter set to N
       expires on the (N+1)th tick, so with a free-running tick the real timeout is at least N ticks. */
    if (p->armed && ((p->phase == PH_RXRESP) || (p->phase == PH_TXRESP)))
    {
        if (p->st->timeoutCounter > 0U)
        {
            p->st->timeoutCounter--;
        }
        else
        {
            l_u8 id = p->id;
            p->armed = 0;
            p->st->timeoutCounterFlag = true;
            emit((unsigned)instance, LIN_NO_EVENT, id);
            p->st->timeoutCounterFlag = false;
            p->gen++;
            if (p->phase != PH_SLEEP)
            {
                set_phase(p, PH_IDLE);
            }
        }
    }
}

lin_status_t LIN_AutoBaudCapture(uint32_t instance)
{
    (void)instance;
    return LIN_ERROR;
}
#endif /* VB_EXTERNAL_DRIVER */

/* ---- external nodes (vbus_ext.h) ----------------------------------------------------------------------------- */
void vb_ext_register(unsigned hw, const vb_ext_ops_t *ops, void *ctx)
{
    if (hw < MAX_PORTS)
    {
        ports[hw].ext = ops;
        ports[hw].ext_ctx = ctx;
    }
}

int vb_is_external(unsigned hw)
{
    return ((hw < MAX_PORTS) && (ports[hw].ext != NULL)) ? 1 : 0;
}

int vb_ext_bus_of(unsigned hw)
{
    return ((hw < MAX_PORTS) && ports[hw].attached) ? (int)ports[hw].bus : -1;
}

void vb_ext_bind_state(unsigned hw, lin_state_t *st)
{
    if (hw < MAX_PORTS)
    {
        ports[hw].st = st;
    }
}

void vb_ext_bind_callback(unsigned hw, lin_callback_t cb)
{
    if (hw < MAX_PORTS)
    {
        ports[hw].cb = cb;
    }
}

void vb_ext_note_event(unsigned hw, lin_event_id_t ev)
{
    if ((hw < MAX_PORTS) && ((unsigned)ev < 16U))
    {
        ports[hw].ev.count[ev]++;
        ports[hw].ev.last_ns[ev] = now_ns;
    }
}

void vb_ext_at(vb_time_t t, vb_ext_fn fn, void *ctx, unsigned a, unsigned long long b)
{
    unsigned i;

    if (t < now_ns)
    {
        t = now_ns;
    }
    push(EV_EXT, 0U, -1, 0U, t, 0U, 0);
    for (i = 0U; i < ev_hi; i++)
    {
        if (events[i].alive && (events[i].type == EV_EXT) && (events[i].seq == ev_seq - 1UL))
        {
            events[i].fn = fn;
            events[i].ctx = ctx;
            events[i].xa = a;
            events[i].xb = b;
            return;
        }
    }
}

void vb_ext_set_tick_hook(void (*fn)(vb_time_t now))
{
    ext_tick_hook = fn;
}

void vb_ext_set_reset_hook(void (*fn)(void))
{
    ext_reset_hook = fn;
}

int vb_ext_tx_break(unsigned hw, vb_time_t t_start)
{
    vport_t *p = &ports[hw];
    unsigned brk = break_bits + 1U;                       /* break and delimiter, in bit times */

    if (p->mute)
    {
        return 1;
    }
    push(EV_BREAK, p->bus, (int)hw, 0, t_start + bits(brk), p->gen, 1);
    if (buses[p->bus].busy_until < t_start + bits(brk))
    {
        buses[p->bus].busy_until = t_start + bits(brk);
    }
    return 0;
}

int vb_ext_tx_byte(unsigned hw, vb_time_t t_end, l_u8 val)
{
    vport_t *p = &ports[hw];

    if (p->mute)
    {
        return 1;
    }
    push(EV_BYTE, p->bus, (int)hw, val, t_end, p->gen, 0);
    if (buses[p->bus].busy_until < t_end)
    {
        buses[p->bus].busy_until = t_end;
    }
    return 0;
}

void vb_ext_tx_cancel(unsigned hw)
{
    ports[hw].gen++;
}

int vb_ext_tx_pulse(unsigned hw, vb_time_t len_ns)
{
    vport_t *p = &ports[hw];

    if (p->mute)
    {
        return 1;
    }
    push_pulse(p->bus, (int)hw, now_ns + len_ns, len_ns);       /* like LIN_DRV_SendWakeupSignal of the built-in model: the node's own pulse does not mark the bus busy */
    return 0;
}

unsigned vb_ext_response_space_bits(void)
{
    return response_space_bits;
}

int vb_ext_is_muted(unsigned hw)
{
    return (hw < MAX_PORTS) ? ports[hw].mute : 0;
}

int vb_ext_baudrate_adjusted_events(void)
{
    return baud_adjust_events;
}

vb_time_t vb_ext_busy_until_ns(unsigned bus)
{
    return (bus < VB_MAX_BUSES) ? buses[bus].busy_until : 0ULL;
}

void vb_ext_note_idle_byte(unsigned hw)
{
    if (hw < MAX_PORTS)
    {
        ports[hw].ev.idle_bytes++;
        ports[hw].ev.idle_byte_last_ns = now_ns;
    }
}

vb_time_t vb_ext_bit_ns(void)
{
    return VB_BIT_NS;
}

unsigned vb_ext_break_bits(void)
{
    return break_bits;
}
