/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_api.h - the application interface of the lin-cp-lite core: the LIN 2.2A API names of spec/interface-names.md section 1 (l_sys_init,
 * l_ifc_init, l_sch_set, l_sch_tick, l_ifc_wake_up, l_ifc_read_status), the node-state query and its constants, the status-word masks, and the
 * functions the generated accessor macros of lin_app_names.h call (lite_sig_rd/wr, lite_flg_*). The application includes lin_app_names.h, which
 * includes this file; nothing else is needed (spec/interface-names.md section 1a). Ours entirely (lite/DESIGN.md). C90, 16-bit int safe.
 *
 * l_sch_set and l_sch_tick exist only in a build that has a commander interface (LITE_NCMD, from the generated lite_cfg.h): LIN 7.2.4.1 and
 * 7.2.4.2 give them to a master node only (LP-4.3, interface-names.md section 1a).
 */
#ifndef LITE_API_H
#define LITE_API_H

#include "lite_types.h"
#include "lite_cfg.h"

/* Status word, LIN 2.2A table 7.1 (the bits LP-7.4 defines; the last-PID byte, bits 8..15, is not kept: the word's upper byte reads 0) */
#define ERROR_IN_RESPONSE 0x0001U
#define SUCCESSFULL_TRANSFER 0x0002U
#define OVERRUN 0x0004U
#define GO_TO_SLEEP_SET 0x0008U
#define BUS_ACTIVITY_SET 0x0010U

/* Node state: the query lin_lld_get_state(ifc) and the constants an application may compare it with. Only IDLE and SLEEP_MODE are part of the
   interface (interface-names.md section 1); the others belong to the core. */
#define LIN_NODE_STATE_UNINIT 0x00U     /* never initialised, or the port refused (LP-11.10) */
#define LIN_NODE_STATE_SLEEP_MODE 0x01U
#define LIN_NODE_STATE_IDLE 0x02U
#define LIN_NODE_STATE_RECV_HEADER 0x11U  /* a break was seen, the identifier is awaited */
#define LIN_NODE_STATE_RECV_WAIT 0x12U    /* the response of a frame this node receives is awaited and has not started */
#define LIN_NODE_STATE_RECV_DATA 0x07U    /* the response is arriving (the open core's value) */
#define LIN_NODE_STATE_SEND_DATA 0x09U    /* this node's response is on the bus (the open core's value) */

l_bool l_sys_init(void);
l_bool l_ifc_init(l_ifc_handle iii);
void l_ifc_wake_up(l_ifc_handle iii);
l_u16 l_ifc_read_status(l_ifc_handle iii);           /* read-reset (LIN 7.2.5.8) */
l_u8 lin_lld_get_state(l_ifc_handle iii);            /* the node state; compare with LIN_NODE_STATE_SLEEP_MODE */
l_u8 lin_lld_set_low_power_mode(l_ifc_handle iii);   /* the compatibility call: puts the interface to bus sleep (the core does it itself after the go-to-sleep frame) */

#if (LITE_NCMD > 0U)
l_u8 l_sch_tick(l_ifc_handle iii);
void l_sch_set(l_ifc_handle iii, l_schedule_handle schedule, l_u8 entry);
#endif

/* ---- what the generated accessor macros call ---- */
/* signal of `width` bits (1..16), LSB at bit `bit` (0..7) of byte `off` of the interface's frame data buffer; atomic against the bus context (LP-5.2) */
l_u16 lite_sig_rd(l_u8 ifc, l_u16 off, l_u8 bit, l_u8 width);
void lite_sig_wr(l_u8 ifc, l_u16 off, l_u8 bit, l_u8 width, l_u16 value);
/* frame flags, packed: `fb` is the byte index of the frame's bit in a plane, `fm` its mask. tst: the old pair (racy by itself, documented); clr; take:
   atomic test-and-clear (LP-6.2). The pair is also loss-free: see lite/DESIGN.md section 5. */
l_bool lite_flg_tst(l_u8 ifc, l_u8 fb, l_u8 fm);
void lite_flg_clr(l_u8 ifc, l_u8 fb, l_u8 fm);
l_bool lite_flg_take(l_u8 ifc, l_u8 fb, l_u8 fm);

#endif /* LITE_API_H */
