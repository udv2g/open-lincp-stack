/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lin.h (tests/lite/compat) - the names tests/bench/vbus.c and vbus.h need from "lin.h" of the open core, for a build of the bench against the lite core: the event
 * ids (the numbers are the engines' and the open core's), the node-state names the driver model of vbus.c writes, and the driver-state record that vb_inject_event
 * fills for an external node. Written from how vbus.c uses them; the open core's header is not included in a lite build. Ours.
 */
#ifndef LITE_COMPAT_LIN_H
#define LITE_COMPAT_LIN_H

#include <stdbool.h>

#include "lite_api.h"
#include "lite_seam.h"

typedef enum
{
    LIN_NO_EVENT = 0,
    LIN_WAKEUP_SIGNAL = 1,
    LIN_BAUDRATE_ADJUSTED = 2,
    LIN_RECV_BREAK_FIELD_OK = 3,
    LIN_SYNC_OK = 4,
    LIN_SYNC_ERROR = 5,
    LIN_PID_OK = 6,
    LIN_PID_ERROR = 7,
    LIN_FRAME_ERROR = 8,
    LIN_READBACK_ERROR = 9,
    LIN_CHECKSUM_ERROR = 10,
    LIN_TX_COMPLETED = 11,
    LIN_RX_COMPLETED = 12,
    LIN_RX_OVERRUN = 13,
    LIN_LAST_RESPONSE_SHORT_ERROR = 14
} lin_event_id_t;

/* the states the built-in driver model of vbus.c writes into its state record (an external node does not use them) */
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
#define CHECK_PARITY 1U

typedef void (*lin_callback_t)(unsigned instance, lin_state_t *state);
/* complete only because vbus.c keeps a copy of it (LP-11.12 check, off with VB_EXTERNAL_DRIVER); the lite model has no driver configuration */
struct lin_user_config_s { l_u8 unused; };
typedef struct lin_user_config_s lin_user_config_t;

#if (LITE_NCMD > 0U)
#define SUPPORT_MASTER_MODE 1U
#else
#define SUPPORT_MASTER_MODE 0U
#endif

/* vbus.c's own timer service call (unused when an external tick hook is registered, which the lite model does) */
extern const l_ifc_handle g_lin_hardware_ifc[HARDWARE_INSTANCE_COUNT];
void lin_lld_timeout_service(l_ifc_handle ifc);

#endif /* LITE_COMPAT_LIN_H */
