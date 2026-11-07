/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * kill_port.c - review scenarios for the test gaps that mutation testing of the S12X port's host tests found (docs/reviews/parts/f3-port-mutants.md).
 * Same conventions as tests/ports/s12x-xgate/c/port_bench.c: one scenario per process, a commander on LI0 and a responder on LI1 generated from one LDF on
 * one virtual bus, the port's real engine, CPU side and seam over the register-level models. Built by tests/review/port/kill_port.py (and mutate_port.py,
 * suites r_kill and r_kill2) with the repository's own tests/ports/s12x-xgate/portbuild.py build(): against tests/fixtures/bench_pair.toml (SCI0 + SCI1)
 * and against tests/review/port/fixtures/pair_sci2.toml (SCI2 + SCI1: an assignment no host test of the repository uses). Every scenario passes on the
 * unmutated port and fails on the mutant named in its comment.
 */
#include "bench_common.h"

#include "linp_diag.h"
#include "linp_hal.h"
#include "linp_shared.h"
#include "sim.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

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
    static const l_u8 spare[1] = { 0xF7U };

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_responder(0U, 40U, spare, 1U);
    publish();
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
}

static void start_normal(void)
{
    l_sch_set(LI0, LI0_Normal, 0U);
}

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

/* the shared block of a hardware instance (the test reads and, where it says so, pokes the engine's counters) */
static linp_inst_t *blk(unsigned hw)
{
    return (hw == 0U) ? &linp_sci0 : ((hw == 1U) ? &linp_sci1 : &linp_sci2);
}

/* RV-F3-1. The counters of the engine are saturating (linp_shared.h: "saturating 16-bit"). No scenario of the repository drives one to 65535, so a counter
   that wraps (mutant E02) or that stops one short (mutant E01) is invisible. The test sets the counters of both blocks to 65534 (the ownership check of the
   models is off for that: the test is the writer) and lets the bus run: each counter that counts a traffic event must reach 65535 and stay there. */
#define V32(x) ((((unsigned long)(x).hi) << 16) | (unsigned long)(x).lo)

static int counters_saturate(void)
{
    unsigned hw;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_config()->check_ownership = 0;
    for (hw = 0U; hw < 2U; hw++)
    {
        linp_inst_t *p = blk(hw == 0U ? HW0 : HW1);

        p->cnt.brk.hi = 0U;  p->cnt.brk.lo = 0xFFFEU;                      /* RV-F-01: the totals are 32-bit, two 16-bit halves with a carry */
        p->cnt.tx_ok.hi = 0U;  p->cnt.tx_ok.lo = 0xFFFEU;
        p->cnt.rx_ok.hi = 0U;  p->cnt.rx_ok.lo = 0xFFFEU;
        p->cnt.dec_n.hi = 0U;  p->cnt.dec_n.lo = 0xFFFEU;
    }
    vb_run_for_us(MS(120));                                              /* a dozen frames: more than two of every kind */
    for (hw = 0U; hw < 2U; hw++)
    {
        linp_inst_t *p = blk(hw == 0U ? HW0 : HW1);

        CHECK(V32(p->cnt.brk) > 0xFFFFUL);                              /* the carry went into the high half: no saturation, no wrap */
        CHECK(V32(p->cnt.dec_n) > 0xFFFFUL);
    }
    CHECK(V32(blk(HW0)->cnt.tx_ok) > 0xFFFFUL);                         /* the commander publishes CmdA, the responder RespA */
    CHECK(V32(blk(HW0)->cnt.rx_ok) > 0xFFFFUL);
    CHECK(V32(blk(HW1)->cnt.tx_ok) > 0xFFFFUL);
    CHECK(V32(blk(HW1)->cnt.rx_ok) > 0xFFFFUL);
    return 0;
}

/* RV-F3-2. A received response of 8 data bytes reaches the CPU side whole. The repository's frames with 8 bytes carry no signal in byte 8 (CmdA and RespA
   end in padding), so nothing it checks depends on the last data byte: a copy that stops one byte short (mutant E05, `i < 7`) goes unseen. The test sends
   CmdA from a scripted commander with eight distinct bytes and reads the event the engine posted (the entry stays in the ring after the CPU took it). */
static int rx_event_carries_all_eight_bytes(void)
{
    static const l_u8 d[8] = { 0x11U, 0x22U, 0x33U, 0x44U, 0x55U, 0x66U, 0x77U, 0x88U };
    linp_inst_t *p = blk(HW1);
    const linp_evt_t *e;
    unsigned i;

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 5000UL, 1U, d, 8U);
    vb_run_for_us(MS(30));
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 1UL);
    e = &p->evt[(p->evt_head + LINP_EVT_DEPTH - 1U) & (LINP_EVT_DEPTH - 1U)];
    CHECK_EQ(e->ev, (unsigned long)LIN_RX_COMPLETED);
    CHECK_EQ(e->n, 8UL);
    for (i = 0U; i < 8U; i++)
    {
        CHECK_EQ(e->d[i], d[i]);
    }
    return 0;
}

#define ERR_BIT 0x0001U

static linp_diag_t dg(unsigned hw)
{
    linp_diag_t d;

    CHECK_EQ(LINP_DiagGet((unsigned char)hw, &d), 0UL);
    return d;
}

static int asleep(l_ifc_handle ifc)
{
    return lin_lld_get_state(ifc) == LIN_NODE_STATE_SLEEP_MODE;
}

/* The CPU leg held off for 12 ms (longer than a frame slot), the existing stale_decision's stimulus; used by the next two scenarios. */
static void hold_off_the_cpu(void)
{
    setup();
    start_normal();
    vb_run_for_us(MS(12));
    sim_cpu_busy_until(vb_now_ns() + 12000000ULL);
    vb_run_for_us(MS(80));
}

/* RV-F3-3. A decision that arrives after the frame it belongs to is dropped BY ITS FRAME SEQUENCE: the hold-off below delivers the decision for the frame
   of id 16 (SEND 8 bytes) while the engine is already waiting for the decision of the frame of id 2. The repository's stale_decision accepts
   `stale >= 1 || evt_stale >= 1 || evdrop >= 1` and then only that the link recovers; with a frame sequence that never advances (mutant E13) or a decision
   that is accepted for any sequence (mutant E33) the late SEND is applied to the newer frame (the stale counter still reads 1: the decision that follows
   finds the engine in TX and is stale instead), the node puts a response on the bus that nobody asked for, and the link recovers all the same. The bus log
   shows it: no frame may carry more bytes than data and checksum of its id. */
static int stale_decision_does_not_transmit(void)
{
    static const struct { l_u8 id; unsigned max_bytes; } limit[] = { { 1U, 9U }, { 2U, 4U }, { 16U, 9U }, { 17U, 3U }, { 40U, 2U }, { 59U, 5U } };
    unsigned long n;
    unsigned long i;
    unsigned k;

    hold_off_the_cpu();
    vb_run_for_us(MS(60));
    CHECK(dg(HW0).xg.stale >= 1U);
    CHECK(dg(HW1).xg.stale >= 1U);
    n = vb_frame_count(0U);
    CHECK(n >= 10UL);
    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *f = vb_frame(0U, i);

        for (k = 0U; k < sizeof(limit) / sizeof(limit[0]); k++)
        {
            if (f->id == limit[k].id)
            {
                if (f->nbytes > limit[k].max_bytes)
                {
                    printf("  frame %lu (id %u) carries %u response bytes, at most %u are possible\n", i, (unsigned)f->id, (unsigned)f->nbytes, limit[k].max_bytes);
                }
                CHECK(f->nbytes <= limit[k].max_bytes);
            }
        }
    }
    return 0;
}

/* RV-F3-11. The tick backlog after a hold-off is replayed up to LINP_TICK_REPLAY_MAX ticks and the rest is counted as lost. tick_replay asserts that
   nothing is lost (a 3 ms hold-off); holdoff_overflow (40 ms) never looks at tick_lost. Here the backlog is 23 ticks: replayed = MAX - 1 (the first tick of the
   backlog is the one the interrupt was for) and lost = backlog - MAX. Mutants C15 (lost counted as the whole backlog) and H03 (MAX 15). */
static int tick_backlog_is_counted(void)
{
    linp_diag_t d;

    hold_off_the_cpu();
    d = dg(HW1);
    CHECK(d.lag_max > LINP_TICK_REPLAY_MAX);
    CHECK_EQ(d.tick_replayed, (unsigned long)(LINP_TICK_REPLAY_MAX - 1U));
    CHECK_EQ(d.tick_lost, (unsigned long)(d.lag_max - LINP_TICK_REPLAY_MAX));
    return 0;
}

/* RV-F3-4. Idle supervision restarts on EVERY byte and EVERY break the SCI reports (LP-11.9), not only on whole frames: a frame always has both, so the
   repository's scenarios cannot tell a missing break counter (mutant E15) from a missing byte counter (mutant E16). A dominant pulse of 10 bit times or more
   is a lone break (break detect, no byte); a short one is a lone byte (0xF8 here, no break). The responder is idle on a silent bus for 4 s, gets the pulse,
   and must still be awake 2.5 s later (5 s idle supervision) and asleep a few seconds after that. */
static int idle_restart_by(unsigned long pulse_us)
{
    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(3900));
    vb_inject_pulse(0U, 1000UL, pulse_us);
    vb_run_for_us(MS(2500));                       /* 6.5 s after the last frame, 2.5 s after the pulse */
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(4000));
    CHECK(asleep(LI1));
    return 0;
}

static int lone_break_restarts_idle(void)
{
    return idle_restart_by(700UL);
}

static int lone_byte_restarts_idle(void)
{
    return idle_restart_by(200UL);
}

/* RV-F3-5. A header that arrives while a response has not started (nothing received yet) is not a short response: only a response cut off after at
   least one byte is (the core's NODATA_TIMEOUT rule, rxSize > bytesRemaining). Two header-only frames of id 1 (CmdA, 8 data bytes expected by LI1) 3 ms
   apart: the second break finds LI1 receiving with no byte. Mutant E20 counts it as LIN_LAST_RESPONSE_SHORT_ERROR. */
static int break_in_rx_without_bytes_is_no_short_response(void)
{
    static const l_u8 none[1] = { 0U };

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 5000UL, 1U, none, 0U);
    vb_script_frame(0U, 8000UL, 1U, none, 0U);
    vb_run_for_us(MS(100));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 2UL);
    CHECK_EQ(count_of(HW1, LIN_LAST_RESPONSE_SHORT_ERROR), 0UL);
    return 0;
}

/* RV-F3-6. A bit error with NO echo byte (the SCI aborts the transmission: SCIASR1.BERRIF set, nothing in the data register) while the PID is written (mutant
   E21) or while a response byte is written (mutant E22) must be reported as a read-back error. The repository's faults change a byte (the echo arrives and the
   byte compare reports the error) or suppress the break; none drops the echo of the PID or of a response byte. */
static int bit_error_without_echo_in_the_pid(void)
{
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK(dg(HW0).xg.berr >= 1U);
    return 0;
}

static int bit_error_without_echo_in_a_response_byte(void)
{
    vb_fault_t f = { 0, -1, 16, 3, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);
    CHECK(dg(HW1).xg.berr >= 1U);
    return 0;
}

/* RV-F3-7. A framing error in the PID byte abandons the header (FRAME_ERROR to the core, no PID event), as one in the sync byte or in a response does
   (errors_are_counted injects it into a response byte only). Mutant E24 leaves the PID byte out of the framing-error check: the byte value is right, the frame
   goes on. */
static int framing_error_in_the_pid(void)
{
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_FRAMING, 1U << HW1, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW1, LIN_FRAME_ERROR), 1UL);
    CHECK_EQ(dg(HW1).xg.fe, 1UL);
    return 0;
}

/* RV-F3-9. SLEEP starts a new epoch: events the engine posted before it took the command are stale and dropped, so the node stays asleep. The repository's
   sleep_beats_older_events relies on a frame being in flight at the moment of the request (timing luck: mutant C09, SLEEP without a new epoch, passes it). Here
   the CPU leg is held off, the commander is parked, the events of the last frames sit in the ring, and only then the node is put to sleep. */
static int sleep_drops_the_events_in_the_ring(void)
{
    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_cpu_busy_until(vb_now_ns() + 30000000ULL);
    vb_run_for_us(MS(5));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(15));                                   /* the last frames end, their events wait for the CPU */
    CHECK(blk(HW1)->evt_head != blk(HW1)->evt_tail);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    vb_run_for_us(MS(1));
    CHECK_EQ(dg(HW1).mode, (unsigned long)LINP_M_SLEEP);
    vb_run_for_us(MS(40));                                   /* the CPU is back and finds the old events */
    CHECK(asleep(LI1));
    CHECK(dg(HW1).evt_stale >= 1U);
    return 0;
}

/* RV-F3-10a. After a response timeout the node is idle again: a responder whose commander sent a header and then fell silent sleeps 5 s later. Mutant C22
   leaves the node state at RECV_DATA, where the core's idle supervision does not count: it never sleeps. */
static int node_is_idle_after_a_response_timeout(void)
{
    static const l_u8 none[1] = { 0U };

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 20000UL, 1U, none, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(6500));
    CHECK(asleep(LI1));
    return 0;
}

/* RV-F3-10b. After a response timeout the engine is told to abort: the next header does not find it still receiving the cut-off response. A response of
   2 data bytes where 8 are expected times out; 30 ms later a whole frame arrives. Mutant C21 posts no ABORT: the engine is still in RX with three bytes
   when the next break comes, and reports LIN_LAST_RESPONSE_SHORT_ERROR for a response that was already reported as a timeout. */
static int no_short_response_after_a_timeout(void)
{
    static const l_u8 two[2] = { 0x11U, 0x22U };
    static const l_u8 eight[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_frame(0U, 5000UL, 1U, two, 2U);
    vb_script_frame(0U, 45000UL, 1U, eight, 8U);
    vb_run_for_us(MS(100));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 2UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 1UL);
    CHECK_EQ(count_of(HW1, LIN_LAST_RESPONSE_SHORT_ERROR), 0UL);
    CHECK_EQ(dg(HW1).mode, (unsigned long)LINP_M_IDLE);
    return 0;
}

/* RV-F3-12. A response cut off after exactly ONE byte is a partial response (the core compares rxSize with bytesRemaining from LIN_DRV_GetReceiveStatus and
   reports NODATA_TIMEOUT, the status word's error bit). truncated_response cuts the checksum off, i.e. after eight bytes. Mutant C24 reports one byte too many
   remaining: after a single byte the response looks as if it never started and no error is reported. */
static int one_byte_partial_response_is_an_error(void)
{
    unsigned idx;

    setup();
    start_normal();
    for (idx = 3U; idx <= 10U; idx++)
    {
        vb_fault_t f = { 0, -1, 16, 0, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };

        f.byte_index = (int)idx;
        CHECK(vb_add_fault(&f) >= 0);
    }
    vb_run_for_us(MS(30));
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED), 0UL);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U);
    return 0;
}

/* RV-F3-13. LIN_DRV_GetTransmitStatus counts down while a response is sent: n + 1 - k, as the bench's driver model does (vbus.c). The responder's RespB
   (2 data bytes) is polled at every 100 us of its transmission; the port is right for it. For RespA (8 data bytes) the port reports 0 throughout: its test
   is `n < 8U`, which excludes the 8-byte response (n = 8). The core never calls the function, so nothing the bench sees depends on it; the second scenario
   (strict expected failure, SC_XFAIL: it fails on the port today) shows the deviation, and mutant C23 (`n <= 8U`) is what makes it pass. */
static int transmit_status_counts_down(unsigned id, unsigned n_data)
{
    unsigned long polls = 0UL;
    unsigned long seen_remaining = 0UL;
    unsigned long t;

    setup();
    start_normal();
    for (t = 0UL; t < 60000UL; t += 100UL)
    {
        uint8_t rem = 0xEEU;
        const linp_inst_t *p = blk(HW1);

        vb_run_for_us(100UL);
        if ((lin_lld_get_state(LI1) == LIN_NODE_STATE_SEND_DATA) && (p->n == n_data) && (p->id == id))
        {
            CHECK_EQ((unsigned long)LIN_DRV_GetTransmitStatus(HW1, &rem), 0UL);
            CHECK_EQ(rem, (unsigned long)(p->n + 1U - p->k));     /* what the bench's model reports */
            polls++;
            if (rem != 0U)
            {
                seen_remaining++;
            }
        }
    }
    CHECK(polls >= 4UL);
    CHECK(seen_remaining >= 1UL);
    return 0;
}

static int transmit_status_counts_down_2_bytes(void)
{
    return transmit_status_counts_down(17U, 2U);
}

static int transmit_status_counts_down_8_bytes(void)
{
    return transmit_status_counts_down(16U, 8U);
}






/* RV-F3-16. A timeout counter is armed when the core decides, and only ticks AFTER that count against it. When the CPU leg is held off over a response and the
   decision is made late, the ticks the engine counted before it (replayed afterwards) are older than the arming and must not run the counter down
   (linp_cpu.c: replay_tick - arm_tick > 0). The tick backlog is replayed up to LINP_TICK_REPLAY_MAX ticks; with `replay_tick + arm_tick` instead (random mutant
   R008) the counter of an 8-byte response (14 ticks) runs out during the replay although the response is complete on the wire: a premature timeout, the
   response is lost and the status word reports an error. The CPU is held off from 11 ms to 15 ms: the PID of RespA (id 16) is handled after the hold-off. */
static int hold_off_over_a_response_does_not_time_it_out(void)
{
    setup();
    start_normal();
    vb_run_for_us(11000UL);
    sim_cpu_busy_until(vb_now_ns() + 4000000ULL);
    vb_run_for_us(MS(44));
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK_EQ(count_of(HW0, LIN_NO_EVENT), 0UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    return 0;
}

static const scenario_t scenarios[] = {
    { "counters_saturate", counters_saturate, 0U },
    { "rx_event_carries_all_eight_bytes", rx_event_carries_all_eight_bytes, 0U },
    { "stale_decision_does_not_transmit", stale_decision_does_not_transmit, 0U },
    { "tick_backlog_is_counted", tick_backlog_is_counted, 0U },
    { "hold_off_over_a_response_does_not_time_it_out", hold_off_over_a_response_does_not_time_it_out, 0U },
    { "lone_break_restarts_idle", lone_break_restarts_idle, 0U },
    { "lone_byte_restarts_idle", lone_byte_restarts_idle, 0U },
    { "break_in_rx_without_bytes_is_no_short_response", break_in_rx_without_bytes_is_no_short_response, 0U },
    { "bit_error_without_echo_in_the_pid", bit_error_without_echo_in_the_pid, 0U },
    { "bit_error_without_echo_in_a_response_byte", bit_error_without_echo_in_a_response_byte, 0U },
    { "framing_error_in_the_pid", framing_error_in_the_pid, 0U },
    { "sleep_drops_the_events_in_the_ring", sleep_drops_the_events_in_the_ring, 0U },
    { "node_is_idle_after_a_response_timeout", node_is_idle_after_a_response_timeout, 0U },
    { "no_short_response_after_a_timeout", no_short_response_after_a_timeout, 0U },
    { "one_byte_partial_response_is_an_error", one_byte_partial_response_is_an_error, 0U },
    { "transmit_status_counts_down_2_bytes", transmit_status_counts_down_2_bytes, 0U },
    { "transmit_status_counts_down_8_bytes", transmit_status_counts_down_8_bytes, 0U },        /* fixed (RV-F-07; was SC_XFAIL) */
};

int main(int argc, char **argv)
{
    (void)frame_is;
    return run_main(argc, argv, scenarios, (unsigned)(sizeof(scenarios) / sizeof(scenarios[0])));
}
