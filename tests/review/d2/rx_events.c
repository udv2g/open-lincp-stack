/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * rx_events.c - scenario for RV-B-15: LP-11.9 says a port MUST raise an event for every byte it receives. A responder that receives the response of a frame it
 * subscribed to (id 1; the bench configuration makes it a frame of eight data bytes and a checksum, and the model's commander publishes it; the data bytes counted are those the log of the bus shows) is given an event for the PID and one for the end of the response; the question is whether it is given one for each of the data
 * bytes in between. The scenario wraps the responder's driver callback (LIN_DRV_InstallCallback, the same call the core makes), logs every call with its time and event id, and counts the
 * calls strictly between LIN_PID_OK and LIN_RX_COMPLETED. LP-11.9 asks for at least the three data bytes. Built by tests/review/repro_RV-B-15.py once with the bench's driver model and once
 * with the S12X port's engine (the control: the port raises them). One scenario per process (bench_common.h).
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE
#define LOG_MAX 64U

static lin_callback_t core_callback;
static unsigned log_n;
static lin_event_id_t log_ev[LOG_MAX];
static vb_time_t log_ns[LOG_MAX];

static void spy(uint32_t instance, void *linState)
{
    if (log_n < LOG_MAX)
    {
        log_ev[log_n] = ((lin_state_t *)linState)->currentEventId;
        log_ns[log_n] = vb_now_ns();
        log_n++;
    }
    if (core_callback != NULL)
    {
        core_callback(instance, linState);
    }
}

static int rx_bytes_are_events(void)
{
    static const l_u8 d3[3] = { 0x11U, 0x22U, 0x33U };
    unsigned i;
    int pid_at = -1;
    int done_at = -1;
    unsigned between = 0U;
    unsigned expect = 0U;
    const vb_frame_t *fr;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    core_callback = LIN_DRV_InstallCallback(HW1, spy);
    CHECK(core_callback != NULL);
    vb_script_frame(0U, 1000UL, 1U, d3, 3U);
    vb_run_for_us(40000UL);
    for (i = 0U; i < log_n; i++)
    {
        if ((log_ev[i] == LIN_PID_OK) && (pid_at < 0))
        {
            pid_at = (int)i;
        }
        if ((log_ev[i] == LIN_RX_COMPLETED) && (done_at < 0))
        {
            done_at = (int)i;
        }
    }
    for (i = 0U; i < log_n; i++)
    {
        printf("  event %u: id %d at %llu us\n", i, (int)log_ev[i], (unsigned long long)(log_ns[i] / 1000ULL));
    }
    fr = vb_frame(0U, 0UL);
    CHECK(fr != NULL);
    CHECK(pid_at >= 0);
    CHECK(done_at > pid_at);
    if ((pid_at >= 0) && (done_at > pid_at))
    {
        between = (unsigned)(done_at - pid_at - 1);
        expect = (fr != NULL) ? ((unsigned)fr->nbytes - 1U) : 0U;                    /* the response the node receives: its data bytes (the checksum has LIN_RX_COMPLETED) */
        printf("  responder driver events logged %u; PID_OK at %llu us, RX_COMPLETED at %llu us, %u events between them for %u data bytes on the wire (LP-11.9: one per data byte)\n", log_n,
               (unsigned long long)(log_ns[pid_at] / 1000ULL), (unsigned long long)(log_ns[done_at] / 1000ULL), between, expect);
        CHECK(expect >= 3U);
        CHECK(between == expect);
    }
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "rx_bytes_are_events", rx_bytes_are_events, 0 },
};

int main(int argc, char **argv)
{
    (void)frame_is;
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
