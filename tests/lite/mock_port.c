/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * mock_port.c - see mock_port.h. Ours.
 */
#include <string.h>

#include "mock_port.h"

l_u8 mp_last_send_ifc;
l_u8 mp_last_send_n;
l_u8 mp_last_send[8];
unsigned mp_sends;
unsigned mp_headers;
l_u8 mp_last_header_id;
l_u8 mp_rx_count;
l_u8 mp_init_result;

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role) { (void)ifc; (void)hw; (void)baud; (void)role; return mp_init_result; }
l_u8 lite_port_deinit(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_header(l_u8 ifc, l_u8 id) { (void)ifc; mp_headers++; mp_last_header_id = id; return 0U; }
l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    mp_last_send_ifc = ifc;
    mp_last_send_n = n;
    memcpy(mp_last_send, data, n);
    mp_sends++;
    return 0U;
}
l_u8 lite_port_receive(l_u8 ifc, l_u8 n) { (void)ifc; (void)n; return 0U; }
l_u8 lite_port_ignore(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_abort(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_idle(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_sleep(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_wake_pulse(l_u8 ifc) { (void)ifc; return 0U; }
l_u8 lite_port_rx_count(l_u8 ifc) { (void)ifc; return mp_rx_count; }
l_u8 lite_cs_enter(void) { return 0U; }
void lite_cs_leave(l_u8 saved) { (void)saved; }
