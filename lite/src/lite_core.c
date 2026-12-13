/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_core.c - lin-cp-lite: the minimal LIN-CP core of spec/lite-core.md. Ours entirely, written from the spec, the profile and the engines'
 * vocabulary; nothing of the open core's protocol sources was opened (lite/DESIGN.md). C90, 16-bit int safe, no 32-bit arithmetic, no loop over
 * bytes except the copy of at most eight data bytes of one frame.
 */
#include "lite_api.h"
#include "lite_seam.h"
#include "lite_core.h"

/* the bit rate the port is told (LP-2.1) */
#define LITE_BAUD 19200U

/* the go-to-sleep command (LP-8.1): id 60, data 00 FF FF FF FF FF FF FF, classic checksum (the port adds it) */
#define LITE_ID_GTS 60U
#define LITE_GTS_LEN 8U
static const l_u8 lite_gts_data[LITE_GTS_LEN] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

/* ---- access to the tables and the state ------------------------------------------------------------------- */
static const lite_ifc_t *ifc_of(l_u8 ifc)
{
    return (ifc < (l_u8)LITE_NIFC) ? &lite_ifc[ifc] : (const lite_ifc_t *)0;
}

static lite_com_t *com_of(const lite_ifc_t *c)
{
    return (lite_com_t *)c->st;
}

static l_u8 is_cmdr(const lite_ifc_t *c)
{
    return (l_u8)(c->role == LITE_ROLE_COMMANDER);
}

/* restart a responder's idle window (LP-11.9) */
static void idle_restart(const lite_ifc_t *c)
{
#if (LITE_NRSP > 0U)
    if (c->role == LITE_ROLE_RESPONDER)
    {
        ((lite_rstate_t *)c->st)->idle = c->idle_k;
    }
#else
    (void)c;
#endif
}

/* ---- frame flags: three planes (set, new since test, tested), each fp bytes (lite/DESIGN.md section 5) ---- */
#define PL_N(c) ((c)->flags + (c)->fp)
#define PL_T(c) ((c)->flags + (l_u8)((c)->fp + (c)->fp))

/* a frame completed (called with the critical section held or from the one context that sets flags) */
static void flag_set(const lite_ifc_t *c, const lite_frame_t *fr)
{
    c->flags[fr->fb] = (l_u8)(c->flags[fr->fb] | fr->fm);
    PL_N(c)[fr->fb] = (l_u8)(PL_N(c)[fr->fb] | fr->fm);
}

l_bool lite_flg_tst(l_u8 ifc, l_u8 fb, l_u8 fm)
{
    const lite_ifc_t *c = &lite_ifc[ifc];
    l_u8 saved;
    l_bool set;

    saved = lite_cs_enter();
    set = (l_bool)((c->flags[fb] & fm) != 0U);
    if (set)
    {
        PL_T(c)[fb] = (l_u8)(PL_T(c)[fb] | fm);
        PL_N(c)[fb] = (l_u8)(PL_N(c)[fb] & (l_u8)~fm);
    }
    lite_cs_leave(saved);
    return set;
}

void lite_flg_clr(l_u8 ifc, l_u8 fb, l_u8 fm)
{
    const lite_ifc_t *c = &lite_ifc[ifc];
    l_u8 saved;

    saved = lite_cs_enter();
    if ((PL_T(c)[fb] & fm) != 0U)
    {
        /* a test found it set: a frame that completed since leaves the flag set for the next test */
        PL_T(c)[fb] = (l_u8)(PL_T(c)[fb] & (l_u8)~fm);
        if ((PL_N(c)[fb] & fm) != 0U)
        {
            PL_N(c)[fb] = (l_u8)(PL_N(c)[fb] & (l_u8)~fm);
        }
        else
        {
            c->flags[fb] = (l_u8)(c->flags[fb] & (l_u8)~fm);
        }
    }
    else
    {
        c->flags[fb] = (l_u8)(c->flags[fb] & (l_u8)~fm);
        PL_N(c)[fb] = (l_u8)(PL_N(c)[fb] & (l_u8)~fm);
    }
    lite_cs_leave(saved);
}

l_bool lite_flg_take(l_u8 ifc, l_u8 fb, l_u8 fm)
{
    const lite_ifc_t *c = &lite_ifc[ifc];
    l_u8 saved;
    l_bool set;

    saved = lite_cs_enter();
    set = (l_bool)((c->flags[fb] & fm) != 0U);
    if (set)
    {
        c->flags[fb] = (l_u8)(c->flags[fb] & (l_u8)~fm);
        PL_N(c)[fb] = (l_u8)(PL_N(c)[fb] & (l_u8)~fm);
        PL_T(c)[fb] = (l_u8)(PL_T(c)[fb] & (l_u8)~fm);
    }
    lite_cs_leave(saved);
    return set;
}

/* ---- signals ------------------------------------------------------------------------------------------------ */
static unsigned int width_mask(l_u8 width)
{
    return (width >= 16U) ? 0xFFFFU : (unsigned int)((1U << width) - 1U);
}

l_u16 lite_sig_rd(l_u8 ifc, l_u16 off, l_u8 bit, l_u8 width)
{
    const l_u8 *p = lite_ifc[ifc].buf + off;
    unsigned int v;
    l_u8 got;
    l_u8 saved;

    if ((l_u8)(bit + width) <= 8U)
    {
        return (l_u16)(((unsigned int)p[0] >> bit) & width_mask(width)); /* one byte: one read, atomic by itself */
    }
    saved = lite_cs_enter();
    v = (unsigned int)p[0] >> bit;
    got = (l_u8)(8U - bit);
    p++;
    while (got < width)
    {
        v |= (unsigned int)p[0] << got;
        got = (l_u8)(got + 8U);
        p++;
    }
    lite_cs_leave(saved);
    return (l_u16)(v & width_mask(width));
}

void lite_sig_wr(l_u8 ifc, l_u16 off, l_u8 bit, l_u8 width, l_u16 value)
{
    l_u8 *p = lite_ifc[ifc].buf + off;
    unsigned int v = (unsigned int)value & width_mask(width);
    l_u8 rem = width;
    l_u8 b = bit;
    l_u8 nb;
    l_u8 m;
    l_u8 saved;

    saved = lite_cs_enter();
    while (rem != 0U)
    {
        nb = (l_u8)(8U - b);
        if (rem < nb)
        {
            nb = rem;
        }
        m = (l_u8)(((1U << nb) - 1U) << b);
        p[0] = (l_u8)((p[0] & (l_u8)~m) | (l_u8)((v << b) & m));
        v >>= nb;
        rem = (l_u8)(rem - nb);
        b = 0U;
        p++;
    }
    lite_cs_leave(saved);
}

/* ---- response_error (LP-7.2): the signal in every carrier ------------------------------------------------- */
static void re_apply(const lite_ifc_t *c, l_u8 set)
{
    l_u8 i;
    l_u8 saved;

    saved = lite_cs_enter();
    for (i = 0U; i < c->nre; i++)
    {
        l_u8 *b = c->buf + c->re[i].off;

        if (set)
        {
            b[0] = (l_u8)(b[0] | c->re[i].mask);
        }
        else
        {
            b[0] = (l_u8)(b[0] & (l_u8)~c->re[i].mask);
        }
    }
    lite_cs_leave(saved);
}

static l_u8 is_carrier(const lite_ifc_t *c, l_u8 fidx)
{
    l_u8 i;

    for (i = 0U; i < c->nre; i++)
    {
        if (c->re[i].frame == fidx)
        {
            return 1U;
        }
    }
    return 0U;
}

/* ---- the frame state machine -------------------------------------------------------------------------------- */
static void enter_idle(lite_com_t *s)
{
    s->node = (l_u8)LIN_NODE_STATE_IDLE;
    s->fidx = (l_u8)LITE_NONE;
    s->tmo = 0U;
}

static void enter_sleep(lite_com_t *s, l_u8 ifc)
{
    (void)lite_port_sleep(ifc);
    s->node = (l_u8)LIN_NODE_STATE_SLEEP_MODE;
    s->fidx = (l_u8)LITE_NONE;
    s->tmo = 0U;
}

/* leave bus sleep for any reason: a full idle window (LP-11.9) */
static void wake(const lite_ifc_t *c, lite_com_t *s)
{
    s->node = (l_u8)LIN_NODE_STATE_IDLE;   /* a commander keeps the frame its tick asked for: its own break from sleep is the wake-up */
    s->tmo = 0U;
    idle_restart(c);
}

/* the frame in progress is the one the event names (LP-11.3: an event for another id is ignored); 0xFF names no frame and matches */
static l_u8 names_frame(const lite_ifc_t *c, const lite_com_t *s, l_u8 id, l_u8 any)
{
    if ((any != 0U) && (id == LITE_ID_NONE))
    {
        return (l_u8)(s->fidx != LITE_NONE);
    }
    return (l_u8)((s->fidx < c->nframes) && (c->frames[s->fidx].id == id));
}

/* an error in the response of a frame this node takes part in (LP-7.1, LP-7.2): the status bit, and on a responder the signal in every carrier */
static void account_error(const lite_ifc_t *c, lite_com_t *s, l_u8 fi)
{
    s->status = (l_u8)(s->status | ERROR_IN_RESPONSE);
    if ((c->role == LITE_ROLE_RESPONDER) && (c->frames[fi].dir != LITE_DIR_GTS))
    {
        re_apply(c, 1U);
    }
}

static void resp_error(const lite_ifc_t *c, lite_com_t *s)
{
    account_error(c, s, s->fidx);
}

/* a transfer completed: the success bit (LIN 2.2A table 7.1; the overrun bit and the last identifier of the status word are not kept, spec/lite-core.md section 4) */
static void note_success(lite_com_t *s)
{
    s->status = (l_u8)(s->status | SUCCESSFULL_TRANSFER);
}

/* the frame table index of an identifier: one load of the generated index (spec/lite-core.md section 6); LITE_NONE if this node does not know the frame */
static l_u8 find_frame(const lite_ifc_t *c, l_u8 id)
{
    return (id < (l_u8)LITE_IDS) ? c->ids[id] : (l_u8)LITE_NONE;
}

static void ignore_frame(lite_com_t *s, l_u8 ifc)
{
    (void)lite_port_ignore(ifc);
    enter_idle(s);
}

/* PID_OK: the decision, before the response's first byte is due (LP-11.5): within 6 bit times of the event's delivery, one load for the lookup */
static void decide(const lite_ifc_t *c, lite_com_t *s, l_u8 ifc, l_u8 id)
{
    l_u8 fi = find_frame(c, id);
    const lite_frame_t *fr;
    l_u8 saved;
    l_u8 rc = 1U;

    if (fi == LITE_NONE)
    {
        ignore_frame(s, ifc);
        return;
    }
    fr = &c->frames[fi];
    if (fr->dir == LITE_DIR_PUBLISH)
    {
        saved = lite_cs_enter();
        rc = lite_port_send(ifc, fr->len, c->buf + fr->off);
        lite_cs_leave(saved);
        if (rc == 0U)
        {
            s->fidx = fi;
            s->node = (l_u8)LIN_NODE_STATE_SEND_DATA;
        }
    }
    else if (fr->dir == LITE_DIR_SUBSCRIBE)
    {
        rc = lite_port_receive(ifc, fr->len);
        if (rc == 0U)
        {
            s->fidx = fi;
            s->node = (l_u8)LIN_NODE_STATE_RECV_WAIT;
            s->tmo = lite_tmo_nostart[fr->len];
            return;
        }
    }
    else if (fr->dir == LITE_DIR_GTS)
    {
        /* LP-8.1: a responder receives the command; a commander sends it only in its own go-to-sleep slot (the tick asked for it) */
        if (c->role == LITE_ROLE_RESPONDER)
        {
            rc = lite_port_receive(ifc, fr->len);
            if (rc == 0U)
            {
                s->fidx = fi;
                s->node = (l_u8)LIN_NODE_STATE_RECV_WAIT;
                s->tmo = lite_tmo_nostart[fr->len];
                return;
            }
        }
        else if (s->fidx == fi)
        {
            rc = lite_port_send(ifc, fr->len, lite_gts_data);
            if (rc == 0U)
            {
                s->node = (l_u8)LIN_NODE_STATE_SEND_DATA;
            }
        }
    }
    if (rc == 0U)
    {
        s->tmo = lite_tmo_resp[fr->len];
        return;
    }
    ignore_frame(s, ifc);
}

/* RX_COMPLETED: data first, flag second, in one critical section (LP-6.1) */
static void rx_done(const lite_ifc_t *c, lite_com_t *s, l_u8 ifc, l_u8 n, const l_u8 *data)
{
    const lite_frame_t *fr;
    l_u8 *dst;
    l_u8 i;
    l_u8 saved;

    fr = &c->frames[s->fidx];
    if (fr->dir == LITE_DIR_GTS)
    {
        /* LP-8.1: the first data byte decides; any other command is not for us */
        if ((n >= 1U) && (data != (const l_u8 *)0) && (data[0] == 0U))
        {
            note_success(s);
            s->status = (l_u8)(s->status | GO_TO_SLEEP_SET);
            enter_sleep(s, ifc);
        }
        else
        {
            enter_idle(s);
        }
        return;
    }
    if ((n != fr->len) || (data == (const l_u8 *)0))
    {
        resp_error(c, s);
        enter_idle(s);
        return;
    }
    dst = c->buf + fr->off;
    saved = lite_cs_enter();
    for (i = 0U; i < n; i++)
    {
        dst[i] = data[i];
    }
    flag_set(c, fr);
    lite_cs_leave(saved);
    note_success(s);
    enter_idle(s);
}

static void tx_done(const lite_ifc_t *c, lite_com_t *s, l_u8 ifc)
{
    const lite_frame_t *fr;
    l_u8 saved;

    fr = &c->frames[s->fidx];
    if (fr->dir == LITE_DIR_GTS)
    {
        if (c->role == LITE_ROLE_COMMANDER)
        {
            /* a commander sleeps after its own successful command, whatever schedule is active (LP-8.2) */
            note_success(s);
            s->status = (l_u8)(s->status | GO_TO_SLEEP_SET);
            enter_sleep(s, ifc);
        }
        else
        {
            enter_idle(s);
        }
        return;
    }
    saved = lite_cs_enter();
    flag_set(c, fr);
    lite_cs_leave(saved);
    if (is_carrier(c, s->fidx))
    {
        re_apply(c, 0U);   /* cleared when an unconditional frame carrying it has been transmitted successfully (LP-7.2) */
    }
    note_success(s);
    enter_idle(s);
}

/* the frame an error event is about: the one it names if this node takes part in it, else (no id) the frame in progress; LITE_NONE if there is none (LP-11.3) */
static l_u8 error_frame(const lite_ifc_t *c, const lite_com_t *s, l_u8 id, l_u8 busy)
{
    l_u8 fi;

    if (id == LITE_ID_NONE)
    {
        return busy ? s->fidx : (l_u8)LITE_NONE;
    }
    fi = find_frame(c, id);
    if ((fi == LITE_NONE) || (c->frames[fi].dir == LITE_DIR_IGNORE))
    {
        return (l_u8)LITE_NONE;
    }
    if (c->frames[fi].dir == LITE_DIR_GTS)
    {
        return ((c->role == LITE_ROLE_RESPONDER) || (s->fidx == fi)) ? fi : (l_u8)LITE_NONE;
    }
    return fi;
}

void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    const lite_ifc_t *c = ifc_of(ifc);
    lite_com_t *s;
    l_u8 busy;
    l_u8 fi;

    if ((c == (const lite_ifc_t *)0) || (ev == LITE_EV_NOTIFY))
    {
        return;
    }
    s = com_of(c);
    if (s->node == LIN_NODE_STATE_UNINIT)
    {
        return;
    }
    if (s->node == LIN_NODE_STATE_SLEEP_MODE)
    {
        if ((ev != LITE_EV_WAKEUP) && (ev != LITE_EV_BREAK_OK))
        {
            return;
        }
        wake(c, s);
    }
    idle_restart(c);
    if (is_cmdr(c))
    {
        if (ev != LITE_EV_ACTIVITY)
        {
            s->pend = (l_u8)(s->pend | LITE_P_ACT);        /* every event but "nothing happened" (LP-7.4 b); the word shows it at the next tick */
        }
    }
    else if ((ev == LITE_EV_BREAK_OK) || (ev == LITE_EV_SYNC_OK) || (ev == LITE_EV_SYNC_ERROR) || (ev == LITE_EV_PID_OK) ||
             (ev == LITE_EV_PID_ERROR) || (ev == LITE_EV_WAKEUP))
    {
        s->status = (l_u8)(s->status | BUS_ACTIVITY_SET);   /* a responder: the header's own events (a foreign completion or error names no frame of ours) */
    }
    busy = (l_u8)((s->node == LIN_NODE_STATE_RECV_WAIT) || (s->node == LIN_NODE_STATE_RECV_DATA) || (s->node == LIN_NODE_STATE_SEND_DATA));
    switch (ev)
    {
        case LITE_EV_BREAK_OK:
            if ((s->node == LIN_NODE_STATE_RECV_DATA) && (s->fidx != LITE_NONE))
            {
                resp_error(c, s);        /* a new break cuts a response that had started: too short (LP-7.1) */
            }
            if (!is_cmdr(c))
            {
                s->fidx = (l_u8)LITE_NONE;
            }
            s->node = (l_u8)LIN_NODE_STATE_RECV_HEADER;
            s->tmo = (l_u8)LITE_TMO_HDR;
            break;
        case LITE_EV_SYNC_ERROR:
        case LITE_EV_PID_ERROR:
            if (s->node == LIN_NODE_STATE_RECV_HEADER)
            {
                s->node = (l_u8)LIN_NODE_STATE_IDLE;
                s->tmo = 0U;
            }
            break;
        case LITE_EV_PID_OK:
            if (s->node == LIN_NODE_STATE_RECV_HEADER)
            {
                decide(c, s, ifc, id);
            }
            break;
        case LITE_EV_RX_COMPLETED:
            if (((s->node == LIN_NODE_STATE_RECV_WAIT) || (s->node == LIN_NODE_STATE_RECV_DATA)) && names_frame(c, s, id, 0U))
            {
                rx_done(c, s, ifc, n, data);
            }
            break;
        case LITE_EV_TX_COMPLETED:
            if ((s->node == LIN_NODE_STATE_SEND_DATA) && names_frame(c, s, id, 0U))
            {
                tx_done(c, s, ifc);
            }
            break;
        case LITE_EV_FRAME_ERROR:
        case LITE_EV_READBACK_ERROR:
        case LITE_EV_CHECKSUM_ERROR:
        case LITE_EV_SHORT_RESPONSE:
            if (s->node == LIN_NODE_STATE_RECV_HEADER)
            {
                s->node = (l_u8)LIN_NODE_STATE_IDLE;       /* an error in the header (a stop bit, a bit of the node's own header): the header is ignored */
                s->tmo = 0U;
            }
            if (is_cmdr(c) && !busy)
            {
                break;                                     /* a mismatch in the node's own break, sync or identifier: the slot is aborted, there is no response, so no status bit (spec/lite-core.md section 5); the event was activity */
            }
            fi = error_frame(c, s, id, busy);
            if (fi != LITE_NONE)
            {
                account_error(c, s, fi);                   /* an error in a frame this node takes part in (a bit error in its own header included, LP-2.6) */
                if (busy && (fi == s->fidx))
                {
                    enter_idle(s);
                }
            }
            break;
        case LITE_EV_RX_OVERRUN:
            if (busy)
            {
                fi = error_frame(c, s, id, busy);
                if (fi == s->fidx)
                {
                    account_error(c, s, fi);               /* the byte is lost; the frame goes on and ends with its own event */
                }
            }
            break;
        default:
            break;                                           /* WAKEUP while awake, SYNC_OK, ACTIVITY: the idle restart above is all */
    }
}

/* ---- the driver tick (LP-11.4, LP-8.3) ---------------------------------------------------------------------- */
static void timeout_ifc(const lite_ifc_t *c, l_u8 ifc)
{
    lite_com_t *s = com_of(c);

#if (LITE_NRSP > 0U)
    if ((c->role == LITE_ROLE_RESPONDER) && (s->node != LIN_NODE_STATE_SLEEP_MODE) && (s->node != LIN_NODE_STATE_UNINIT))
    {
        lite_rstate_t *r = (lite_rstate_t *)c->st;

        /* LP-8.3: the idle window runs whatever the node is waiting for (a header, a response that never starts); it is restarted by events, not by a timeout */
        if (r->idle > 1U)
        {
            r->idle--;
        }
        else
        {
            enter_sleep(s, ifc);                         /* the k-th tick after the last event; no status bit */
            return;
        }
    }
#endif
    switch (s->node)
    {
        case LIN_NODE_STATE_RECV_HEADER:
            if (s->tmo > 1U)
            {
                s->tmo--;
            }
            else
            {
                (void)lite_port_idle(ifc);
                enter_idle(s);                              /* the header timeout aborts the slot, no status bit */
            }
            break;
        case LIN_NODE_STATE_RECV_WAIT:
            if (lite_port_rx_count(ifc) != 0U)
            {
                s->node = (l_u8)LIN_NODE_STATE_RECV_DATA;   /* the response has started: T_Response_Maximum counts from here (LP-11.4 c) */
                s->tmo = lite_tmo_resp[c->frames[s->fidx].len];
            }
            else if (s->tmo > 1U)
            {
                s->tmo--;
            }
            else
            {
                (void)lite_port_abort(ifc);                 /* no response at all is not an error (LP-7.3) */
                enter_idle(s);
            }
            break;
        case LIN_NODE_STATE_RECV_DATA:
        case LIN_NODE_STATE_SEND_DATA:
            if (s->tmo > 1U)
            {
                s->tmo--;
            }
            else
            {
                (void)lite_port_abort(ifc);                 /* a partial response (LP-7.1), or ours that never completed */
                resp_error(c, s);
                enter_idle(s);
            }
            break;
        default:
            break;
    }
}

void lite_timeout_tick(void)
{
    l_u8 i;

    for (i = 0U; i < (l_u8)LITE_NIFC; i++)
    {
        timeout_ifc(&lite_ifc[i], i);
    }
}

/* ---- the API ---------------------------------------------------------------------------------------------------- */
static void state_clear(const lite_ifc_t *c, l_u8 all)
{
    lite_com_t *s = com_of(c);

    s->node = (l_u8)LIN_NODE_STATE_UNINIT;
    s->fidx = (l_u8)LITE_NONE;
    s->tmo = 0U;
    s->pend = 0U;                /* LP-7.4 f: an event no tick had taken yet does not show after a re-initialisation */
    if (all != 0U)
    {
        s->status = 0U;          /* the status word is sticky until read (LIN 7.2.5.8): only the power-up clears it, l_ifc_init does not */
    }
#if (LITE_NCMD > 0U)
    if (c->role == LITE_ROLE_COMMANDER)
    {
        lite_cstate_t *m = (lite_cstate_t *)c->st;

        m->sched = (l_u8)LITE_SCHED_NULL;
        m->slot = 0U;
        m->req = (l_u8)LITE_NONE;
        m->req_entry = 0U;
        if (all != 0U)
        {
            m->count = 0U;      /* l_ifc_init leaves the countdown alone (LP-3.3); the power-up clears it */
        }
    }
#endif
    if (all != 0U)
    {
        l_u8 i;

        for (i = 0U; i < (l_u8)(c->fp + c->fp + c->fp); i++)
        {
            c->flags[i] = 0U;   /* the power-up clears the frame flags; l_ifc_init does not (they are cleared only by the application, LP-6.1) */
        }
    }
#if (LITE_NRSP > 0U)
    if (c->role == LITE_ROLE_RESPONDER)
    {
        ((lite_rstate_t *)c->st)->idle = 0U;
    }
#endif
}

l_bool l_sys_init(void)
{
    l_u8 i;

    for (i = 0U; i < (l_u8)LITE_NIFC; i++)
    {
        state_clear(&lite_ifc[i], 1U);
    }
    return 0U;
}

l_bool l_ifc_init(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_com_t *s;
    l_u8 saved;

    if (c == (const lite_ifc_t *)0)
    {
        return 1U;
    }
    s = com_of(c);
    saved = lite_cs_enter();
    state_clear(c, 0U);
    lite_cs_leave(saved);
    if (lite_port_init(iii, c->hw, LITE_BAUD, c->role) != 0U)
    {
        return 1U;                   /* unusable but safe: node UNINIT, every later call a no-op (LP-11.10) */
    }
    saved = lite_cs_enter();
    s->node = (l_u8)LIN_NODE_STATE_IDLE;
    idle_restart(c);
    lite_cs_leave(saved);
    return 0U;
}

l_u8 lin_lld_get_state(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);

    return (c == (const lite_ifc_t *)0) ? (l_u8)LIN_NODE_STATE_UNINIT : com_of(c)->node;
}

l_u8 lin_lld_set_low_power_mode(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_com_t *s;

    if (c == (const lite_ifc_t *)0)
    {
        return 1U;
    }
    s = com_of(c);
    if (s->node == LIN_NODE_STATE_UNINIT)
    {
        return 1U;
    }
    enter_sleep(s, iii);
    return 0U;
}

void l_ifc_wake_up(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_com_t *s;
    l_u8 saved;

    if (c == (const lite_ifc_t *)0)
    {
        return;
    }
    s = com_of(c);
    if (s->node == LIN_NODE_STATE_UNINIT)
    {
        return;
    }
    if (lite_port_wake_pulse(iii) != 0U)
    {
        return;
    }
    saved = lite_cs_enter();
    if (s->node == LIN_NODE_STATE_SLEEP_MODE)
    {
        wake(c, s);
    }
    else
    {
        idle_restart(c);
    }
    if (is_cmdr(c))
    {
        s->pend = (l_u8)(s->pend | LITE_P_ACT);   /* the node's own pulse is bus activity, seen at the next tick (LP-7.4 c) */
    }
    lite_cs_leave(saved);
}

l_u16 l_ifc_read_status(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_com_t *s;
    l_u8 saved;
    l_u8 v;

    if (c == (const lite_ifc_t *)0)
    {
        return 0U;
    }
    s = com_of(c);
    saved = lite_cs_enter();
    v = s->status;
    s->status = 0U;
    lite_cs_leave(saved);
    return (l_u16)v;
}

#if (LITE_NCMD > 0U)
/* ---- the schedule runner (LP-3) -------------------------------------------------------------------------------- */
/* ask the port for the header of frame `fi` (a table index); the frame is remembered as the one the tick asked for only if the port took the
   header and no other frame is in progress (a frame of another node on the bus must not lose its identity to the schedule's next slot) */
static l_u8 start_header(const lite_ifc_t *c, lite_cstate_t *s, l_u8 ifc, l_u8 id, l_u8 fi)
{
    l_u8 taken = (l_u8)(lite_port_header(ifc, id) == 0U);

    if (!taken && ((s->c.node == LIN_NODE_STATE_RECV_WAIT) || (s->c.node == LIN_NODE_STATE_RECV_DATA) || (s->c.node == LIN_NODE_STATE_SEND_DATA)))
    {
        /* The port refused: it still waits for a response. A slot is longer than the longest frame (LP-3.2), so the frame of the slot that has just ended is over: what
           it never completed is dropped (a partial response is an error, LP-7.1) and the header is asked for once more. The timeout of the response would do it a
           little later; this keeps the next slot on time. */
        (void)lite_port_abort(ifc);
        if ((s->c.node == LIN_NODE_STATE_RECV_DATA) || (s->c.node == LIN_NODE_STATE_SEND_DATA))
        {
            resp_error(c, &s->c);
        }
        enter_idle(&s->c);
        taken = (l_u8)(lite_port_header(ifc, id) == 0U);
    }
    if (taken && ((s->c.node == LIN_NODE_STATE_IDLE) || (s->c.node == LIN_NODE_STATE_SLEEP_MODE)))
    {
        s->c.fidx = fi;          /* the frame the tick asked for (not while another frame is in progress: it must not lose its identity to the next slot) */
    }
    return taken;                /* a header the port refused is not bus activity (LP-7.4 a) */
}

/* the entry point: take the request (atomically against l_sch_set, LP-10.3), then start the next slot of the active schedule; returns 1 if the port took a header */
static l_u8 entry_point(const lite_ifc_t *c, lite_cstate_t *s, l_u8 ifc)
{
    const lite_sched_t *sc;
    const lite_slot_t *sl;
    l_u8 saved;
    l_u8 taken;

    saved = lite_cs_enter();
    if (s->req != LITE_NONE)
    {
        s->sched = s->req;
        s->slot = s->req_entry;
        s->req = (l_u8)LITE_NONE;
    }
    lite_cs_leave(saved);
    if (s->sched == LITE_SCHED_NULL)
    {
        return 0U;
    }
    if (s->sched == LITE_SCHED_GOTO_SLEEP)
    {
        if (s->slot == 0U)
        {
            s->slot = 1U;
            taken = start_header(c, s, ifc, LITE_ID_GTS, (l_u8)(c->nframes - 1U));
            s->count = c->gts_ticks;
            return taken;
        }
        s->sched = (l_u8)LITE_SCHED_NULL;      /* one command, no repeat (LP-8.2) */
        return 0U;
    }
    sc = &c->sched[s->sched - 2U];
    if (s->slot >= sc->n)
    {
        s->slot = 0U;
    }
    sl = &c->slots[sc->first + s->slot];
    s->slot++;
    taken = start_header(c, s, ifc, c->frames[sl->frame].id, sl->frame);
    s->count = sl->ticks;
    return taken;
}

/* LP-3.6: the 1-based number of the entry the next call starts, 0 if it starts none */
static l_u8 next_entry(const lite_ifc_t *c, const lite_cstate_t *s)
{
    l_u8 sched = s->sched;
    l_u8 slot = s->slot;

    if (s->count > 1U)
    {
        return 0U;
    }
    if (s->req != LITE_NONE)
    {
        sched = s->req;
        slot = s->req_entry;
    }
    if (sched == LITE_SCHED_NULL)
    {
        return 0U;
    }
    if (sched == LITE_SCHED_GOTO_SLEEP)
    {
        return (l_u8)((slot == 0U) ? 1U : 0U);
    }
    if (slot >= c->sched[sched - 2U].n)
    {
        slot = 0U;
    }
    return (l_u8)(slot + 1U);
}

l_u8 l_sch_tick(l_ifc_handle iii)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_cstate_t *s;
    l_u8 sent = 0U;

    if ((c == (const lite_ifc_t *)0) || (c->role != LITE_ROLE_COMMANDER))
    {
        return 0U;
    }
    s = (lite_cstate_t *)c->st;
    if (s->c.node == LIN_NODE_STATE_UNINIT)
    {
        return 0U;
    }
    if (s->count != 0U)
    {
        s->count--;
    }
    if (s->count == 0U)
    {
        sent = entry_point(c, s, iii);
    }
    if ((sent != 0U) || ((s->c.pend & LITE_P_ACT) != 0U))
    {
        s->c.status = (l_u8)(s->c.status | BUS_ACTIVITY_SET);
        s->c.pend = (l_u8)(s->c.pend & (l_u8)(0xFFU ^ LITE_P_ACT));
    }
    return next_entry(c, s);
}

void l_sch_set(l_ifc_handle iii, l_schedule_handle schedule, l_u8 entry)
{
    const lite_ifc_t *c = ifc_of(iii);
    lite_cstate_t *s;
    l_u8 saved;

    if ((c == (const lite_ifc_t *)0) || (c->role != LITE_ROLE_COMMANDER))
    {
        return;
    }
    s = (lite_cstate_t *)c->st;
    if ((s->c.node == LIN_NODE_STATE_UNINIT) || (schedule >= (l_u8)(2U + c->nsched)))
    {
        return;
    }
    if ((schedule >= 2U) && (entry > c->sched[schedule - 2U].n))
    {
        return;                      /* an entry beyond the last of an LDF schedule is ignored (LIN 7.2.4.2); the null and the go-to-sleep schedule take any entry: a request to park or to sleep is never lost */
    }
    saved = lite_cs_enter();
    s->req = schedule;
    s->req_entry = (l_u8)(((schedule >= 2U) && (entry > 1U)) ? (entry - 1U) : 0U);   /* the built-in schedules always start at their beginning */
    lite_cs_leave(saved);
}
#endif /* LITE_NCMD */
