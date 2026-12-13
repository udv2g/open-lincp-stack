/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * core_unit.c - unit tests of the lin-cp-lite core against a mock port: no bus, no time model, the test plays the port and the timers.
 * The fixture is tests/lite/fixtures/mini (one commander LI0, one responder LI1). The mock port records every operation; the critical
 * section is modelled: events injected while it is held are queued and delivered when it is left (interrupts masked). Ours.
 */
#include <stdio.h>
#include <string.h>

#include "lite_api.h"
#include "lite_seam.h"

#define LI0 ((l_ifc_handle)0U)
#define LI1 ((l_ifc_handle)1U)
#define SCHED_S ((l_schedule_handle)2U)
#define SCHED_T ((l_schedule_handle)3U)
#define SCHED_NULL ((l_schedule_handle)0U)
#define SCHED_GTS ((l_schedule_handle)1U)

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); failures++; } } while (0)
#define CHECK_EQ(a, b) do { unsigned long a_ = (unsigned long)(a); unsigned long b_ = (unsigned long)(b); if (a_ != b_) { printf("FAIL %s:%d: %s = %lu, expected %lu\n", __FILE__, __LINE__, #a, a_, b_); failures++; } } while (0)

/* ---- the mock port ---- */
enum { OP_INIT = 1, OP_DEINIT, OP_HEADER, OP_SEND, OP_RECEIVE, OP_IGNORE, OP_ABORT, OP_IDLE, OP_SLEEP, OP_WAKE };
typedef struct { int op; l_u8 ifc; l_u8 a; l_u8 n; l_u8 data[8]; } call_t;
#define MAXCALLS 512
static call_t calls[MAXCALLS];
static unsigned ncalls;
static l_u8 init_result;
static l_u8 rx_cnt[2];
static l_u8 header_result;

static void rec(int op, l_u8 ifc, l_u8 a, l_u8 n, const l_u8 *d)
{
    if (ncalls < MAXCALLS)
    {
        calls[ncalls].op = op;
        calls[ncalls].ifc = ifc;
        calls[ncalls].a = a;
        calls[ncalls].n = n;
        memset(calls[ncalls].data, 0, 8);
        if (d != NULL)
        {
            memcpy(calls[ncalls].data, d, n);
        }
        ncalls++;
    }
}

static unsigned count_op(int op, l_u8 ifc)
{
    unsigned i;
    unsigned n = 0U;

    for (i = 0U; i < ncalls; i++)
    {
        if ((calls[i].op == op) && (calls[i].ifc == ifc))
        {
            n++;
        }
    }
    return n;
}

static const call_t *last_op(int op, l_u8 ifc)
{
    unsigned i = ncalls;

    while (i > 0U)
    {
        i--;
        if ((calls[i].op == op) && (calls[i].ifc == ifc))
        {
            return &calls[i];
        }
    }
    return NULL;
}

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role) { rec(OP_INIT, ifc, hw, (l_u8)(role | (baud == 19200U ? 0x10U : 0U)), NULL); return init_result; }
l_u8 lite_port_deinit(l_u8 ifc) { rec(OP_DEINIT, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_header(l_u8 ifc, l_u8 id) { rec(OP_HEADER, ifc, id, 0, NULL); return header_result; }
l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *d) { rec(OP_SEND, ifc, 0, n, d); return 0U; }
l_u8 lite_port_receive(l_u8 ifc, l_u8 n) { rec(OP_RECEIVE, ifc, 0, n, NULL); return 0U; }
l_u8 lite_port_ignore(l_u8 ifc) { rec(OP_IGNORE, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_abort(l_u8 ifc) { rec(OP_ABORT, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_idle(l_u8 ifc) { rec(OP_IDLE, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_sleep(l_u8 ifc) { rec(OP_SLEEP, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_wake_pulse(l_u8 ifc) { rec(OP_WAKE, ifc, 0, 0, NULL); return 0U; }
l_u8 lite_port_rx_count(l_u8 ifc) { return rx_cnt[ifc]; }

/* critical section: a depth counter; events injected while it is held are queued and delivered when the outermost section is left */
typedef struct { l_u8 ifc, ev, id, n; l_u8 data[8]; } qev_t;
static unsigned cs_depth;
static unsigned cs_enters;
static qev_t queue[16];
static unsigned nqueue;

static void deliver(const qev_t *q)
{
    lite_event(q->ifc, q->ev, q->id, q->n, q->data);
}

l_u8 lite_cs_enter(void)
{
    cs_enters++;
    return (l_u8)(cs_depth++);
}

void lite_cs_leave(l_u8 saved)
{
    unsigned i;

    cs_depth = saved;
    while ((cs_depth == 0U) && (nqueue != 0U))
    {
        qev_t q = queue[0];

        for (i = 1U; i < nqueue; i++)
        {
            queue[i - 1U] = queue[i];
        }
        nqueue--;
        deliver(&q);
    }
}

/* an event as the port raises it: held back while the interrupts are masked */
static void ev(l_u8 ifc, l_u8 e, l_u8 id, l_u8 n, const l_u8 *d)
{
    qev_t q;

    q.ifc = ifc;
    q.ev = e;
    q.id = id;
    q.n = n;
    memset(q.data, 0, 8);
    if (d != NULL)
    {
        memcpy(q.data, d, n);
    }
    if (cs_depth != 0U)
    {
        queue[nqueue++] = q;
    }
    else
    {
        deliver(&q);
    }
}

static void tick_u(unsigned n)
{
    while (n-- > 0U)
    {
        lite_timeout_tick();
    }
}

static void fresh(void)
{
    ncalls = 0U;
    init_result = 0U;
    header_result = 0U;
    memset(rx_cnt, 0, sizeof(rx_cnt));
    cs_depth = 0U;
    nqueue = 0U;
    CHECK(l_sys_init() == 0U);
    CHECK(l_ifc_init(LI0) == 0U);
    CHECK(l_ifc_init(LI1) == 0U);
    /* the frame data is static data with its initial values; put them back (the tests change them) */
    lite_sig_wr(0U, 0U, 0U, 8U, 0x5AU);
    lite_sig_wr(0U, 1U, 0U, 8U, 0xFFU);
    lite_sig_wr(0U, 2U, 0U, 16U, 0xFFFFU);
    lite_sig_wr(0U, 4U, 0U, 8U, 0xFFU);
    lite_sig_wr(1U, 0U, 0U, 16U, 0xFFFFU);
    lite_sig_wr(1U, 2U, 0U, 16U, 0xFFFEU);
    ncalls = 0U;
}

/* one complete frame as the port would report it for a header the commander sent: BREAK_OK, SYNC_OK, PID_OK */
static void header_events(l_u8 ifc, l_u8 id)
{
    ev(ifc, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    ev(ifc, LITE_EV_SYNC_OK, LITE_ID_NONE, 0U, NULL);
    ev(ifc, LITE_EV_PID_OK, id, 0U, NULL);
}

/* ---- tests ---- */
static void t_init(void)
{
    const call_t *c;

    fresh();
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK(ncalls == 0U);
    CHECK(l_sys_init() == 0U);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_UNINIT);
    init_result = 1U;
    ncalls = 0U;
    CHECK(l_ifc_init(LI1) != 0U);
    c = last_op(OP_INIT, 1U);
    CHECK(c != NULL);
    if (c != NULL)
    {
        CHECK_EQ(c->a, 1U);                              /* hardware instance */
        CHECK_EQ(c->n, LITE_ROLE_RESPONDER | 0x10U);     /* role, baud 19200 */
    }
    /* LP-11.10: a refused init leaves the interface unusable and every call safe */
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_UNINIT);
    ncalls = 0U;
    l_ifc_wake_up(LI1);
    CHECK(ncalls == 0U);
    ev(LI1, LITE_EV_BREAK_OK, 0xFFU, 0U, NULL);
    ev(LI1, LITE_EV_PID_OK, 1U, 0U, NULL);
    CHECK(ncalls == 0U);
    tick_u(20);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_UNINIT);
    CHECK_EQ(l_ifc_read_status(LI1), 0U);
    /* a handle outside the table (an inert interface is 255) is refused */
    CHECK(l_ifc_init(255U) != 0U);
    CHECK_EQ(lin_lld_get_state(255U), LIN_NODE_STATE_UNINIT);
    l_sch_set(255U, SCHED_S, 0U);
    CHECK_EQ(l_sch_tick(255U), 0U);
}

static void t_schedule_runner(void)
{
    unsigned t;
    unsigned heads[16];
    unsigned nh = 0U;
    unsigned i;
    l_u8 ret;

    fresh();
    /* NULL: no headers, however long */
    for (t = 0U; t < 10U; t++)
    {
        CHECK_EQ(l_sch_tick(LI0), 0U);
    }
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
    /* S: A(2) B(3) C(2) X(2), then wraps. Selected between ticks: the first header is at the next tick */
    l_sch_set(LI0, SCHED_S, 0U);
    for (t = 1U; t <= 20U; t++)
    {
        unsigned before = count_op(OP_HEADER, 0U);

        ret = l_sch_tick(LI0);
        if (count_op(OP_HEADER, 0U) > before)
        {
            heads[nh++] = t;
        }
        (void)ret;
    }
    /* tick 1: A, 3: B, 6: C, 8: X, 10: A, 12: B, 15: C, 17: X, 19: A */
    CHECK_EQ(nh, 9U);
    {
        static const unsigned want[9] = { 1U, 3U, 6U, 8U, 10U, 12U, 15U, 17U, 19U };
        static const l_u8 ids[9] = { 1U, 2U, 3U, 9U, 1U, 2U, 3U, 9U, 1U };
        unsigned k = 0U;

        for (i = 0U; i < nh && i < 9U; i++)
        {
            CHECK_EQ(heads[i], want[i]);
        }
        for (i = 0U; i < ncalls; i++)
        {
            if (calls[i].op == OP_HEADER)
            {
                CHECK_EQ(calls[i].a, ids[k]);
                k++;
            }
        }
    }
    /* the return value (LP-3.6): the number of the entry the next call starts */
    fresh();
    l_sch_set(LI0, SCHED_S, 0U);
    CHECK_EQ(l_sch_tick(LI0), 0U);     /* tick 1 starts A (count 2): the next call (count 1 -> 0)... */
}

static void t_return_value(void)
{
    fresh();
    l_sch_set(LI0, SCHED_S, 0U);
    /* tick 1 starts entry 1 (A, 2 ticks): after it count = 2, the next call decrements to 1: no entry; the one after starts entry 2 */
    CHECK_EQ(l_sch_tick(LI0), 0U);
    CHECK_EQ(l_sch_tick(LI0), 2U);     /* after this tick count = 1: the next call starts entry 2 */
    CHECK_EQ(l_sch_tick(LI0), 0U);     /* tick 3 starts B (3 ticks) */
    CHECK_EQ(l_sch_tick(LI0), 0U);
    CHECK_EQ(l_sch_tick(LI0), 3U);     /* next call starts entry 3 (C) */
}

static void t_start_latency(void)
{
    unsigned t;

    /* a request made while a slot runs waits for its end, through NULL or not (LP-3.3) */
    fresh();
    l_sch_set(LI0, SCHED_S, 0U);
    (void)l_sch_tick(LI0);                                  /* tick 1: A, 2 ticks */
    l_sch_set(LI0, SCHED_NULL, 0U);
    l_sch_set(LI0, SCHED_T, 0U);
    ncalls = 0U;
    (void)l_sch_tick(LI0);                                  /* tick 2: A's slot runs on */
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
    (void)l_sch_tick(LI0);                                  /* tick 3: its end: T starts */
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
    CHECK_EQ(last_op(OP_HEADER, 0U)->a, 1U);
    /* parked in NULL for long: the countdown has run out, a request starts at the next tick */
    fresh();
    for (t = 0U; t < 30U; t++)
    {
        (void)l_sch_tick(LI0);
    }
    l_sch_set(LI0, SCHED_T, 0U);
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
    /* the countdown is never cleared: a re-init in the middle of a slot waits (LP-3.3) */
    fresh();
    l_sch_set(LI0, SCHED_S, 0U);
    (void)l_sch_tick(LI0);                                  /* A, 2 ticks */
    CHECK(l_ifc_init(LI0) == 0U);
    l_sch_set(LI0, SCHED_T, 0U);
    ncalls = 0U;
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
    /* entry 3 of S starts at its third slot; an entry beyond the last (S has 4) is ignored: the commander stays parked */
    fresh();
    l_sch_set(LI0, SCHED_S, 3U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(last_op(OP_HEADER, 0U)->a, 3U);
    fresh();
    l_sch_set(LI0, SCHED_S, 5U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
    l_sch_set(LI0, SCHED_S, 4U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(last_op(OP_HEADER, 0U)->a, 9U);
    /* the null and the go-to-sleep schedule take any entry (a request to park or to sleep is never lost); an LDF schedule ignores one beyond its last */
    fresh();
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    l_sch_set(LI0, SCHED_NULL, 3U);
    for (t = 0U; t < 8U; t++)
    {
        (void)l_sch_tick(LI0);
    }
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);                   /* parked */
    fresh();
    l_sch_set(LI0, SCHED_GTS, 2U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(last_op(OP_HEADER, 0U)->a, 60U);
    /* an unknown schedule is ignored */
    fresh();
    l_sch_set(LI0, 7U, 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 0U);
}

static void t_decisions(void)
{
    static const l_u8 data_b[2] = { 0x12U, 0x34U };

    fresh();
    /* the commander publishes A: PID_OK(1) is answered with send of the buffer's two bytes */
    l_sch_set(LI0, SCHED_S, 0U);
    (void)l_sch_tick(LI0);
    header_events(0U, 1U);
    CHECK_EQ(count_op(OP_SEND, 0U), 1U);
    CHECK_EQ(last_op(OP_SEND, 0U)->n, 2U);
    CHECK_EQ(last_op(OP_SEND, 0U)->data[0], 0x5AU);
    CHECK_EQ(last_op(OP_SEND, 0U)->data[1], 0xFFU);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_SEND_DATA);
    ev(0U, LITE_EV_TX_COMPLETED, 1U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI0) & SUCCESSFULL_TRANSFER) != 0U);
    CHECK(lite_flg_tst(0U, 0U, 0x01U));
    /* B is received: the data and the flag appear together */
    ncalls = 0U;
    header_events(0U, 2U);
    CHECK_EQ(count_op(OP_RECEIVE, 0U), 1U);
    CHECK_EQ(last_op(OP_RECEIVE, 0U)->n, 2U);
    CHECK(!lite_flg_tst(0U, 0U, 0x02U));
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, data_b);
    CHECK(lite_flg_tst(0U, 0U, 0x02U));
    CHECK_EQ(lite_sig_rd(0U, 2U, 0U, 16U), 0x3412U);
    /* an id the node does not own (a foreign frame, 61, 62, 63, a frame of the table with direction ignore): ignore, nothing changes */
    ncalls = 0U;
    header_events(0U, 40U);
    header_events(0U, 61U);
    header_events(0U, 62U);
    header_events(0U, 63U);
    header_events(0U, 9U);
    CHECK_EQ(count_op(OP_IGNORE, 0U), 5U);
    CHECK_EQ(count_op(OP_SEND, 0U) + count_op(OP_RECEIVE, 0U), 0U);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    /* completion events for a frame that is not in progress are ignored (LP-11.3) */
    ev(0U, LITE_EV_RX_COMPLETED, 3U, 1U, data_b);
    ev(0U, LITE_EV_TX_COMPLETED, 200U, 0U, NULL);
    ev(0U, LITE_EV_CHECKSUM_ERROR, 77U, 0U, NULL);
    CHECK(!lite_flg_tst(0U, 0U, 0x04U));
    /* a completion naming another id than the frame in progress is ignored too */
    header_events(0U, 3U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 1U, data_b);
    CHECK(!lite_flg_tst(0U, 0U, 0x04U));
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_RECV_WAIT);
    ev(0U, LITE_EV_RX_COMPLETED, 3U, 1U, data_b);
    CHECK(lite_flg_tst(0U, 0U, 0x04U));
    CHECK_EQ(lite_sig_rd(0U, 4U, 0U, 8U), 0x12U);
}

static void t_errors_and_response_error(void)
{
    static const l_u8 d2[2] = { 0x01U, 0x02U };
    static const l_u8 d8[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    fresh();
    /* the responder: A is received, B published; response_error is bit 0 of B's byte 0 */
    CHECK_EQ(lite_sig_rd(1U, 2U, 0U, 1U), 0U);
    header_events(1U, 1U);
    CHECK_EQ(last_op(OP_RECEIVE, 1U)->n, 2U);
    ev(1U, LITE_EV_CHECKSUM_ERROR, 1U, 0U, NULL);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    CHECK_EQ(lite_sig_rd(1U, 2U, 0U, 1U), 1U);                 /* set at once, in the carrier (LP-7.2) */
    CHECK(!lite_flg_tst(1U, 0U, 0x01U));                       /* the data of a frame with an error reaches no signal */
    CHECK_EQ(lite_sig_rd(1U, 0U, 0U, 16U), 0xFFFFU);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    /* no response at all is no error (LP-7.3) */
    (void)l_ifc_read_status(LI1);
    header_events(1U, 1U);
    tick_u(7);                                                /* the no-start window of a 2-byte response: 5 + 1 ticks; the idle window (10) has not run out */
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_op(OP_ABORT, 1U), 1U);
    CHECK_EQ(l_ifc_read_status(LI1) & ERROR_IN_RESPONSE, 0U);
    /* it is cleared when the carrier B has been transmitted successfully */
    header_events(1U, 2U);
    CHECK_EQ(last_op(OP_SEND, 1U)->n, 2U);
    CHECK_EQ(last_op(OP_SEND, 1U)->data[0] & 1U, 1U);          /* the response carried the set bit */
    ev(1U, LITE_EV_TX_COMPLETED, 2U, 0U, NULL);
    CHECK_EQ(lite_sig_rd(1U, 2U, 0U, 1U), 0U);
    /* a read-back error while transmitting is an error in the response too, and a frame error, an overrun and a short response */
    header_events(1U, 2U);
    ev(1U, LITE_EV_READBACK_ERROR, 2U, 0U, NULL);
    CHECK_EQ(lite_sig_rd(1U, 2U, 0U, 1U), 1U);
    (void)l_ifc_read_status(LI1);
    header_events(1U, 1U);
    ev(1U, LITE_EV_FRAME_ERROR, 1U, 0U, NULL);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    header_events(1U, 1U);
    ev(1U, LITE_EV_RX_OVERRUN, 1U, 0U, NULL);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_WAIT);   /* the frame goes on after a lost byte */
    ev(1U, LITE_EV_CHECKSUM_ERROR, 1U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    header_events(1U, 1U);
    ev(1U, LITE_EV_SHORT_RESPONSE, 1U, 0U, NULL);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    /* a header with a parity or sync error is ignored: no response error, no decision */
    (void)l_ifc_read_status(LI1);
    ncalls = 0U;
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    ev(1U, LITE_EV_PID_ERROR, LITE_ID_NONE, 0U, NULL);
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    ev(1U, LITE_EV_SYNC_ERROR, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK_EQ(l_ifc_read_status(LI1) & ERROR_IN_RESPONSE, 0U);
    CHECK(ncalls == 0U);
    /* an error in the commander's frame: the status bit, no signal */
    fresh();
    l_sch_set(LI0, SCHED_S, 2U);
    (void)l_sch_tick(LI0);
    header_events(0U, 2U);
    ev(0U, LITE_EV_CHECKSUM_ERROR, 2U, 0U, NULL);
    CHECK((l_ifc_read_status(LI0) & ERROR_IN_RESPONSE) != 0U);
    CHECK(!lite_flg_tst(0U, 0U, 0x02U));
    /* an error that names a frame the commander knows but takes no part in (id 9, LITE_DIR_IGNORE), while it is in another frame: no status bit, and the frame in
       progress goes on (LP-11.3). The seeded mutant LR152 (`||` made `&&` in error_frame) counts it against the ignored frame; its out-of-bounds read of the frame
       table for an id the node does not know is what the sanitized bench saw, until the bench's globals moved past the redzone. */
    fresh();
    l_sch_set(LI0, SCHED_S, 2U);
    (void)l_sch_tick(LI0);
    header_events(0U, 2U);
    {
        l_u8 st0 = (l_u8)lin_lld_get_state(LI0);

        (void)l_ifc_read_status(LI0);
        ev(0U, LITE_EV_CHECKSUM_ERROR, 9U, 0U, NULL);
        CHECK_EQ(l_ifc_read_status(LI0) & ERROR_IN_RESPONSE, 0U);
        CHECK_EQ((l_u8)lin_lld_get_state(LI0), st0);
        ev(0U, LITE_EV_FRAME_ERROR, 50U, 0U, NULL);                       /* and one the node does not know at all */
        CHECK_EQ(l_ifc_read_status(LI0) & ERROR_IN_RESPONSE, 0U);
        CHECK_EQ((l_u8)lin_lld_get_state(LI0), st0);
    }
    /* the go-to-sleep frame with an error does not put a responder to sleep */
    fresh();
    header_events(1U, 60U);
    CHECK_EQ(last_op(OP_RECEIVE, 1U)->n, 8U);
    ev(1U, LITE_EV_CHECKSUM_ERROR, 60U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    /* id 60 with a first byte other than 0 is no command */
    header_events(1U, 60U);
    {
        l_u8 other[8];

        memcpy(other, d8, 8);
        other[0] = 1U;
        ev(1U, LITE_EV_RX_COMPLETED, 60U, 8U, other);
    }
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK_EQ(l_ifc_read_status(LI1) & GO_TO_SLEEP_SET, 0U);
    (void)d2;
}

static void t_sleep_wake(void)
{
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    unsigned t;

    /* a responder sleeps on the command, bit 3 is readable while asleep, a read clears it, a wake-up does not bring it back */
    fresh();
    header_events(1U, 60U);
    ev(1U, LITE_EV_RX_COMPLETED, 60U, 8U, gts);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(count_op(OP_SLEEP, 1U), 1U);
    CHECK((l_ifc_read_status(LI1) & GO_TO_SLEEP_SET) != 0U);
    CHECK_EQ(l_ifc_read_status(LI1) & GO_TO_SLEEP_SET, 0U);
    ev(1U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, NULL);          /* a sleeping node ignores everything but a wake-up */
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    ev(1U, LITE_EV_WAKEUP, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(l_ifc_read_status(LI1) & GO_TO_SLEEP_SET, 0U);
    /* a break wakes a sleeper too, and its header goes on */
    fresh();
    (void)lin_lld_set_low_power_mode(LI1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_HEADER);
    /* the commander: GOTO_SLEEP_SCHEDULE sends id 60 once, sleeps after the successful transmission, whatever schedule is active */
    fresh();
    l_sch_set(LI0, SCHED_GTS, 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(last_op(OP_HEADER, 0U)->a, 60U);
    header_events(0U, 60U);
    CHECK_EQ(last_op(OP_SEND, 0U)->n, 8U);
    CHECK(memcmp(last_op(OP_SEND, 0U)->data, gts, 8) == 0);
    l_sch_set(LI0, SCHED_NULL, 0U);                            /* the application switched meanwhile */
    ev(0U, LITE_EV_TX_COMPLETED, 60U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_SLEEP_MODE);
    CHECK((l_ifc_read_status(LI0) & GO_TO_SLEEP_SET) != 0U);
    /* the command is not repeated: the GTS schedule ends after one slot */
    fresh();
    l_sch_set(LI0, SCHED_GTS, 0U);
    (void)l_sch_tick(LI0);
    for (t = 0U; t < 30U; t++)
    {
        (void)l_sch_tick(LI0);
    }
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
    /* a go-to-sleep frame that failed on the wire does not put the commander to sleep */
    fresh();
    l_sch_set(LI0, SCHED_GTS, 0U);
    (void)l_sch_tick(LI0);
    header_events(0U, 60U);
    ev(0U, LITE_EV_READBACK_ERROR, 60U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    CHECK_EQ(l_ifc_read_status(LI0) & GO_TO_SLEEP_SET, 0U);
    /* a commander can start a schedule while asleep; its own break wakes it */
    fresh();
    (void)lin_lld_set_low_power_mode(LI0);
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
    ev(0U, LITE_EV_WAKEUP, LITE_ID_NONE, 0U, NULL);
    header_events(0U, 1U);
    CHECK_EQ(count_op(OP_SEND, 0U), 1U);                       /* the frame was decided although the node had been asleep */
    /* the node's own wake-up pulse: the port is asked, the node leaves sleep with a full window */
    fresh();
    (void)lin_lld_set_low_power_mode(LI1);
    l_ifc_wake_up(LI1);
    CHECK_EQ(count_op(OP_WAKE, 1U), 1U);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
}

static void t_idle_window(void)
{
    /* the fixture's window is n = 10 ticks: the node sleeps on tick 11 (expiry on tick n + 1, LP-8.3) */
    fresh();
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(l_ifc_read_status(LI1) & GO_TO_SLEEP_SET, 0U);   /* sleep after inactivity sets no bit (LP-7.4) */
    /* every event restarts it, also the ones the node ignores */
    fresh();
    tick_u(9);
    ev(1U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, NULL);
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    fresh();
    tick_u(9);
    header_events(1U, 40U);                                   /* another node's frame */
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    /* leaving sleep gives a full window whatever the counter was; the node's own pulse too */
    fresh();
    tick_u(11);
    ev(1U, LITE_EV_WAKEUP, LITE_ID_NONE, 0U, NULL);
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    fresh();
    tick_u(8);
    l_ifc_wake_up(LI1);
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    /* l_ifc_init restarts it */
    fresh();
    tick_u(8);
    CHECK(l_ifc_init(LI1) == 0U);
    tick_u(10);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    /* the window does not run while a frame is in progress */
    fresh();
    header_events(1U, 1U);                                    /* receive A; nothing comes: the node is in RECV_WAIT ... */
    rx_cnt[1] = 1U;                                           /* ... and a byte has arrived: the response is running */
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_DATA);
    /* a commander has no idle window (LP-8.4) */
    fresh();
    tick_u(5000);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_op(OP_SLEEP, 0U), 0U);
}

static void t_timeouts(void)
{
    unsigned t;

    /* a header that never completes: idle after n + 1 ticks (5 + 1) */
    fresh();
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_HEADER);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_op(OP_IDLE, 1U), 1U);
    /* a partial response: T_Response_Maximum (2 bytes: 5 ticks) counted from the tick that saw the first byte; error after n + 1 ticks more */
    fresh();
    header_events(1U, 1U);
    tick_u(2);
    rx_cnt[1] = 1U;
    tick_u(1);                                                /* the byte is seen: RECV, tmo = 5 */
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_DATA);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_DATA);   /* never cut inside T_Response_Maximum (LP-11.4 a) */
    CHECK_EQ(l_ifc_read_status(LI1) & ERROR_IN_RESPONSE, 0U);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    CHECK_EQ(lite_sig_rd(1U, 2U, 0U, 1U), 1U);                /* response_error */
    /* the response is complete within the time at any phase of the tick: no timeout */
    for (t = 0U; t < 8U; t++)
    {
        static const l_u8 d[2] = { 1U, 2U };

        fresh();
        header_events(1U, 1U);
        tick_u(t);
        ev(1U, LITE_EV_RX_COMPLETED, 1U, 2U, d);
        tick_u(30);
        CHECK_EQ(l_ifc_read_status(LI1) & ERROR_IN_RESPONSE, 0U);
    }
    /* a new break cuts a response that had started: too short, an error (LP-7.1) */
    fresh();
    header_events(1U, 1U);
    rx_cnt[1] = 1U;
    tick_u(1);
    ev(1U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_HEADER);
    /* a response of ours that never completes is aborted and counted as an error */
    fresh();
    header_events(1U, 2U);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SEND_DATA);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) != 0U);
}

static void t_flags(void)
{
    static const l_u8 d[2] = { 1U, 2U };

    /* the old pair loses no frame that completes between the test and the clear */
    fresh();
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
    CHECK(lite_flg_tst(0U, 0U, 0x02U));
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);                  /* completes between "found set" and "clear" */
    lite_flg_clr(0U, 0U, 0x02U);
    CHECK(lite_flg_tst(0U, 0U, 0x02U));                       /* not lost */
    lite_flg_clr(0U, 0U, 0x02U);
    CHECK(!lite_flg_tst(0U, 0U, 0x02U));
    /* a clear with no test before it clears, whatever completed before */
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
    lite_flg_clr(0U, 0U, 0x02U);
    CHECK(!lite_flg_tst(0U, 0U, 0x02U));
    /* take: test and clear in one critical section; a frame completing "during" it (the event is held back) is kept */
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
    CHECK(lite_flg_take(0U, 0U, 0x02U));
    CHECK(!lite_flg_take(0U, 0U, 0x02U));
    header_events(0U, 2U);
    ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
    {
        l_u8 saved = lite_cs_enter();                         /* the application is inside take; the completion arrives now */

        header_events(0U, 2U);                                /* held back until the section is left */
        ev(0U, LITE_EV_RX_COMPLETED, 2U, 2U, d);
        lite_cs_leave(saved);
    }
    CHECK(lite_flg_take(0U, 0U, 0x02U));
    CHECK(!lite_flg_tst(0U, 0U, 0x02U));
}

static void t_signals(void)
{
    /* a 12-bit signal across two bytes at bit 6, a write changes only its own bits, the bits no signal covers stay as they were */
    fresh();
    CHECK_EQ(lite_sig_rd(0U, 0U, 0U, 8U), 0x5AU);
    lite_sig_wr(0U, 0U, 6U, 12U, 0xABCU);
    CHECK_EQ(lite_sig_rd(0U, 0U, 6U, 12U), 0xABCU);
    CHECK_EQ(lite_sig_rd(0U, 0U, 0U, 6U), 0x1AU);             /* 0x5A & 0x3F */
    CHECK_EQ(lite_sig_rd(0U, 2U, 2U, 6U), 0x3FU);             /* bits above the 12 stay 1 */
    lite_sig_wr(0U, 0U, 0U, 16U, 0x1234U);
    CHECK_EQ(lite_sig_rd(0U, 0U, 0U, 16U), 0x1234U);
    lite_sig_wr(0U, 0U, 3U, 16U, 0xFFFFU);                    /* 16 bits at bit 3: three bytes */
    CHECK_EQ(lite_sig_rd(0U, 0U, 3U, 16U), 0xFFFFU);
    CHECK_EQ(lite_sig_rd(0U, 0U, 0U, 3U), 4U);                /* 0x34 & 7 */
    lite_sig_wr(0U, 4U, 0U, 1U, 0U);
    CHECK_EQ(lite_sig_rd(0U, 4U, 0U, 8U), 0xFEU);
    lite_sig_wr(0U, 4U, 7U, 1U, 0U);
    CHECK_EQ(lite_sig_rd(0U, 4U, 0U, 8U), 0x7EU);
    lite_sig_wr(0U, 4U, 0U, 8U, 0x1FFU);                      /* the value is masked to the width */
    CHECK_EQ(lite_sig_rd(0U, 4U, 0U, 8U), 0xFFU);
    /* the critical section is balanced */
    CHECK_EQ(cs_depth, 0U);
}

static void t_activity(void)
{
    /* LP-7.4 bit 4 of a commander: set at a tick that sent a header, or after an event or the node's own pulse; not by silence, not by ACTIVITY */
    fresh();
    (void)l_sch_tick(LI0);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);
    ev(0U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, NULL);
    (void)l_sch_tick(LI0);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);
    ev(0U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);  /* appears at the tick */
    (void)l_sch_tick(LI0);
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);
    l_ifc_wake_up(LI0);
    (void)l_sch_tick(LI0);
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);   /* the tick that sent a header */
    /* l_ifc_init clears the record (LP-7.4 f) */
    fresh();
    ev(0U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    CHECK(l_ifc_init(LI0) == 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);
    /* a header the port refused is not activity */
    fresh();
    header_result = 1U;
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    CHECK_EQ(count_op(OP_HEADER, 0U), 1U);
}

/* revision 2 of lite-core.md: the status word's bits, the node's own header, ACTIVITY, the id index and the go-to-sleep entry */
static void t_revision2(void)
{
    static const l_u8 d2[2] = { 1U, 2U };
    unsigned id;
    l_u16 st;

    /* the status word keeps bits 0, 1, 3 and 4 only: no last-PID byte, no overrun bit, however many frames pass unread */
    fresh();
    for (id = 0U; id < 3U; id++)
    {
        header_events(1U, 1U);
        ev(1U, LITE_EV_RX_COMPLETED, 1U, 2U, d2);
    }
    st = l_ifc_read_status(LI1);
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);
    CHECK_EQ(st & (l_u16)~(ERROR_IN_RESPONSE | SUCCESSFULL_TRANSFER | GO_TO_SLEEP_SET | BUS_ACTIVITY_SET), 0U);
    /* an echo mismatch of the commander's own header (READBACK_ERROR naming the id being sent): the slot is dropped, no status bit, but it is activity */
    fresh();
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    ev(0U, LITE_EV_BREAK_OK, LITE_ID_NONE, 0U, NULL);
    ev(0U, LITE_EV_READBACK_ERROR, 1U, 0U, NULL);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_op(OP_SEND, 0U), 0U);
    (void)l_sch_tick(LI0);
    st = l_ifc_read_status(LI0);
    CHECK_EQ(st & ERROR_IN_RESPONSE, 0U);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    /* the same error in the node's own response is counted (LP-7.1) */
    fresh();
    l_sch_set(LI0, SCHED_T, 0U);
    (void)l_sch_tick(LI0);
    header_events(0U, 1U);
    CHECK_EQ(count_op(OP_SEND, 0U), 1U);
    ev(0U, LITE_EV_READBACK_ERROR, 1U, 0U, NULL);
    CHECK((l_ifc_read_status(LI0) & ERROR_IN_RESPONSE) != 0U);
    /* ACTIVITY restarts a responder's idle count and sets no status bit, a commander's none either */
    fresh();
    tick_u(5);
    ev(1U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, NULL);
    CHECK_EQ(l_ifc_read_status(LI1) & BUS_ACTIVITY_SET, 0U);
    ev(0U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, NULL);
    (void)l_sch_tick(LI0);
    CHECK_EQ(l_ifc_read_status(LI0) & BUS_ACTIVITY_SET, 0U);
    /* a response that never starts: the no-start timeout (k = 6 ticks for a 2-byte frame) returns the node to idle quietly, and the idle window (k = 11) runs on whatever the node waited for
       and puts it to sleep at the 11th tick after the header's last event (T:response_never_starts_goes_idle) */
    fresh();
    header_events(1U, 1U);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_WAIT);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_RECV_WAIT);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    CHECK_EQ(l_ifc_read_status(LI1) & ERROR_IN_RESPONSE, 0U);
    tick_u(4);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_IDLE);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI1), LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(l_ifc_read_status(LI1) & (ERROR_IN_RESPONSE | GO_TO_SLEEP_SET), 0U);
    /* RV-L-22: the no-start abort uses its own count (k_nostart(1) = 6, not k_response(1) = 4): a legal late response of one byte is not aborted */
    fresh();
    header_events(0U, 3U);                                     /* the commander's subscribed one-byte frame */
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_RECV_WAIT);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_RECV_WAIT);
    rx_cnt[0] = 1U;                                            /* the first byte is seen at the 6th tick: the response has started in time */
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_RECV_DATA);
    fresh();
    header_events(0U, 3U);
    tick_u(5);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_RECV_WAIT);
    tick_u(1);
    CHECK_EQ(lin_lld_get_state(LI0), LIN_NODE_STATE_IDLE);     /* never started: quiet abort at the 6th tick */
    /* the id index: ids 61 to 63 and ids the node does not know are ignored, id 60 is a responder's go-to-sleep command (receive 8) and nothing a commander answers outside its slot */
    fresh();
    for (id = 61U; id <= 63U; id++)
    {
        ncalls = 0U;
        header_events(1U, (l_u8)id);
        CHECK_EQ(count_op(OP_IGNORE, 1U), 1U);
        CHECK_EQ(count_op(OP_RECEIVE, 1U) + count_op(OP_SEND, 1U), 0U);
    }
    ncalls = 0U;
    header_events(1U, 60U);
    CHECK_EQ(count_op(OP_RECEIVE, 1U), 1U);
    CHECK_EQ(last_op(OP_RECEIVE, 1U)->n, 8U);
    fresh();
    header_events(0U, 60U);
    CHECK_EQ(count_op(OP_IGNORE, 0U), 1U);
    CHECK_EQ(count_op(OP_SEND, 0U), 0U);
    ncalls = 0U;
    header_events(0U, 40U);
    CHECK_EQ(count_op(OP_IGNORE, 0U), 1U);
}

int main(void)
{
    t_init();
    t_schedule_runner();
    t_return_value();
    t_start_latency();
    t_decisions();
    t_errors_and_response_error();
    t_sleep_wake();
    t_idle_window();
    t_timeouts();
    t_flags();
    t_signals();
    t_activity();
    t_revision2();
    if (failures != 0)
    {
        printf("core_unit: %d check(s) failed\n", failures);
        return 1;
    }
    printf("core_unit: ok\n");
    return 0;
}
