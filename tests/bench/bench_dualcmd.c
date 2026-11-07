/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * bench_dualcmd.c - two commanders (LI0 on bus 0, LI1 on bus 1) generated from one LDF, one node name on both
 * interfaces, running at the same time over two virtual buses. Scripted responders answer on each bus with different
 * data. Checks: each bus carries exactly its own timeline and data, faults on one bus never show up on the other,
 * and putting one interface to sleep leaves the other running.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE
#define ERR_BIT 0x0001U

static const l_u8 IDS[6] = { 1U, 16U, 2U, 40U, 17U, 59U };
static const unsigned long OFFS_MS[6] = { 2UL, 12UL, 22UL, 32UL, 44UL, 54UL };
#define CYCLE_MS 62UL

static const l_u8 *wire_for(unsigned bus, unsigned idx, unsigned *len)
{
    static const l_u8 *const T0[6] = { W_CMDA_0, W_RESPA_0, W_CMDB, W_SPAREA_0, W_RESPB_0, W_CMDC_0 };
    static const l_u8 *const T1[6] = { W_CMDA_1, W_RESPA_1, W_CMDB, W_SPAREA_1, W_RESPB_1, W_CMDC_1 };
    static const unsigned L[6] = { 9U, 9U, 4U, 2U, 3U, 5U };

    *len = L[idx];
    return bus ? T1[idx] : T0[idx];
}

static void setup(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 1U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    vb_set_sch_tick(LI1, LIN_LI1_TIME_BASE_US);
    vb_script_responder(0U, 16U, D_RESPA_0, 8U);
    vb_script_responder(0U, 17U, D_RESPB_0, 2U);
    vb_script_responder(0U, 40U, D_SPAREA_0, 1U);
    vb_script_responder(1U, 16U, D_RESPA_1, 8U);
    vb_script_responder(1U, 17U, D_RESPB_1, 2U);
    vb_script_responder(1U, 40U, D_SPAREA_1, 1U);
    l_u16_wr_LI0_CmdWord(0x1111U);
    l_u16_wr_LI1_CmdWord(0x2222U);
}

/* between two frames (a header starts at 2 ms past every 62 ms cycle and 12, 22, 32, 44, 54 ms): steady state */
#define QUIET_AFTER_MS 247UL

static int awake(l_ifc_handle ifc)
{
    lin_node_state_t st = (lin_node_state_t)lin_lld_get_state(ifc);

    return (st != LIN_NODE_STATE_SLEEP_MODE) && (st != LIN_NODE_STATE_UNINIT);
}

static void start_both(void)
{
    l_sch_set(LI0, LI0_Normal, 0U);
    l_sch_set(LI1, LI1_Normal, 0U);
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

/* every frame on 'bus' up to the last complete one: timeline and wire bytes */
static void timeline_ok(unsigned bus, unsigned long min_frames)
{
    unsigned long n = vb_frame_count(bus);
    unsigned long k;

    CHECK(n >= min_frames);
    for (k = 0UL; k < n; k++)
    {
        unsigned idx = (unsigned)(k % 6UL);
        unsigned len;
        const l_u8 *want = wire_for(bus, idx, &len);
        const vb_frame_t *f = vb_frame(bus, k);
        unsigned long start_ms = (CYCLE_MS * (k / 6UL)) + OFFS_MS[idx];

        CHECK(f != NULL);
        if (f == NULL)
        {
            continue;
        }
        if (f->break_start_ns != (vb_time_t)start_ms * 1000000ULL)
        {
            printf("  bus %u frame %lu starts at %llu ns, expected %lu ms\n", bus, k, f->break_start_ns, start_ms);
            failures++;
        }
        CHECK(frame_is(bus, k, IDS[idx], want, len));
    }
}

static int independent_buses(void)
{
    setup();
    start_both();
    vb_run_for_us(MS(QUIET_AFTER_MS));
    timeline_ok(0U, 24UL);
    timeline_ok(1U, 24UL);
    CHECK_EQ(vb_frame_count(0U), vb_frame_count(1U));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x111UL);
    CHECK_EQ(l_u16_rd_LI1_RespCount(), 0x222UL);
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0x0A0AUL);
    CHECK_EQ(l_u16_rd_LI1_RespWord(), 0x0B0BUL);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespA(), 0x5AUL);
    CHECK_EQ(l_u8_rd_LI1_RespMirror_RespA(), 0x5BUL);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespB(), 0x5AUL);
    CHECK_EQ(l_u8_rd_LI1_RespMirror_RespB(), 0x5BUL);
    CHECK(l_bool_rd_LI0_RespFlag_RespB() == 0);
    CHECK(l_bool_rd_LI1_RespFlag_RespB() == 1);
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 1UL);
    CHECK_EQ(l_u8_rd_LI1_SpareStatus(), 3UL);
    CHECK_EQ(l_u16_rd_LI0_CmdWord(), 0x1111UL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x2222UL);
    clean(HW0);
    clean(HW1);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int fault_on_bus0_only(void)
{
    /* every RespA on bus 0 reaches LI0 with a bad checksum; every RespB header is corrupted on LI0's own line, which
       its read-back catches (a commander cannot see a parity error in its own header) */
    vb_fault_t cks = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, -1 };
    vb_fault_t par = { 0, -1, 17, 1, 0x40U, 0xFFU, 0, 1U << HW0, -1 };

    setup();
    start_both();
    vb_add_fault(&cks);
    vb_add_fault(&par);
    vb_run_for_us(MS(QUIET_AFTER_MS));
    /* bus 1 and its interface are untouched */
    timeline_ok(1U, 24UL);
    CHECK_EQ(l_u16_rd_LI1_RespCount(), 0x222UL);
    CHECK_EQ(l_u16_rd_LI1_RespWord(), 0x0B0BUL);
    CHECK_EQ(l_u8_rd_LI1_SpareStatus(), 3UL);
    clean(HW1);
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    CHECK(l_flg_tst_LI1_RespA_flag());
    /* bus 0 lost its RespA/RespB data and says so, but kept its own timeline */
    CHECK(count_of(HW0, LIN_CHECKSUM_ERROR) >= 3UL);
    CHECK(count_of(HW0, LIN_READBACK_ERROR) >= 3UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0xBEEFUL);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespB(), 0x5AUL); /* the LDF's initial value, not bus 1's 0x5B */
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 1UL);          /* SpareA on bus 0 was not faulted */
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U);
    CHECK_EQ(vb_frame_count(0U), vb_frame_count(1U));
    return 0;
}

static int different_faults_on_each_bus(void)
{
    /* bus 0: a bit error on CmdA's data seen by everyone (commander read-back); bus 1: LI1's own PID corrupted for
       everyone on the first CmdB */
    vb_fault_t a = { 0, 0, 1, 4, 0x10U, 0xFFU, 0, 0xFFFFFFFFU, 1 };
    vb_fault_t b = { 1, -1, 2, 1, 0x01U, 0xFFU, 0, 0xFFFFFFFFU, 1 };

    setup();
    start_both();
    vb_add_fault(&a);
    vb_add_fault(&b);
    vb_run_for_us(MS(200));
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);
    CHECK_EQ(count_of(HW0, LIN_PID_ERROR), 0UL);
    CHECK_EQ(count_of(HW1, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 0UL);
    /* each side recovered and data still flows on both */
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x111UL);
    CHECK_EQ(l_u16_rd_LI1_RespCount(), 0x222UL);
    CHECK(frame_is(0U, 6UL, 1U, W_CMDA_0, 9U));
    CHECK(frame_is(1U, 6UL, 1U, W_CMDA_1, 9U));
    return 0;
}

static int sleep_one_interface(void)
{
    unsigned long n1;

    setup();
    start_both();
    vb_run_for_us(MS(130));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(awake(LI1));
    n1 = vb_frame_count(1U);
    vb_run_for_us(MS(130));
    CHECK(vb_frame_count(1U) >= n1 + 12UL); /* bus 1 keeps its schedule */
    CHECK(awake(LI1));
    /* bus 1 timeline is unbroken */
    {
        unsigned long k;
        for (k = 1UL; k < vb_frame_count(1U); k++)
        {
            unsigned idx = (unsigned)(k % 6UL);
            unsigned long start_ms = (CYCLE_MS * (k / 6UL)) + OFFS_MS[idx];
            CHECK(vb_frame(1U, k) != NULL);
            if (vb_frame(1U, k) != NULL)
            {
                CHECK_EQ(vb_frame(1U, k)->break_start_ns, (unsigned long long)start_ms * 1000000ULL);
            }
        }
    }
    /* LI0 wakes and resumes */
    l_ifc_wake_up(LI0);
    vb_run_for_us(MS(2));
    CHECK(awake(LI0));
    l_sch_set(LI0, LI0_Normal, 0U);
    n1 = vb_frame_count(0U);
    vb_run_for_us(MS(130));
    CHECK(vb_frame_count(0U) >= n1 + 12UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x111UL);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "independent_buses", independent_buses, 0U },
    { "fault_on_bus0_only", fault_on_bus0_only, 0U },
    { "different_faults_on_each_bus", different_faults_on_each_bus, 0U },
    { "sleep_one_interface", sleep_one_interface, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
