/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine.c - the LIN byte engine of the S12X port. It runs as XGATE threads (one per SCI, one for the CPU's commands, one for the PIT
 * tick), written from DESIGN.md and from the MC9S12XE reference manual (chapter 20 SCI, 17 PIT, 10 XGATE); no vendor driver was read.
 *
 * RESTRICTED C (the XGATE subset, DESIGN.md section 2): unsigned char/short only, no division or multiplication except by powers of two
 * and by the constants of array indexing, no function pointers, no recursion, no switch on sparse values, no struct by value, no library
 * calls, loops of bounded length. All register access goes through linp_hal.h. The engine never reads a CPU object: it sees the shared
 * blocks of linp_shared.h only, and every shared field has one writer (the tag of the field).
 *
 * What it does, in one line each:
 *   linp_engine_sci(p)   one SCI interrupt: serve the SCI's flags (bytes, break, bit error) and advance the frame state machine;
 *   linp_engine_cmd()    the CPU's software trigger: take the commands the CPU queued for every SCI;
 *   linp_engine_tick()   the 500 us PIT tick: count it, ask the CPU to run the core's timeout service.
 * Nothing in here waits for the CPU. When the core must decide (PID received: send, receive or ignore the response) the engine posts the
 * event, goes on listening, holds the bytes that arrive meanwhile, and acts when the decision command comes (DESIGN.md 3.4).
 */
#include "linp_config.h"

#if defined(LINP_TARGET_S12X) && LINP_ENGINE_ON_XGATE
#pragma CODE_SEG XGATE_CODE            /* the firmware's linker parameter file places this section in RAM_FC (the XGATE cannot run from the flash the CPU sees) */
#endif
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_proto.h"
#include "linp_engine.h"

/* ---- the hardware layer's contract, version 2 (ports/common/DESIGN.md section 6, docs/PORT-CONTRACT.md): a hardware layer may define each of these; the defaults are
   the S12 SCI's behaviour and expand to the tokens the engine had before them ---- */
#ifndef LINP_HAS_BIT_ERROR
#define LINP_HAS_BIT_ERROR 1                    /* 0: no bit-error flag; an overrun while sending is a read-back error */
#endif
#ifndef LINP_HAS_BREAK_WINDOW
#define LINP_HAS_BREAK_WINDOW 0                 /* 1: the break detector hides bytes; set_mode calls LINP_SCI_SEQ_BREAK_DETECT and LINP_SCI_SEQ_FRAME_WINDOW */
#endif
#ifndef LINP_CUT_FRAME
#define LINP_CUT_FRAME LINP_CUT_DETECTOR        /* what a 0x00 with a framing error inside the frame window means */
#endif
#ifndef LINP_EDGE_ACTIVITY
#define LINP_EDGE_ACTIVITY 0                    /* 1: an RxD edge flag the round clears counts as bus activity */
#endif
#ifndef LINP_SCI_ACK
#define LINP_SCI_ACK(p, flag) LINP_WR(p, LINP_SCI_ASR1, flag)      /* acknowledge a break, bit-error or edge flag */
#endif
#ifndef LINP_SCI_SEQ_PUT
#define LINP_SCI_SEQ_PUT(p, b) LINP_WR(p, LINP_SCI_DRL, b)         /* write one byte to the transmitter */
#endif
#if (LINP_HAS_BIT_ERROR != 0) && (LINP_HAS_BIT_ERROR != 1)
#error "LINP_HAS_BIT_ERROR is 0 or 1"
#endif
#if (LINP_HAS_BREAK_WINDOW != 0) && (LINP_HAS_BREAK_WINDOW != 1)
#error "LINP_HAS_BREAK_WINDOW is 0 or 1"
#endif
#if (LINP_EDGE_ACTIVITY != 0) && (LINP_EDGE_ACTIVITY != 1)
#error "LINP_EDGE_ACTIVITY is 0 or 1"
#endif
#if (LINP_CUT_FRAME != LINP_CUT_DETECTOR) && (LINP_CUT_FRAME != LINP_CUT_RELOCK) && (LINP_CUT_FRAME != LINP_CUT_FE00)
#error "LINP_CUT_FRAME is LINP_CUT_DETECTOR, LINP_CUT_RELOCK or LINP_CUT_FE00"
#endif
#if (LINP_CUT_FRAME != LINP_CUT_DETECTOR) && !LINP_HAS_BREAK_WINDOW
#error "LINP_CUT_FRAME other than LINP_CUT_DETECTOR needs LINP_HAS_BREAK_WINDOW 1: without a break window the hardware's break flag reports the break"
#endif

/* The interrupt model (ports/common/DESIGN.md section 9.3). A port may declare it; by default it follows from the build: the engine on the XGATE, or a raised build
   (LINP_RAISED from the hardware layer's levels), is the raised form with a doorbell, every other build is one level. A declared model must match the build. */
#ifndef LINP_IRQ_MODEL
#if LINP_ENGINE_ON_XGATE || (defined(LINP_RAISED) && LINP_RAISED)
#define LINP_IRQ_MODEL LINP_IRQ_RAISED_DOORBELL
#else
#define LINP_IRQ_MODEL LINP_IRQ_ONE_LEVEL
#endif
#endif
#if (LINP_IRQ_MODEL != LINP_IRQ_ONE_LEVEL) && (LINP_IRQ_MODEL != LINP_IRQ_RAISED_DOORBELL)
#error "LINP_IRQ_MODEL is LINP_IRQ_ONE_LEVEL or LINP_IRQ_RAISED_DOORBELL"
#endif
#if (LINP_IRQ_MODEL == LINP_IRQ_ONE_LEVEL) && (LINP_ENGINE_ON_XGATE || (defined(LINP_RAISED) && LINP_RAISED))
#error "LINP_IRQ_MODEL is one level, but the engine runs above the core's level (on the XGATE, or LINP_RAISED)"
#endif
#if (LINP_IRQ_MODEL == LINP_IRQ_RAISED_DOORBELL) && !(LINP_ENGINE_ON_XGATE || (defined(LINP_RAISED) && LINP_RAISED))
#error "LINP_IRQ_MODEL is raised with a doorbell, but this build has no doorbell (the engine on the CPU and LINP_RAISED 0)"
#endif
#if LINP_DIRECT_CALL && (LINP_IRQ_MODEL != LINP_IRQ_ONE_LEVEL)
#error "LINP_DIRECT_CALL needs LINP_IRQ_MODEL one level: the engine's interrupt runs the core's code"
#endif

/* The response buffers: a responder in direct-call mode sends from the buffer it receives into (the decision comes before any response byte). */
#if LINP_DIRECT_CALL && (LINP_ROLE_SET == LINP_ROLES_RESPONDER)
#define LINP_TXB(p) ((p)->pend)
#else
#define LINP_TXB(p) p->txb
#endif
#define LINP_RXB(p) p->pend

/* Counting, by counter set. LINP_SAT_INC and LINP_CTR_INC count the common set (LINP_COUNTERS 1 and 2), LINP_SAT_INC2 the counters of the full block only. */
#if LINP_COUNTERS > 0
/* A saturating counter. A function, not an inline macro: one copy for the twenty places that count, and no do { } while (0), whose constant condition the XGATE compiler reports. */
static void sat_inc(linp_u16 *x)
{
    if (*x != 0xFFFFU)
    {
        *x = (linp_u16)(*x + 1U);
    }
}

#define LINP_SAT_INC(x) sat_inc(&(x))

/* A frame total: 32 bits as two 16-bit halves, high word first (the XGATE has no 32-bit add); it wraps at 2^32, which an hour of traffic does not approach. */
static void inc32(linp_u32 *x)
{
    x->lo = (linp_u16)(x->lo + 1U);
    if (x->lo == 0U)
    {
        x->hi = (linp_u16)(x->hi + 1U);
    }
}

#define LINP_CTR_INC(x) inc32(&(x))
#else
#define LINP_SAT_INC(x) ((void)0)
#define LINP_CTR_INC(x) ((void)0)
#endif
#if LINP_COUNTERS == 2
#define LINP_SAT_INC2(x) LINP_SAT_INC(x)
#else
#define LINP_SAT_INC2(x) ((void)0)
#endif
#if LINP_ONE_INSTANCE
#define LINP_SLOT_OF(p) 0U
#else
#define LINP_SLOT_OF(p) p->slot
#endif

/* ---- trace ----------------------------------------------------------------------------------------------------------------------------- */
#if (LINP_XG_TRACE != 0) && (LINP_TRACE_DEPTH > 0U)
static void trace(const linp_inst_t *p, linp_u8 kind, linp_u8 a, linp_u8 b)
{
    linp_u8 h;
    linp_trace_t *t;

#if LINP_ONE_INSTANCE
    (void)p;                             /* one instance: the slot is 0, and the block is not read */
#endif
    h = linp_glob.xg_trace_head;
    t = &linp_glob.xg_trace[h];
    t->t = LINP_TIME16();
    t->tick = (linp_u8)(linp_glob.tick & 0xFFU);
    t->kind = (linp_u8)(kind | (linp_u8)(LINP_SLOT_OF(p) << 4));
    t->a = a;
    t->b = b;
    linp_glob.xg_trace_head = (linp_u8)((h + 1U) & (LINP_TRACE_DEPTH - 1U));
}
#define LINP_TRACE(p, kind, a, b) trace((p), (kind), (a), (b))
#else
#define LINP_TRACE(p, kind, a, b) ((void)0)
#endif

/* ---- events to the CPU ----------------------------------------------------------------------------------------------------------------- */
/* Queue an event; the ring holds LINP_EVT_DEPTH - 1 entries and a full ring drops the NEW event (counted), because only the CPU may move the
   tail. `data` (n bytes, may be 0) travels by value. */
#if LINP_DIRECT_CALL
/* Direct-call mode: latch the event (at most two per handler, a third is dropped and counted); dc_flush hands them to the adapter when the handler returns. `n` and
   `data` are not kept: RX_COMPLETED's are the engine's own `n` and buffer at that time. */
static void ev_post(linp_inst_t *p, linp_u8 ev, linp_u8 id, linp_u8 n, const linp_u8 *data)
{
    (void)n;
    (void)data;
    if (p->dc_n >= 2U)
    {
        LINP_SAT_INC2(p->cnt.evdrop);
        return;
    }
    p->dc_ev[p->dc_n] = ev;
    p->dc_id[p->dc_n] = id;
    p->dc_n = (linp_u8)(p->dc_n + 1U);
}
#else
static void ev_post(linp_inst_t *p, linp_u8 ev, linp_u8 id, linp_u8 n, const linp_u8 *data)
{
    linp_u8 h;
    linp_u8 nx;
    linp_u8 i;
    linp_evt_t *e;

    h = p->evt_head;
    nx = (linp_u8)((h + 1U) & (LINP_EVT_DEPTH - 1U));
    if (nx == p->evt_tail)
    {
        LINP_SAT_INC(p->cnt.evdrop);
        return;
    }
    e = &p->evt[h];
    e->ev = ev;
    e->id = id;
    e->n = n;
    e->ep = p->ep;
    e->tk = (linp_u8)(linp_glob.tick & 0xFFU);
    if (data != 0)
    {
        for (i = 0U; (i < n) && (i < 8U); i++)
        {
            e->d[i] = data[i];
        }
    }
    p->evt_head = nx;                    /* published last: the CPU never sees a half-written entry */
    p->fresh = 1U;
}
#endif

static void set_mode(linp_inst_t *p, linp_u8 m)
{
    if (p->mode != m)
    {
#if LINP_HAS_BREAK_WINDOW
        if (p->mode == LINP_M_RS)
        {
            p->ign = 0U;                 /* the RS restart's mark (on_break) ends with RS, whatever ends it */
        }
#endif
        p->mode = m;
#if LINP_HAS_BREAK_WINDOW
        if ((m == LINP_M_IDLE) || (m == LINP_M_WK))
        {
            LINP_SCI_SEQ_BREAK_DETECT(p);    /* detector on: a new header is looked for; in WK it hides our own pulse, and a break that meets the pulse is flagged (LP-8.9) */
        }
        else if (m != LINP_M_OFF)
        {
            LINP_SCI_SEQ_FRAME_WINDOW(p);    /* detector off, bytes on */
        }
#endif
        LINP_TRACE(p, LINP_T_MODE, m, 0U);
    }
}

/* An error to the trace and to the CPU: the trace entry names the event and the byte or id that went with it (`tb`), the event carries `eid`. One function for the dozen places that
   report an error: the XGATE has no room for a dozen copies of the same two calls (RAM_FC is 3840 bytes, DESIGN.md 5). */
static void err_ev(linp_inst_t *p, linp_u8 ev, linp_u8 tb, linp_u8 eid)
{
    LINP_TRACE(p, LINP_T_ERR, ev, tb);
#if (LINP_XG_TRACE == 0) || (LINP_TRACE_DEPTH == 0U)
    (void)tb;
#endif
    ev_post(p, ev, eid, 0U, 0);
}

/* ---- SCI -------------------------------------------------------------------------------------------------------------------------------- */
static void sci_put(linp_inst_t *p, linp_u8 b)
{
    LINP_SCI_SEQ_PUT(p, b);
}

#if LINP_ROLE_SET == LINP_ROLES_BOTH
static void sci_break(linp_inst_t *p)
{
    LINP_SCI_SEQ_BREAK(p);               /* toggle SBK: one break character of 13 bit times then at least one recessive bit; the register is written whole, never read-modified */
}
#endif

static void sci_init(linp_inst_t *p, linp_u8 sbr_hi, linp_u8 sbr_lo)
{
    LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo);    /* the register sequence of the SCI block version (linp_sci_v5.h) */
}

/* ---- frame state ------------------------------------------------------------------------------------------------------------------------ */
static void frame_reset(linp_inst_t *p)
{
    p->k = 0U;
    p->n = 0xFFU;
    p->rx_cnt = 0U;
    p->ign = 0U;
}

static void to_idle(linp_inst_t *p)
{
    set_mode(p, LINP_M_IDLE);
}

#if !LINP_DIRECT_CALL
/* The CPU's decision for a PID event has arrived: how long it took (TCNT ticks). Nothing waited for it; this is what the old engine's spin measured. */
static void dec_measure(linp_inst_t *p)
{
    linp_u16 d;

    d = (linp_u16)(LINP_TIME16() - p->t_pid);
    p->cnt.dec_last = d;
    if (d > p->cnt.dec_max)
    {
        p->cnt.dec_max = d;
    }
    LINP_CTR_INC(p->cnt.dec_n);
}
#endif

static void wake_event(linp_inst_t *p)
{
    LINP_SAT_INC(p->cnt.wake);
    LINP_TRACE(p, LINP_T_WAKE, 0U, 0U);
    ev_post(p, LINP_EV_WAKEUP, 0U, 0U, 0);
}

static void wake(linp_inst_t *p)
{
    to_idle(p);
    wake_event(p);
}

static void readback_error(linp_inst_t *p)
{
    linp_u8 id;

#if LINP_ROLE_SET == LINP_ROLES_BOTH
    id = ((p->mode == LINP_M_TX)) ? p->id : p->hid;
#else
    id = p->id;
#endif
    LINP_SAT_INC(p->cnt.rdbk);
    err_ev(p, LINP_EV_READBACK_ERROR, id, id);
    to_idle(p);
}

static void pid_ok(linp_inst_t *p, linp_u8 pid)
{
    p->pid = pid;
    p->id = (linp_u8)(pid & 0x3FU);
#if LINP_DIRECT_CALL
    frame_reset(p);
    set_mode(p, LINP_M_AW);
    LINP_TRACE(p, LINP_T_PID, p->id, 0U);
    ev_post(p, LINP_EV_PID_OK, p->id, 0U, 0);
#else
    p->fseq = (linp_u8)(p->fseq + 1U);
    frame_reset(p);
    p->t_pid = LINP_TIME16();
    set_mode(p, LINP_M_AW);
    LINP_TRACE(p, LINP_T_PID, p->id, p->fseq);
    ev_post(p, LINP_EV_PID_OK, p->id, p->fseq, 0);
#endif
}

static void rx_complete(linp_inst_t *p)
{
    linp_u8 c;

    c = linp_checksum(LINP_RXB(p), p->n, p->pid);
    if (c != LINP_RXB(p)[p->n])
    {
        LINP_SAT_INC(p->cnt.csum);
        err_ev(p, LINP_EV_CHECKSUM_ERROR, p->id, p->id);
    }
    else
    {
        LINP_CTR_INC(p->cnt.rx_ok);
        LINP_TRACE(p, LINP_T_RXDONE, p->id, p->n);
        ev_post(p, LINP_EV_RX_COMPLETED, p->id, p->n, LINP_RXB(p));
    }
    to_idle(p);
}

/* The next response byte to the SCI, or the end of the response. p->k counts bytes whose echo has been confirmed. */
static void tx_next(linp_inst_t *p)
{
    if (p->k > p->n)
    {
        LINP_CTR_INC(p->cnt.tx_ok);
        LINP_TRACE(p, LINP_T_TXDONE, p->id, p->n);
        to_idle(p);
        ev_post(p, LINP_EV_TX_COMPLETED, p->id, 0U, 0);
    }
    else
    {
        sci_put(p, LINP_TXB(p)[p->k]);
    }
}

/* ---- what the SCI tells us ------------------------------------------------------------------------------------------------------------- */
static void on_break(linp_inst_t *p)
{
    linp_u8 m;

    m = p->mode;
    p->activity = (linp_u8)(p->activity + 1U);
    p->ign = 0U;                         /* a break ends the frame in progress, ignored or not */
    LINP_CTR_INC(p->cnt.brk);
    LINP_TRACE(p, LINP_T_BREAK, m, 0U);
    if (m == LINP_M_OFF)
    {
        return;
    }
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    if (m == LINP_M_HB)
    {
        /* our own break came back: the header goes on with the sync byte. From sleep, the break is the node's wake-up, reported first (LP-11.6) */
        if (p->hsleep != 0U)
        {
            p->hsleep = 0U;
            wake_event(p);
        }
        ev_post(p, LINP_EV_BREAK_OK, 0U, 0U, 0);
        set_mode(p, LINP_M_HS);
        sci_put(p, 0x55U);
        return;
    }
#endif
    if (m == LINP_M_SLEEP)
    {
        wake(p);
#if defined(LINP_TARGET_HOST)
        if (LINP_FHL() != 0U)            /* a run-time switch on the host, so both settings are tested */
        {
            return;                      /* woken by this break; its header finds the node idle (ISO 17987-2 5.3.2 allows it) */
        }
#elif LINP_FIRST_HEADER_LOST
        return;                          /* woken by this break; its header finds the node idle (ISO 17987-2 5.3.2 allows it): the build-time choice */
#endif
    }
    else if ((m == LINP_M_RX) && (p->k != 0U))
    {
        LINP_SAT_INC(p->cnt.shrt);
        err_ev(p, LINP_EV_SHORT_RESPONSE, p->id, p->id);
    }
    set_mode(p, LINP_M_RS);
#if LINP_HAS_BREAK_WINDOW
    if (m == LINP_M_WK)
    {
        p->ign = 2U;                     /* the flag met our own pulse: in RS a 0x00 with FE is then the commander's break (on_byte); ign is not read in RS */
    }
#endif
    ev_post(p, LINP_EV_BREAK_OK, 0U, 0U, 0);
}

#if LINP_HAS_BIT_ERROR
static void on_berr(linp_inst_t *p)
{
    linp_u8 m;

    m = p->mode;
    p->activity = (linp_u8)(p->activity + 1U);
    LINP_SAT_INC2(p->cnt.berr);
    LINP_TRACE(p, LINP_T_BERR, m, 0U);
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    if ((m == LINP_M_HB) || (m == LINP_M_HS) || (m == LINP_M_HP) || (m == LINP_M_TX))
#else
    if (m == LINP_M_TX)
#endif
    {
        readback_error(p);
    }
    else if (m == LINP_M_WK)
    {
        to_idle(p);                      /* somebody else holds the bus: the pulse did not go out whole; nothing to tell the core */
    }
}
#endif

#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME != LINP_CUT_DETECTOR)
/* A character 0x00 with a framing error inside the frame window is a break that cut the frame (the detector is off there): reported as a short response when a
   response byte had come, as a framing error otherwise; then idle, which re-arms the detector. LINP_CUT_FE00 takes the character as the break as well. */
static void cut_frame(linp_inst_t *p, linp_u8 m)
{
    if (((m == LINP_M_AW) || (m == LINP_M_RX)) && (p->k != 0U))
    {
        LINP_SAT_INC(p->cnt.shrt);
        err_ev(p, LINP_EV_SHORT_RESPONSE, p->id, p->id);
    }
    else
    {
        err_ev(p, LINP_EV_FRAME_ERROR, 0U, ((m == LINP_M_AW) || (m == LINP_M_RX)) ? p->id : LINP_NO_ID);
    }
    to_idle(p);
#if LINP_CUT_FRAME == LINP_CUT_FE00
    on_break(p);
#endif
}
#endif

#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME == LINP_CUT_FE00)
/* LINP_CUT_FE00: a received 0x00 with a framing error inside the frame window, a received frame's or the node's own response, is a break that ends the frame
   (contract H10). Read before the byte is handled, so an overrun of the same handler is left to the frame's own error (contract S4: two events at most). */
static linp_u8 fe00_cut(const linp_inst_t *p, linp_u8 b, linp_u8 sr1)
{
    linp_u8 m;

    m = p->mode;
    return (linp_u8)((b == 0x00U) && ((sr1 & LINP_SR1_RDRF) != 0U) && ((sr1 & LINP_SR1_FE) != 0U) &&
                     ((m == LINP_M_RS) || (m == LINP_M_RP) || (m == LINP_M_AW) || (m == LINP_M_RX) || (m == LINP_M_TX)));
}
#endif

#if !LINP_HAS_BIT_ERROR
/* The modes in which the node's own byte is on the bus and its echo is awaited. */
static linp_u8 echo_awaited(linp_u8 m)
{
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    return (linp_u8)((m == LINP_M_TX) || (m == LINP_M_HB) || (m == LINP_M_HS) || (m == LINP_M_HP));
#else
    return (linp_u8)(m == LINP_M_TX);
#endif
}
#endif

static void on_byte(linp_inst_t *p, linp_u8 b, linp_u8 sr1)
{
    linp_u8 m;
    linp_u8 fe;
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME == LINP_CUT_FE00)
    linp_u8 cut;

    cut = fe00_cut(p, b, sr1);
#endif

    p->activity = (linp_u8)(p->activity + 1U);
    if ((sr1 & LINP_SR1_NF) != 0U)
    {
        LINP_SAT_INC(p->cnt.nf);
    }
#if !LINP_HAS_BIT_ERROR
    if (((sr1 & LINP_SR1_OR) != 0U) && (echo_awaited(p->mode) != 0U))
    {
        LINP_SAT_INC(p->cnt.ovr);        /* without a bit-error flag a lost echo is the only sign of a collision: a read-back error */
        readback_error(p);
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME == LINP_CUT_FE00)
        if (cut != 0U)
        {
            on_break(p);                 /* FE00: the character is the break that cut our response */
        }
#endif
        return;
    }
#endif
    if ((sr1 & LINP_SR1_OR) != 0U)
    {
        LINP_SAT_INC(p->cnt.ovr);        /* the byte that arrived on top of an unread one is lost; the frame goes on without it */
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME == LINP_CUT_FE00)
        if (cut == 0U)                   /* FE00: a frame this character cuts reports its own error; the loss goes with it (contract S4) */
#endif
#if LINP_DIRECT_CALL
        err_ev(p, LINP_EV_RX_OVERRUN, p->id, ((p->mode == LINP_M_AW) || (p->mode == LINP_M_RX) || (p->mode == LINP_M_TX)) ? p->id : LINP_NO_ID);   /* a header-phase error names no frame (contract S6) */
#else
        err_ev(p, LINP_EV_RX_OVERRUN, p->id, p->id);
#endif
    }
    if ((sr1 & LINP_SR1_RDRF) == 0U)
    {
        return;                          /* only OR was set: the dummy read of the data register was all that was needed */
    }
    fe = (linp_u8)(sr1 & LINP_SR1_FE);
    if (fe != 0U)
    {
        LINP_SAT_INC(p->cnt.fe);
    }
    m = p->mode;
    if ((fe != 0U) && ((m == LINP_M_RS) || (m == LINP_M_RP) || (m == LINP_M_AW) || (m == LINP_M_RX)))
    {
        /* a framing error in the header or in a received response: nothing more can be trusted of this frame */
#if LINP_HAS_BREAK_WINDOW
        if ((b == 0x00U) && (m == LINP_M_RS) && (p->ign == 2U))
        {
            on_break(p);                 /* the flag that met our pulse was another node's pulse: this break, where the sync was due, starts the header again */
            return;
        }
#endif
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME != LINP_CUT_DETECTOR)
        if (b == 0x00U)
        {
            cut_frame(p, m);
            return;
        }
#endif
        err_ev(p, LINP_EV_FRAME_ERROR, ((m == LINP_M_AW) || (m == LINP_M_RX)) ? p->id : 0U, ((m == LINP_M_AW) || (m == LINP_M_RX)) ? p->id : LINP_NO_ID);
        to_idle(p);
        return;
    }
    if (m == LINP_M_SLEEP)
    {
        if ((b & 0x0FU) == 0U)
        {
            /* a dominant pulse of 4.5 bit times or more (234 us at 19.2 kbit/s) arrives as 0xF0 .. 0x00: a wake-up (ISO 17987-2 5.3.1 sends 250 us to 5 ms) */
            wake(p);
        }
    }
    else if (m == LINP_M_RS)
    {
        if (b != 0x55U)
        {
            LINP_SAT_INC(p->cnt.hdr);
            err_ev(p, LINP_EV_SYNC_ERROR, b, LINP_NO_ID);
            to_idle(p);
        }
        else
        {
            LINP_TRACE(p, LINP_T_SYNC, 0U, 0U);
            ev_post(p, LINP_EV_SYNC_OK, 0U, 0U, 0);
            set_mode(p, LINP_M_RP);
        }
    }
    else if (m == LINP_M_RP)
    {
        if (linp_pid_check(b) == 0xFFU)
        {
            LINP_SAT_INC(p->cnt.hdr);
            err_ev(p, LINP_EV_PID_ERROR, b, (linp_u8)(b & 0x3FU));
            to_idle(p);
        }
        else
        {
            pid_ok(p, b);
        }
    }
    else if ((m == LINP_M_AW) || (m == LINP_M_RX))
    {
        if (p->k < 9U)
        {
            LINP_RXB(p)[p->k] = b;
            p->k = (linp_u8)(p->k + 1U);
        }
        /* published for GetReceiveStatus: data bytes so far, never more than the number the CPU asked for */
        p->rx_cnt = (linp_u8)((p->k > 8U) ? 8U : p->k);
        if (m == LINP_M_RX)
        {
            if (p->rx_cnt > p->n)
            {
                p->rx_cnt = p->n;
            }
            if (p->k > p->n)
            {
                rx_complete(p);
            }
        }
    }
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    else if (m == LINP_M_HS)
    {
        if ((fe != 0U) || (b != 0x55U))
        {
            readback_error(p);
        }
        else
        {
            ev_post(p, LINP_EV_SYNC_OK, 0U, 0U, 0);
            set_mode(p, LINP_M_HP);
            sci_put(p, p->pid);
        }
    }
    else if (m == LINP_M_HP)
    {
        if ((fe != 0U) || (b != p->pid))
        {
            readback_error(p);
        }
        else
        {
            pid_ok(p, b);
        }
    }
#endif
    else if (m == LINP_M_TX)
    {
        if ((fe != 0U) || (b != LINP_TXB(p)[p->k]))
        {
            readback_error(p);
#if LINP_HAS_BREAK_WINDOW && (LINP_CUT_FRAME == LINP_CUT_FE00)
            if (cut != 0U)
            {
                on_break(p);             /* FE00: the character is a break that cut our own response (contract H10) */
            }
#endif
        }
        else
        {
            p->k = (linp_u8)(p->k + 1U);
            tx_next(p);
        }
    }
    else if (m == LINP_M_WK)
    {
        if (b == 0x80U)
        {
            to_idle(p);                  /* the echo of our own wake-up pulse */
        }
    }
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    else if (m == LINP_M_HB)
    {
        readback_error(p);               /* a byte where our break should have come back */
    }
#endif
    else if (p->ign == 0U)
    {
        LINP_SAT_INC2(p->cnt.orphan);     /* idle: a byte with no break in front of it and no frame of another node under way, ignored */
    }
    else
    {
        /* the response of a frame this node answered IGNORE for: another node's bytes, not stray ones */
    }
}

/* ---- commands from the CPU ------------------------------------------------------------------------------------------------------------ */
static void do_cmd(linp_inst_t *p, const linp_cmd_t *c)
{
    linp_u8 op;
    linp_u8 i;
    linp_u8 m;
    linp_u8 ok;

    op = c->op;
    m = p->mode;
#if !LINP_DIRECT_CALL
    p->ep = c->ep;                       /* every command carries the CPU side's epoch at the time it was queued: the engine adopts it, in order */
    p->cmd_seen = (linp_u16)(p->cmd_seen + 1U);
#endif
    LINP_TRACE(p, LINP_T_CMD, op, c->a);
    if (op == LINP_OP_INIT)
    {
        sci_init(p, c->a, c->n);
        frame_reset(p);
        p->activity = 0U;
#if LINP_DIRECT_CALL
        p->dc_n = 0U;
#else
        p->fresh = 0U;
#endif
        set_mode(p, LINP_M_IDLE);
    }
    else if (op == LINP_OP_DEINIT)
    {
        LINP_SCI_SEQ_DEINIT(p, m != LINP_M_OFF);       /* transmitter, receiver and the receive interrupt off, and the break and bit-error detectors with their interrupts: the SCI is silent until the next INIT (the firmware's pilot.unplug) */
        set_mode(p, LINP_M_OFF);
    }
    else if (m == LINP_M_OFF)
    {
        /* not initialised: nothing else is honoured */
    }
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    else if (op == LINP_OP_HEADER)
    {
        p->hid = (linp_u8)(c->a & 0x3FU);
        p->pid = linp_pid_make(c->a);
        frame_reset(p);
        p->hsleep = (m == LINP_M_SLEEP) ? 1U : 0U;      /* the commander's own break is its wake-up (LP-11.6); reported when the break is back */
        set_mode(p, LINP_M_HB);
        sci_break(p);
    }
#endif
    else if ((op == LINP_OP_SEND) || (op == LINP_OP_RECV) || (op == LINP_OP_IGNORE))
    {
        /* the decision for the PID event of frame sequence `a`: only while that frame is awaiting it (a newer break or a forced mode makes it stale) */
#if LINP_DIRECT_CALL
        ok = (linp_u8)((m == LINP_M_AW) && (p->n == 0xFFU));      /* inside the event that asked for it: nothing can be stale, only made twice */
#else
        ok = (linp_u8)((m == LINP_M_AW) && (c->a == p->fseq));
#endif
        if ((op != LINP_OP_IGNORE) && ((c->n < 1U) || (c->n > 8U)))
        {
            ok = 0U;
        }
        if (ok == 0U)
        {
            LINP_SAT_INC2(p->cnt.stale);
        }
        else
        {
#if !LINP_DIRECT_CALL
            dec_measure(p);
#endif
            if (op == LINP_OP_IGNORE)
            {
                to_idle(p);
                p->ign = 1U;                     /* what follows until the next break is another node's response */
            }
            else if (op == LINP_OP_RECV)
            {
                p->n = c->n;
                set_mode(p, LINP_M_RX);
                if (p->rx_cnt > p->n)
                {
                    p->rx_cnt = p->n;
                }
                if (p->k > p->n)
                {
                    rx_complete(p);          /* the whole response was already in */
                }
            }
            else
            {
                for (i = 0U; (i < c->n) && (i < 8U); i++)
                {
                    LINP_TXB(p)[i] = c->d[i];
                }
                LINP_TXB(p)[c->n] = linp_checksum(c->d, c->n, p->pid);
                p->n = c->n;
                p->k = 0U;
                p->rx_cnt = 0U;
                p->activity = (linp_u8)(p->activity + 1U);
                set_mode(p, LINP_M_TX);
                tx_next(p);
            }
        }
    }
    else if ((op == LINP_OP_ABORT) || (op == LINP_OP_IDLE))
    {
        if (m != LINP_M_SLEEP)
        {
            frame_reset(p);
            to_idle(p);
        }
    }
    else if (op == LINP_OP_SLEEP)
    {
        frame_reset(p);
        set_mode(p, LINP_M_SLEEP);
    }
    else if (op == LINP_OP_WAKEUP)
    {
        p->activity = (linp_u8)(p->activity + 1U);
        frame_reset(p);
        set_mode(p, LINP_M_WK);
        sci_put(p, 0x80U);               /* start bit and seven zero bits: 8 bit times, 417 us dominant, inside 250 us .. 5 ms (ISO 17987-2 5.3.1) */
    }
#if !LINP_DIRECT_CALL
    else if (op == LINP_OP_NUDGE)
    {
        p->fresh = 1U;
    }
#endif
    else
    {
        /* LINP_OP_NOP and anything unknown */
    }
}

#if LINP_DIRECT_CALL
/* ---- direct-call mode: the latch to the adapter, and commands as a call ---------------------------------------------------------------- */
/* At the end of each SCI-flag handler, when the engine's state for that byte is final: hand the latched events to the adapter in order. A core that commands from
   inside an event (the decision, a go-to-sleep) is not undone by the handler afterwards. If the frame is still awaiting a decision after its PID event, the core
   made none: the frame is ignored (the safety net of ports/common/DESIGN.md section 4.2). */
static void dc_flush(linp_inst_t *p)
{
    linp_u8 i;
    linp_u8 ev;
    linp_u8 pid_seen;

    pid_seen = 0U;
    for (i = 0U; (i < p->dc_n) && (i < 2U); i++)
    {
        ev = p->dc_ev[i];
        if (ev == LINP_EV_RX_COMPLETED)
        {
            LINP_DC_DELIVER(p, ev, p->dc_id[i], p->n, LINP_RXB(p));
        }
        else
        {
            LINP_DC_DELIVER(p, ev, p->dc_id[i], 0U, 0);
        }
        if (ev == LINP_EV_PID_OK)
        {
            pid_seen = 1U;
        }
    }
    p->dc_n = 0U;
    if ((pid_seen != 0U) && (p->mode == LINP_M_AW) && (p->n == 0xFFU))
    {
        to_idle(p);
        p->ign = 1U;
    }
}

void linp_engine_op(linp_inst_t *p, linp_u8 op, linp_u8 a, linp_u8 n, const linp_u8 *d)
{
    linp_cmd_t c;
    linp_u8 i;

    c.op = op;
    c.a = a;
    c.n = n;
    c.ep = 0U;
    for (i = 0U; i < 8U; i++)
    {
        c.d[i] = ((d != 0) && (i < n)) ? d[i] : 0U;
    }
    do_cmd(p, &c);
}
#else
static void take_cmds(linp_inst_t *p)
{
    linp_u8 t;
    linp_u8 guard;

    guard = 0U;
    while ((p->cmd_tail != p->cmd_head) && (guard < (linp_u8)(LINP_CMD_DEPTH << 1)))
    {
        t = p->cmd_tail;
        do_cmd(p, &p->cmd[t]);
        p->cmd_tail = (linp_u8)((t + 1U) & (LINP_CMD_DEPTH - 1U));   /* the slot is free only now: the CPU may rewrite it */
        guard = (linp_u8)(guard + 1U);
    }
}

/* ---- thread bodies --------------------------------------------------------------------------------------------------------------------- */
static void notify_if_fresh(linp_inst_t *p)
{
    if (p->fresh != 0U)
    {
        p->fresh = 0U;
        LINP_XG_NOTIFY_CPU(p->sci);
    }
}
#endif

#if LINP_COUNTERS == 2
static void thread_time(linp_inst_t *p, linp_u16 t0)
{
    linp_u16 d;

    d = (linp_u16)(LINP_TIME16() - t0);
    if (d > p->cnt.thr_max)
    {
        p->cnt.thr_max = d;
    }
}
#endif

/* One SCI interrupt. Status before data (RM 20.3.2.7: a flag is cleared by reading SCISR1 with it set and then reading SCIDRL), the alternate
   status register for break and bit error. Bounded: at most LINP_SCI_ROUNDS passes; whatever is left raises the interrupt again. */
#define LINP_SCI_ROUNDS 6U

void linp_engine_sci(linp_inst_t *p)
{
    linp_u8 sr1;
    linp_u8 asr1;
    linp_u8 b;
    linp_u8 round;
#if LINP_COUNTERS == 2
    linp_u16 t0;
#endif

    if (p->mode == LINP_M_OFF)
    {
        return;                          /* not initialised: the SCI's registers are not in the alternate map yet, touch nothing */
    }
#if LINP_COUNTERS == 2
    t0 = LINP_TIME16();
#endif
    for (round = 0U; round < LINP_SCI_ROUNDS; round++)
    {
        sr1 = LINP_RD(p, LINP_SCI_SR1);
        asr1 = LINP_RD(p, LINP_SCI_ASR1);
#if LINP_HAS_BIT_ERROR
        if (((sr1 & (LINP_SR1_RDRF | LINP_SR1_OR)) == 0U) && ((asr1 & (LINP_ASR1_BKDIF | LINP_ASR1_BERRIF | LINP_ASR1_RXEDGIF)) == 0U))
#else
        if (((sr1 & (LINP_SR1_RDRF | LINP_SR1_OR)) == 0U) && ((asr1 & (LINP_ASR1_BKDIF | LINP_ASR1_RXEDGIF)) == 0U))
#endif
        {
            break;
        }
        if ((asr1 & LINP_ASR1_RXEDGIF) != 0U)
        {
            LINP_SCI_ACK(p, LINP_ASR1_RXEDGIF);
#if LINP_EDGE_ACTIVITY
            p->activity = (linp_u8)(p->activity + 1U);
#endif
        }
        if ((sr1 & (LINP_SR1_RDRF | LINP_SR1_OR)) != 0U)
        {
            b = LINP_RD(p, LINP_SCI_DRL);
            on_byte(p, b, sr1);
#if LINP_DIRECT_CALL
            dc_flush(p);
#endif
        }
#if LINP_HAS_BIT_ERROR
        if ((asr1 & LINP_ASR1_BERRIF) != 0U)
        {
            LINP_SCI_ACK(p, LINP_ASR1_BERRIF);
            on_berr(p);
#if LINP_DIRECT_CALL
            dc_flush(p);
#endif
        }
#endif
        if ((asr1 & LINP_ASR1_BKDIF) != 0U)
        {
            LINP_SCI_ACK(p, LINP_ASR1_BKDIF);
#if LINP_HAS_BREAK_WINDOW
            if ((p->mode != LINP_M_IDLE) && (p->mode != LINP_M_WK) && (p->mode != LINP_M_SLEEP))
            {
                continue;                /* the frame window: a stray flag (the RM may set it at 10 bit times with LBKDE 0, also for a 0x00 data byte) is only cleared */
            }
#endif
            on_break(p);
#if LINP_DIRECT_CALL
            dc_flush(p);
#endif
        }
    }
#if !LINP_DIRECT_CALL
    notify_if_fresh(p);
#endif
#if LINP_COUNTERS == 2
    thread_time(p, t0);
#endif
}

#if !LINP_DIRECT_CALL
/* The CPU's software trigger. The trigger is cleared FIRST, then the rings are drained: a command queued after the clear sets the trigger again,
   one queued before it is seen by the drain (DESIGN.md 3.3). */
void linp_engine_cmd(void)
{
    LINP_XG_SWT_CLEAR();
#if LINP_SCI0_ENABLED
    take_cmds(&linp_sci0);
    notify_if_fresh(&linp_sci0);
#endif
#if LINP_SCI1_ENABLED
    take_cmds(&linp_sci1);
    notify_if_fresh(&linp_sci1);
#endif
#if LINP_SCI2_ENABLED
    take_cmds(&linp_sci2);
    notify_if_fresh(&linp_sci2);
#endif
}

/* The PIT0 tick. Counted here, however late the CPU is; the CPU side replays what it missed (DESIGN.md 3.6). The PIT's time-out flag is one bit: if this thread
   starts more than a period after the time-out, the next time-out has merged into the flag already set and one interrupt stands for two. The time stamp `tick_t` is
   when the tick being served was due (the first run is the reference, a run that finds itself earlier moves the reference down to it); a run that is a whole period
   or more behind it counts the merged time-outs in `tick_merged` (at most four, TCNT wraps every 2.7 ms). They are not added to `tick`: the core's timeouts run slow
   by that many ticks, and the diagnostics say so (LINP_DiagGet adds them to tick_lost) instead of the loss being silent. */
void linp_engine_tick(void)
{
    linp_u16 now;
    linp_u16 d;
    linp_u8 n;

    LINP_XG_PIT_ACK();
    linp_glob.tick = (linp_u16)(linp_glob.tick + 1U);
    now = LINP_TIME16();
    if (linp_glob.tick_seen == 0U)
    {
        linp_glob.tick_seen = 1U;
        linp_glob.tick_t = now;
    }
    else
    {
        linp_glob.tick_t = (linp_u16)(linp_glob.tick_t + LINP_TCNT_PER_TICK);
        d = (linp_u16)(now - linp_glob.tick_t);
        if (d >= 0x8000U)
        {
            linp_glob.tick_t = now;                                  /* earlier than the reference: it moves down */
        }
        else
        {
            for (n = 0U; (n < 4U) && (d >= LINP_TCNT_PER_TICK); n++)
            {
                d = (linp_u16)(d - LINP_TCNT_PER_TICK);
                linp_glob.tick_t = (linp_u16)(linp_glob.tick_t + LINP_TCNT_PER_TICK);
                linp_glob.tick_merged = (linp_u16)(linp_glob.tick_merged + 1U);
            }
        }
    }
    LINP_XG_NOTIFY_CPU(LINP_CH_PIT0);
}
#endif
