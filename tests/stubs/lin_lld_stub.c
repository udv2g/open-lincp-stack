/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * Test double for the low-level driver: see lin_lld_stub.h. Ours, not NXP's.
 */
#include "lin_lld_stub.h"

stub_header_t stub_headers[STUB_MAX_HEADERS];
unsigned stub_header_count;
unsigned long stub_tick;

unsigned stub_init_count[LIN_NUM_OF_IFCS];
unsigned stub_set_response_count[LIN_NUM_OF_IFCS];
l_u8 stub_set_response_len[LIN_NUM_OF_IFCS];
l_u8 stub_set_response_data[LIN_NUM_OF_IFCS][8];
unsigned stub_rx_response_count[LIN_NUM_OF_IFCS];
l_u8 stub_rx_response_len[LIN_NUM_OF_IFCS];
unsigned stub_ignore_count[LIN_NUM_OF_IFCS];
unsigned stub_low_power_count[LIN_NUM_OF_IFCS];
unsigned stub_wake_count[LIN_NUM_OF_IFCS];

static l_u8 s_response_buffer[LIN_NUM_OF_IFCS][10];

l_u8 *stub_response_buffer(l_ifc_handle iii)
{
    return s_response_buffer[iii];
}

void stub_reset(void)
{
    unsigned i;

    stub_header_count = 0U;
    stub_tick = 0UL;
    for (i = 0U; i < LIN_NUM_OF_IFCS; i++)
    {
        stub_init_count[i] = 0U;
        stub_set_response_count[i] = 0U;
        stub_rx_response_count[i] = 0U;
        stub_ignore_count[i] = 0U;
        stub_low_power_count[i] = 0U;
        stub_wake_count[i] = 0U;
    }
}

/* Parity as in LIN 2.2A 2.3.1.3: P0 = ID0^ID1^ID2^ID4, P1 = ~(ID1^ID3^ID4^ID5). */
l_u8 lin_process_parity(l_u8 pid, l_u8 typeAction)
{
    l_u8 id;
    l_u8 p0;
    l_u8 p1;
    l_u8 made;

    id = (l_u8)(pid & 0x3FU);
    p0 = (l_u8)(((id >> 0) ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U);
    p1 = (l_u8)((~((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5))) & 1U);
    made = (l_u8)(id | (l_u8)(p0 << 6) | (l_u8)(p1 << 7));
    if (typeAction == CHECK_PARITY)
    {
        return (made == pid) ? id : (l_u8)0xFFU;
    }
    return made;
}

l_bool lin_lld_init(l_ifc_handle iii)
{
    g_lin_protocol_state_array[iii].response_buffer_ptr = s_response_buffer[iii];
    stub_init_count[iii]++;
    return (l_bool)0;
}

l_u8 lin_lld_deinit(l_ifc_handle iii)
{
    (void)iii;
    return 0U;
}

l_u8 lin_lld_int_enable(l_ifc_handle iii)
{
    (void)iii;
    return 0U;
}

l_u8 lin_lld_int_disable(l_ifc_handle iii)
{
    (void)iii;
    return 0U;
}

l_u8 lin_lld_get_state(l_ifc_handle iii)
{
    (void)iii;
    return 0U;
}

l_u8 lin_lld_tx_header(l_ifc_handle iii, l_u8 id)
{
    if (stub_header_count < STUB_MAX_HEADERS)
    {
        stub_headers[stub_header_count].ifc = iii;
        stub_headers[stub_header_count].id = id;
        stub_headers[stub_header_count].tick = stub_tick;
        stub_header_count++;
    }
    return LIN_LLD_OK;
}

l_u8 lin_lld_tx_wake_up(l_ifc_handle iii)
{
    stub_wake_count[iii]++;
    return LIN_LLD_OK;
}

l_u8 lin_lld_ignore_response(l_ifc_handle iii)
{
    stub_ignore_count[iii]++;
    return LIN_LLD_OK;
}

l_u8 lin_lld_set_low_power_mode(l_ifc_handle iii)
{
    stub_low_power_count[iii]++;
    return LIN_LLD_OK;
}

l_u8 lin_lld_set_response(l_ifc_handle iii, l_u8 response_length)
{
    l_u8 i;

    stub_set_response_count[iii]++;
    stub_set_response_len[iii] = response_length;
    for (i = 0U; (i < response_length) && (i < 8U); i++)
    {
        stub_set_response_data[iii][i] = s_response_buffer[iii][i];
    }
    return LIN_LLD_OK;
}

l_u8 lin_lld_rx_response(l_ifc_handle iii, l_u8 response_length)
{
    stub_rx_response_count[iii]++;
    stub_rx_response_len[iii] = response_length;
    return LIN_LLD_OK;
}

void lin_lld_timeout_service(l_ifc_handle iii)
{
    (void)iii;
}

l_u8 ld_read_by_id_callout(l_ifc_handle iii, l_u8 id, l_u8 *data)
{
    (void)iii;
    (void)id;
    (void)data;
    return 0U;
}
