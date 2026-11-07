/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * kill_d2.c - bench scenarios that kill the mutants the repository's bench lets survive (the mutation-testing part of the review). Same conventions as
 * tests/bench/bench_pair.c and bench_dualresp.c (bench_common.h, one scenario per process), built by tests/review/d2/kill.py with the
 * suite's own build(): -DSOAK_CFG=1 against tests/fixtures/bench_pair.toml, -DSOAK_CFG=3 against bench_dualresp.toml. Every
 * scenario passes on the unmutated build and fails on the mutant named in its comment (tests/review/d2/mutants.py).
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

#if SOAK_CFG == 1
static void setup(void)
{
    static const l_u8 spare[1] = { 0xF7U }    /* SpareStatus = 5 with the unused bits recessive (spec revision 4); 0x14 before */;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    vb_script_responder(0U, 40U, spare, 1U);
}

/* A12: bus activity must re-arm a responder's idle counter. Thirty seconds of ordinary traffic (the node is idle for about a third of
   the time: without re-arming it would reach its 5 s after 15 s): the responder never sleeps, so it never has to be woken (LP-8.3:
   sleep only after 4 s of bus inactivity). */
static int busy_bus_no_idle_sleep(void)
{
    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30000));
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), 0UL);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(vb_frame_count(0U) > 2800UL);
    return 0;
}

/* A41: a frame flag is cleared only by the application (LP-6.1): a later frame with an error must leave a set flag set. */
static int flag_survives_a_later_error(void)
{
    vb_fault_t f = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    CHECK(l_flg_tst_LI0_RespA_flag());                    /* the first RespA arrived */
    CHECK(l_flg_tst_LI1_CmdA_flag());
    vb_add_fault(&f);                                     /* the next RespA reaches the commander with a bad checksum */
    vb_run_for_us(MS(60));
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 1UL);
    CHECK(l_flg_tst_LI0_RespA_flag());                    /* still set: nobody cleared it */
    return 0;
}

/* A60: the commander's response is never half of a new value (LP-5.2): same mechanism as bench_pair signal_write_in_progress,
   on a frame the commander publishes. */
static int commander_signal_write_in_progress(void)
{
    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    l_u16_wr_LI0_CmdWord(0xCAFEU);
    g_lin_frame_updating_flag_tbl[BL_LI0_CmdA_HANDLE] = 0x08U;            /* byte 3 of CmdA is being rewritten */
    g_buffer_backup_data[3] = 0x11U;                                        /* its previous value */
    g_lin_frame_data_buffer[BL_LI0_CmdA_OFFSET + 3U] = 0xEEU;               /* the half-written byte */
    vb_run_for_us(MS(8));                                                   /* CmdA goes out at 2 ms */
    CHECK(vb_frame(0U, 0UL) != NULL);
    if (vb_frame(0U, 0UL) != NULL)
    {
        CHECK_EQ((l_u8)vb_frame(0U, 0UL)->bytes[3], 0x11UL);
    }
    g_lin_frame_updating_flag_tbl[BL_LI0_CmdA_HANDLE] = 0U;
    return 0;
}

/* A07: a header that lost its sync byte at one node must not leave that node in a header state: the core's frame timeout returns it
   to idle (header + response timeout, 9.5 ms), so that it can still go to sleep by inactivity (LP-8.3). */
static int lost_sync_byte_returns_to_idle(void)
{
    vb_fault_t f = { 0, 0, -1, 0, 0U, 0xFFU, 1, 1U << HW1, 1 };         /* frame 0, sync byte, never arrives at LI1 */

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_add_fault(&f);
    vb_run_for_us(MS(3));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);                              /* no further break: only the node's own timeout can help */
    vb_run_for_us(MS(30));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(6000));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);            /* and it still goes to sleep after 5 s of silence */
    return 0;
}

/* C22: two nodes answering the same header (a configuration error): the wire is the wired AND of both (dominant wins), and the
   node whose bit lost reads back a wrong byte and stops (LP-2.6). */
static int two_publishers_arbitration(void)
{
    static const l_u8 other[8] = { 0x02U, 0xFFU, 0x0FU, 0xF0U, 0x55U, 0xAAU, 0x01U, 0x80U };
    const vb_frame_t *fr;
    l_u8 mine;

    setup();
    vb_script_responder(0U, 16U, other, 8U);
    l_sch_set(LI0, LI0_Normal, 0U);
    mine = g_lin_frame_data_buffer[BL_LI1_RespA_OFFSET];                 /* first byte of RespA: 0x01, the LDF's start values */
    vb_run_for_us(MS(30));
    fr = vb_frame(0U, 1UL);
    CHECK(fr != NULL);
    if (fr != NULL)
    {
        CHECK_EQ(fr->id, 16UL);
        CHECK(fr->nbytes >= 1U);
        CHECK(((mine & other[0]) != mine) && ((mine & other[0]) != other[0]));   /* the AND is neither node's own byte */
        CHECK_EQ(fr->bytes[0], (unsigned long)(mine & other[0]));
    }
    CHECK(count_of(HW1, LIN_READBACK_ERROR) >= 1UL);           /* the core's responder lost the bit it did not win */
    return 0;
}

/* C04: a fault that only one node sees does not touch the other (listener mask). The responder's PID error of header_parity_error:
   the commander, which is sending the header, sees nothing wrong. */
static int fault_for_one_listener_only(void)
{
    vb_fault_t f = { 0, -1, 16, 1, 0x40U, 0xFFU, 0, 1U << HW1, 1 };

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_add_fault(&f);
    vb_run_for_us(MS(26));
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 0UL);
    CHECK_EQ(count_of(HW0, LIN_PID_ERROR), 0UL);
    return 0;
}

/* A53: l_sch_tick returns, as LIN 7.2.4.1 defines it (LP-3.6), the number of the next schedule entry if the next call starts that
   entry's frame, else 0. Normal: slots of 5, 5, 5, 6, 5, 5 ticks. */
static int sch_tick_return_value(void)
{
    static const unsigned want[] = { 0U, 0U, 0U, 0U, 2U, 0U, 0U, 0U, 0U, 3U, 0U, 0U, 0U, 0U, 4U };
    unsigned i;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    for (i = 0U; i < sizeof(want) / sizeof(want[0]); i++)
    {
        unsigned got = (unsigned)l_sch_tick(LI0);

        if (got != want[i])
        {
            printf("  call %u returned %u, expected %u\n", i + 1U, got, want[i]);
            failures++;
        }
    }
    return 0;
}

/* RV-D2-12 (core, LP-8.2): "when that frame (the go-to-sleep command) has completed the commander enters bus sleep". The core decides
   that in lin_update_tx from the schedule that is active at that moment (lin_common_proto.c, the type test on the active schedule):
   if the application selects another schedule while the command is on the bus, the responders sleep and the commander does not.
   EXPECTED TO FAIL on the open core (this scenario passes once the commander sleeps whatever schedule is active). */
static int commander_sleeps_after_gts_despite_schedule_switch(void)
{
    unsigned long n0;
    unsigned guard = 0U;
    vb_time_t t0;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(100));
    n0 = vb_frame_count(0U);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    while ((vb_frame_count(0U) == n0) && (guard++ < 100U))
    {
        vb_run_for_us(500UL);                                   /* until the go-to-sleep header is on the bus */
    }
    CHECK(vb_frame_count(0U) == n0 + 1UL);
    t0 = vb_frame(0U, n0)->break_start_ns;
    vb_run_for_us(3000UL);
    l_sch_set(LI0, LI0_Normal, 0U);                              /* the application changes its mind 3 ms into the frame */
    vb_run_for_us((unsigned long)((t0 + 8500000ULL - vb_now_ns()) / 1000ULL));   /* the frame ended at about 7 ms; the next slot is 10 ms away */
    CHECK_EQ(vb_frame(0U, n0)->id, 60UL);
    CHECK(vb_frame(0U, n0)->nbytes == 9U);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);  /* the responder received the command */
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);  /* LP-8.2: the commander enters bus sleep when the frame has completed */
    return 0;
}

/* RV-D2-14 (core + port contract, LP-8.3): a responder that wakes itself (l_ifc_wake_up) must stay awake for at least 4 s of bus silence
   afterwards. The core re-arms the idle counter only in its driver callback (lin.c CallbackHandler); the driver model sends the waking node no
   event for its own wake-up pulse, so a counter left half-run by an earlier sleep (here: the application's own sleep request after 4.5 s of silence)
   puts the node back to sleep early. EXPECTED TO FAIL with the bench's driver model; a port that reports LIN_WAKEUP_SIGNAL for the node's own wake-up
   passes it. (T:wake_by_pulse / sleep_and_wake wake a node that GTS put to sleep, whose counter was re-armed by that frame's callback.) */
static int idle_counter_rearmed_by_own_wake_up(void)
{
    setup();
    vb_run_for_us(MS(4500));                                    /* silence: the responder's counter has 1000 ticks (0.5 s) left */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);                /* the application's own decision to sleep */
    vb_run_for_us(MS(100));
    l_ifc_wake_up(LI1);                                          /* ... and its own wake-up */
    vb_run_for_us(MS(3000));                                     /* 3 s of silence since the wake-up: still inside the 4 s minimum */
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}
#endif

#if SOAK_CFG == 3
static void setup3(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 1U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
}

/* A20: every interface's timeout service uses its own node state (LP-9.1). LI0 is asleep (a go-to-sleep command on bus 0); LI1 on bus 1
   saw one frame and then silence: it must still go to sleep after 5 s although LI0 is in sleep mode the whole time. */
static int idle_sleep_while_the_other_interface_sleeps(void)
{
    static const l_u8 gts[8] = { 0U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };

    setup3();
    vb_script_frame(0U, 1000UL, 60U, gts, 8U);
    vb_script_frame(1U, 2000UL, 1U, d, 8U);
    vb_run_for_us(MS(6000));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}
#endif

#if SOAK_CFG == 3
/* A33: only the go-to-sleep command (id 60, first data byte 0) puts a responder to sleep (LP-8.1, LP-4.2). A master-request frame for
   another node address must not; the real command still must. (bench_dualresp: the commanders are scripted, so nothing else answers.) */
static int id60_nonzero_first_byte_ignored(void)
{
    static const l_u8 other[8] = { 0x01U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    setup3();
    vb_script_frame(0U, 1000UL, 60U, other, 8U);
    vb_script_frame(1U, 1000UL, 60U, other, 8U);
    vb_run_for_us(MS(40));
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    vb_script_frame(0U, 1000UL, 60U, gts, 8U);
    vb_run_for_us(MS(40));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);   /* the control: the real command works, on its bus only */
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}
#endif

#if SOAK_CFG == 1
/* A77 (patch 0006, RV-D2-15): l_ifc_init clears the commander's "driver event since the last tick" flag. An event that arrives after the last tick and
   before a re-initialisation must not make the first tick of the re-initialised interface report bus activity on a silent bus (LIN 2.2A 7.2.5.8).
   The event is injected through the core's own callback (the same seam tests/review/d1/d1_pair.c uses). */
static void inject_event(unsigned hw, lin_event_id_t ev)
{
    static lin_state_t fake;
    lin_callback_t cb = LIN_DRV_InstallCallback(hw, NULL);

    (void)LIN_DRV_InstallCallback(hw, cb);
    memset(&fake, 0, sizeof(fake));
    fake.currentEventId = ev;
    cb(hw, &fake);
}

/* A81, A83 (patch 0006, RV-D2-16): a responder's driver events and its own wake-up pulse are not bus activity of the commander on ANOTHER interface of the
   same core (the two roles mixed, each on its own bus). The patch keeps its record in the commander's block; a mutant that lets the responder's callback or its
   wake-up pulse write block 0 shows as activity on the commander's silent bus. */
static int responder_activity_is_not_commander_activity(void)
{
    unsigned st;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 1U);                                   /* the responder on a bus of its own */
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI0);                         /* the word is sticky until read */
    inject_event(HW1, LIN_RX_OVERRUN);                    /* an event of the responder (the commander's bus is silent) */
    vb_run_for_us(MS(10));
    st = l_ifc_read_status(LI0);
    printf("  commander status after a responder event: 0x%04X (bit 4 %s)\n", st, ((st & 0x0010U) != 0U) ? "set" : "clear");
    CHECK((st & 0x0010U) == 0U);
    l_ifc_wake_up(LI1);                                   /* the responder's own wake-up pulse, on its own bus */
    vb_run_for_us(MS(10));
    st = l_ifc_read_status(LI0);
    printf("  commander status after the responder's wake-up pulse: 0x%04X (bit 4 %s)\n", st, ((st & 0x0010U) != 0U) ? "set" : "clear");
    CHECK((st & 0x0010U) == 0U);
    return 0;
}

/* RV-B-13 (F1-04): LP-11.10 says every call on an interface whose l_ifc_init failed is a no-op or returns a start value, and lists l_ifc_wake_up; patch 0004 and the
   bench's failed_init_safe cover l_sch_set, l_sch_tick, l_ifc_goto_sleep, the status and the signals, not l_ifc_wake_up. Here the model has no hardware instance 0, so the driver's
   init fails; then the wake-up request is made. Run under a sanitizer by tests/review/repro_RV-B-13.py. */
static int failed_init_then_wake_up(void)
{
    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) != 0);
    l_ifc_wake_up(LI0);
    vb_run_for_us(MS(20));
    CHECK(l_ifc_init(LI1) == 0);                          /* the other interface is unaffected */
    return 0;
}

static int init_clears_commander_activity_flag(void)
{
    unsigned st;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(80));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    inject_event(HW0, LIN_RX_OVERRUN);                    /* after the last tick: the flag is set and no tick has taken it */
    CHECK(l_ifc_init(LI0) == 0);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    (void)l_ifc_read_status(LI0);                         /* the word is sticky until read: clear what the traffic before left in it */
    vb_run_for_us(MS(5));
    st = l_ifc_read_status(LI0);
    printf("  status 5 ms after the re-initialisation, silent bus: 0x%04X (bit 4 %s)\n", st, ((st & 0x0010U) != 0U) ? "set" : "clear");
    CHECK((st & 0x0010U) == 0U);
    return 0;
}

#endif

static const scenario_t SCENARIOS[] = {
#if SOAK_CFG == 1
    { "busy_bus_no_idle_sleep", busy_bus_no_idle_sleep, 0U },
    { "flag_survives_a_later_error", flag_survives_a_later_error, 0U },
    { "commander_signal_write_in_progress", commander_signal_write_in_progress, 0U },
    { "lost_sync_byte_returns_to_idle", lost_sync_byte_returns_to_idle, 0U },
    { "two_publishers_arbitration", two_publishers_arbitration, 0U },
    { "fault_for_one_listener_only", fault_for_one_listener_only, 0U },
    { "sch_tick_return_value", sch_tick_return_value, 0U },
    { "commander_sleeps_after_gts_despite_schedule_switch", commander_sleeps_after_gts_despite_schedule_switch, SC_XFAIL },
    { "idle_counter_rearmed_by_own_wake_up", idle_counter_rearmed_by_own_wake_up, SC_XFAIL },
    { "init_clears_commander_activity_flag", init_clears_commander_activity_flag, 0U },
    { "failed_init_then_wake_up", failed_init_then_wake_up, 0U },
    { "responder_activity_is_not_commander_activity", responder_activity_is_not_commander_activity, 0U },
#endif
#if SOAK_CFG == 3
    { "idle_sleep_while_the_other_interface_sleeps", idle_sleep_while_the_other_interface_sleeps, 0U },
    { "id60_nonzero_first_byte_ignored", id60_nonzero_first_byte_ignored, 0U },
#endif
};

int main(int argc, char **argv)
{
    (void)frame_is;          /* bench_common.h helper not needed here */
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
