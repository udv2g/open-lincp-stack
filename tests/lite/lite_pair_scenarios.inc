/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_pair_scenarios.inc - the scenarios of tests/bench/bench_pair.c that cannot run unchanged against the lite core because they measure something through the open
 * core's own tables or events; each is replaced here by the same requirement shown through the application interface and the bus (inserted before the scenario table
 * by tests/lite/adapt.py, which removes the originals), the two lite-only scenarios, and the kill scenarios adopted from the lite core review (at the end). Ours.
 */
static int truncated_response(void)
{
    /* LP-11.4 c (T:partial_response_error), the lite core's version: the checksum byte never reaches the commander. The open core's bench reads the instant of the
       driver's timeout event; the lite core's timeout is inside the core, so the instant the error appears in the status word is polled (every 100 us): no earlier than
       T_Response_Maximum (1.4 * 10 * 9 bits) after the response started, and well inside the slot. */
    vb_fault_t f = { 0, -1, 16, 10, 0U, 0xFFU, 1, 1U << HW0, 1 };
    vb_time_t err = 0ULL;
    vb_time_t start;
    unsigned k;

    setup();
    start_normal();
    vb_add_fault(&f);
    for (k = 0U; k < 300U; k++)
    {
        vb_run_for_us(100UL);
        if ((err == 0ULL) && ((l_ifc_read_status(LI0) & ERR_BIT) != 0U))
        {
            err = vb_now_ns();
        }
    }
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);
    CHECK(err != 0ULL);                                   /* the receive timeout reports the short response */
    CHECK(vb_frame(0U, 1UL) != NULL);
    if ((err != 0ULL) && (vb_frame(0U, 1UL) != NULL))
    {
        start = vb_frame(0U, 1UL)->break_start_ns + (34ULL * VB_BIT_NS);
        CHECK(err >= start + (126ULL * VB_BIT_NS));
        CHECK(err < start + 10000000ULL);
    }
    vb_run_for_us(MS(80));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    return 0;
}

static int signal_write_in_progress(void)
{
    /* T:signal_atomic_rw, the response half (LP-5.2), the lite core's version: a signal write is one critical section, so the core cannot answer with half a value.
       The new value goes out whole at the next response and not before it is written; the write took the critical section. */
    unsigned long before;

    setup();
    start_normal();
    vb_run_for_us(MS(22));
    CHECK_EQ((unsigned long)vb_frame(0U, 1UL)->bytes[3], 0x1FUL);          /* RespWord = 0x7E1F, bytes 3 and 4 */
    CHECK_EQ((unsigned long)vb_frame(0U, 1UL)->bytes[4], 0x7EUL);
    before = lu_cs_enters();
    l_u16_wr_LI1_RespWord(0x3C5AU);
    CHECK(lu_cs_enters() > before);
    vb_run_for_us(MS(62));
    CHECK_EQ((unsigned long)vb_frame(0U, 7UL)->bytes[3], 0x5AUL);
    CHECK_EQ((unsigned long)vb_frame(0U, 7UL)->bytes[4], 0x3CUL);
    return 0;
}

static int commander_signal_write_in_progress(void)
{
    /* RV-D2-04 (LP-5.2), the lite core's version: the commander's response is never half of a new value (see signal_write_in_progress) */
    unsigned long before;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    l_u16_wr_LI0_CmdWord(0xCAFEU);
    vb_run_for_us(MS(8));                                                   /* CmdA goes out at 2 ms */
    CHECK(vb_frame(0U, 0UL) != NULL);
    if (vb_frame(0U, 0UL) != NULL)
    {
        CHECK_EQ((unsigned long)vb_frame(0U, 0UL)->bytes[2], 0xFEUL);
        CHECK_EQ((unsigned long)vb_frame(0U, 0UL)->bytes[3], 0xCAUL);
    }
    before = lu_cs_enters();
    l_u16_wr_LI0_CmdWord(0x1234U);
    CHECK(lu_cs_enters() > before);
    vb_run_for_us(MS(62));
    CHECK_EQ((unsigned long)vb_frame(0U, 6UL)->bytes[2], 0x34UL);
    CHECK_EQ((unsigned long)vb_frame(0U, 6UL)->bytes[3], 0x12UL);
    return 0;
}

static int port_return_zero(void)
{
    /* T:port_return_zero (LP-11.1), the lite core's version: success is 0 at the seam: the model's operations answered 0 to every call the core made (a refused init is
       the only non-zero, and the core reports it) */
    setup();
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    l_ifc_wake_up(LI1);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int table_properties(void)
{
    /* RV-D2-11, the lite core's version: initial values of subscribed signals before any frame, and the constants the generator emitted: the go-to-sleep slot (the
       smallest slot valid for 8 bytes: 5 declared 2 ms bases) and the idle window of the responder */
    vb_reset();                                           /* no publish(): the frame buffer still holds the LDF's initial values */
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    CHECK_EQ(l_u8_rd_LI1_CmdByte_CmdA(), 0xA5UL);
    CHECK_EQ(l_u8_rd_LI1_CmdNibble(), 5UL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0x1234UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0xBEEFUL);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespA(), 0x5AUL);
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 2UL);
    CHECK(l_bool_rd_LI0_RespFlag_RespA() != 0);
    CHECK_EQ(lite_ifc[0].gts_ticks, 5UL);
    CHECK_EQ(lite_ifc[1].idle_k, (unsigned long)((IDLE_MS * 1000UL + TIME_OUT_UNIT_US - 1UL) / TIME_OUT_UNIT_US) + 1UL);   /* k = n + 1 */
    CHECK_EQ(lite_ifc[0].role, (unsigned long)LITE_ROLE_COMMANDER);
    CHECK_EQ(lite_ifc[1].role, (unsigned long)LITE_ROLE_RESPONDER);
    CHECK_EQ(lite_tmo_resp[8], 15UL);                     /* k = floor(1.4 * 10 * 9 * T_Bit / U) + 2 */
    CHECK_EQ(LITE_TMO_HDR, 6UL);                          /* k = floor(1.4 * 34 * T_Bit / U) + 2 */
    {
        unsigned ifc;
        unsigned id;

        for (ifc = 0U; ifc < LITE_NIFC; ifc++)             /* the id index (one load) agrees with the frame table; ids 61 to 63 are absent; id 60 is the go-to-sleep entry (LP-4.2) */
        {
            const lite_ifc_t *c = &lite_ifc[ifc];
            unsigned k;

            for (id = 0U; id < 64U; id++)
            {
                k = c->ids[id];
                if (k == LITE_NONE)
                {
                    continue;
                }
                CHECK(k < c->nframes);
                CHECK_EQ(c->frames[k].id, (unsigned long)id);
            }
            CHECK_EQ(c->frames[c->nframes - 1U].dir, (unsigned long)LITE_DIR_GTS);
            CHECK_EQ(c->ids[60], (unsigned long)(c->nframes - 1U));
            CHECK_EQ(c->ids[61], (unsigned long)LITE_NONE);
            CHECK_EQ(c->ids[62], (unsigned long)LITE_NONE);
            CHECK_EQ(c->ids[63], (unsigned long)LITE_NONE);
        }
    }
    return 0;
}

static int driver_config_untouched(void)
{
    /* T:ids_and_user_config_const (LP-11.12) is about the open core's driver configuration and identifier lists. The lite core has neither as mutable objects (its tables are const
       by construction: nothing in lite_cfg.c that the core could write is a table), so the scenario keeps its normal-schedule half; parameter 1 (the write) does not exist here. */
    setup();
    start_normal();
    vb_run_for_us(MS(100));
    CHECK(vb_frame_count(0U) > 3UL);
    return 0;
}

static int response_never_starts_goes_idle(void)
{
    /* T:response_never_starts_goes_idle (lite-core.md section 5, LP-7.3, LP-8.3): a header for a frame the responder subscribes to (CmdA, id 1) and no response ever comes.
       The responder's no-start timeout returns the node to idle quietly (no status bit, no error), and the idle window of LP-8.3, which runs whatever the node was waiting for,
       puts it to sleep inside (T_cfg, T_cfg + one tick] of the header's last event (V-19), not later by the response timeout. */
    unsigned long us = 0UL;
    unsigned long limit_us = (IDLE_MS * 1000UL) + 4000UL;      /* a 2.5 ms header, one tick and a margin: an idle count that waited out the 7.5 ms response timeout would be later */

    setup();
    vb_run_for_us(MS(100));
    CHECK(!asleep(LI1));
    (void)l_ifc_read_status(LI1);
    vb_set_mute(HW0, 1);                                       /* the commander node publishes CmdA and would answer a foreign header for it: it is silent */
    vb_script_frame(0U, 0UL, 1U, NULL, 0U);
    vb_run_for_us(MS(12));
    us += 12000UL;
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI1) & ERROR_IN_RESPONSE) == 0U);
    CHECK(!asleep(LI1));
    while (!asleep(LI1) && (us < limit_us + 100000UL))
    {
        vb_run_for_us(100UL);
        us += 100UL;
    }
    printf("  the responder slept %lu us after the header started (configured %lu ms)\n", us, (unsigned long)IDLE_MS);
    CHECK(asleep(LI1));
    CHECK(us > (IDLE_MS * 1000UL));                            /* never before the configured time after the header started */
    CHECK(us < limit_us);
    CHECK((l_ifc_read_status(LI1) & (ERROR_IN_RESPONSE | GO_TO_SLEEP_SET)) == 0U);
    return 0;
}

static int no_start_timeout_never_early(void)
{
    /* T:no_start_timeout_never_early (lite-core.md section 5, RV-L-22): a response that starts at the latest legal moment is received. The standard lets a response of N bytes start
       up to 13.6 + 4 * (N + 1) bit times after a nominal header (21.6 bit times for N = 1) and the core sees its first byte only when that byte has completed, so the no-start abort
       must not use the partial-response count k_response(N): the one-byte SpareA of the commander's Normal schedule is answered 21 bit times late and must arrive. */
    static const l_u8 d[1] = { 0x55U };
    long phase_us = bench_arg(0, 0);                           /* parameter 0: the phase of the driver tick, 0..499 us (the abort is early only at some phases) */
    long space = bench_arg(1, 21);                             /* parameter 1: the idle bits before the response, at most 21 for N = 1 */
    unsigned cycle;

    setup();
    vb_set_timer_phase_ns((vb_time_t)(phase_us + 1L) * 1000ULL);
    vb_set_response_space_bits((unsigned)space);
    vb_script_responder(0U, 40U, d, 1U);
    start_normal();
    vb_run_for_us(MS(200));
    CHECK(l_flg_tst_LI0_SpareA_flag());
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 0x05UL);
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED) > 0UL ? 1UL : 0UL, 1UL);
    for (cycle = 0U; cycle < 2U; cycle++)
    {
        l_flg_clr_LI0_SpareA_flag();
        vb_run_for_us(MS(80));
        CHECK(l_flg_tst_LI0_SpareA_flag());                    /* every cycle: none was aborted */
    }
    /* no check of the status word: the model applies the late response space to the commander's own responses too (a real engine's own space is a few bits), and a long own frame
       with that space can run into its own k_response at some phases: that is not what this scenario is about */
    return 0;
}

/*
 * The kill scenarios of the lite core's review (rows RV-LC-01 to RV-LC-31 except the model,
 * bus and spec rows), adopted into the bench unchanged in what they check: only the "kill_" prefix of their names is dropped and the helper err_instant is renamed
 * first_error_us. The review's own copies stay in tests/review/lite/kill_lc.inc. Each passes on the lite core and fails on the mutants its comment names. The
 * "ROW:" lines are the table rows (tests/lite/adapt.py adds them to the scenario table). RV-LC-32 needs a fixture with two response_error carriers:
 * lite_carriers_scenarios.inc.
 */

/* ROW: { "null_keeps_slot_in_progress", null_keeps_slot_in_progress, 0U }, */
static int null_keeps_slot_in_progress(void)
{
    /* RV-LC-01 (LA06; LP-3.3, G-11): selecting NULL while a slot runs does not end the slot: its frame completes without an error, and a schedule selected one tick later
       starts when that slot has run out. null_then_schedule_waits_for_the_slot checks only the second half, which the bus model's busy rule makes true anyway. */
    vb_time_t slot_start;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(run_until_frame(1UL, MS(30)));                   /* RespA's break: its slot has just begun */
    slot_start = vb_frame(0U, 1UL)->break_start_ns;
    (void)l_ifc_read_status(LI0);
    (void)l_flg_clr_LI0_RespA_flag();
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(2000UL);
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(7));
    CHECK(l_flg_tst_LI0_RespA_flag());                     /* the frame of the slot in progress completed */
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK(run_until_frame(2UL, MS(20)));
    CHECK(vb_frame(0U, 2UL)->break_start_ns >= slot_start + 10000000ULL);
    return 0;
}

/* ROW: { "init_keeps_countdown", init_keeps_countdown, 0U }, */
static int init_keeps_countdown(void)
{
    /* RV-LC-02 (LA07; LP-3.3, lite-core section 4, DESIGN 3): l_ifc_init leaves the slot countdown alone: a schedule selected right after a re-initialisation mid-slot starts
       exactly when the slot in progress runs out. sch_start_latency re-initialises and then waits 80 ms, so the countdown has run out either way. */
    vb_time_t slot_start;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(run_until_frame(1UL, MS(30)));
    slot_start = vb_frame(0U, 1UL)->break_start_ns;
    vb_run_for_us(1000UL);
    CHECK(l_ifc_init(LI0) == 0);
    l_sch_set(LI0, LI0_Fast, 0U);
    CHECK(run_until_frame(2UL, MS(20)));
    CHECK(vb_frame(0U, 2UL)->break_start_ns >= slot_start + 10000000ULL);
    CHECK(vb_frame(0U, 2UL)->break_start_ns <= slot_start + 10000000ULL + 1000000ULL);
    return 0;
}

/* ROW: { "refused_header_retried", refused_header_retried, 0U }, */
static int refused_header_retried(void)
{
    /* RV-LC-03 (LA16; lite-core section 5): a responder stops in the middle of RespA (its own read-back fails); at the next entry point the commander may still be waiting for
       the rest. The core then drops that response and asks for the header once more, so the next slot is on time at every phase of the driver tick. */
    long ph;

    for (ph = 0L; ph < 500L; ph += 25L)
    {
        vb_fault_t f = { 0, 1, -1, 4, 0x01U, 0xFFU, 0, 0xFFFFFFFFU, 1 };    /* frame 1 (RespA), data byte 2 flipped for everyone: the responder stops */

        setup();
        vb_set_timer_phase_ns((vb_time_t)(ph + 1L) * 1000ULL);
        CHECK(vb_add_fault(&f) >= 0);
        l_sch_set(LI0, LI0_Normal, 0U);
        vb_run_for_us(MS(40));
        CHECK(vb_frame_count(0U) >= 3UL);
        if (vb_frame_count(0U) >= 3UL)
        {
            vb_time_t gap = vb_frame(0U, 2UL)->break_start_ns - vb_frame(0U, 1UL)->break_start_ns;
            if (gap != 10000000ULL)
            {
                printf("  phase %ld: the slot after the cut response started %llu us after it\n", ph, (unsigned long long)(gap / 1000ULL));
            }
            CHECK_EQ(gap, 10000000ULL);
        }
    }
    return 0;
}

/* ROW: { "signal_read_atomic", signal_read_atomic, 0U }, */
static int signal_read_atomic(void)
{
    /* RV-LC-04 (LC07; LP-5.2): a signal read that spans bytes takes the critical section (signal_write_in_progress checks the write only). The model counts the pair. */
    unsigned long before;

    setup();
    before = lu_cs_enters();
    (void)l_u16_rd_LI0_RespWord();
    CHECK(lu_cs_enters() > before);
    return 0;
}

/* ROW: { "flag_take_atomic", flag_take_atomic, 0U }, */
static int flag_take_atomic(void)
{
    /* RV-LC-05 (LC10; LP-6.2): the atomic take takes the critical section */
    unsigned long before;

    setup();
    before = lu_cs_enters();
    (void)l_flg_take_LI0_RespA_flag();
    CHECK(lu_cs_enters() > before);
    return 0;
}

/* ROW: { "tst_clr_pair_loses_nothing", tst_clr_pair_loses_nothing, 0U }, */
static int tst_clr_pair_loses_nothing(void)
{
    /* RV-LC-06 (LC12; lite/DESIGN.md section 5): the documented claim that the tst/clr pair loses no frame: a frame that completes between the test and the clear
       leaves the flag set for the next test */
    setup();
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(20));
    CHECK(l_flg_tst_LI0_RespA_flag());
    vb_run_for_us(MS(20));                                 /* another RespA completes after the test */
    l_flg_clr_LI0_RespA_flag();
    CHECK(l_flg_tst_LI0_RespA_flag());
    l_flg_clr_LI0_RespA_flag();
    CHECK(!l_flg_tst_LI0_RespA_flag());                    /* and the pair does clear when nothing came in between */
    return 0;
}

/* ROW: { "take_clears", take_clears, 0U }, */
static int take_clears(void)
{
    /* RV-LC-07 (LC14; LP-6.2, T:frame_flag_take_no_loss): the take returns the flag and clears it */
    setup();
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(20));
    CHECK(l_flg_take_LI0_RespA_flag());
    CHECK(!l_flg_tst_LI0_RespA_flag());
    CHECK(!l_flg_take_LI0_RespA_flag());
    return 0;
}

/* ROW: { "init_keeps_flags", init_keeps_flags, 0U }, */
static int init_keeps_flags(void)
{
    /* RV-LC-08 (LC20; LP-6.1: a frame flag is cleared only by the application): l_ifc_init does not clear it */
    setup();
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(20));
    CHECK(l_flg_tst_LI0_RespA_flag());
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(20));
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_flg_tst_LI0_RespA_flag());
    return 0;
}

/* ROW: { "nostart_timeout_not_activity", nostart_timeout_not_activity, 0U }, */
static int nostart_timeout_not_activity(void)
{
    /* RV-LC-09 (LD05; LP-7.4 e): the lite core's own no-start timeout (a subscribed response that never comes) is not bus activity. commander_timeout_is_not_activity injects
       the open core's timeout event, which on the seam is ACTIVITY: it does not reach the lite core's timeout. */
    l_u16 st;

    setup();
    park_and_clear();
    vb_set_mute(HW1, 1);                                   /* the responder is silent: RespA's response never starts */
    l_sch_set(LI0, LI0_Fast, 0U);
    CHECK(run_until_frame(vb_frame_count(0U) + 1UL, MS(30)));     /* CmdA, then RespA's break */
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);             /* no slot after RespA's */
    vb_run_for_us(MS(4));                                  /* the header and its events are reported by now */
    (void)l_ifc_read_status(LI0);
    vb_run_for_us(MS(12));                                 /* the no-start abort (k_nostart(8) ticks after the decision) and a tick after it */
    st = l_ifc_read_status(LI0);
    printf("  status after the no-start timeout: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    CHECK((st & ERR_BIT) == 0U);
    return 0;
}

/* ROW: { "refused_header_not_activity", refused_header_not_activity, 0U }, */
static int refused_header_not_activity(void)
{
    /* RV-LC-10 (LD08; LP-7.4 a): a header the port refuses is not bus activity. The bus is held dominant by something the commander's driver does not report (the model
       reports no pulse to an awake node) and the commander's first slot is refused. */
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(10));
    (void)l_ifc_read_status(LI0);
    vb_inject_pulse(0U, 0UL, 3000UL);
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(2500UL);                                 /* one tick inside the pulse: the header is refused */
    st = l_ifc_read_status(LI0);
    printf("  status after a refused header: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

/* ROW: { "own_wake_up_awake_restarts_idle", own_wake_up_awake_restarts_idle, 0U }, */
static int own_wake_up_awake_restarts_idle(void)
{
    /* RV-LC-11 (LE05; LP-8.3, LP-11.9): the node's own wake-up pulse while it is awake restarts its idle count (own_wake_up_restarts_idle covers the pulse from sleep) */
    setup();
    vb_run_for_us(MS(IDLE_MS - 1000UL));
    CHECK(!asleep(LI1));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(IDLE_MS - 500UL));
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(1000));
    CHECK(asleep(LI1));
    return 0;
}

/* ROW: { "refused_wake_pulse_stays_asleep", refused_wake_pulse_stays_asleep, 0U }, */
static int refused_wake_pulse_stays_asleep(void)
{
    /* RV-LC-12 (LE16; lite/include/lite_seam.h rule 2: a refused operation is a dropped step): a wake-up the port cannot send leaves the node asleep */
    setup();
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    vb_set_mute(HW1, 1);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(5));
    CHECK(asleep(LI1));
    return 0;
}

/* the instant (us after the break of frame 1) at which the commander's status word first shows bit 0, polled every 10 us for at most limit_us; 0 if never */
static unsigned long first_error_us(unsigned long limit_us)
{
    unsigned long us;
    vb_time_t brk = vb_frame(0U, 1UL)->break_start_ns;

    for (us = 0UL; us < limit_us; us += 10UL)
    {
        vb_run_for_us(10UL);
        if ((l_ifc_read_status(LI0) & ERR_BIT) != 0U)
        {
            return (unsigned long)((vb_now_ns() - brk) / 1000ULL);
        }
    }
    return 0UL;
}

/* ROW: { "partial_timeout_upper_bound", partial_timeout_upper_bound, 0U }, */
static int partial_timeout_upper_bound(void)
{
    /* RV-LC-13 (LF02; lite-core sections 5 and 8): the error of a partial response comes no later than T_Response_Maximum + 10 bit times + 3U after the response started,
       at every phase of the driver tick (truncated_response bounds it by the 10 ms slot only). RespA's checksum never reaches the commander; nothing follows RespA's slot. */
    long ph;

    for (ph = 0L; ph < 500L; ph += 25L)
    {
        vb_fault_t f = { 0, 1, 16, 10, 0U, 0xFFU, 1, 1U << HW0, 1 };
        unsigned long err;
        unsigned long start_us = (unsigned long)((34ULL + 4ULL) * VB_BIT_NS / 1000ULL);               /* the response starts 4 bits after the PID */
        unsigned long bound_us = start_us + (unsigned long)(136ULL * VB_BIT_NS / 1000ULL) + 3UL * TIME_OUT_UNIT_US;

        setup();
        vb_set_timer_phase_ns((vb_time_t)(ph + 1L) * 1000ULL);
        CHECK(vb_add_fault(&f) >= 0);
        l_sch_set(LI0, LI0_Fast, 0U);
        CHECK(run_until_frame(1UL, MS(30)));
        l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
        (void)l_ifc_read_status(LI0);
        err = first_error_us(15000UL);
        if ((err == 0UL) || (err > bound_us))
        {
            printf("  phase %ld: error at %lu us after the break, bound %lu\n", ph, err, bound_us);
        }
        CHECK(err != 0UL);
        CHECK(err <= bound_us);
    }
    return 0;
}

/* ROW: { "partial_timeout_from_response_start", partial_timeout_from_response_start, 0U }, */
static int partial_timeout_from_response_start(void)
{
    /* RV-LC-14 (LF03; LP-11.4 c): the partial-response timeout counts from the response's start, not from the decision: a legal late response (40 idle bits after the PID,
       at most 13.6 + 4 * 9 = 49.6 for 8 bytes) whose checksum is lost is not reported earlier than T_Response_Maximum after it started (truncated_response measures from
       the PID with a 4-bit response space, so a count from the decision passes it). */
    long ph;

    for (ph = 0L; ph < 500L; ph += 25L)
    {
        vb_fault_t f = { 0, 1, 16, 10, 0U, 0xFFU, 1, 1U << HW0, 1 };
        unsigned long err;
        unsigned long start_us = (unsigned long)((34ULL + 40ULL) * VB_BIT_NS / 1000ULL);
        unsigned long low_us = start_us + (unsigned long)(126ULL * VB_BIT_NS / 1000ULL);

        setup();
        vb_set_timer_phase_ns((vb_time_t)(ph + 1L) * 1000ULL);
        vb_set_response_space_bits(40U);
        CHECK(vb_add_fault(&f) >= 0);
        l_sch_set(LI0, LI0_Fast, 0U);
        CHECK(run_until_frame(1UL, MS(30)));
        l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
        (void)l_ifc_read_status(LI0);
        err = first_error_us(15000UL);
        if ((err == 0UL) || (err < low_us))
        {
            printf("  phase %ld: error at %lu us after the break, not before %lu\n", ph, err, low_us);
        }
        CHECK(err != 0UL);
        CHECK(err >= low_us);
    }
    return 0;
}

/* ROW: { "header_timeout_upper_bound", header_timeout_upper_bound, 0U }, */
static int header_timeout_upper_bound(void)
{
    /* RV-LC-15 (LF11; lite-core sections 5 and 8): a header that lost its sync byte leaves the header state no later than T_Header_Maximum + 10 bit times + 3U after the
       break began (lost_sync_byte_returns_to_idle looks 30 ms later) */
    vb_fault_t f = { 0, 0, -1, 0, 0U, 0xFFU, 1, 1U << HW1, 1 };
    unsigned long us = 0UL;
    unsigned long bound_us = (unsigned long)(((34ULL * 14ULL / 10ULL) + 10ULL) * VB_BIT_NS / 1000ULL) + 3UL * TIME_OUT_UNIT_US;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(vb_add_fault(&f) >= 0);
    CHECK(run_until_frame(0UL, MS(10)));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    while ((lin_lld_get_state(LI1) != LIN_NODE_STATE_IDLE) && (us < 30000UL))
    {
        vb_run_for_us(10UL);
        us = (unsigned long)((vb_now_ns() - vb_frame(0U, 0UL)->break_start_ns) / 1000ULL);
    }
    printf("  the responder left the header state %lu us after the break began (bound %lu)\n", us, bound_us);
    CHECK(us <= bound_us);
    return 0;
}

/* ROW: { "idle_sleep_reaches_the_port", idle_sleep_reaches_the_port, 0U }, */
static int idle_sleep_reaches_the_port(void)
{
    /* RV-LC-16 (LG02; LP-9, LP-8.3): a responder's idle sleep puts ITS port to sleep, so a wake-up pulse on its bus wakes it again */
    setup();
    vb_run_for_us(MS(IDLE_MS + 1000UL));
    CHECK(asleep(LI1));
    vb_inject_pulse(0U, 0UL, 1000UL);
    vb_run_for_us(MS(5));
    CHECK(!asleep(LI1));
    return 0;
}

/* ROW: { "commander_ignores_foreign_gts_header", commander_ignores_foreign_gts_header, 0U }, */
static int commander_ignores_foreign_gts_header(void)
{
    /* RV-LC-17 (LB02; lite-core section 4 LP-8, DESIGN 6): a commander sends the go-to-sleep command only in its own go-to-sleep slot: another node's id-60 header gets
       no response from it */
    unsigned long n;

    setup();
    park_and_clear();
    n = vb_frame_count(0U);
    vb_script_frame(0U, 1000UL, 60U, NULL, 0U);
    vb_run_for_us(MS(15));
    CHECK_EQ(vb_frame_count(0U), n + 1UL);
    if (vb_frame_count(0U) == n + 1UL)
    {
        CHECK_EQ(vb_frame(0U, n)->nbytes, 0UL);
    }
    CHECK(!asleep(LI0));
    CHECK(!asleep(LI1));
    return 0;
}

/* ROW: { "completion_of_another_id_while_receiving", completion_of_another_id_while_receiving, 0U }, */
static int completion_of_another_id_while_receiving(void)
{
    /* RV-LC-18 (LB07; LP-11.3): a completion that names another id while the node receives a frame is ignored (foreign_id_event_ignored injects them only while idle) */
    setup();
    start_normal();
    vb_run_for_us(4000UL);                                 /* LI1 is receiving CmdA (PID at 3.77 ms) */
    (void)l_ifc_read_status(LI1);
    vb_inject_event(HW1, LIN_RX_COMPLETED, 50U, 0, 0U);
    vb_run_for_us(MS(6));
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

/* ROW: { "tx_completion_of_another_id_while_sending", tx_completion_of_another_id_while_sending, 0U }, */
static int tx_completion_of_another_id_while_sending(void)
{
    /* RV-LC-19 (LB06; LP-11.3): the same for a transmit completion while the node sends RespA: its flag is set only when RespA has gone out */
    setup();
    start_normal();
    vb_run_for_us(14500UL);                                /* LI1 sends RespA (PID at 13.77 ms) */
    vb_inject_event(HW1, LIN_TX_COMPLETED, 50U, 0, 0U);
    CHECK(!l_flg_tst_LI1_RespA_flag());
    vb_run_for_us(MS(6));
    CHECK(l_flg_tst_LI1_RespA_flag());
    return 0;
}

/* ROW: { "overrun_is_an_error_at_once", overrun_is_an_error_at_once, 0U }, */
static int overrun_is_an_error_at_once(void)
{
    /* RV-LC-20 (LB14; LP-7.1, lite-core section 5, DD-5): a receive overrun in a frame the node receives is an error at once, not only at the response timeout */
    vb_fault_t f = { 0, 0, -1, 3, 0U, 0xFFU, VB_FAULT_OVERRUN, 1U << HW1, 1 };     /* CmdA (frame 0), data byte 1 lost at LI1 */

    setup();
    CHECK(vb_add_fault(&f) >= 0);
    start_normal();
    vb_run_for_us(5300UL);                                 /* that byte ended at 5.02 ms */
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) != 0U);
    return 0;
}

/* ROW: { "own_header_echo_sets_no_error", own_header_echo_sets_no_error, 0U }, */
static int own_header_echo_sets_no_error(void)
{
    /* RV-LC-21 (LB15; lite-core section 5, DD-11): an echo mismatch in the commander's own header aborts the slot and sets no status bit (the open core sets bit 0, G-19) */
    vb_fault_t f = { 0, 0, -1, 0, 0x01U, 0xFFU, 0, 1U << HW0, 1 };               /* frame 0: the commander reads its own sync byte back wrong */

    setup();
    CHECK(vb_add_fault(&f) >= 0);
    start_normal();
    vb_run_for_us(MS(9));
    CHECK(count_of(HW0, LIN_READBACK_ERROR) == 1UL);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    return 0;
}

/* ROW: { "responder_activity_bit_header_only", responder_activity_bit_header_only, 0U }, */
static int responder_activity_bit_header_only(void)
{
    /* RV-LC-22 (LD06; lite-core section 4 LP-7): a responder's bit 4 is set by the events of a header only, not by ACTIVITY (the response bytes of a frame it ignores) */
    l_u16 st;

    setup();
    vb_run_for_us(MS(10));
    (void)l_ifc_read_status(LI1);
    vb_script_frame(0U, 0UL, 40U, NULL, 0U);              /* SpareA: the scripted Spare node answers, LI1 ignores it */
    vb_run_for_us(1850UL);
    st = l_ifc_read_status(LI1);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);                  /* the header */
    vb_run_for_us(MS(3));
    st = l_ifc_read_status(LI1);
    printf("  responder status after the ignored response: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

/* ROW: { "model_header_timing", model_header_timing, 0U }, */
static int model_header_timing(void)
{
    /* RV-LC-23 (LI01): the seam model's header is break (13 bits), delimiter, sync, PID: the listener's PID_OK comes 34 bit times after the break began */
    setup();
    start_normal();
    vb_run_for_us(MS(5));
    CHECK(vb_frame(0U, 0UL) != NULL);
    CHECK_EQ((unsigned long)((vb_events(HW1)->last_ns[LIN_PID_OK] - vb_frame(0U, 0UL)->break_start_ns) / 1000ULL), (unsigned long)(34ULL * VB_BIT_NS / 1000ULL));
    return 0;
}

/* ROW: { "sch_tick_return_value_full_cycle", sch_tick_return_value_full_cycle, 0U }, */
static int sch_tick_return_value_full_cycle(void)
{
    /* RV-LC-26 (LR016, LR100, LR190; LP-3.6): l_sch_tick returns the 1-based number of the entry the NEXT call starts, else 0: checked at every tick through two cycles of
       Normal (the wrap included) and through the go-to-sleep schedule (sch_tick_return_value samples a few ticks of one schedule) */
    static const l_u8 normal[6] = { 1U, 16U, 2U, 40U, 17U, 59U };
    l_u8 prev = 0xFFU;
    l_u8 ret;
    unsigned k;
    unsigned long n;

    setup_notick();
    l_sch_set(LI0, LI0_Normal, 0U);
    for (k = 0U; k < 90U; k++)
    {
        if (k == 70U)
        {
            l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
        }
        n = vb_frame_count(0U);
        ret = l_sch_tick(LI0);
        vb_run_for_us(2000UL);
        if ((prev != 0xFFU) && (k != 70U))
        {
            int started = vb_frame_count(0U) > n;
            l_u8 want = (k > 70U) ? 60U : ((prev >= 1U) && (prev <= 6U) ? normal[prev - 1U] : 0xFFU);

            if (prev == 0U)
            {
                CHECK(!started);
            }
            else
            {
                CHECK(started);
                if (started)
                {
                    CHECK_EQ(vb_frame(0U, n)->id, (unsigned long)want);
                }
            }
        }
        prev = ret;
    }
    CHECK(asleep(LI0));
    return 0;
}

/* ROW: { "gts_with_any_entry", gts_with_any_entry, 0U }, */
static int gts_with_any_entry(void)
{
    /* RV-LC-27 (LR150; lite-core section 4 LP-3, DD-4): the go-to-sleep schedule takes any entry: selected with entry 2 it still sends the command once and the cluster sleeps */
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    start_normal();
    vb_run_for_us(MS(50));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 2U);
    vb_run_for_us(MS(100));
    for (i = 0UL; i < vb_frame_count(0U); i++)
    {
        if ((vb_frame(0U, i) != NULL) && (vb_frame(0U, i)->id == 60U))
        {
            found++;
        }
    }
    CHECK_EQ(found, 1UL);
    CHECK(asleep(LI0));
    CHECK(asleep(LI1));
    return 0;
}

/* ROW: { "init_keeps_status", init_keeps_status, 0U }, */
static int init_keeps_status(void)
{
    /* RV-LC-28 (LR124, LR248; lite/DESIGN.md sections 3 and 6, LIN 7.2.5.8): the status word is sticky until read; l_ifc_init does not clear it */
    setup();
    start_normal();
    vb_run_for_us(MS(30));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(20));
    CHECK(l_ifc_init(LI1) == 0);
    CHECK((l_ifc_read_status(LI1) & SUCCESSFULL_TRANSFER) != 0U);
    return 0;
}

/* ROW: { "invalid_schedule_handle_ignored", invalid_schedule_handle_ignored, 0U }, */
static int invalid_schedule_handle_ignored(void)
{
    /* RV-LC-29 (LA20, LR017, LR170; lite-core section 4 LP-3, DESIGN 3): l_sch_set with a handle beyond the last schedule is ignored: Normal goes on */
    unsigned long n;
    unsigned long i;
    int spare = 0;
    int cmdc = 0;

    setup();
    start_normal();
    vb_run_for_us(MS(30));
    l_sch_set(LI0, (l_schedule_handle)4U, 0U);
    n = vb_frame_count(0U);
    vb_run_for_us(MS(130));
    for (i = n; i < vb_frame_count(0U); i++)
    {
        spare |= (vb_frame(0U, i)->id == 40U);
        cmdc |= (vb_frame(0U, i)->id == 59U);
    }
    CHECK(spare && cmdc);
    return 0;
}

/* ROW: { "no_activity_after_gts_sleep", no_activity_after_gts_sleep, 0U }, */
static int no_activity_after_gts_sleep(void)
{
    /* RV-LC-30 (LR276; LP-7.4 a): after the go-to-sleep command the commander is asleep and its bus silent: the entry point at the end of the go-to-sleep slot sends no
       header, so the status word shows no bus activity for it */
    unsigned k;
    l_u16 st;

    setup();
    start_normal();
    vb_run_for_us(MS(50));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    for (k = 0U; (k < 400U) && !asleep(LI0); k++)
    {
        vb_run_for_us(100UL);
    }
    CHECK(asleep(LI0));
    vb_run_for_us(2500UL);                                 /* the tick after the command's completion event has reported it */
    (void)l_ifc_read_status(LI0);
    vb_run_for_us(MS(20));                                 /* the end of the go-to-sleep slot and more ticks, all asleep */
    st = l_ifc_read_status(LI0);
    printf("  commander status after the go-to-sleep slot: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

/* ROW: { "dropped_partial_is_error", dropped_partial_is_error, 0U }, */
static int dropped_partial_is_error(void)
{
    /* RV-LC-31 (LF13, LR090, LR165; LP-7.1, lite-core section 5): a partial response that the next entry point drops (before its own timeout fires: it depends on the tick
       phase) is still an error in response */
    long ph;

    for (ph = 0L; ph < 500L; ph += 25L)
    {
        vb_fault_t f = { 0, 1, -1, 4, 0x01U, 0xFFU, 0, 0xFFFFFFFFU, 1 };    /* RespA's data byte 2 flipped for everyone: the responder stops */
        l_u16 st;

        setup();
        vb_set_timer_phase_ns((vb_time_t)(ph + 1L) * 1000ULL);
        CHECK(vb_add_fault(&f) >= 0);
        l_sch_set(LI0, LI0_Normal, 0U);
        vb_run_for_us(MS(10));
        (void)l_ifc_read_status(LI0);                      /* CmdA is over; RespA starts at 12 ms */
        vb_run_for_us(MS(14));
        st = l_ifc_read_status(LI0);
        if ((st & ERR_BIT) == 0U)
        {
            printf("  phase %ld: the cut response was not reported (0x%04X)\n", ph, (unsigned)st);
        }
        CHECK((st & ERR_BIT) != 0U);
    }
    return 0;
}
