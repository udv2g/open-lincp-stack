/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_cfg.c - HAND-WRITTEN fixture for the core's unit test: one commander (LI0, hardware 0) and one responder (LI1, hardware 1).
 *   LI0 frames: A id 1 (2 bytes, published), B id 2 (2 bytes, subscribed), C id 3 (1 byte, subscribed), X id 9 (3 bytes, someone else's response)
 *   LI1 frames: A id 1 (2 bytes, subscribed), B id 2 (2 bytes, published; carries response_error in bit 0 of its byte 0)
 */
#include "lite_cfg.h"
#include "lite_seam.h"

/* response timeout counts k, driver ticks of 500 us: floor(1.4 * 10 * (N + 1) * T_Bit / U) + 2 */
const l_u8 lite_tmo_resp[9] = { 0U, 4U, 6U, 7U, 9U, 10U, 12U, 13U, 15U };
/* no-start abort counts: max(k_response(N), floor((23.6 + 4 * (N + 1)) * T_Bit / U) + 3) */
const l_u8 lite_tmo_nostart[9] = { 0U, 6U, 6U, 7U, 9U, 10U, 12U, 13U, 15U };

/* ---- LI0: commander ---- */
static l_u8 lite_buf_LI0[5] = { 0x5AU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
static l_u8 lite_flg_LI0[3];
static lite_cstate_t lite_st_LI0;
static const lite_frame_t lite_frames_LI0[5] =
{
    { 1U, 2U, LITE_DIR_PUBLISH, 0U, 0x01U, 0U, 0U },
    { 2U, 2U, LITE_DIR_SUBSCRIBE, 0U, 0x02U, 0U, 2U },
    { 3U, 1U, LITE_DIR_SUBSCRIBE, 0U, 0x04U, 0U, 4U },
    { 9U, 3U, LITE_DIR_IGNORE, 0U, 0U, 0U, 0U },
    { 60U, 8U, LITE_DIR_GTS, 0U, 0U, 0U, 0U }
};
static const l_u8 lite_ids_LI0[64] =
{
    255U, 0U, 1U, 2U, 255U, 255U, 255U, 255U,  255U, 3U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 4U, 255U, 255U, 255U
};
static const lite_slot_t lite_slots_LI0[5] =
{
    { 0U, 2U }, { 1U, 3U }, { 2U, 2U }, { 3U, 2U },     /* S */
    { 0U, 4U }                                          /* T */
};
static const lite_sched_t lite_sched_LI0[2] = { { 0U, 4U }, { 4U, 1U } };   /* handle 2 = S, handle 3 = T */

/* ---- LI1: responder ---- */
static l_u8 lite_buf_LI1[4] = { 0xFFU, 0xFFU, 0xFEU, 0xFFU };
static l_u8 lite_flg_LI1[3];
static lite_rstate_t lite_st_LI1;
static const lite_frame_t lite_frames_LI1[3] =
{
    { 1U, 2U, LITE_DIR_SUBSCRIBE, 0U, 0x01U, 0U, 0U },
    { 2U, 2U, LITE_DIR_PUBLISH, 0U, 0x02U, 0U, 2U },
    { 60U, 8U, LITE_DIR_GTS, 0U, 0U, 0U, 0U }
};
static const l_u8 lite_ids_LI1[64] =
{
    255U, 0U, 1U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,
    255U, 255U, 255U, 255U, 255U, 255U, 255U, 255U,  255U, 255U, 255U, 255U, 2U, 255U, 255U, 255U
};
static const lite_re_t lite_re_LI1[1] = { { 2U, 0x01U, 1U } };

const lite_ifc_t lite_ifc[LITE_NIFC] =
{
    {
        LITE_ROLE_COMMANDER, 0U, 5U, 2U, 5U, 0U, 1U, 0U, 0U,
        lite_ids_LI0, lite_frames_LI0, lite_sched_LI0, lite_slots_LI0, (const lite_re_t *)0,
        lite_buf_LI0, lite_flg_LI0, &lite_st_LI0
    },
    {
        LITE_ROLE_RESPONDER, 1U, 3U, 0U, 0U, 1U, 1U, 0U, 11U,
        lite_ids_LI1, lite_frames_LI1, (const lite_sched_t *)0, (const lite_slot_t *)0, lite_re_LI1,
        lite_buf_LI1, lite_flg_LI1, &lite_st_LI1
    }
};
