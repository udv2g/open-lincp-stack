/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * shim/lin.h - this review's own header for building tests/bench/vbus.c (with -DVB_EXTERNAL_DRIVER) against the lite core: the names vbus.c and vbus.h use
 * from the open core's "lin.h", written from how vbus.c uses them (event ids as the seam's LITE_EV_* numbers, the driver-state record vb_inject_event fills,
 * the node-state names the built-in model writes). Nothing here is read by the lite core. Review harness only.
 */
#ifndef REVIEW_SHIM_LIN_H
#define REVIEW_SHIM_LIN_H

#include <stdbool.h>
#include <stdint.h>

#include "lite_api.h"
#include "lite_seam.h"

typedef enum
{
    LIN_NO_EVENT = LITE_EV_ACTIVITY,
    LIN_WAKEUP_SIGNAL = LITE_EV_WAKEUP,
    LIN_BAUDRATE_ADJUSTED = 2,
    LIN_RECV_BREAK_FIELD_OK = LITE_EV_BREAK_OK,
    LIN_SYNC_OK = LITE_EV_SYNC_OK,
    LIN_SYNC_ERROR = LITE_EV_SYNC_ERROR,
    LIN_PID_OK = LITE_EV_PID_OK,
    LIN_PID_ERROR = LITE_EV_PID_ERROR,
    LIN_FRAME_ERROR = LITE_EV_FRAME_ERROR,
    LIN_READBACK_ERROR = LITE_EV_READBACK_ERROR,
    LIN_CHECKSUM_ERROR = LITE_EV_CHECKSUM_ERROR,
    LIN_TX_COMPLETED = LITE_EV_TX_COMPLETED,
    LIN_RX_COMPLETED = LITE_EV_RX_COMPLETED,
    LIN_RX_OVERRUN = LITE_EV_RX_OVERRUN,
    LIN_LAST_RESPONSE_SHORT_ERROR = LITE_EV_SHORT_RESPONSE
} lin_event_id_t;

#define LIN_NODE_STATE_SEND_BREAK_FIELD 0x03U
#define LIN_NODE_STATE_RECV_SYNC 0x04U
#define LIN_NODE_STATE_RECV_PID 0x06U

typedef struct
{
    lin_event_id_t currentEventId;
    l_u8 currentId;
    bool timeoutCounterFlag;
    l_u8 rxSize;
    unsigned long timeoutCounter;
    l_u8 currentNodeState;
} lin_state_t;

typedef l_u8 lin_node_state_t;
typedef void (*lin_callback_t)(unsigned instance, lin_state_t *state);
typedef struct { l_u8 unused; } lin_user_config_t;

#if (LITE_NCMD > 0U)
#define SUPPORT_MASTER_MODE 1U
#else
#define SUPPORT_MASTER_MODE 0U
#endif

extern const l_ifc_handle g_lin_hardware_ifc[HARDWARE_INSTANCE_COUNT];
void lin_lld_timeout_service(l_ifc_handle ifc);

#endif /* REVIEW_SHIM_LIN_H */
