/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * d1_rev.c - audit scenarios: the bench_pair roles the other way round. Responder (node Resp) on LI0, commander (node Cmdr)
 * on LI1, one bus. tests/fixtures has only the commander-on-LI0 variant; the core indexes several arrays with
 * per-role handles (master_ifc_handle, slave_ifc_handle, schedule_start, frame_start) that are all 0 for the first
 * interface of a role, so a mixed pair where the commander is the second interface needs its own proof (LP-9.3, LP-1.2).
 * This file also holds the patch checks on that layout (patches/0001: idle supervision by interface role).
 */
#include "bench_common.h"

#define HWR LIN_LI0_HARDWARE_INSTANCE   /* responder */
#define HWC LIN_LI1_HARDWARE_INSTANCE   /* commander */
#define ERR_BIT 0x0001U

static void publish(void)
{
    l_bool_wr_LI1_CmdFlag(1);
    l_u8_wr_LI1_CmdNibble(0xCU);
    l_u8_wr_LI1_CmdByte(0x3CU);
    l_u16_wr_LI1_CmdWord(0xCAFEU);
    l_bool_wr_LI0_RespFlag(0);
    l_bool_wr_LI0_RespError(1);
    l_u16_wr_LI0_RespCount(0x123U);
    l_u16_wr_LI0_RespWord(0x7E1FU);
    l_u8_wr_LI0_RespMirror(0x77U);
}

static void setup(void)
{
    static const l_u8 spare[1] = { 0xF7U }    /* SpareStatus = 5, unused bits recessive (spec revision 4) */;

    vb_reset();
    vb_attach(HWR, 0U);
    vb_attach(HWC, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI1, LIN_LI1_TIME_BASE_US);
    vb_script_responder(0U, 40U, spare, 1U);
    publish();
}

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

static int rev_session(void)
{
    /* the same 300 ms as the `session` scenario of bench_pair, on the reversed layout: the schedule's frame times, the wire bytes (expected bytes
       from tests/bench_scenario.py, checksums computed by the Python side), the values on both sides, flags, clean status */
    static const l_u8 IDS[6] = { 1U, 16U, 2U, 40U, 17U, 59U };
    static const unsigned long OFFS_MS[6] = { 2UL, 12UL, 22UL, 32UL, 44UL, 54UL };
    static const l_u8 *WIRE[6] = { W_CMDA, W_RESPA, W_CMDB, W_SPAREA, W_RESPB, W_CMDC };
    static const unsigned WLEN[6] = { 9U, 9U, 4U, 2U, 3U, 5U };
    unsigned long n;
    unsigned long k;
    l_u16 st0;
    l_u16 st1;

    setup();
    l_sch_set(LI1, LI1_Normal, 0U);
    vb_run_for_us(MS(300));
    n = vb_frame_count(0U);
    CHECK(n >= 28UL);
    for (k = 0UL; k < n; k++)
    {
        unsigned idx = (unsigned)(k % 6UL);
        const vb_frame_t *f = vb_frame(0U, k);
        unsigned long start_ms = (62UL * (k / 6UL)) + OFFS_MS[idx];

        CHECK(f != NULL);
        if (f == NULL)
        {
            continue;
        }
        CHECK_EQ(f->break_start_ns, (unsigned long long)start_ms * 1000000ULL);
        CHECK(frame_is(0U, k, IDS[idx], WIRE[idx], WLEN[idx]));
    }
    CHECK(l_bool_rd_LI0_CmdFlag() == 1);
    CHECK_EQ(l_u8_rd_LI0_CmdNibble(), 0xCUL);
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0xCAFEUL);
    CHECK_EQ(l_u16_rd_LI1_RespCount(), 0x123UL);
    CHECK_EQ(l_u16_rd_LI1_RespWord(), 0x7E1FUL);
    CHECK_EQ(l_u8_rd_LI1_SpareStatus(), 5UL);
    CHECK(l_flg_tst_LI0_CmdA_flag());
    CHECK(l_flg_tst_LI1_RespA_flag());
    CHECK(l_flg_tst_LI1_SpareA_flag());
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK_EQ(count_of(HWC, LIN_PID_OK), n);
    CHECK_EQ(count_of(HWR, LIN_PID_OK), n);
    CHECK_EQ(count_of(HWC, LIN_CHECKSUM_ERROR) + count_of(HWR, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(count_of(HWC, LIN_READBACK_ERROR) + count_of(HWR, LIN_READBACK_ERROR), 0UL);
    st0 = l_ifc_read_status(LI0);
    st1 = l_ifc_read_status(LI1);
    CHECK((st0 & ERR_BIT) == 0U);
    CHECK((st1 & ERR_BIT) == 0U);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int rev_sleep_and_wake(void)
{
    /* go-to-sleep from the commander on LI1, both nodes sleep; the responder on LI0 wakes the bus; the commander resumes */
    unsigned long n;
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    l_sch_set(LI1, LI1_Normal, 0U);
    vb_run_for_us(MS(100));
    l_sch_set(LI1, LI1_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *fr = vb_frame(0U, i);

        if ((fr != NULL) && (fr->id == 60U))
        {
            found++;
            CHECK(frame_is(0U, i, 60U, W_GTS, 9U));
        }
    }
    CHECK_EQ(found, 1UL);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK((l_ifc_read_status(LI0) & GO_TO_SLEEP_SET) != 0U);
    l_ifc_wake_up(LI0);
    vb_run_for_us(MS(5));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    l_sch_set(LI1, LI1_Normal, 0U);
    vb_run_for_us(MS(100));
    CHECK(vb_frame_count(0U) > n + 6UL);
    CHECK(l_flg_tst_LI0_CmdA_flag());
    return 0;
}

static int rev_commander_parked_long(void)
{
    /* parameter 0: seconds parked in the NULL schedule (default 600). The responder on LI0 sleeps after 5 s; the commander on LI1
       must stay awake (patch 0001 decides by the interface's role, g_lin_protocol_user_cfg_array[iii].function) and then start
       a schedule that the responder wakes for. On a stock core the commander sleeps after 65536 ticks (32.8 s). */
    long secs = bench_arg(0, 600);
    long s;
    long slept_at_ms = -1;
    long resp_slept_at_ms = -1;
    unsigned long n;

    setup();
    for (s = 0; s < secs * 10; s++)
    {
        vb_run_for_us(MS(100));
        if ((slept_at_ms < 0) && (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE))
        {
            slept_at_ms = s * 100L + 100L;
        }
        if ((resp_slept_at_ms < 0) && (lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE))
        {
            resp_slept_at_ms = s * 100L + 100L;
        }
    }
    printf("  parked %ld s: commander LI1 %s (seen asleep by %ld ms), responder LI0 asleep by %ld ms\n", secs,
           (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE) ? "ASLEEP" : "awake", slept_at_ms, resp_slept_at_ms);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK((resp_slept_at_ms >= 5000) && (resp_slept_at_ms <= 6000));
    l_sch_set(LI1, LI1_Normal, 0U);
    n = vb_frame_count(0U);
    vb_run_for_us(MS(130));
    CHECK(vb_frame_count(0U) >= n + 12UL);
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(l_flg_tst_LI0_CmdA_flag());
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0xCAFEUL);
    return 0;
}

static int rev_responder_idle_5s(void)
{
    /* the responder on LI0 sleeps by its own timer 5 s after the last bus event; the commander on LI1 is untouched */
    setup();
    vb_run_for_us(MS(4900));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(200));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "rev_session", rev_session, 0U },
    { "rev_sleep_and_wake", rev_sleep_and_wake, 0U },
    { "rev_commander_parked_long", rev_commander_parked_long, SC_ARGS | SC_XFAIL_STOCK },
    { "rev_responder_idle_5s", rev_responder_idle_5s, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
