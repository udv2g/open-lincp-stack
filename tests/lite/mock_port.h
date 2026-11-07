/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * mock_port.h - a port for the generator tests of the lite core: it records the operations the core asks for and answers 0, and lets a test play the bus by calling
 * lite_event() itself. Ours.
 */
#ifndef MOCK_PORT_H
#define MOCK_PORT_H

#include "lite_seam.h"

extern l_u8 mp_last_send_ifc;
extern l_u8 mp_last_send_n;
extern l_u8 mp_last_send[8];
extern unsigned mp_sends;
extern unsigned mp_headers;
extern l_u8 mp_last_header_id;
extern l_u8 mp_rx_count;
extern l_u8 mp_init_result;

#endif /* MOCK_PORT_H */
