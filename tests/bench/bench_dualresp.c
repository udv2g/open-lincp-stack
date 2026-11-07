/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * bench_dualresp.c - two responders (LI0 on bus 0, LI1 on bus 1) generated from one LDF, receiving and answering
 * concurrently. Scripted commanders send headers and data on each bus, at the same instant or overlapping. The point
 * is the dual-interface lesson of the XGATE work: per-interface state only, no cross-talk between two channels that
 * are busy at once (the bench interleaves the two buses' bytes in time order).
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE
#define ERR_BIT 0x0001U

static void setup(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 1U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    l_u16_wr_LI0_RespCount(0x111U);
    l_u16_wr_LI1_RespCount(0x222U);
    l_u16_wr_LI0_RespWord(0x0A0AU);
    l_u16_wr_LI1_RespWord(0x0B0BU);
    l_u8_wr_LI0_RespMirror(0x5AU);
    l_u8_wr_LI1_RespMirror(0x5BU);
    l_bool_wr_LI0_RespError(0);
    l_bool_wr_LI1_RespError(0);
    l_bool_wr_LI0_RespFlag(0); /* signal packed into two frames: the plain name writes both */
    l_bool_wr_LI1_RespFlag(1);
}

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

static void clean(unsigned hw)
{
    CHECK_EQ(count_of(hw, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_READBACK_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_PID_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_FRAME_ERROR), 0UL);
}

static int concurrent_receive(void)
{
    setup();
    /* the same instant on both buses; CmdA then CmdC, different data per bus */
    vb_script_frame(0U, 1000UL, 1U, D_CMDA_0, 8U);
    vb_script_frame(1U, 1000UL, 1U, D_CMDA_1, 8U);
    vb_script_frame(0U, 12000UL, 59U, D_CMDC_0, 4U);
    vb_script_frame(1U, 12000UL, 59U, D_CMDC_1, 4U);
    vb_run_for_us(MS(30));
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0x1111UL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x2222UL);
    CHECK_EQ(l_u8_rd_LI0_CmdNibble(), 5UL);
    CHECK_EQ(l_u8_rd_LI1_CmdNibble(), 5UL);
    CHECK(l_flg_tst_LI0_CmdA_flag());
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED), 2UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 2UL);
    clean(HW0);
    clean(HW1);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    return 0;
}

static int concurrent_publish(void)
{
    setup();
    vb_script_frame(0U, 1000UL, 16U, NULL, 0U); /* header only: the core answers */
    vb_script_frame(1U, 1000UL, 16U, NULL, 0U);
    vb_script_frame(0U, 12000UL, 17U, NULL, 0U);
    vb_script_frame(1U, 12000UL, 17U, NULL, 0U);
    vb_run_for_us(MS(30));
    CHECK(frame_is(0U, 0UL, 16U, W_RESPA_0, 9U));
    CHECK(frame_is(1U, 0UL, 16U, W_RESPA_1, 9U));
    CHECK(frame_is(0U, 1UL, 17U, W_RESPB_0, 3U));
    CHECK(frame_is(1U, 1UL, 17U, W_RESPB_1, 3U));
    CHECK_EQ(count_of(HW0, LIN_TX_COMPLETED), 2UL);
    CHECK_EQ(count_of(HW1, LIN_TX_COMPLETED), 2UL);
    clean(HW0);
    clean(HW1);
    return 0;
}

static int overlapping_traffic(void)
{
    /* bus 1 starts 3 ms into bus 0's frame, so the two receivers are in different byte positions of different frames */
    setup();
    vb_script_frame(0U, 1000UL, 1U, D_CMDA_0, 8U);
    vb_script_frame(1U, 4000UL, 59U, D_CMDC_1, 4U);
    vb_script_frame(0U, 9000UL, 16U, NULL, 0U);
    vb_script_frame(1U, 10000UL, 1U, D_CMDA_1, 8U);
    vb_script_frame(1U, 20000UL, 16U, NULL, 0U);
    vb_run_for_us(MS(40));
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0x1111UL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x2222UL);
    CHECK_EQ(l_u8_rd_LI1_CmdByte_CmdC(), 0xA5UL);
    CHECK(frame_is(0U, 1UL, 16U, W_RESPA_0, 9U));
    CHECK(frame_is(1U, 2UL, 16U, W_RESPA_1, 9U));
    clean(HW0);
    clean(HW1);
    return 0;
}

static int fault_isolation(void)
{
    /* bus 0: bad checksum for LI0 on CmdA, and LI0's TX of RespA hit by a bit error; bus 1 clean and simultaneous */
    vb_fault_t cks = { 0, 0, 1, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };
    vb_fault_t bit = { 0, 2, 16, 6, 0x08U, 0xFFU, 0, 0xFFFFFFFFU, 1 };

    setup();
    vb_add_fault(&cks);
    vb_add_fault(&bit);
    vb_script_frame(0U, 1000UL, 1U, D_CMDA_0, 8U);
    vb_script_frame(1U, 1000UL, 1U, D_CMDA_1, 8U);
    vb_script_frame(0U, 12000UL, 59U, D_CMDC_0, 4U);
    vb_script_frame(1U, 12000UL, 59U, D_CMDC_1, 4U);
    vb_script_frame(0U, 23000UL, 16U, NULL, 0U);
    vb_script_frame(1U, 23000UL, 16U, NULL, 0U);
    vb_run_for_us(MS(40));
    /* LI0: CmdA discarded (init value stays), CmdC fine, RespA read-back error; LI1: everything fine */
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0x1234UL);
    CHECK_EQ(l_u8_rd_LI0_CmdByte_CmdC(), 0xA5UL);
    CHECK(!l_flg_tst_LI0_CmdA_flag());
    CHECK(l_flg_tst_LI0_CmdC_flag());
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x2222UL);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK(frame_is(1U, 2UL, 16U, W_RESPA_1, 9U));
    clean(HW1);
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    CHECK_EQ(count_of(HW1, LIN_TX_COMPLETED), 1UL);
    CHECK_EQ(count_of(HW0, LIN_TX_COMPLETED), 0UL);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int sleep_independent(void)
{
    static const l_u8 gts[8] = { 0U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    setup();
    vb_script_frame(0U, 1000UL, 60U, gts, 8U); /* go-to-sleep on bus 0 only */
    vb_script_frame(1U, 1000UL, 1U, D_CMDA_1, 8U);
    vb_run_for_us(MS(30));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI0) & GO_TO_SLEEP_SET) != 0U);
    CHECK((l_ifc_read_status(LI1) & GO_TO_SLEEP_SET) == 0U);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x2222UL);
    /* a header on bus 0 wakes LI0; LI1 never noticed any of it. The header that wakes may be processed or lost: a second one
       follows and must come through either way. */
    vb_script_frame(0U, 1000UL, 1U, D_CMDA_0, 8U);
    vb_script_frame(0U, 25000UL, 1U, D_CMDA_0, 8U);
    vb_run_for_us(MS(40));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0x1111UL);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 1UL);
    return 0;
}

static int idle_sleep_while_the_other_interface_sleeps(void)
{
    /* RV-D2-05 (A20, LP-9.1): every interface's timeout service uses its own node state. LI0 is asleep (a go-to-sleep command on bus 0); LI1 on bus 1
       saw one frame and then silence: it must still go to sleep after its idle time although LI0 is in sleep mode the whole time. */
    static const l_u8 gts[8] = { 0U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };

    setup();
    vb_script_frame(0U, 1000UL, 60U, gts, 8U);
    vb_script_frame(1U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(30));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    vb_run_for_us(MS(6000));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}

static int id60_nonzero_first_byte_ignored(void)
{
    /* RV-D2-02 (A33, LP-8.1, LP-4.2): only the go-to-sleep command (id 60, first data byte 0) puts a responder to sleep; a master-request frame for
       another node address does not and sets no error; the real command still does (the commanders are scripted: nothing else answers) */
    static const l_u8 other[8] = { 0x01U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    setup();
    vb_script_frame(0U, 1000UL, 60U, other, 8U);
    vb_script_frame(1U, 1000UL, 60U, other, 8U);
    vb_run_for_us(MS(40));
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR) + count_of(HW1, LIN_CHECKSUM_ERROR), 0UL);
    vb_script_frame(0U, 1000UL, 60U, gts, 8U);
    vb_run_for_us(MS(40));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);   /* the control: the real command works, on its bus only */
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "concurrent_receive", concurrent_receive, 0U },
    { "concurrent_publish", concurrent_publish, 0U },
    { "overlapping_traffic", overlapping_traffic, 0U },
    { "fault_isolation", fault_isolation, 0U },
    { "sleep_independent", sleep_independent, 0U },
    { "idle_sleep_while_the_other_interface_sleeps", idle_sleep_while_the_other_interface_sleeps, 0U },
    { "id60_nonzero_first_byte_ignored", id60_nonzero_first_byte_ignored, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
