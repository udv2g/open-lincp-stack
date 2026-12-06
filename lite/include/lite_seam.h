/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_seam.h - the seam between the lin-cp-lite core and a port (byte engine): operations DOWN (the port implements them), events and
 * ticks UP (the core implements them, the port calls them), and the critical-section pair (the port or the application supplies it).
 * Specified in spec/lite-core.md section 5; the vocabulary is that of ports/common/engine/include/linp_shared.h (LINP_OP_*, LINP_EV_*), so
 * that an engine needs a thin adapter and no change. Ours entirely (lite/DESIGN.md).
 *
 * RULES of the seam (the port's adapter and its tests rely on them):
 *  1. Interfaces are named by their HANDLE `ifc` (0 or 1, the order among the real interfaces: LI0, LI1; an inert interface has none).
 *     lite_port_init() tells the port which hardware instance the handle is bound to.
 *  2. Every operation returns 0 on success and non-zero if the port cannot do it now (the core then drops the step: LP-11.10 for init,
 *     a missed slot for a header). An operation NEVER calls lite_event() from inside itself: events come later, from the port's interrupt
 *     or CPU leg.
 *  3. lite_event(), lite_timeout_tick() and l_sch_tick() do not preempt one another (one interrupt level, or the port serialises them:
 *     lite/DESIGN.md section 2). Everything the application can call from the main loop is safe against them through
 *     lite_cs_enter()/lite_cs_leave().
 *  4. Data handed down (lite_port_send) is valid only during the call: the port copies it. Data handed up (lite_event) is valid only
 *     during the call: the core copies it.
 *  5. No operation may be called, and no event delivered, for an interface that lite_port_init() has not accepted.
 *
 * C90, 16-bit int safe.
 */
#ifndef LITE_SEAM_H
#define LITE_SEAM_H

#include "lite_types.h"

/* ---- events, port to core: lite_event(ifc, ev, id, n, data) ---- the numbers are those of the engines' LINP_EV_* (and of the open core's event ids) */
#define LITE_EV_ACTIVITY 0U       /* a byte or edge seen while the node is idle and nothing else applies (LP-11.9): restarts the idle count. The engines' LINP_EV_NONE */
#define LITE_EV_WAKEUP 1U         /* a wake-up pulse or a break seen while asleep; also the commander's own break sent from sleep (LP-11.6) */
#define LITE_EV_BREAK_OK 3U       /* a break was recognised (the node's own included): a header follows */
#define LITE_EV_SYNC_OK 4U        /* the sync byte was good (informative: restarts the idle count, nothing else) */
#define LITE_EV_SYNC_ERROR 5U     /* the sync byte was wrong: the header is ignored (LP-2.5) */
#define LITE_EV_PID_OK 6U         /* the header is complete, `id` is the 6-bit identifier: the core DECIDES by calling send, receive or ignore before returning */
#define LITE_EV_PID_ERROR 7U      /* parity error: the header is ignored (LP-2.5) */
#define LITE_EV_FRAME_ERROR 8U    /* a stop bit read dominant: the frame is abandoned */
#define LITE_EV_READBACK_ERROR 9U /* the node's own bit on the bus was not what it sent (LP-2.6) */
#define LITE_EV_CHECKSUM_ERROR 10U
#define LITE_EV_TX_COMPLETED 11U  /* the response was sent and read back without error; `id` names the frame */
#define LITE_EV_RX_COMPLETED 12U  /* the response was received without error: `n` data bytes (1..8) in `data`, `id` names the frame */
#define LITE_EV_RX_OVERRUN 13U    /* a received byte was lost */
#define LITE_EV_SHORT_RESPONSE 14U /* a response was cut short by the next break (at least one byte received, not all) */
#define LITE_EV_NOTIFY 15U        /* not an event (the engines' doorbell): ignored */
#define LITE_ID_NONE 0xFFU        /* `id` of an event that names no frame */

/* The two entry points the PORT calls. `data` may be 0 for every event but RX_COMPLETED. Short; no loop over frames except the table
   search of a PID_OK (at most the interface's frame count). */
/* Operations the core calls from within lite_event() for the same interface are ORDERED before lite_event() returns, not necessarily finished (an engine on another core, the XGATE,
   may complete them later); the events they cause are queued until lite_event() returns, and lite_event() is never called recursively. The core depends on the order only. */
void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data);
/* The driver tick, every `core.timeout_unit_us` (`U`), for all interfaces: header and response timeouts, the idle count (LP-11.4, LP-8.3). */
void lite_timeout_tick(void);

/* ---- operations, core to port (each returns 0 on success) ---- */
/* Configure and silence interface `ifc`: hardware instance `hw` (the generated hardware index), bit rate `baud` (19200, LP-2.1; the port computes
   the divisor from its clock and checks the tolerance of LP-2.1), role LITE_ROLE_*. Mode idle. Non-zero: the interface is unusable (LP-11.10). */
l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role);
l_u8 lite_port_deinit(l_u8 ifc);                     /* silence it */
l_u8 lite_port_header(l_u8 ifc, l_u8 id);            /* commander: break (13 bit times), sync 0x55, protected identifier of `id`, each byte read back; works from sleep (LP-11.6) */
l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data); /* respond: n data bytes (1..8) and the checksum the port adds (classic for ids 60 and 61, enhanced otherwise, LP-2.4), each byte read back */
l_u8 lite_port_receive(l_u8 ifc, l_u8 n);            /* expect n data bytes and a checksum (same checksum rule); RX_COMPLETED follows, or an error event */
l_u8 lite_port_ignore(l_u8 ifc);                     /* the response that follows is not this node's */
l_u8 lite_port_abort(l_u8 ifc);                      /* drop what is in progress and go idle (unless asleep) */
l_u8 lite_port_idle(l_u8 ifc);                       /* leave what is in progress and go idle (unless asleep) */
l_u8 lite_port_sleep(l_u8 ifc);                      /* enter bus sleep: only a wake-up pulse or a break (LITE_EV_WAKEUP) ends it */
l_u8 lite_port_wake_pulse(l_u8 ifc);                 /* send the wake-up pulse (250 us to 5 ms, LP-8.5); the port is awake (idle) afterwards */
/* The number of data bytes the port has received of the response the core asked for with lite_port_receive(), at most n (the checksum is not counted; 0 before the first).
   The core polls it at every driver tick while it waits for a response (spec/lite-core.md section 5): without a byte the response has not started and is
   not an error (LP-7.3; the no-start timeout of lite_tmo_nostart[] ends the wait quietly), with one it is a partial response and a timeout of T_Response_Maximum counted from that tick is an
   error (LP-11.4). */
l_u8 lite_port_rx_count(l_u8 ifc);

/* ---- roles, as lite_port_init() gets them ---- */
#define LITE_ROLE_COMMANDER 0U
#define LITE_ROLE_RESPONDER 1U

/* ---- the critical-section pair (LP-10.3, LP-11.8): supplied by the port or the application, one pair for the node ----
   lite_cs_enter() masks the interrupts that can reach the core and returns what it needs to undo it (the condition-code register on the
   HC12, the PS on the HCS08); lite_cs_leave(saved) restores exactly that, so the pair nests and is safe inside an interrupt. The core holds it
   for a few instructions only (a signal write, a flag take, a copy of at most 8 bytes). */
l_u8 lite_cs_enter(void);
void lite_cs_leave(l_u8 saved);

#endif /* LITE_SEAM_H */
