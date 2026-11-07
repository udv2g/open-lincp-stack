/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_core.h - the types of the tables the generator emits for core.kind = "lite" (lite_cfg.c) and the core reads (lite_core.c), and the
 * mutable per-interface state. See lite/DESIGN.md sections 2 and 3. Ours entirely. C90, 16-bit int safe.
 *
 * The generated lite_cfg.h defines, before including this file's users: LITE_NIFC (real interfaces), LITE_NCMD (commander interfaces),
 * LITE_NRSP, LITE_TMO_HDR (the header timeout's count k) and declares lite_tmo_resp[] (the partial-response timeout's count k by data length), lite_tmo_nostart[] (the no-start abort's count by data length, never smaller) and lite_ifc[]. lite_cfg.h includes this file.
 */
#ifndef LITE_CORE_H
#define LITE_CORE_H

#include "lite_types.h"

/* Frame direction as the interface sees it */
#define LITE_DIR_PUBLISH 0U   /* this node sends the response */
#define LITE_DIR_SUBSCRIBE 1U /* this node receives the response */
#define LITE_DIR_IGNORE 2U    /* a header of the commander's schedule whose response belongs to others: no buffer, no flag */
#define LITE_DIR_GTS 3U       /* the go-to-sleep command (id 60), the last entry of the frame table: a responder receives it, a commander sends it (constant data, no buffer, no flag) */

/* Schedule handles: 0 and 1 are the built-ins (model.md section 5); the LDF's schedules follow (handle 2 + index into lite_sched[]) */
#define LITE_SCHED_NULL 0U
#define LITE_SCHED_GOTO_SLEEP 1U
#define LITE_NONE 0xFFU      /* no frame in progress, no schedule request pending; in an id index: no such frame */
#define LITE_IDS 64U         /* entries of an id index: one per 6-bit identifier */

typedef struct
{
    l_u8 id;        /* 6-bit identifier */
    l_u8 len;       /* data bytes 1..8 */
    l_u8 dir;       /* LITE_DIR_* */
    l_u8 fb;        /* byte index of the frame's flag bit in each plane of the packed flags (unused for LITE_DIR_IGNORE) */
    l_u8 fm;        /* its mask */
    l_u8 pad;
    l_u16 off;      /* byte offset of the frame's data in the interface's buffer */
} lite_frame_t;

typedef struct
{
    l_u8 frame;     /* index into the frame table */
    l_u8 ticks;     /* slot length in ticks of l_sch_tick (LP-3.1: delay / T_decl) */
} lite_slot_t;

typedef struct
{
    l_u8 first;     /* index of the first slot in lite_slot[] */
    l_u8 n;         /* slots */
} lite_sched_t;

typedef struct
{
    l_u16 off;      /* byte offset of the carrying byte in the interface's buffer */
    l_u8 mask;      /* the response_error bit in it */
    l_u8 frame;     /* index of the frame that carries it */
} lite_re_t;

/* per-interface mutable state. The commander's and the responder's differ; both start with lite_com_t (a pointer to either is a pointer to its first member). */
typedef struct
{
    l_u8 node;      /* LIN_NODE_STATE_* */
    l_u8 status;    /* the status word's low byte (LP-7.4) */
    l_u8 fidx;      /* frame in progress: index into the frame table, or LITE_NONE; on a commander also the frame whose header the tick just asked for */
    l_u8 tmo;       /* header, response or no-start timeout: the count k still to run, the counter expires at the k-th following driver tick (spec/lite-core.md section 5) */
    l_u8 pend;      /* LITE_P_* */
} lite_com_t;

#define LITE_P_ACT 0x01U    /* commander: bus activity seen since the previous tick (LP-7.4 bit 4 is set at the tick) */

typedef struct
{
    lite_com_t c;
    l_u8 sched;     /* active schedule */
    l_u8 slot;      /* index of the next slot of the active schedule to start */
    l_u8 count;     /* ticks left of the slot in progress; never cleared by a call (LP-3.3) */
    l_u8 req;       /* schedule requested by l_sch_set, LITE_NONE if none */
    l_u8 req_entry; /* its start entry, counted from 0 */
} lite_cstate_t;

typedef struct
{
    lite_com_t c;
    l_u16 idle;     /* driver ticks left of the idle window (LP-8.3): expires at the k-th tick after the last restart; runs only while the node is idle and awake */
} lite_rstate_t;

/* per-interface constants */
typedef struct
{
    l_u8 role;              /* LITE_ROLE_* (lite_seam.h) */
    l_u8 hw;                /* hardware instance the port binds to */
    l_u8 nframes;           /* entries of the frame table, the go-to-sleep entry (the last) included */
    l_u8 nsched;            /* the LDF's schedules (commander) */
    l_u8 gts_ticks;         /* the go-to-sleep slot, LP-8.2 (commander) */
    l_u8 nre;               /* response_error carriers (responder) */
    l_u8 fp;                /* bytes of one plane of the packed flags */
    l_u8 pad;
    l_u16 idle_k;           /* the idle window's count k = n + 1, n = ceil(T_cfg / U) (responder) */
    const l_u8 *ids;        /* LITE_IDS bytes: identifier -> frame table index, LITE_NONE if the node does not know the frame */
    const lite_frame_t *frames;
    const lite_sched_t *sched;
    const lite_slot_t *slots;
    const lite_re_t *re;
    l_u8 *buf;              /* frame data */
    l_u8 *flags;            /* three planes of fp bytes: set, new-since-test, tested */
    void *st;               /* lite_cstate_t or lite_rstate_t */
} lite_ifc_t;

#endif /* LITE_CORE_H */
