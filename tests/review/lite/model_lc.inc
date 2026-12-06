/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * model_lc.inc - this review's checks of the bench's seam model (tests/lite/lite_uart.c) against the seam of spec/lite-core.md section 5
 * (the lite core's review, rows RV-LC-24 and RV-LC-25). Inserted like kill_lc.inc by tests/review/lite/repro_lc.py; each FAILS while the model
 * deviates from the seam and passes once it does not.
 */

/* ROW: { "model_header_refused_during_own_pulse", model_header_refused_during_own_pulse, 0U }, */
static int model_header_refused_during_own_pulse(void)
{
    /* RV-LC-24 (lite-core section 5, header(): "non-zero if a frame, a wake-up pulse or a sleep transition is in progress"): the port refuses a header while the node's
       own wake-up pulse is still on the bus */
    setup();
    park_and_clear();
    CHECK(lin_lld_set_low_power_mode(LI0) == 0U);
    l_ifc_wake_up(LI0);                                    /* a 400 us pulse from now */
    vb_run_for_us(100UL);
    CHECK(lite_port_header(LI0, 1U) != 0U);
    return 0;
}

/* ROW: { "model_pulse_edge_is_activity", model_pulse_edge_is_activity, 0U }, */
static int model_pulse_edge_is_activity(void)
{
    /* RV-LC-25 (spec/lite-core.md section 5, ACTIVITY: "at least once per driver tick `U` in which any byte or any dominant/recessive edge occurred, in every mode but sleep"):
       a dominant pulse on the bus of an awake responder restarts its idle count */
    setup();
    vb_run_for_us(MS(IDLE_MS - 1000UL));
    CHECK(!asleep(LI1));
    vb_inject_pulse(0U, 0UL, 400UL);
    vb_run_for_us(MS(IDLE_MS - 500UL));
    CHECK(!asleep(LI1));
    return 0;
}

/* ROW: { "model_dropped_byte_is_no_transition", model_dropped_byte_is_no_transition, 0U }, */
static int model_dropped_byte_is_no_transition(void)
{
    /* RV-LC-33 (tests/bench/vbus.h, VB_FAULT_DROP: "the byte never arrives"; for its sender, tests/bench/vbus_ext.h, VB_EXT_DROPPED: "the bus was not driven"): a byte that a drop fault removes for every node is not a
       transition of the bus, so vb_last_transition_ns(), the origin of the idle window, does not count it. A header whose sync and PID are dropped everywhere ends
       its transitions with the break. */
    vb_fault_t f0 = { 0, 0, -1, 0, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };
    vb_fault_t f1 = { 0, 0, -1, 1, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };
    vb_time_t t0;

    setup_notick();
    f0.frame_no = (long)vb_frame_count(0U);
    f1.frame_no = (long)vb_frame_count(0U);
    CHECK(vb_add_fault(&f0) >= 0);
    CHECK(vb_add_fault(&f1) >= 0);
    t0 = vb_now_ns();
    vb_script_frame(0U, 0UL, 50U, NULL, 0U);
    vb_run_for_us(MS(5));
    printf("  last transition %llu ns after the break began (break end %llu)\n", (unsigned long long)(vb_last_transition_ns(0U) - t0), (unsigned long long)(14ULL * VB_BIT_NS));
    CHECK_EQ((unsigned long)(vb_last_transition_ns(0U) - t0), (unsigned long)(14ULL * VB_BIT_NS));
    return 0;
}
