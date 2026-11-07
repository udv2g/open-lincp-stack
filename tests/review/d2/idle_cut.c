/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * idle_cut.c - scenarios for RV-B-14: a responder's idle window FROM THE LAST TRANSITION of the bus after a header or a response that is
 * cut off (ISO 17987-6 PT-CT 64.4 and 64.6: 4 s < t_SLEEP < 10 s). Built by tests/review/repro_RV-B-14.py against tests/fixtures/bench_pair_idle<N>.toml, once with the bench's
 * driver model and once with the S12X port's engine (tests/ports/s12x-xgate/portbuild.py). Written from the standard and the core's own timeout service, not from the port's
 * own scenario (tests/ports/s12x-xgate/c/port_bench.c). Same conventions as tests/bench/bench_pair.c (bench_common.h, one scenario per process).
 *
 * Origins. The model's vb_last_transition_ns() is the END OF THE LAST BYTE'S STOP BIT. For a header cut after its sync byte the scripted header still puts the PID on the wire (the fault drops it
 * at the listener only), so the origin used is that instant less one byte time: the end of the sync byte, which is up to one bit time (52 us) later than the true last edge. Likewise a frame
 * cut after its third data byte: its checksum byte is dropped, origin = the end of the third data byte. A later origin makes the measured time SHORTER: the figures printed are lower bounds.
 *
 * A third cut kind (patch 0008 check): a lone break, the sync byte and the PID both dropped at the listener, so the core sees a break and nothing more; the node waits in RECV_SYNC until its
 * own frame timeout. Origin = the last transition less two byte times (the end of the break delimiter).
 *
 * Each scenario prints, as microseconds after that origin, (a) when the responder's node state first returns to IDLE after having been busy (the core's own header or response timeout, or the
 * end of the frame) and (b) when it sleeps. Parameter: the phase of the 500 us timer against the bus in us.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

static int idle_cut(int kind, unsigned long phase_us)
{
    static const l_u8 d3[3] = { 0x11U, 0x22U, 0x33U };
    vb_fault_t drop_pid = { 0, -1, 16, 1, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };   /* bus 0, any frame, id 16, byte 1 (the PID) never arrives */
    vb_fault_t drop_sync = { 0, -1, -1, 0, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };  /* bus 0, any frame and id (the id is not known yet at the sync byte), byte 0 (the sync byte) never arrives: with the PID dropped too the node sees a lone break */
    vb_fault_t drop_sum = { 0, -1, 1, 5, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };    /* id 1, byte 5 (the checksum after three data bytes) never arrives */
    vb_time_t origin;
    vb_time_t t_idle = 0ULL;
    vb_time_t t_sleep = 0ULL;
    int busy_seen = 0;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_set_timer_phase_ns((vb_time_t)phase_us * 1000ULL);
    if (kind == 1)
    {
        CHECK(vb_add_fault(&drop_pid) >= 0);
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);
    }
    else if (kind == 3)
    {
        CHECK(vb_add_fault(&drop_sync) >= 0);
        CHECK(vb_add_fault(&drop_pid) >= 0);
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);
    }
    else if (kind == 2)
    {
        CHECK(vb_add_fault(&drop_sum) >= 0);
        vb_script_frame(0U, 1000UL, 1U, d3, 3U);
    }
    else
    {
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);                                     /* the responder's own frame, answered: the control */
    }
    /* the frame (or what is left of it) and the core's own timeouts are over well within 40 ms; note when the node first returns to IDLE after having been busy */
    while (vb_now_ns() < 40000000ULL)
    {
        const lin_node_state_t st = lin_lld_get_state(LI1);
        if ((st != LIN_NODE_STATE_IDLE) && (st != LIN_NODE_STATE_SLEEP_MODE))
        {
            busy_seen = 1;
        }
        if ((st == LIN_NODE_STATE_IDLE) && busy_seen && (t_idle == 0ULL))
        {
            t_idle = vb_now_ns();
        }
        vb_run_for_us(50UL);
    }
    origin = vb_last_transition_ns(0U);
    CHECK(origin > 0ULL);
    if (kind != 0)
    {
        origin -= ((kind == 3) ? 20ULL : 10ULL) * VB_BIT_NS;                                                    /* the dropped PID or checksum byte is still on the wire: see the head of this file */
    }
    while (vb_now_ns() < origin + 11000000000ULL)
    {
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            t_sleep = vb_now_ns();
            break;
        }
        vb_run_for_us(50UL);
    }
    printf("  kind %d (%s), timer phase %lu us: back in IDLE %llu us after the origin (busy seen %d), asleep %llu us after the origin\n", kind,
           (kind == 3) ? "lone break" : (kind == 1) ? "header cut after sync" : ((kind == 2) ? "frame cut after 3 data bytes" : "complete frame"), phase_us,
           (unsigned long long)((t_idle > origin) ? (t_idle - origin) / 1000ULL : 0ULL), busy_seen,
           (unsigned long long)((t_sleep > origin) ? (t_sleep - origin) / 1000ULL : 0ULL));
    CHECK(t_sleep != 0ULL);
    CHECK((t_sleep - origin) > 4000000000ULL);                                          /* PT-CT 64: strict at both ends */
    CHECK((t_sleep - origin) < 10000000000ULL);
    return 0;
}

static int idle_complete(void) { return idle_cut(0, (unsigned long)bench_arg(0, 0L)); }
static int idle_cut_header(void) { return idle_cut(1, (unsigned long)bench_arg(0, 0L)); }
static int idle_cut_response(void) { return idle_cut(2, (unsigned long)bench_arg(0, 0L)); }
static int idle_lone_break(void) { return idle_cut(3, (unsigned long)bench_arg(0, 0L)); }

static const scenario_t SCENARIOS[] = {
    { "idle_complete", idle_complete, SC_ARGS },
    { "idle_cut_header", idle_cut_header, SC_ARGS },
    { "idle_cut_response", idle_cut_response, SC_ARGS },
    { "idle_lone_break", idle_lone_break, SC_ARGS },
};

int main(int argc, char **argv)
{
    (void)frame_is;
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
