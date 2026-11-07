/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * d1_pair.c - audit scenarios on the bench_pair configuration (commander LI0, node Cmdr; responder LI1, node
 * Resp; one LDF, one virtual bus). Same driver model and conventions as tests/bench/bench_pair.c (it includes the same
 * bench_common.h), but the scenarios probe the vendored core for gaps the profile does not list (spec/lincp-profile.md
 * section 13). Each scenario runs in its own process. A scenario flagged SC_XFAIL is a strict expected failure: it
 * exits non-zero while the gap exists and prints why. Scenarios without the flag document behaviour that the review
 * found to be fine (or that is a characterisation of the core); they pass.
 *
 * Build and run with tests/review/d1/run_d1.py; see tests/review/d1/README.md.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE
#define ERR_BIT 0x0001U

static void publish(void)
{
    l_bool_wr_LI0_CmdFlag(1);
    l_u8_wr_LI0_CmdNibble(0xCU);
    l_u8_wr_LI0_CmdByte(0x3CU);
    l_u16_wr_LI0_CmdWord(0xCAFEU);
    l_bool_wr_LI1_RespFlag(0);
    l_bool_wr_LI1_RespError(1);
    l_u16_wr_LI1_RespCount(0x123U);
    l_u16_wr_LI1_RespWord(0x7E1FU);
    l_u8_wr_LI1_RespMirror(0x77U);
}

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
    publish();
}

static void start_normal(void)
{
    l_sch_set(LI0, LI0_Normal, 0U);
}

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

static unsigned long long ns_to_us(vb_time_t t)
{
    return (unsigned long long)(t / 1000ULL);
}

/* the latest time at which the driver model delivered any event to hardware instance hw (the core's idle counter is
   reloaded at the end of every callback, lowlevel/lin.c:609). Since RV-B-15 a byte that reaches a node while it is idle is
   delivered as a LIN_NO_EVENT callback that is counted apart (idle_bytes, idle_byte_last_ns), so the per-kind arrays alone miss
   it: after a sync error the node is idle again and the header's PID byte arrives as such a byte. */
static vb_time_t last_event_ns(unsigned hw)
{
    const vb_events_t *e = vb_events(hw);
    vb_time_t t = 0ULL;
    unsigned k;

    for (k = 0U; k < 16U; k++)
    {
        if (e->count[k] && (e->last_ns[k] > t))
        {
            t = e->last_ns[k];
        }
    }
    if (e->idle_bytes && (e->idle_byte_last_ns > t))
    {
        t = e->idle_byte_last_ns;
    }
    return t;
}

/* ======================================================================================================================
 * RV-D1-01  frame flag of a commander is set before the received data is visible
 * ====================================================================================================================== */
static int flag_before_data_commander(void)
{
    /* LP-6.1: the frame flag says "the frame has been received without error"; LP-5.3: a subscribed signal holds its
       initial value only until such a frame is received. A real application tests a frame flag and then reads the signals,
       and may do so BEFORE l_sch_tick in the same timer interrupt. For a commander the core sets the flag at RX completion
       (coreapi/lin_common_proto.c:273) but copies the data into the signal buffer only in the next l_sch_tick
       (coreapi/lin_common_api.c:116-135, called from l_sch_tick:254). This scenario samples every 10 us and looks at the
       signal at the first instant the flag is set. */
    unsigned long us;
    int flag_seen = 0;
    int data_seen = 0;
    unsigned long t_flag = 0UL;
    unsigned long t_data = 0UL;
    unsigned long value_at_flag = 0UL;

    setup();
    start_normal();
    for (us = 0UL; (us < 40000UL) && !(flag_seen && data_seen); us += 10UL)
    {
        vb_run_for_us(10UL);
        if (!flag_seen && l_flg_tst_LI0_RespA_flag())
        {
            flag_seen = 1;
            t_flag = us + 10UL;
            value_at_flag = (unsigned long)l_u16_rd_LI0_RespCount();
        }
        if (flag_seen && !data_seen && (l_u16_rd_LI0_RespCount() == 0x123U))
        {
            data_seen = 1;
            t_data = us + 10UL;
        }
    }
    CHECK(flag_seen);
    CHECK(data_seen);
    printf("  RespA flag set at %lu us, signal RespCount read 0x%lX at that instant (published 0x123, initial 0xABC); new value visible at %lu us: window %lu us (tick %u us)\n",
           t_flag, value_at_flag, t_data, t_data - t_flag, (unsigned)LIN_LI0_TIME_BASE_US);
    if (value_at_flag != 0x123UL)
    {
        printf("  REASON: the commander's frame flag is set %lu us before the received data reaches the signal (data is copied by the next l_sch_tick)\n",
               t_data - t_flag);
    }
    CHECK_EQ(value_at_flag, 0x123UL);
    return 0;
}

static int flag_vs_data_responder_control(void)
{
    /* control for the scenario above: on a responder the data is copied into the signal buffer before the flag is set
       (lin_process_uncd_frame, then lin_common_proto.c:273), so the same sampling never sees the flag without the data */
    unsigned long us;
    int flag_seen = 0;
    unsigned long value_at_flag = 0UL;

    setup();
    start_normal();
    for (us = 0UL; (us < 40000UL) && !flag_seen; us += 10UL)
    {
        vb_run_for_us(10UL);
        if (l_flg_tst_LI1_CmdA_flag())
        {
            flag_seen = 1;
            value_at_flag = (unsigned long)l_u16_rd_LI1_CmdWord();
        }
    }
    CHECK(flag_seen);
    CHECK_EQ(value_at_flag, 0xCAFEUL);
    return 0;
}

/* ======================================================================================================================
 * RV-D1-02  the countdown of the slot that was running is kept across the NULL schedule and across l_ifc_init
 * ====================================================================================================================== */
static unsigned long first_break_after(vb_time_t t_ns)
{
    unsigned long n = vb_frame_count(0U);
    unsigned long i;

    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *f = vb_frame(0U, i);

        if ((f != NULL) && (f->break_start_ns >= t_ns))
        {
            return (unsigned long)((f->break_start_ns - t_ns) / 1000ULL);
        }
    }
    return 0xFFFFFFFFUL;
}

static int stale_slot_after_null(void)
{
    /* LP-3.3 (a schedule that is selected starts at its beginning). l_sch_tick keeps the remaining ticks of the running slot in
       next_transmit_tick (lin_common_api.c:276, 334) and does not decrement it in the NULL schedule (273), so the first header
       of the next schedule waits for the rest of a slot that ended - for the core - long ago. Same after the go-to-sleep schedule
       (its slot is entered, then NULL is active with the countdown still running). */
    vb_time_t t0;
    unsigned long delay_us;
    unsigned long tick = (unsigned long)LIN_LI0_TIME_BASE_US;

    setup();
    start_normal();
    vb_run_for_us(3000UL);                         /* CmdA started at 2 ms: 4 of its 5 ticks are still to count */
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(500));
    vb_run_for_us(1UL);                            /* just after a tick */
    t0 = vb_now_ns();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    delay_us = first_break_after(t0);
    printf("  l_sch_set(Normal) at t0; first header %lu us after t0 (ideal: within one tick = %lu us)\n", delay_us, tick);
    if (delay_us > tick)
    {
        printf("  REASON: first header after the NULL schedule is %lu us late: the rest of the old slot (next_transmit_tick) was kept\n",
               delay_us - tick);
    }
    CHECK(delay_us <= tick);
    return 0;
}

static int stale_slot_after_goto_sleep(void)
{
    /* the same, after the go-to-sleep schedule and a wake-up: the first header of the restarted schedule waits for the
       unused ticks of the go-to-sleep slot (a typical application path: go to sleep, then restart the schedule) */
    vb_time_t t0;
    unsigned long delay_us;
    unsigned long tick = (unsigned long)LIN_LI0_TIME_BASE_US;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    vb_run_for_us(MS(300));
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    delay_us = first_break_after(t0);
    printf("  l_sch_set(Normal) after go-to-sleep at t0; first header %lu us after t0 (ideal: within one tick = %lu us)\n", delay_us, tick);
    if (delay_us > tick)
    {
        printf("  REASON: first header after the go-to-sleep schedule is %lu us late: unused ticks of the go-to-sleep slot were kept\n",
               delay_us - tick);
    }
    CHECK(delay_us <= tick);
    return 0;
}

static int stale_slot_after_init(void)
{
    /* l_ifc_init called a second time (a restart of the application's LIN part): the NULL schedule is selected again, but
       next_transmit_tick, the frame flags, current_id and the other schedules' start entries are not cleared
       (lin_common_api.c:415-456). Characterisation: the same stale wait as after the NULL schedule. */
    vb_time_t t0;
    unsigned long delay_us;
    unsigned long tick = (unsigned long)LIN_LI0_TIME_BASE_US;

    setup();
    start_normal();
    vb_run_for_us(3000UL);
    CHECK(l_ifc_init(LI0) == 0);
    vb_run_for_us(MS(50));
    CHECK_EQ(vb_frame_count(0U), 1UL);             /* NULL schedule: nothing more was sent */
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    delay_us = first_break_after(t0);
    printf("  second l_ifc_init(LI0), then l_sch_set(Normal): first header %lu us after (tick %lu us)\n", delay_us, tick);
    CHECK(delay_us != 0xFFFFFFFFUL);
    /* documented, not asserted as a failure: same root cause as stale_slot_after_null */
    return 0;
}

/* ======================================================================================================================
 * l_sch_set edge cases and the l_sch_tick return value (LP-3.3, LP-3.6): fine, documented
 * ====================================================================================================================== */
static unsigned long id_of_next_header_after(vb_time_t t_ns)
{
    unsigned long n = vb_frame_count(0U);
    unsigned long i;

    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *f = vb_frame(0U, i);

        if ((f != NULL) && (f->break_start_ns >= t_ns))
        {
            return (unsigned long)f->id;
        }
    }
    return 0xFFUL;
}

static int sch_set_edge_cases(void)
{
    /* Normal has 6 entries (ids 1, 16, 2, 40, 17, 59). */
    vb_time_t t0;

    /* (a) entry beyond the last: the call is ignored, the running schedule goes on (lin_common_api.c:76) */
    setup();
    start_normal();
    vb_run_for_us(MS(15));
    l_sch_set(LI0, LI0_Fast, 7U);                      /* Fast has 2 entries: 7 > 2, ignored */
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    vb_run_for_us(MS(40));
    CHECK_EQ(id_of_next_header_after(t0), 2UL);        /* Normal continues with CmdB (id 2) */

    /* (b) entry equal to the number of slots starts at the last slot */
    setup();
    start_normal();
    vb_run_for_us(MS(15));
    l_sch_set(LI0, LI0_Fast, 2U);                      /* last entry of Fast: RespA, id 16 */
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    vb_run_for_us(MS(40));
    CHECK_EQ(id_of_next_header_after(t0), 16UL);

    /* (c) entry 1 behaves like 0 */
    setup();
    start_normal();
    vb_run_for_us(MS(15));
    l_sch_set(LI0, LI0_Fast, 1U);
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    vb_run_for_us(MS(40));
    CHECK_EQ(id_of_next_header_after(t0), 1UL);

    /* (d) the NULL schedule has no slots, so entry 1 is out of range there and the call is ignored; entry 0 works.
       LIN 7.2.4.2 says the value "should" be 0..N, N = 0 here: ignoring is permitted, but a caller that passes 1 (as a schedule-switching
       macro does with whatever entry it is given) silently does not park the schedule. */
    setup();
    start_normal();
    vb_run_for_us(MS(15));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 1U);
    vb_run_for_us(MS(100));
    printf("  l_sch_set(NULL, 1) ignored: frames still flowing = %d\n", vb_frame_count(0U) > 4UL);
    CHECK(vb_frame_count(0U) > 4UL);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    {
        unsigned long n = vb_frame_count(0U);

        vb_run_for_us(MS(100));
        CHECK_EQ(vb_frame_count(0U), n);
    }

    /* (f) a responder interface has no schedule runner: l_sch_set and l_sch_tick on LI1 do nothing (lin_common_api.c:73, 250) */
    setup();
    start_normal();
    vb_run_for_us(MS(15));
    l_sch_set(LI1, LI1_Normal, 0U);
    CHECK_EQ(l_sch_tick(LI1), 0UL);
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    vb_run_for_us(MS(40));
    CHECK_EQ(id_of_next_header_after(t0), 2UL);        /* LI0 went on with CmdB as if nothing had been called */

    /* (e) the schedule that is already running, selected again: it restarts at its beginning at the next slot start */
    setup();
    start_normal();
    vb_run_for_us(MS(25));                             /* CmdA 2, RespA 12, CmdB 22 on the bus; SpareA next at 32 ms */
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(1UL);
    t0 = vb_now_ns();
    vb_run_for_us(MS(40));
    CHECK_EQ(id_of_next_header_after(t0), 1UL);        /* after CmdB's slot: CmdA again, not SpareA */
    return 0;
}

static int tick_return_values(void)
{
    /* LP-3.6 / LIN 7.2.4.1: l_sch_tick returns the number (1..N) of the entry whose frame the NEXT call starts, else 0.
       Direct calls, one per tick; Normal has 6 slots of 5, 5, 5, 6, 5, 5 ticks (delays 10, 10, 10, 12, 10, 10 ms at 2 ms).
       Expected sequence computed by hand from the slot lengths (independent of the core). */
    static const unsigned slots[6] = { 5U, 5U, 5U, 6U, 5U, 5U };
    unsigned expect[64];
    unsigned n = 0U;
    unsigned s;
    unsigned k;
    unsigned bad = 0U;

    setup();
    vb_run_for_us(1UL);
    l_sch_set(LI0, LI0_Normal, 0U);
    /* tick 1 starts entry 1; ticks 2..slots[0] count; the call that returns 2 is the last tick of slot 1 */
    for (s = 0U; s < 6U; s++)
    {
        for (k = 0U; k < slots[s]; k++)
        {
            /* the tick that is the last one of slot s returns the 1-based number of the next entry */
            expect[n++] = (k == (slots[s] - 1U)) ? (((s + 1U) % 6U) + 1U) : 0U;
        }
    }
    for (k = 0U; k < n; k++)
    {
        unsigned got = l_sch_tick(LI0);

        if (got != expect[k])
        {
            printf("  tick %u returned %u, expected %u\n", k + 1U, got, expect[k]);
            bad++;
        }
    }
    /* second cycle, then the NULL schedule returns 0 */
    for (k = 0U; k < n; k++)
    {
        unsigned got = l_sch_tick(LI0);

        if (got != expect[k])
        {
            printf("  cycle 2 tick %u returned %u, expected %u\n", k + 1U, got, expect[k]);
            bad++;
        }
    }
    CHECK_EQ(bad, 0UL);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    for (k = 0U; k < 40U; k++)
    {
        if (l_sch_tick(LI0) != 0U)
        {
            bad++;
        }
    }
    CHECK_EQ(bad, 0UL);
    return 0;
}

/* ======================================================================================================================
 * go-to-sleep handling (LP-8.1, LP-4.2, LP-2.5) on a responder: what a node does with an id 60 frame
 * ====================================================================================================================== */
#define GTS_CASES 11
static int gts_case(void)
{
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 zeros[8] = { 0x00U, 0U, 0U, 0U, 0U, 0U, 0U, 0U };
    static const l_u8 nad1[8] = { 0x01U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    static const l_u8 junk[8] = { 0x00U, 0x12U, 0x34U, 0x56U, 0x78U, 0x9AU, 0xBCU, 0xDEU };
    static const l_u8 req[8] = { 0x7FU, 0x06U, 0xB2U, 0x01U, 0xFFU, 0x7FU, 0x3FU, 0x01U };
    static const char *const names[GTS_CASES] = {
        "mandated frame 00 FF*7, classic checksum",
        "byte 0 = 00, bytes 1..7 = 00 (not the mandated data)",
        "byte 0 = 01 (not NAD 0)",
        "checksum bit flipped",
        "enhanced checksum instead of classic",
        "header only, no response",
        "checksum byte missing (truncated response)",
        "PID parity bit flipped",
        "master request to NAD 7F (not go-to-sleep)",
        "only 4 data bytes then silence",
        "byte 0 = 00, bytes 1..7 arbitrary"
    };
    /* expected by the profile: sleeps iff a complete frame with a good classic checksum and byte 0 == 0 arrived (LP-8.1,
       LP-2.5, LP-7.1); the error bit is set for a response that started but was damaged or short, not for no response */
    static const int expect_sleep[GTS_CASES] = { 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1 };
    static const int expect_err[GTS_CASES] = { 0, 0, 0, 1, 1, 0, 1, 0, 0, 1, 0 };
    long c = bench_arg(0, 0);
    vb_fault_t f;
    unsigned sleeping;
    unsigned err;

    if ((c < 0) || (c >= GTS_CASES))
    {
        printf("case out of range\n");
        failures++;
        return 0;
    }
    setup();
    vb_set_mute(HW0, 1);       /* the commander core on this bus would answer an id 60 header itself (it publishes id 60): it only listens here */
    memset(&f, 0, sizeof(f));
    f.bus = 0;
    f.frame_no = -1;
    f.id = -1;
    f.and_mask = 0xFFU;
    f.listeners = 1U << HW1;
    f.remaining = 1;
    switch (c)
    {
        case 0: vb_script_frame(0U, 1000UL, 60U, gts, 8U); break;
        case 1: vb_script_frame(0U, 1000UL, 60U, zeros, 8U); break;
        case 2: vb_script_frame(0U, 1000UL, 60U, nad1, 8U); break;
        case 3: vb_script_frame(0U, 1000UL, 60U, gts, 8U); f.byte_index = 10; f.xor_mask = 0x01U; vb_add_fault(&f); break;
        case 4: vb_script_frame(0U, 1000UL, 60U, gts, 8U); f.byte_index = 10; f.xor_mask = 0xC3U; vb_add_fault(&f); break; /* classic 00 -> enhanced C3 */
        case 5: vb_script_frame(0U, 1000UL, 60U, NULL, 0U); break;
        case 6: vb_script_frame(0U, 1000UL, 60U, gts, 8U); f.byte_index = 10; f.drop = 1; vb_add_fault(&f); break;
        case 7: vb_script_frame(0U, 1000UL, 60U, gts, 8U); f.byte_index = 1; f.xor_mask = 0x40U; vb_add_fault(&f); break;
        case 8: vb_script_frame(0U, 1000UL, 60U, req, 8U); break;
        case 9: vb_script_frame(0U, 1000UL, 60U, gts, 4U); break;
        default: vb_script_frame(0U, 1000UL, 60U, junk, 8U); break;
    }
    vb_run_for_us(MS(60));
    sleeping = (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE) ? 1U : 0U;
    err = ((l_ifc_read_status(LI1) & ERR_BIT) != 0U) ? 1U : 0U;
    printf("  case %ld (%s): responder asleep=%u (expected %d), error bit=%u (expected %d), commander state %d\n", c, names[c], sleeping,
           expect_sleep[c], err, expect_err[c], (int)lin_lld_get_state(LI0));
    CHECK_EQ(sleeping, (unsigned long)expect_sleep[c]);
    CHECK_EQ(err, (unsigned long)expect_err[c]);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);       /* the parked commander (muted, so it sends nothing) does not sleep */
    return 0;
}

static int gts_lost_on_commander_tx(void)
{
    /* a bit error in the go-to-sleep frame the commander sends: the frame does not complete, so (LP-8.2) the commander does not
       enter sleep; nothing retries (the schedule is already back in NULL, lin_common_proto.c:599-605), the responder keeps
       listening and sleeps by its own timer. Characterisation: a lost go-to-sleep is silent; the application must check the node
       state (an application that does not check has to put the commander to sleep by itself). */
    vb_fault_t f = { 0, -1, 60, 4, 0x01U, 0xFFU, 0, 0xFFFFFFFFU, 1 };

    setup();
    start_normal();
    vb_run_for_us(MS(30));
    vb_add_fault(&f);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    printf("  commander state %d, responder state %d, GO_TO_SLEEP bit on commander %d, readback errors %lu\n",
           (int)lin_lld_get_state(LI0), (int)lin_lld_get_state(LI1), (l_ifc_read_status(LI0) & GO_TO_SLEEP_SET) != 0U,
           count_of(HW0, LIN_READBACK_ERROR) + count_of(HW1, LIN_READBACK_ERROR));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR) + count_of(HW1, LIN_READBACK_ERROR), 1UL);
    {
        unsigned long n = vb_frame_count(0U);

        vb_run_for_us(MS(300));
        CHECK_EQ(vb_frame_count(0U), n);                  /* no retry */
    }
    vb_run_for_us(MS(5000));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);   /* the responder sleeps 5 s after the damaged frame */
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    return 0;
}

/* ======================================================================================================================
 * responder idle supervision: exact instants (LP-8.3); parameter 0: the configured timeout in ms (the harness builds the
 * configuration with that value), parameter 1: timer phase in us
 * ====================================================================================================================== */
static int responder_idle_instant(void)
{
    long cfg_ms = bench_arg(0, 5000);
    long phase_us = bench_arg(1, 0);
    unsigned long us;
    vb_time_t slept_ns = 0ULL;
    vb_time_t last_ns;
    long long after_us;

    setup();
    vb_set_timer_phase_ns((vb_time_t)(phase_us + 1L) * 1000ULL);
    vb_run_for_us((unsigned long)cfg_ms * 1000UL - 5000UL);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    for (us = 0UL; us < 12000UL; us += 20UL)
    {
        vb_run_for_us(20UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            slept_ns = vb_now_ns();
            break;
        }
    }
    CHECK(slept_ns != 0ULL);
    last_ns = last_event_ns(HW1);                     /* 0: the counter started at l_ifc_init (t = 0) */
    after_us = (long long)ns_to_us(slept_ns) - (long long)ns_to_us(last_ns);
    printf("  configured %ld ms, timer phase %ld us: responder asleep %lld us after t=0 (sleeps no earlier than %ld ms, at most %lld us later)\n",
           cfg_ms, phase_us, after_us, cfg_ms, after_us - cfg_ms * 1000LL);
    CHECK(after_us >= cfg_ms * 1000LL);               /* never early */
    CHECK(after_us <= cfg_ms * 1000LL + 600LL);       /* n+1 expiry: at most one tick (500 us) late, plus the 20 us sampling step */
    return 0;
}

static int responder_idle_window(void)
{
    /* RV-D1-06. LP-8.3: a responder MUST sleep after a bus inactivity of at least 4 s and at most 10 s; config.md accepts every
       idle_timeout_ms from 4000 to 10000. The core counts ticks and expires on tick n+1 (lowlevel/lin.c:447), and the count restarts at
       the callback of the last event, not at the last bus transition. So the instant is in (cfg, cfg + 0.5 ms] after the event: right
       at the lower bound, never early; at the upper bound, always late. Parameter 0: configured ms (the harness builds the
       configuration with it), parameter 1: timer phase in us. The scenario asserts the profile's window literally. */
    long cfg_ms = bench_arg(0, 10000);
    long phase_us = bench_arg(1, 250);
    unsigned long us;
    long long after_us = -1;

    setup();
    vb_set_timer_phase_ns((vb_time_t)(phase_us + 1L) * 1000ULL);
    vb_run_for_us((unsigned long)cfg_ms * 1000UL - 5000UL);
    for (us = 0UL; us < 12000UL; us += 10UL)
    {
        vb_run_for_us(10UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            after_us = (long long)ns_to_us(vb_now_ns());
            break;
        }
    }
    printf("  configured %ld ms, timer phase %ld us: asleep %lld us after the last event (profile window 4000000..10000000 us)\n", cfg_ms, phase_us, after_us);
    CHECK(after_us >= 4000000LL);
    CHECK(after_us <= 10000000LL);
    if (after_us > 10000000LL)
    {
        printf("  REASON: the responder sleeps %lld us after the 10 s the profile allows\n", after_us - 10000000LL);
    }
    return 0;
}

static int responder_idle_reset_by_activity(void)
{
    /* what restarts the responder's idle count: every driver event (the callback reloads the counter, lowlevel/lin.c:609): a
       valid header of another node, a PID error, a sync error. parameter 0: 0 = header with an id nobody here has, 1 = PID error,
       2 = sync error */
    static const l_u8 d[1] = { 0U };
    long kind = bench_arg(0, 0);
    vb_fault_t f;
    vb_time_t ev_ns;
    unsigned long us;
    vb_time_t slept_ns = 0ULL;

    setup();
    memset(&f, 0, sizeof(f));
    f.bus = 0;
    f.frame_no = -1;
    f.id = -1;
    f.and_mask = 0xFFU;
    f.listeners = 1U << HW1;
    f.remaining = 1;
    vb_script_frame(0U, 4000000UL, (kind == 0) ? 33U : 33U, d, 0U);        /* header only, at 4.0 s */
    if (kind == 1)
    {
        f.byte_index = 1;
        f.xor_mask = 0x40U;
        vb_add_fault(&f);
    }
    if (kind == 2)
    {
        f.byte_index = 0;
        f.xor_mask = 0x01U;
        vb_add_fault(&f);
    }
    vb_run_for_us(MS(4100));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    ev_ns = last_event_ns(HW1);
    CHECK(ev_ns > 4000000000ULL);
    for (us = 0UL; us < 6000000UL; us += 100UL)
    {
        vb_run_for_us(100UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            slept_ns = vb_now_ns();
            break;
        }
    }
    CHECK(slept_ns != 0ULL);
    printf("  kind %ld: last event at %llu us, responder asleep %llu us later (5000 ms expected)\n", kind, ns_to_us(ev_ns),
           ns_to_us(slept_ns) - ns_to_us(ev_ns));
    CHECK((ns_to_us(slept_ns) - ns_to_us(ev_ns)) >= 5000000ULL);
    CHECK((ns_to_us(slept_ns) - ns_to_us(ev_ns)) <= 5000700ULL);
    return 0;
}

static int wake_up_restarts_idle_count(void)
{
    /* RV-D1-05: a responder that the application put to sleep and then wakes itself (l_ifc_wake_up). The core reloads the idle
       counter only inside the driver callback (lowlevel/lin.c:609); l_ifc_wake_up (lin_common_api.c:465) and lin_lld_tx_wake_up
       (lin.c:233) do not touch it. With the driver model a node's own wake-up pulse raises no event, so the count continues from
       where it was when the application put the node to sleep: the node falls asleep again long before 5 s have passed. */
    vb_time_t slept_ns = 0ULL;
    vb_time_t woke_ns;
    unsigned long us;

    setup();
    vb_run_for_us(MS(4900));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);          /* application-forced sleep, 4.9 s into the idle count */
    vb_run_for_us(MS(20));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    l_ifc_wake_up(LI1);
    woke_ns = vb_now_ns();
    for (us = 0UL; us < 6000000UL; us += 100UL)
    {
        vb_run_for_us(100UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            slept_ns = vb_now_ns();
            break;
        }
    }
    CHECK(slept_ns != 0ULL);
    printf("  woke itself at %llu us, asleep again %llu us later (5000000 expected)\n", ns_to_us(woke_ns), ns_to_us(slept_ns) - ns_to_us(woke_ns));
    if ((ns_to_us(slept_ns) - ns_to_us(woke_ns)) < 4000000ULL)
    {
        printf("  REASON: the idle counter was not restarted by l_ifc_wake_up; the node went back to sleep %llu us after waking\n",
               ns_to_us(slept_ns) - ns_to_us(woke_ns));
    }
    CHECK((ns_to_us(slept_ns) - ns_to_us(woke_ns)) >= 4000000ULL);
    return 0;
}

/* ======================================================================================================================
 * header supervision (lowlevel/lin.c:472-485)
 * ====================================================================================================================== */
static int header_cut_short(void)
{
    /* the responder sees a break and then nothing (the sync and PID bytes are lost): the core's header timeout returns it to
       IDLE; measured from the break. T_Header_Maximum is 2.48 ms; the core waits (res[8] + header ticks + 1) ticks. */
    static const l_u8 d[1] = { 0U };
    vb_fault_t f0 = { 0, -1, -1, 0, 0U, 0xFFU, 1, 1U << HW1, 1 };
    vb_fault_t f1 = { 0, -1, -1, 1, 0U, 0xFFU, 1, 1U << HW1, 1 };
    unsigned long us;
    unsigned long idle_after = 0UL;

    setup();
    vb_script_frame(0U, 1000UL, 33U, d, 0U);
    vb_add_fault(&f0);
    vb_add_fault(&f1);
    vb_run_for_us(1000UL + 14UL * 52UL + 100UL);          /* just after the break was recognised */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_RECV_SYNC);
    for (us = 0UL; us < 30000UL; us += 50UL)
    {
        vb_run_for_us(50UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE)
        {
            idle_after = us + 50UL;
            break;
        }
    }
    printf("  responder back to IDLE %lu us after the break was recognised\n", idle_after);
    CHECK(idle_after != 0UL);
    CHECK(idle_after >= 2480UL);                          /* not before T_Header_Maximum */
    CHECK(idle_after <= 12000UL);
    return 0;
}

/* ======================================================================================================================
 * status word (LP-7.4; optional, an application need not read it)
 * ====================================================================================================================== */
static int commander_bus_activity_bit(void)
{
    /* LIN 2.2A 7.2.5.8 bit 4: set if the node has detected bus activity (2.6.3: a transition between recessive and dominant); the
       status word is read-reset. A commander parked in the NULL schedule on a silent bus: the core sets the bit on every tick
       (l_sch_tick -> lin_update_word_status_lin21 with event PID_OK, lin_lin21_proto.c:92-96). */
    unsigned st;

    setup();
    start_normal();
    vb_run_for_us(MS(80));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI0);                          /* clear */
    vb_run_for_us(MS(500));
    st = l_ifc_read_status(LI0);
    printf("  status after 500 ms of silence in NULL: 0x%04X (BUS_ACTIVITY bit %s)\n", st, ((st & BUS_ACTIVITY_SET) != 0U) ? "set" : "clear");
    if ((st & BUS_ACTIVITY_SET) != 0U)
    {
        printf("  REASON: the commander reports bus activity although nothing was on the bus since the previous read\n");
    }
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

static int status_word_bits(void)
{
    /* the status bits of a responder over a few frames: successful transfer, overrun after two or more frames, read clears */
    unsigned st;

    setup();
    start_normal();
    vb_run_for_us(MS(30));
    st = l_ifc_read_status(LI1);
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);
    CHECK((st & OVERRUN) != 0U);                           /* three or more frames since the last read */
    CHECK((st & ERR_BIT) == 0U);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    CHECK((st >> 8) != 0U);                                /* last PID */
    st = l_ifc_read_status(LI1);                           /* nothing happened between the two reads */
    CHECK_EQ(st, 0UL);
    return 0;
}

/* ======================================================================================================================
 * the driver model's checksum for ids 62 and 63 (LP-2.4 says classic for 60 and 61 only)
 * ====================================================================================================================== */
static int checksum_ids_62_63(void)
{
    /* RV-D1-06. LP-2.4: enhanced for ids 0..59, classic for 60 and 61; ids 62 and 63 are not mentioned (LP-4.2: ignored).
       tests/bench/vbus.c:118 selects the classic form for every id >= 60 (comment and docs/BENCH.md say "60 and 61"); the vendor
       driver source in the snapshot (lowlevel/lin_driver.c:670) uses classic for the protected ids of 60 and 61 only. Data 4A 55
       93 E5: classic checksum 0xE6 whatever the PID; enhanced for PID 0xFE (id 62) is 0x?? below. Not a J3068 matter (ids 62, 63
       are never on a LIN-CP bus); it decides whether the model and the profile agree. */
    static const l_u8 data[4] = { 0x4AU, 0x55U, 0x93U, 0xE5U };
    l_u8 classic = LIN_MakeChecksumByte(data, 4U, 0x3CU);           /* id 60, classic by every rule */
    l_u8 id62 = LIN_MakeChecksumByte(data, 4U, 0xFEU);              /* PID of id 62 */
    l_u8 id63 = LIN_MakeChecksumByte(data, 4U, 0xBFU);              /* PID of id 63 */
    /* enhanced by hand: sum with end-around carry of PID + data, inverted */
    unsigned s62 = 0xFEU;
    unsigned s63 = 0xBFU;
    unsigned i;

    for (i = 0U; i < 4U; i++)
    {
        s62 += data[i];
        if (s62 > 255U)
        {
            s62 -= 255U;
        }
        s63 += data[i];
        if (s63 > 255U)
        {
            s63 -= 255U;
        }
    }
    printf("  classic %02X; model id 62: %02X (enhanced would be %02X); model id 63: %02X (enhanced would be %02X)\n", classic, id62,
           (~s62) & 0xFFU, id63, (~s63) & 0xFFU);
    CHECK_EQ(classic, 0xE6UL);
    CHECK_EQ(id62, (unsigned long)((~s62) & 0xFFU));
    CHECK_EQ(id63, (unsigned long)((~s63) & 0xFFU));
    return 0;
}

/* ======================================================================================================================
 * the patch: long park, and equivalence of the traces for a responder that is busy
 * ====================================================================================================================== */
static int commander_parked_long(void)
{
    /* parameter 0: seconds of virtual time to park the commander in the NULL schedule (default 600 = 10 minutes). With
       patches/0001 it never sleeps and still starts a schedule at the end; on the stock core it sleeps after 65536 ticks. */
    long secs = bench_arg(0, 600);
    long s;
    long slept_at_ms = -1;
    unsigned long n;

    setup();
    for (s = 0; s < secs * 10; s++)
    {
        vb_run_for_us(MS(100));
        if ((slept_at_ms < 0) && (lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE))
        {
            slept_at_ms = s * 100L + 100L;
        }
    }
    printf("  parked %ld s: commander %s (first seen asleep by %ld ms), responder %s\n", secs,
           (lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE) ? "ASLEEP" : "awake", slept_at_ms,
           (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE) ? "asleep" : "awake");
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    start_normal();
    n = vb_frame_count(0U);
    vb_run_for_us(MS(130));
    CHECK(vb_frame_count(0U) >= n + 12UL);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

static void dump_trace(void)
{
    unsigned long i;
    unsigned hw;
    unsigned k;

    for (i = 0UL; i < vb_log_count(); i++)
    {
        const vb_frame_t *f = vb_log_entry(i);
        unsigned b;

        printf("F %u %lu %llu id=%02X pid=%02X n=%u", f->bus, f->frame_no, (unsigned long long)f->break_start_ns, (unsigned)f->id, (unsigned)f->pid,
               (unsigned)f->nbytes);
        for (b = 0U; b < f->nbytes; b++)
        {
            printf(" %02X", (unsigned)f->bytes[b]);
        }
        printf("\n");
    }
    for (hw = 0U; hw < 2U; hw++)
    {
        const vb_events_t *e = vb_events(hw);

        for (k = 0U; k < 16U; k++)
        {
            if (e->count[k])
            {
                printf("E %u %u count=%lu last=%llu\n", hw, k, e->count[k], (unsigned long long)e->last_ns[k]);
            }
        }
    }
}

static int trace_for_patch_diff(void)
{
    /* One fixed run with traffic, faults, go-to-sleep, wake-up, a responder idle sleep and its wake by header; it prints the
       whole frame log, every driver event counter with the time of the last one, the node states and the status words. The
       harness runs it on a patched and on a stock build and requires the output to be identical: the patch must not change
       the behaviour of a responder that is not idle, nor of anything that happens within the first 32 seconds. */
    vb_fault_t f1 = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };
    vb_fault_t f2 = { 0, -1, 1, 1, 0x40U, 0xFFU, 0, 1U << HW1, 1 };
    vb_fault_t f3 = { 0, -1, 16, 6, 0x08U, 0xFFU, 0, 0xFFFFFFFFU, 1 };

    setup();
    start_normal();
    vb_add_fault(&f1);
    vb_run_for_us(MS(80));
    vb_add_fault(&f2);
    vb_add_fault(&f3);
    vb_run_for_us(MS(200));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    printf("S states %d %d status %04X %04X\n", (int)lin_lld_get_state(LI0), (int)lin_lld_get_state(LI1), l_ifc_read_status(LI0), l_ifc_read_status(LI1));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(5));
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(6000));
    printf("S states %d %d status %04X %04X\n", (int)lin_lld_get_state(LI0), (int)lin_lld_get_state(LI1), l_ifc_read_status(LI0), l_ifc_read_status(LI1));
    l_sch_set(LI0, LI0_Normal, 3U);
    vb_run_for_us(MS(500));
    printf("S states %d %d status %04X %04X\n", (int)lin_lld_get_state(LI0), (int)lin_lld_get_state(LI1), l_ifc_read_status(LI0), l_ifc_read_status(LI1));
    printf("V %04X %04X %04X %02X %02X %02X\n", l_u16_rd_LI0_RespCount(), l_u16_rd_LI0_RespWord(), l_u16_rd_LI1_CmdWord(), l_u8_rd_LI0_SpareStatus(),
           l_u8_rd_LI0_RespMirror_RespA(), l_u8_rd_LI1_CmdByte_CmdA());
    dump_trace();
    return 0;
}


/* ======================================================================================================================
 * injected driver events: what the core does with events the driver model never produces (framing error, short response,
 * overrun, wake-up while awake), and with ids that are not in the node's table. The callback the core installed is
 * fetched from the driver model and called with a state structure of our own.
 * ====================================================================================================================== */
static void inject(unsigned hw, lin_event_id_t ev, l_u8 id, int timeout_flag, l_u8 rx_size)
{
    static lin_state_t fake;
    lin_callback_t cb = LIN_DRV_InstallCallback(hw, NULL);

    (void)LIN_DRV_InstallCallback(hw, cb);
    memset(&fake, 0, sizeof(fake));
    fake.currentEventId = ev;
    fake.currentId = id;
    fake.timeoutCounterFlag = timeout_flag ? true : false;
    fake.rxSize = rx_size;
    cb(hw, &fake);
}

static int injected_events(void)
{
    /* coverage and characterisation of lowlevel/lin.c:554-561 (framing error, last response short), lin.c:562-565, and the
       events the core ignores. Responder LI1, frame RespA (id 16) is its own. */
    unsigned st;

    setup();
    start_normal();
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI1);
    l_flg_clr_LI1_CmdA_flag();

    inject(HW1, LIN_FRAME_ERROR, 1U, 0, 0U);                 /* framing error while CmdA (id 1) is the current frame */
    st = l_ifc_read_status(LI1);
    printf("  FRAME_ERROR id 1: status 0x%04X\n", st);
    CHECK((st & ERR_BIT) != 0U);
    CHECK(!l_flg_tst_LI1_CmdA_flag());                       /* a frame with an error sets no frame flag (LP-5.3, LP-6.1) */

    inject(HW1, LIN_LAST_RESPONSE_SHORT_ERROR, 1U, 0, 0U);
    st = l_ifc_read_status(LI1);
    CHECK((st & ERR_BIT) != 0U);

    inject(HW1, LIN_SYNC_ERROR, 0U, 0, 0U);                  /* sync error (not J2602): no status effect */
    st = l_ifc_read_status(LI1);
    CHECK((st & ERR_BIT) == 0U);

    inject(HW1, LIN_RX_OVERRUN, 1U, 0, 0U);                  /* UART receive overrun: the core does not look at it */
    st = l_ifc_read_status(LI1);
    printf("  RX_OVERRUN event: status 0x%04X (error bit %s)\n", st, ((st & ERR_BIT) != 0U) ? "set" : "clear: the core ignores the event");
    CHECK((st & ERR_BIT) == 0U);

    inject(HW1, LIN_RX_COMPLETED, 50U, 0, 0U);               /* a completion for an id the node does not own: counted, nothing else (lin_update_rx checks) */
    st = l_ifc_read_status(LI1);
    CHECK((st & ERR_BIT) == 0U);                             /* (the status word is not updated for it either: lin_common_proto.c:299-311 is inside the check) */

    inject(HW1, LIN_WAKEUP_SIGNAL, 0U, 0, 0U);               /* wake-up event on an awake node: nothing, but the idle count restarts */
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}

static int idle_restart_by_any_event(void)
{
    /* the responder's idle count restarts on every event the driver delivers, also on one the core does nothing with
       (lowlevel/lin.c:609): an injected RX_OVERRUN 4.9 s into the count postpones the sleep by 4.9 s */
    unsigned long us;
    vb_time_t slept_ns = 0ULL;

    setup();
    vb_run_for_us(MS(4900));
    inject(HW1, LIN_RX_OVERRUN, 1U, 0, 0U);
    vb_run_for_us(MS(200));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    for (us = 0UL; us < 6000000UL; us += 500UL)
    {
        vb_run_for_us(500UL);
        if (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE)
        {
            slept_ns = vb_now_ns();
            break;
        }
    }
    CHECK(slept_ns != 0ULL);
    printf("  asleep at %llu ms (last event at 4900 ms)\n", ns_to_us(slept_ns) / 1000ULL);
    CHECK((ns_to_us(slept_ns) / 1000ULL) >= 9900ULL);
    return 0;
}

static int unknown_id_events(void)
{
    /* RV-D1-03. lin_get_frame_index returns 0xFF for an id the node does not own. lin_update_rx checks for it
       (lin_common_proto.c:234); lin_update_tx does not (371-381: lin_update_tx_flags(iii, 0xFF) reads frame_tbl[255], then
       g_lin_frame_flag_handle_tbl[0xFF] = true writes element 255 of a 13-element array), and lin_handle_error does not
       (470 and 507 read frame_tbl[255]). The port decides which id it reports with an error or completion event; nothing in
       lin_driver.h requires it to be one of the node's. Here: a TX completion and a checksum error that name id 50. */
    volatile l_bool *flags = (volatile l_bool *)g_lin_frame_flag_handle_tbl;
    l_bool before = flags[255];
    l_bool after;

    setup();
    CHECK(before == 0);
    inject(HW1, LIN_TX_COMPLETED, 50U, 0, 0U);
    after = flags[255];
    printf("  after TX_COMPLETED for id 50: g_lin_frame_flag_handle_tbl[255] = %d (the table has %u elements)\n", (int)after, (unsigned)LIN_NUM_OF_FRMS);
    if (after)
    {
        printf("  REASON: the core wrote past the end of the frame flag table (index 0xFF, 'not found' from lin_get_frame_index)\n");
    }
    CHECK(after == 0);
    return 0;
}

static int ifc_init_failure(void)
{
    /* RV-D1-04. If the driver's init fails (here: the model has no hardware instance 0; LP-11.1: a port that returns the named
       LIN_SUCCESS has the same effect), l_ifc_init returns non-zero and leaves master_data.schedule_start_entry_ptr NULL
       (lin_common_api.c:441 is inside the success branch). l_sch_set then stores through that pointer (95): address
       0 + schedule handle. On the S12X the register block starts at address 0. */
    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    printf("  l_ifc_init(LI0) with a failing driver returns %d\n", (int)l_ifc_init(LI0));
    CHECK(l_ifc_init(LI0) != 0);
    fflush(stdout);
    l_sch_set(LI0, LI0_Normal, 0U);             /* the application ignored the init result */
    printf("  l_sch_set returned without a fault\n");
    return 0;
}

/* ======================================================================================================================
 * more coverage and characterisation of sleep, wake-up and the schedule runner
 * ====================================================================================================================== */
static int goto_sleep_api(void)
{
    /* l_ifc_goto_sleep (lin_common_api.c:386) instead of l_sch_set(GOTO_SLEEP_SCHEDULE): same result; on a responder it is ignored */
    unsigned long n;
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_ifc_goto_sleep(LI1);                                  /* responder: no effect */
    vb_run_for_us(MS(30));
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    l_ifc_goto_sleep(LI0);
    vb_run_for_us(MS(100));
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *f = vb_frame(0U, i);

        if ((f != NULL) && (f->id == 60U))
        {
            found++;
            CHECK(frame_is(0U, i, 60U, W_GTS, 9U));
        }
    }
    CHECK_EQ(found, 1UL);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK((l_ifc_read_status(LI0) & GO_TO_SLEEP_SET) != 0U);
    return 0;
}

static int gts_then_schedule_switch(void)
{
    /* Characterisation. The commander enters sleep when the id 60 frame completes AND the active schedule is the NULL schedule at
       that moment (lin_common_proto.c:362); LP-8.2 says "when that frame has completed". If the application selects another
       schedule while the frame is on the bus, the responder sleeps and the commander does not. */
    unsigned long us;
    unsigned long n0;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    n0 = vb_frame_count(0U);
    for (us = 0UL; us < 40000UL; us += 50UL)
    {
        vb_run_for_us(50UL);
        if ((vb_frame_count(0U) > n0) && (vb_frame(0U, n0)->id == 60U))   /* the id is logged when the PID byte has been seen */
        {
            break;
        }
    }
    CHECK(vb_frame_count(0U) == n0 + 1UL);
    CHECK_EQ(vb_frame(0U, n0)->id, 60UL);
    l_sch_set(LI0, LI0_Normal, 0U);                         /* while the go-to-sleep frame is on the bus */
    vb_run_for_us(7500UL);                                  /* its end is at about 6.7 ms, the next header comes at 10 ms */
    printf("  responder %s, commander %s after the go-to-sleep frame (schedule switched during it)\n",
           (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE) ? "asleep" : "awake",
           (lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE) ? "asleep" : "awake");
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);          /* patch 0005 (RV-D2-12): the commander sleeps whatever schedule is active; it stayed awake before */
    return 0;
}

static int commander_signal_write_in_progress(void)
{
    /* the commander's half of T:signal_atomic_rw: l_sch_tick copies the previous bytes while a signal of the frame is being written
       (lin_common_api.c:205-211); tests/bench/bench_pair.c only covers the responder's half. CmdWord (bytes 2..3 of CmdA) is 0xCAFE. */
    setup();
    g_lin_frame_updating_flag_tbl[BL_LI0_CmdA_HANDLE] = 0x08U;
    g_buffer_backup_data[3] = 0xCAU;
    g_lin_frame_data_buffer[BL_LI0_CmdA_OFFSET + 3U] = 0xEEU;
    start_normal();
    vb_run_for_us(MS(8));
    CHECK(vb_frame(0U, 0UL) != NULL);
    CHECK_EQ((unsigned long)vb_frame(0U, 0UL)->bytes[3], 0xCAUL);
    g_lin_frame_updating_flag_tbl[BL_LI0_CmdA_HANDLE] = 0U;
    g_lin_frame_data_buffer[BL_LI0_CmdA_OFFSET + 3U] = 0xCAU;
    return 0;
}

static int sleep_mid_frame(void)
{
    /* the application puts the responder to sleep while it is sending RespA (lowlevel/lin.c:330 does not look at the state; an
       application may do this to the commander shortly after the go-to-sleep command). The model aborts the
       transfer; the commander sees a short response; the next header wakes the responder and the frames after it are fine. */
    unsigned long wake0;

    setup();
    start_normal();
    vb_run_for_us(MS(15));                                  /* RespA started at 12 ms: the responder is in SEND_DATA */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SEND_DATA);
    wake0 = count_of(HW1, LIN_WAKEUP_SIGNAL);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    vb_run_for_us(MS(15));
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U);        /* the commander counted a short response */
    CHECK(l_u16_rd_LI0_RespCount() == 0xABCU);              /* and took nothing of it */
    vb_run_for_us(MS(130));
    printf("  responder woke %lu time(s) by the next header; state %d\n", count_of(HW1, LIN_WAKEUP_SIGNAL) - wake0, (int)lin_lld_get_state(LI1));
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    return 0;
}

static int wake_up_corner_cases(void)
{
    /* l_ifc_wake_up while awake, in the middle of a frame, and twice in a row, with the driver model: no state change, no event.
       The model has no wake-up pulse on the wire for awake nodes, so what a real pulse does to a frame in progress is not shown. */
    unsigned long ev0;
    unsigned long ev1;

    setup();
    start_normal();
    vb_run_for_us(MS(14));                                  /* RespA is on the bus */
    ev0 = count_of(HW0, LIN_WAKEUP_SIGNAL);
    ev1 = count_of(HW1, LIN_WAKEUP_SIGNAL);
    l_ifc_wake_up(LI0);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(40));
    CHECK_EQ(count_of(HW0, LIN_WAKEUP_SIGNAL), ev0);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), ev1);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    CHECK(frame_is(0U, 1UL, 16U, W_RESPA, 9U));
    /* both asleep, then two wake-up calls back to back: one wake-up event on the other node */
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    ev0 = count_of(HW0, LIN_WAKEUP_SIGNAL);
    l_ifc_wake_up(LI1);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(5));
    CHECK_EQ(count_of(HW0, LIN_WAKEUP_SIGNAL), ev0 + 1UL);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int second_gts_to_sleeping_node(void)
{
    /* Characterisation of the driver model against hardware evidence: a second go-to-sleep command sent to a node that is already
       asleep was observed to take it out of sleep for about 5 s, i.e. the real driver does not process the first header after the
       wake-up. An earlier bench model processed it; with the first-header
       switch at its default ('lost') the responder stays awake and falls asleep 5 s later, as measured. Nothing is
       asserted about which is right (spec/lincp-profile.md LP-8.5: both outcomes are conformant); the numbers are printed. */
    unsigned long us;
    vb_time_t slept2 = 0ULL;
    vb_time_t t2;
    unsigned long n;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    n = vb_frame_count(0U);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);            /* a second go-to-sleep command */
    t2 = vb_now_ns();
    for (us = 0UL; us < 12000000UL; us += 1000UL)
    {
        vb_run_for_us(1000UL);
        if ((us > 20000UL) && (lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE))
        {
            slept2 = vb_now_ns();
            break;
        }
    }
    printf("  second go-to-sleep: frames on the bus after it %lu, responder asleep again %llu ms after (measured on hardware: stays awake ~5000 ms)"
#ifdef VB_FIRST_HEADER_LOST
           " [bench first-header model: %s]"
#endif
           "\n",
           vb_frame_count(0U) - n, (slept2 != 0ULL) ? (ns_to_us(slept2) - ns_to_us(t2)) / 1000ULL : 0ULL
#ifdef VB_FIRST_HEADER_LOST
           , (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? "lost" : "processed"
#endif
           );
    CHECK(vb_frame_count(0U) == n + 1UL);
    return 0;
}

static int frame_timeout_abort_in_send_data(void)
{
    /* the core's own supervision of a frame that it is sending (lowlevel/lin.c:486-496, never reached by the other scenarios): a
       responder whose response starts far later than the nominal gap (here 70 idle bits) is cut off by the frame timeout
       (response max + header max, in ticks, from the break) before it is finished. T_Frame_Maximum is 9.04 ms. */
    const vb_frame_t *f;

    setup();
    vb_set_response_space_bits(70U);
    start_normal();
    vb_run_for_us(MS(40));
    f = vb_frame(0U, 1UL);
    CHECK(f != NULL);
    if (f != NULL)
    {
        printf("  RespA with 70 idle bits before the response: %u of 9 wire bytes; responder state %d\n", (unsigned)f->nbytes,
               (int)lin_lld_get_state(LI1));
        CHECK(f->nbytes < 9U);
    }
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int slot_shorter_than_frame(void)
{
    /* The application ticks the commander twice as fast as the LDF declares (1 ms against 2 ms): every slot is 5 ms, an 8-byte frame
       needs 6.7 ms. The core starts a header at every slot start whatever the bus is doing and ignores the result of
       lin_lld_tx_header (lin_common_api.c:321); the driver model refuses a header while the bus is busy (LIN_BUS_BUSY), so the slot
       is lost with no error flag or status bit (RespA never goes out). The generator forbids this configuration (LP-3.2); this is what
       happens when the port's timer does not run at the declared period. */
    unsigned long n;
    unsigned long i;
    unsigned long ticks_started = 0UL;
    unsigned long ids_seen = 0UL;
    unsigned st0;
    unsigned st1;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, 1000UL);
    publish();
    start_normal();
    vb_run_for_us(MS(62));                                  /* one cycle of Normal at the declared tick: 6 slots */
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        ids_seen = ids_seen * 100UL + (unsigned long)vb_frame(0U, i)->id;
    }
    ticks_started = 12UL;                                   /* 62 ms at 5 ms per slot */
    st0 = l_ifc_read_status(LI0);
    st1 = l_ifc_read_status(LI1);
    printf("  at a 1 ms tick: %lu frames on the bus in 62 ms (about %lu slots started), id sequence (two digits each, first id without its leading zero) %lu; "
           "status LI0 0x%04X, LI1 0x%04X; timeout callbacks without data: %lu\n",
           n, ticks_started, ids_seen, st0, st1, count_of(HW0, LIN_NO_EVENT) + count_of(HW1, LIN_NO_EVENT));
    CHECK(n < ticks_started);                               /* slots were lost: RespA (id 16) never appears */
    for (i = 0UL; i < n; i++)
    {
        CHECK(vb_frame(0U, i)->id != 16U);
    }
    CHECK((st0 & ERR_BIT) == 0U);                           /* and nobody is told */
    CHECK((st1 & ERR_BIT) == 0U);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR) + count_of(HW1, LIN_READBACK_ERROR), 0UL);
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR) + count_of(HW1, LIN_CHECKSUM_ERROR), 0UL);
    return 0;
}

static int status_saturation(void)
{
    /* the processed-frame counter that drives the overrun bit saturates at 255 (lin_common_proto.c:223, 340, 444); the status bits
       over 300 frames without a read */
    unsigned st;

    setup();
    start_normal();
    vb_run_for_us(MS(3200));
    st = l_ifc_read_status(LI1);
    CHECK((st & OVERRUN) != 0U);
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);
    CHECK((st & ERR_BIT) == 0U);
    return 0;
}

static int irq_api_calls(void)
{
    /* l_sys_irq_disable / l_sys_irq_restore (lin_common_api.c:553-572) forward to the driver; nothing else uses them */
    setup();
    CHECK(l_sys_irq_disable(LI0) == 0U);
    l_sys_irq_restore(LI0);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "flag_before_data_commander", flag_before_data_commander, 0 },        /* fixed (was SC_XFAIL) */
    { "flag_vs_data_responder_control", flag_vs_data_responder_control, 0U },
    { "stale_slot_after_null", stale_slot_after_null, 0 },        /* fixed (was SC_XFAIL) */
    { "stale_slot_after_goto_sleep", stale_slot_after_goto_sleep, 0 },        /* fixed (was SC_XFAIL) */
    { "stale_slot_after_init", stale_slot_after_init, 0U },
    { "sch_set_edge_cases", sch_set_edge_cases, 0U },
    { "tick_return_values", tick_return_values, 0U },
    { "gts_case", gts_case, SC_ARGS },
    { "gts_lost_on_commander_tx", gts_lost_on_commander_tx, 0U },
    { "responder_idle_instant", responder_idle_instant, SC_ARGS },
    { "responder_idle_window", responder_idle_window, SC_ARGS },
    { "responder_idle_reset_by_activity", responder_idle_reset_by_activity, SC_ARGS },
    { "wake_up_restarts_idle_count", wake_up_restarts_idle_count, 0 },        /* fixed (was SC_XFAIL) */
    { "header_cut_short", header_cut_short, 0U },
    { "commander_bus_activity_bit", commander_bus_activity_bit, 0U },        /* fixed by patch 0006 (was SC_XFAIL) */
    { "status_word_bits", status_word_bits, 0U },
    { "checksum_ids_62_63", checksum_ids_62_63, 0 },        /* fixed (was SC_XFAIL) */
    { "commander_parked_long", commander_parked_long, SC_ARGS | SC_XFAIL_STOCK },
    { "trace_for_patch_diff", trace_for_patch_diff, 0U },
    { "injected_events", injected_events, 0U },
    { "idle_restart_by_any_event", idle_restart_by_any_event, 0U },
    { "unknown_id_events", unknown_id_events, 0 },        /* fixed (was SC_XFAIL) */
    { "ifc_init_failure", ifc_init_failure, 0 },        /* fixed (was SC_XFAIL) */
    { "goto_sleep_api", goto_sleep_api, 0U },
    { "gts_then_schedule_switch", gts_then_schedule_switch, 0U },
    { "commander_signal_write_in_progress", commander_signal_write_in_progress, 0U },
    { "sleep_mid_frame", sleep_mid_frame, 0U },
    { "wake_up_corner_cases", wake_up_corner_cases, 0U },
    { "second_gts_to_sleeping_node", second_gts_to_sleeping_node, 0U },
    { "frame_timeout_abort_in_send_data", frame_timeout_abort_in_send_data, 0U },
    { "slot_shorter_than_frame", slot_shorter_than_frame, 0U },
    { "status_saturation", status_saturation, 0U },
    { "irq_api_calls", irq_api_calls, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
