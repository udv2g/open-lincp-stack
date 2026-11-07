/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * Test double for the low-level driver (lin_lld_*), written by us from how the BSD protocol code in
 * upstream/mcux-lin_stack/coreapi calls it (declarations in include/lin.h). It records what the core asks the
 * "hardware" to do so a host test can play the bus: send headers, accept responses, report events.
 */
#ifndef LIN_LLD_STUB_H
#define LIN_LLD_STUB_H

#include "lin.h"

#define STUB_MAX_HEADERS 512U

typedef struct
{
    l_ifc_handle ifc;
    l_u8 id;
    unsigned long tick;
} stub_header_t;

extern stub_header_t stub_headers[STUB_MAX_HEADERS];
extern unsigned stub_header_count;
extern unsigned long stub_tick; /* the test advances this before each l_sch_tick */

/* what the core asked the driver to do on interface iii */
extern unsigned stub_init_count[LIN_NUM_OF_IFCS];
extern unsigned stub_set_response_count[LIN_NUM_OF_IFCS];
extern l_u8 stub_set_response_len[LIN_NUM_OF_IFCS];
extern l_u8 stub_set_response_data[LIN_NUM_OF_IFCS][8];
extern unsigned stub_rx_response_count[LIN_NUM_OF_IFCS];
extern l_u8 stub_rx_response_len[LIN_NUM_OF_IFCS];
extern unsigned stub_ignore_count[LIN_NUM_OF_IFCS];
extern unsigned stub_low_power_count[LIN_NUM_OF_IFCS];
extern unsigned stub_wake_count[LIN_NUM_OF_IFCS];

/* the buffer the core sends from and receives into (the real driver owns this too) */
l_u8 *stub_response_buffer(l_ifc_handle iii);

void stub_reset(void);

#endif /* LIN_LLD_STUB_H */
