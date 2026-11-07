/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_pair_scenarios.inc - the scenarios of tests/bench/bench_pair.c that cannot run unchanged against the lite core because they measure something through the open
 * core's own tables or events; each is replaced here by the same requirement shown through the application interface and the bus (inserted before the scenario table
 * by tests/lite/adapt.py, which removes the originals). Ours.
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
