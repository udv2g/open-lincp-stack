/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * idle_foreign.c - scenario for RV-F-29: a responder's idle count after a frame of ANOTHER node.
 * Built by tests/review/repro_RV-F-29.py against tests/fixtures/bench_pair_idle4000.toml, once with the bench's driver model and once with the S12X port's engine
 * (tests/ports/s12x-xgate/portbuild.py). Same conventions as tests/bench/bench_pair.c (bench_common.h, one scenario per process).
 *
 * The standard measures a slave's inactivity from the LAST TRANSITION of the bus (LIN 2.2A 2.6.3). Here the last transition is the end of the response of a frame the
 * responder neither publishes nor subscribes (id 40, one data byte answered by a scripted node). The responder must not sleep before 4 s after that instant.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

static vb_time_t sleep_after(vb_time_t origin)
{
    while ((lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE) && (vb_now_ns() - origin < 11000000000ULL))
    {
        vb_run_for_us(50UL);
    }
    return (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE) ? (vb_now_ns() - origin) : 0ULL;
}

/* frame_id: 40 = a frame of another node (the responder takes no part in it), 16 = the responder's own frame (the control: it must hold) */
static int idle_after_frame(unsigned frame_id, unsigned data_len)
{
    static const l_u8 data[1] = { 0x5AU };
    vb_time_t origin;
    vb_time_t t;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_script_frame(0U, 0UL, frame_id, (data_len != 0U) ? data : NULL, data_len);
    vb_run_for_us(MS(12UL));
    CHECK(vb_frame_count(0U) == 1UL);
    origin = vb_last_transition_ns(0U);
    CHECK(origin > 0ULL);
    t = sleep_after(origin);
    printf("  frame id %u: the responder sleeps %llu us after the last transition of the bus (configured 4000 ms)\n", frame_id, (unsigned long long)(t / 1000ULL));
    CHECK(t > 4000000000ULL);                             /* LP-8.3, revision 7: strictly more than 4 s after the last transition */
    return 0;
}

static int idle_after_foreign_frame(void) { return idle_after_frame(40U, 1U); }
static int idle_after_own_frame(void) { return idle_after_frame(16U, 0U); }

static const scenario_t SCENARIOS[] = {
    { "idle_after_foreign_frame", idle_after_foreign_frame, 0U },
    { "idle_after_own_frame", idle_after_own_frame, 0U },
};

int main(int argc, char **argv)
{
    (void)frame_is;          /* bench_common.h helper not needed here */
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
