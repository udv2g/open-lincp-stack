/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * dc_engine.c - host tests of the shared byte engine in direct-call mode (ports/common/DESIGN.md sections 4 to 6), through the S12 SCI port's hardware layer
 * (ports/s12-sci/include, LINP_TARGET_HOST) against a scripted SCI register file: the test sets the status and data registers, calls linp_engine_sci() as the
 * port's interrupt would, and records every event the engine hands to the adapter's hook (LINP_DC_DELIVER, linp_dc_deliver below). One scenario per process:
 * `dc_engine NAME`, `dc_engine list`. Exit status 0 = pass.
 *
 * Built by tests/ports/common/engine_switches.py with the engine compiled into this unit (#include "linp_engine.c" after the configuration), so a scenario can
 * read the block directly. The build's switches come from -D: LINP_DIRECT_CALL 1 always, and per build LINP_ROLE_SET, LINP_HAS_BIT_ERROR, LINP_HAS_BREAK_WINDOW,
 * LINP_CUT_FRAME, LINP_EDGE_ACTIVITY, LINP_COUNTERS, LINP_ONE_INSTANCE. The SCI is SCI1 (the only one enabled).
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_hal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- the scripted SCI (offsets of linp_hal_s12sciv5.h, AMAP = 1 for the alternate ones) -------------------------------------------- */
static struct
{
    linp_u8 sr1;
    linp_u8 asr1;
    linp_u8 drl;                 /* the byte the receiver holds */
    linp_u8 tx[64];              /* bytes the engine wrote to the transmitter */
    unsigned ntx;
    unsigned sr1_read;           /* SR1 was read with RDRF or OR set: the next DRL read clears them */
    unsigned writes;
} sci;

/* the break-window hooks, recorded (a build with LINP_HAS_BREAK_WINDOW 1 defines the sequences as these calls) */
static unsigned seq_detect;
static unsigned seq_window;
void test_seq_break_detect(void);
void test_seq_frame_window(void);
void test_seq_break_detect(void)
{
    seq_detect++;
}
void test_seq_frame_window(void)
{
    seq_window++;
}

#if LINP_ONE_INSTANCE
/* one interface: the hardware layer reaches its SCI by a constant, not by the block's base */
#undef LINP_RD
#undef LINP_WR
#define LINP_RD(p, off) ((void)(p), linp_host_rd8(0x00D0U, (off)))
#define LINP_WR(p, off, v) ((void)(p), linp_host_wr8(0x00D0U, (off), (linp_u8)(v)))
#endif

linp_u8 linp_host_rd8(linp_u16 base, linp_u8 off)
{
    (void)base;
    if (off == LINP_SCI_SR1)
    {
        if ((sci.sr1 & (LINP_SR1_RDRF | LINP_SR1_OR)) != 0U)
        {
            sci.sr1_read = 1U;
        }
        return sci.sr1;
    }
    if (off == LINP_SCI_ASR1)
    {
        return sci.asr1;
    }
    if (off == LINP_SCI_DRL)
    {
        if (sci.sr1_read)
        {
            sci.sr1 = (linp_u8)(sci.sr1 & (linp_u8)~(LINP_SR1_RDRF | LINP_SR1_OR | LINP_SR1_FE | LINP_SR1_NF));
            sci.sr1_read = 0U;
        }
        return sci.drl;
    }
    return 0U;
}

void linp_host_wr8(linp_u16 base, linp_u8 off, linp_u8 v)
{
    (void)base;
    sci.writes++;
    if (off == LINP_SCI_ASR1)
    {
        sci.asr1 = (linp_u8)(sci.asr1 & (linp_u8)~v);          /* write 1 to clear */
    }
    else if (off == LINP_SCI_DRL)
    {
        if (sci.ntx < sizeof(sci.tx))
        {
            sci.tx[sci.ntx] = v;
        }
        sci.ntx++;
    }
}

linp_u16 linp_host_time16(void)
{
    return 0U;
}

unsigned linp_host_fhl(void)
{
    return 0U;
}

/* the S12 SCI hardware layer's host functions the engine's unit never calls; defined so that the unit links on its own */
linp_u8 linp_host_irq_save(void)
{
    return 0U;
}
void linp_host_irq_restore(linp_u8 saved)
{
    (void)saved;
}

/* ---- the engine, compiled into this unit ---------------------------------------------------------------------------------------------- */
#include "linp_engine.c"

linp_inst_t linp_sci1;
#if (LINP_XG_TRACE != 0) && (LINP_TRACE_DEPTH > 0U)
linp_glob_t linp_glob;
#endif

/* ---- the recording hook (the adapter's place) ----------------------------------------------------------------------------------------- */
#define MAXEV 64U
static struct
{
    linp_u8 ev;
    linp_u8 id;
    linp_u8 n;
    linp_u8 d[9];
} rec[MAXEV];
static unsigned nrec;
static int in_op;                      /* an operation is running: no event may come from inside it (lite_seam.h rule 2) */
static int bad_nested;
static void (*on_pid)(linp_u8 id);     /* what the core does inside PID_OK */

void linp_dc_deliver(linp_inst_t *p, linp_u8 ev, linp_u8 id, linp_u8 n, const linp_u8 *data)
{
    unsigned i;

    if (in_op)
    {
        bad_nested++;
    }
    if (nrec < MAXEV)
    {
        rec[nrec].ev = ev;
        rec[nrec].id = id;
        rec[nrec].n = n;
        for (i = 0U; (i < n) && (i < 9U) && (data != 0); i++)
        {
            rec[nrec].d[i] = data[i];
        }
        nrec++;
    }
    (void)p;
    if ((ev == LINP_EV_PID_OK) && (on_pid != 0))
    {
        on_pid(id);
    }
}

static void op(linp_u8 o, linp_u8 a, linp_u8 n, const linp_u8 *d)
{
    in_op = 1;
    linp_engine_op(&linp_sci1, o, a, n, d);
    in_op = 0;
}

static int failures;
#define CHECK(c)                                                                                                    \
    do                                                                                                              \
    {                                                                                                               \
        if (!(c))                                                                                                   \
        {                                                                                                           \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                                                     \
            failures++;                                                                                             \
        }                                                                                                           \
    } while (0)

/* ---- driving the SCI ---------------------------------------------------------------------------------------------------------------- */
static void irq(void)
{
    unsigned before = nrec;

    linp_engine_sci(&linp_sci1);
    CHECK(linp_sci1.dc_n == 0U);                 /* the latch is empty when the interrupt returns */
    CHECK(nrec - before <= 6U);                  /* at most two per handler, three handlers */
}

static void rx(linp_u8 b, linp_u8 extra)
{
    sci.drl = b;
    sci.sr1 = (linp_u8)(sci.sr1 | LINP_SR1_RDRF | extra);
    irq();
}

static void brk(void)
{
    sci.asr1 = (linp_u8)(sci.asr1 | LINP_ASR1_BKDIF);
    irq();
}

static void echo_tx(void)
{
    /* the bus returns every byte the engine wrote, one at a time, as the SCI's receiver sees them */
    unsigned k = 0U;

    while (k < sci.ntx)
    {
        linp_u8 b = sci.tx[k];
        unsigned had = sci.ntx;

        k++;
        rx(b, 0U);
        (void)had;
    }
}

static void header(linp_u8 id)
{
    brk();
    rx(0x55U, 0U);
    rx(linp_pid_make(id), 0U);
}

static int has(unsigned from, linp_u8 ev)
{
    unsigned i;

    for (i = from; i < nrec; i++)
    {
        if (rec[i].ev == ev)
        {
            return (int)i;
        }
    }
    return -1;
}

static void reset(void)
{
    memset(&sci, 0, sizeof(sci));
    memset(&linp_sci1, 0, sizeof(linp_sci1));
    memset(rec, 0, sizeof(rec));
    nrec = 0U;
    on_pid = 0;
    seq_detect = seq_window = 0U;
#if !LINP_ONE_INSTANCE
    linp_sci1.base = 0x00D0U;
    linp_sci1.sci = 1U;
#endif
    op(LINP_OP_INIT, 0U, 156U, 0);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    CHECK(nrec == 0U);
}

static linp_u8 data4[4] = { 0x11U, 0x22U, 0x33U, 0x44U };
static void decide_send(linp_u8 id)
{
    (void)id;
    op(LINP_OP_SEND, 0U, 4U, data4);
}
static void decide_recv(linp_u8 id)
{
    (void)id;
    op(LINP_OP_RECV, 0U, 2U, 0);
}
static void decide_ignore(linp_u8 id)
{
    (void)id;
    op(LINP_OP_IGNORE, 0U, 0U, 0);
}
static void decide_send_twice(linp_u8 id)
{
    (void)id;
    op(LINP_OP_SEND, 0U, 4U, data4);
    op(LINP_OP_RECV, 0U, 2U, 0);            /* a second decision: refused, the first stands */
}
static void decide_sleep(linp_u8 id)
{
    (void)id;
    op(LINP_OP_IGNORE, 0U, 0U, 0);
    op(LINP_OP_SLEEP, 0U, 0U, 0);           /* the go-to-sleep command as the core takes it: from inside the event */
}

#if LINP_COUNTERS == 2
#define DROPS() (linp_sci1.cnt.evdrop)
#else
#define DROPS() 0U
#endif

/* ---- scenarios ------------------------------------------------------------------------------------------------------------------------ */
static void s_receive(void)
{
    linp_u8 c;
    int i;
    unsigned at;

    reset();
    on_pid = decide_recv;
    header(0x10U);
    CHECK(has(0U, LINP_EV_BREAK_OK) == 0);
    CHECK(has(0U, LINP_EV_SYNC_OK) == 1);
    CHECK(has(0U, LINP_EV_PID_OK) == 2 && rec[2].id == 0x10U && rec[2].n == 0U);
    CHECK(linp_sci1.mode == LINP_M_RX && linp_sci1.n == 2U);
    at = nrec;
    rx(0xA5U, 0U);
    CHECK(linp_sci1.rx_cnt == 1U);
    rx(0x5AU, 0U);
    c = linp_checksum((const linp_u8 *)"\xA5\x5A", 2U, linp_pid_make(0x10U));
    rx(c, 0U);
    i = has(at, LINP_EV_RX_COMPLETED);
    CHECK(i >= 0);
    if (i >= 0)
    {
        CHECK(rec[i].id == 0x10U && rec[i].n == 2U && rec[i].d[0] == 0xA5U && rec[i].d[1] == 0x5AU);
    }
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    CHECK(DROPS() == 0U);
}

static void s_send(void)
{
    int i;

    reset();
    on_pid = decide_send;
    header(0x21U);
    CHECK(linp_sci1.mode == LINP_M_TX);
    CHECK(sci.ntx == 1U && sci.tx[0] == 0x11U);          /* the first byte goes out from the decision; the rest one per echo */
    echo_tx();
    CHECK(sci.ntx == 5U);
    CHECK(sci.tx[4] == linp_checksum(data4, 4U, linp_pid_make(0x21U)));
    i = has(0U, LINP_EV_TX_COMPLETED);
    CHECK(i >= 0 && rec[i].id == 0x21U);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    CHECK(DROPS() == 0U);
}

static void s_safety_net(void)
{
    unsigned i;

    reset();
    on_pid = 0;                                          /* the core decides nothing */
    header(0x05U);
    CHECK(linp_sci1.mode == LINP_M_IDLE && linp_sci1.ign == 1U);
    for (i = 0U; i < 5U; i++)
    {
        rx((linp_u8)(0x30U + i), 0U);                    /* another node's response */
    }
#if LINP_COUNTERS == 2
    CHECK(linp_sci1.cnt.orphan == 0U);
#endif
    CHECK(has(3U, LINP_EV_RX_COMPLETED) < 0);
}

static void s_decision_once(void)
{
    reset();
    on_pid = decide_send_twice;
    header(0x21U);
    CHECK(linp_sci1.mode == LINP_M_TX && linp_sci1.n == 4U);
#if LINP_COUNTERS == 2
    CHECK(linp_sci1.cnt.stale == 1U);
#endif
    /* a decision outside the event that asked for it is refused too */
    reset();
    op(LINP_OP_RECV, 0U, 2U, 0);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    on_pid = decide_ignore;
    header(0x06U);
    op(LINP_OP_SEND, 0U, 4U, data4);
    CHECK(linp_sci1.mode == LINP_M_IDLE && sci.ntx == 0U);
}

static void s_command_inside_event(void)
{
    /* a go-to-sleep taken inside the event stands: the handler does not undo it afterwards (DESIGN.md 4.2) */
    reset();
    on_pid = decide_sleep;
    header(0x3CU);
    CHECK(linp_sci1.mode == LINP_M_SLEEP);
}

static void s_ops_post_nothing(void)
{
    /* every operation in every mode: nothing delivered from inside it, nothing left in the latch (lite_seam.h rule 2) */
    static const linp_u8 ops[] = { LINP_OP_INIT, LINP_OP_DEINIT, LINP_OP_HEADER, LINP_OP_SEND, LINP_OP_RECV, LINP_OP_IGNORE, LINP_OP_ABORT, LINP_OP_SLEEP,
                                   LINP_OP_IDLE, LINP_OP_WAKEUP, LINP_OP_NOP, 0x7FU };
    unsigned mode;
    unsigned k;

    for (mode = 0U; mode < 6U; mode++)
    {
        for (k = 0U; k < sizeof(ops); k++)
        {
            unsigned before;

            reset();
            on_pid = (mode == 2U) ? decide_recv : ((mode == 3U) ? decide_send : 0);
            if (mode == 1U)
            {
                op(LINP_OP_SLEEP, 0U, 0U, 0);
            }
            else if ((mode == 2U) || (mode == 3U))
            {
                header(0x11U);
                rx(0x01U, 0U);
            }
            else if (mode == 4U)
            {
                brk();
                rx(0x55U, 0U);                           /* the PID comes next */
            }
            else if (mode == 5U)
            {
                op(LINP_OP_DEINIT, 0U, 0U, 0);
            }
            before = nrec;
            op(ops[k], 0x11U, 2U, data4);
            CHECK(nrec == before);
            CHECK(linp_sci1.dc_n == 0U);
        }
    }
    CHECK(bad_nested == 0);
}

static void s_errors(void)
{
    int i;

    reset();
    brk();
    rx(0x54U, 0U);                                       /* a wrong sync byte */
    i = has(0U, LINP_EV_SYNC_ERROR);
    CHECK(i >= 0 && rec[i].id == LINP_NO_ID);
    CHECK(LINP_NO_ID == 0xFFU);
    brk();
    rx(0x55U, LINP_SR1_FE);                              /* a framing error in the header */
    i = has(0U, LINP_EV_FRAME_ERROR);
    CHECK(i >= 0 && rec[i].id == LINP_NO_ID);
    on_pid = decide_recv;
    header(0x10U);
    rx(0x01U, 0U);
    rx(0x02U, 0U);
    rx(0x00U, 0U);                                       /* a wrong checksum */
    i = has(0U, LINP_EV_CHECKSUM_ERROR);
    CHECK(i >= 0 && rec[i].id == 0x10U);
    /* a response cut short by the next break: two events from one handler, in order */
    header(0x10U);
    rx(0x01U, 0U);
    nrec = 0U;
#if LINP_HAS_BREAK_WINDOW
    rx(0x00U, LINP_SR1_FE);                              /* with the detector off in the frame window the next break comes as a 0x00 with FE */
#if LINP_CUT_FRAME == LINP_CUT_RELOCK
    CHECK(nrec == 1U && rec[0].ev == LINP_EV_SHORT_RESPONSE && rec[0].id == 0x10U && linp_sci1.mode == LINP_M_IDLE);
    brk();                                               /* idle, detector on: a new header for the overrun case */
#else
    CHECK(nrec == 2U && rec[0].ev == LINP_EV_SHORT_RESPONSE && rec[0].id == 0x10U && rec[1].ev == LINP_EV_BREAK_OK);
#endif
#else
    brk();
    CHECK(nrec == 2U && rec[0].ev == LINP_EV_SHORT_RESPONSE && rec[0].id == 0x10U && rec[1].ev == LINP_EV_BREAK_OK);
#endif
    /* an overrun while receiving */
    rx(0x55U, 0U);
    rx(linp_pid_make(0x10U), 0U);
    nrec = 0U;
    rx(0x01U, LINP_SR1_OR);
    CHECK(has(0U, LINP_EV_RX_OVERRUN) == 0);
    CHECK(DROPS() == 0U);
}

static void s_sleep_and_wake(void)
{
    int i;

    reset();
    op(LINP_OP_SLEEP, 0U, 0U, 0);
    rx(0x00U, LINP_SR1_FE);                              /* a wake-up pulse */
    i = has(0U, LINP_EV_WAKEUP);
    CHECK(i >= 0 && linp_sci1.mode == LINP_M_IDLE);
    op(LINP_OP_SLEEP, 0U, 0U, 0);
    nrec = 0U;
    brk();                                               /* a break wakes too: wake-up, then the break */
    CHECK(nrec == 2U && rec[0].ev == LINP_EV_WAKEUP && rec[1].ev == LINP_EV_BREAK_OK);
    /* the node's own pulse */
    reset();
    op(LINP_OP_WAKEUP, 0U, 0U, 0);
    CHECK(linp_sci1.mode == LINP_M_WK && sci.ntx == 1U && sci.tx[0] == 0x80U);
    rx(0x80U, 0U);
    CHECK(linp_sci1.mode == LINP_M_IDLE && nrec == 0U);
}

#if !LINP_HAS_BIT_ERROR
static void s_overrun_while_sending(void)
{
    int i;

    reset();
    on_pid = decide_send;
    header(0x21U);
    nrec = 0U;
    rx(0x11U, LINP_SR1_OR);                              /* the echo was lost: with no bit-error flag, a read-back error */
    i = has(0U, LINP_EV_READBACK_ERROR);
    CHECK(i >= 0 && rec[i].id == 0x21U);
    CHECK(has(0U, LINP_EV_RX_OVERRUN) < 0);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    CHECK(sci.ntx == 1U);                                /* nothing more was written */
}
#endif

#if LINP_HAS_BIT_ERROR
static void s_bit_error(void)
{
    int i;

    reset();
    on_pid = decide_send;
    header(0x21U);
    nrec = 0U;
    sci.asr1 = (linp_u8)(sci.asr1 | LINP_ASR1_BERRIF);
    irq();
    i = has(0U, LINP_EV_READBACK_ERROR);
    CHECK(i >= 0 && rec[i].id == 0x21U);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
}
#endif

#if LINP_HAS_BREAK_WINDOW
static void s_break_window(void)
{
    reset();
    CHECK(seq_detect == 1U);                             /* INIT: off -> idle, detector on */
    on_pid = decide_recv;
    brk();
    CHECK(seq_window == 1U);                             /* idle -> RS: bytes on */
    rx(0x55U, 0U);
    rx(linp_pid_make(0x10U), 0U);
    rx(0x01U, 0U);
    rx(0x02U, 0U);
    rx(linp_checksum((const linp_u8 *)"\x01\x02", 2U, linp_pid_make(0x10U)), 0U);
    CHECK(linp_sci1.mode == LINP_M_IDLE);
    CHECK(seq_detect == 2U);                             /* the end of the frame re-arms the detector */
    op(LINP_OP_SLEEP, 0U, 0U, 0);
    CHECK(seq_window >= 2U);                             /* asleep, bytes on: a wake-up pulse arrives as a character */
}
#endif

#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME != LINP_CUT_DETECTOR)
static void s_cut_frame(void)
{
    reset();
    on_pid = decide_recv;
    header(0x10U);
    rx(0x01U, 0U);
    nrec = 0U;
    rx(0x00U, LINP_SR1_FE);                              /* a break cut the response after one byte */
    CHECK(nrec >= 1U && rec[0].ev == LINP_EV_SHORT_RESPONSE && rec[0].id == 0x10U);
#if LINP_CUT_FRAME == LINP_CUT_RELOCK
    CHECK(nrec == 1U && linp_sci1.mode == LINP_M_IDLE);
#else
    CHECK(nrec == 2U && rec[1].ev == LINP_EV_BREAK_OK && linp_sci1.mode == LINP_M_RS);
#endif
    reset();
    brk();
    nrec = 0U;
    rx(0x00U, LINP_SR1_FE);                              /* in the header: a framing error that names no frame */
    CHECK(nrec >= 1U && rec[0].ev == LINP_EV_FRAME_ERROR && rec[0].id == LINP_NO_ID);
}
#endif

#if LINP_EDGE_ACTIVITY
static void s_edge_activity(void)
{
    linp_u8 a;

    reset();
    a = linp_sci1.activity;
    sci.asr1 = (linp_u8)(sci.asr1 | LINP_ASR1_RXEDGIF);
    irq();
    CHECK(linp_sci1.activity == (linp_u8)(a + 1U));
    CHECK((sci.asr1 & LINP_ASR1_RXEDGIF) == 0U);
}
#endif

static void s_block_size(void)
{
    unsigned want = (LINP_ONE_INSTANCE ? 0U : 4U) + 8U + 5U + 9U + ((LINP_ROLE_SET == LINP_ROLES_BOTH) ? 12U : 0U) +
                    ((LINP_COUNTERS == 2) ? 46U : ((LINP_COUNTERS == 1) ? 28U : 0U));

    printf("block %u bytes\n", (unsigned)sizeof(linp_inst_t));
    CHECK(sizeof(linp_inst_t) == want);
}

typedef struct
{
    const char *name;
    void (*fn)(void);
} scen_t;

static const scen_t scens[] = {
    { "receive", s_receive },
    { "send", s_send },
    { "safety_net", s_safety_net },
    { "decision_once", s_decision_once },
    { "command_inside_event", s_command_inside_event },
    { "ops_post_nothing", s_ops_post_nothing },
    { "errors", s_errors },
    { "sleep_and_wake", s_sleep_and_wake },
#if !LINP_HAS_BIT_ERROR
    { "overrun_while_sending", s_overrun_while_sending },
#endif
#if LINP_HAS_BIT_ERROR
    { "bit_error", s_bit_error },
#endif
#if LINP_HAS_BREAK_WINDOW
    { "break_window", s_break_window },
#endif
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME != LINP_CUT_DETECTOR)
    { "cut_frame", s_cut_frame },
#endif
#if LINP_EDGE_ACTIVITY
    { "edge_activity", s_edge_activity },
#endif
    { "block_size", s_block_size },
};

int main(int argc, char **argv)
{
    size_t i;

    if ((argc < 2) || (strcmp(argv[1], "list") == 0))
    {
        for (i = 0U; i < sizeof(scens) / sizeof(scens[0]); i++)
        {
            printf("%s\n", scens[i].name);
        }
        return 0;
    }
    for (i = 0U; i < sizeof(scens) / sizeof(scens[0]); i++)
    {
        if (strcmp(argv[1], scens[i].name) == 0)
        {
            scens[i].fn();
            printf("%s: %s\n", scens[i].name, failures ? "FAIL" : "ok");
            return failures ? 1 : 0;
        }
    }
    printf("no scenario %s\n", argv[1]);
    return 2;
}
