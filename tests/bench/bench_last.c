/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * bench_last.c - RV-D2-09: a configuration in which the frame the commander subscribes to is the last one in the global frame buffer (responder on
 * LI0, commander on LI1, tests/fixtures/bus_last.ldf), so that the commander's copy of a received frame ends exactly at the end of the buffer.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

static void setup(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI1, LIN_LI1_TIME_BASE_US);
}

static int commander_frame_last_in_buffer(void)
{
    unsigned long k;

    setup();
    CHECK_EQ(BL_LI1_FAnswer_OFFSET + 3UL, (unsigned long)LIN_FRAME_BUF_SIZE);      /* the commander's frame ends the buffer */
    l_u8_wr_LI1_Order(0x5AU);
    l_u16_wr_LI0_Answer(0x1234U);
    l_sch_set(LI1, LI1_S, 0U);
    vb_run_for_us(MS(60));
    CHECK(l_flg_tst_LI1_FAnswer_flag());
    CHECK_EQ(l_u16_rd_LI1_Answer(), 0x1234UL);
    CHECK(l_flg_tst_LI0_FOrder_flag());
    CHECK_EQ(l_u8_rd_LI0_Order(), 0x5AUL);
    for (k = 0UL; k < 5UL; k++)                                                     /* and it goes on, with changing values */
    {
        l_flg_clr_LI1_FAnswer_flag();
        l_u16_wr_LI0_Answer((l_u16)(0x4000UL + k));
        vb_run_for_us(MS(40));
        CHECK(l_flg_tst_LI1_FAnswer_flag());
        CHECK_EQ(l_u16_rd_LI1_Answer(), 0x4000UL + k);
    }
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "commander_frame_last_in_buffer", commander_frame_last_in_buffer, 0U },
};

int main(int argc, char **argv)
{
    (void)frame_is;
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
