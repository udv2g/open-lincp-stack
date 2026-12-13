/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * bench_pair.c - a commander (LI0, node Cmdr) and a responder (LI1, node Resp) generated from one LDF, on one virtual
 * LIN bus, running the unmodified upstream core and lowlevel/lin.c over the driver model in vbus.c. A scripted node
 * stands in for the third LDF node "Spare". Each scenario runs in its own process (clean global state).
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

#ifndef IDLE_MS
#define IDLE_MS 5000UL
#endif

#ifdef LIN_CORE_PATCH_COMMANDER_FLAG_AFTER_DATA
#define SC_NEEDS_FLAG_AFTER_DATA 0U
#else
#define SC_NEEDS_FLAG_AFTER_DATA SC_XFAIL
#endif
#ifdef LIN_CORE_PATCH_DRIVER_EVENT_GUARDS
#define SC_NEEDS_EVENT_GUARDS 0U
#else
#define SC_NEEDS_EVENT_GUARDS SC_XFAIL
#endif
#ifdef LIN_CORE_PATCH_SLEEP_AND_IDLE
#define SC_NEEDS_SLEEP_AND_IDLE 0U
#else
#define SC_NEEDS_SLEEP_AND_IDLE SC_XFAIL
#endif
#ifdef LIN_CORE_PATCH_COMMANDER_BUS_ACTIVITY
#define SC_NEEDS_BUS_ACTIVITY 0U
#else
#define SC_NEEDS_BUS_ACTIVITY SC_XFAIL
#endif
#ifdef LIN_CORE_PATCH_IDLE_THROUGH_TIMEOUTS
#define SC_NEEDS_IDLE_THROUGH 0U
#else
#define SC_NEEDS_IDLE_THROUGH SC_XFAIL
#endif
#define ERR_BIT 0x0001U

/* Normal schedule: frame ids, response bytes expected on the wire, start offsets in ms within a 62 ms cycle */
static const l_u8 IDS[6] = { 1U, 16U, 2U, 40U, 17U, 59U };
static const unsigned long OFFS_MS[6] = { 2UL, 12UL, 22UL, 32UL, 44UL, 54UL };
static const l_u8 *WIRE[6] = { W_CMDA, W_RESPA, W_CMDB, W_SPAREA, W_RESPB, W_CMDC };
static const unsigned WLEN[6] = { 9U, 9U, 4U, 2U, 3U, 5U };
#define CYCLE_MS 62UL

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

static void setup_notick(void)
{
    static const l_u8 spare[1] = { 0xF7U }; /* SpareStatus = 5 at bit 2; the bits no signal covers are recessive (1), LP-5.7 */

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_responder(0U, 40U, spare, 1U);
    publish();
}

static void setup(void)
{
    setup_notick();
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

static void no_driver_errors(unsigned hw)
{
    CHECK_EQ(count_of(hw, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_READBACK_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_PID_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_SYNC_ERROR), 0UL);
    CHECK_EQ(count_of(hw, LIN_FRAME_ERROR), 0UL);
}

/* T_wake on the bench model (LP-8.5): 100 ms plus one schedule cycle. On hardware it is TEVstart, 1.0 s. */
#define T_WAKE_MS (100UL + CYCLE_MS)

/* The node 'hw' was asleep and the commander has started a schedule (frame 'frames_before' is the first one after the sleep). Require
   that the node woke on that first break and that frames flow again within T_wake of it. Do NOT assert what became of
   the first header itself: the standard lets a woken node lose it or take it, and a real stack may do either. */
static void wake_on_first_break_and_flow(unsigned hw, unsigned long frames_before, unsigned long rx_before)
{
    const vb_frame_t *f;
    vb_time_t break_end;
    unsigned long used_us;
    unsigned long guard = 0UL;

    while ((vb_frame_count(0U) <= frames_before) && (guard < 300UL))
    {
        vb_run_for_us(1000UL);
        guard++;
    }
    f = vb_frame(0U, frames_before);
    CHECK(f != NULL);
    if (f == NULL)
    {
        return;
    }
    break_end = f->break_start_ns + (14ULL * VB_BIT_NS);
    CHECK_EQ(count_of(hw, LIN_WAKEUP_SIGNAL), 1UL);
    CHECK(vb_events(hw)->last_ns[LIN_WAKEUP_SIGNAL] == break_end); /* on the first break, not a later one */
    used_us = (unsigned long)((vb_now_ns() - break_end) / 1000ULL);
    if (used_us < MS(T_WAKE_MS))
    {
        vb_run_for_us(MS(T_WAKE_MS) - used_us);
    }
    CHECK(count_of(hw, LIN_RX_COMPLETED) > rx_before); /* frames flow within T_wake of the break */
    printf("  info: first header after the wake-up break was %s (the bench's setting: %s)\n",
           (count_of(hw, LIN_PID_OK) > 0UL) ? "seen" : "not seen", (vb_first_header_after_wake() == VB_FIRST_HEADER_LOST) ? "lost" : "processed");
}

static int asleep(l_ifc_handle ifc)
{
    return lin_lld_get_state(ifc) == LIN_NODE_STATE_SLEEP_MODE;
}

/* run until the next frame appears on the bus (its break is delivered), at most 'limit_us' */
static int run_until_frame(unsigned long frames_before, unsigned long limit_us)
{
    unsigned long used = 0UL;

    while ((vb_frame_count(0U) <= frames_before) && (used < limit_us))
    {
        vb_run_for_us(100UL);
        used += 100UL;
    }
    return vb_frame_count(0U) > frames_before;
}

/* ---- scenarios ----------------------------------------------------------------------------------------------- */
static int session(void)
{
    unsigned long n;
    unsigned long k;
    unsigned long tx0 = 0UL;
    unsigned long rx0 = 0UL;
    unsigned long tx1 = 0UL;
    unsigned long rx1 = 0UL;
    l_u16 st0;
    l_u16 st1;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    n = vb_frame_count(0U);
    CHECK(n >= 28UL);
    for (k = 0UL; k < n; k++)
    {
        unsigned idx = (unsigned)(k % 6UL);
        const vb_frame_t *f = vb_frame(0U, k);
        unsigned long start_ms = (CYCLE_MS * (k / 6UL)) + OFFS_MS[idx];

        CHECK(f != NULL);
        if (f == NULL)
        {
            continue;
        }
        if (f->break_start_ns != (vb_time_t)start_ms * 1000000ULL)
        {
            printf("  frame %lu starts at %llu ns, expected %lu ms\n", k, f->break_start_ns, start_ms);
            failures++;
        }
        CHECK(frame_is(0U, k, IDS[idx], WIRE[idx], WLEN[idx]));
        if ((idx == 0U) || (idx == 2U) || (idx == 5U))
        {
            tx0++;
            rx1++;
        }
        else
        {
            rx0++;
            if ((idx == 1U) || (idx == 4U))
            {
                tx1++;
            }
        }
    }
    /* what each side holds now */
    CHECK(l_bool_rd_LI1_CmdFlag() == 1);
    CHECK_EQ(l_u8_rd_LI1_CmdNibble(), 0xCUL);
    CHECK_EQ(l_u8_rd_LI1_CmdByte_CmdA(), 0x3CUL);
    CHECK_EQ(l_u8_rd_LI1_CmdByte_CmdC(), 0x3CUL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0xCAFEUL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0x7E1FUL);
    CHECK(l_bool_rd_LI0_RespError() == 1);
    CHECK(l_bool_rd_LI0_RespFlag_RespA() == 0);
    CHECK(l_bool_rd_LI0_RespFlag_RespB() == 0);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespA(), 0x77UL);
    CHECK_EQ(l_u8_rd_LI0_RespMirror_RespB(), 0x77UL);
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 5UL);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK(l_flg_tst_LI0_SpareA_flag());
    CHECK(l_flg_tst_LI0_CmdA_flag());
    CHECK(l_flg_tst_LI1_RespA_flag());
    l_flg_clr_LI1_CmdA_flag();
    CHECK(!l_flg_tst_LI1_CmdA_flag());
    /* driver events: every header decoded by both, no errors, completions match the schedule */
    no_driver_errors(HW0);
    no_driver_errors(HW1);
    CHECK_EQ(count_of(HW0, LIN_PID_OK), n);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), n);
    CHECK(count_of(HW0, LIN_TX_COMPLETED) >= tx0 - 1UL);
    CHECK(count_of(HW0, LIN_RX_COMPLETED) >= rx0 - 2UL);
    CHECK(count_of(HW1, LIN_TX_COMPLETED) >= tx1 - 1UL);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) >= rx1 - 1UL);
    /* status words: transfers succeeded, no error, nobody went to sleep */
    st0 = l_ifc_read_status(LI0);
    st1 = l_ifc_read_status(LI1);
    CHECK((st0 & ERR_BIT) == 0U);
    CHECK((st1 & ERR_BIT) == 0U);
    CHECK((st0 & SUCCESSFULL_TRANSFER) != 0U);
    CHECK((st1 & SUCCESSFULL_TRANSFER) != 0U);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int header_parity_error(void)
{
    vb_fault_t f = { 0, -1, 16, 1, 0x40U, 0xFFU, 0, 1U << HW1, 1 };

    setup();
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(26)); /* the first RespA slot starts at 12 ms */
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 1UL);
    CHECK_EQ(count_of(HW0, LIN_PID_ERROR), 0UL);
    CHECK(frame_is(0U, 1UL, 16U, W_RESPA, 0U)); /* a responder that sees bad parity does not answer: no response bytes */
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);  /* nothing arrived: the LDF's initial value */
    CHECK(!l_flg_tst_LI0_RespA_flag());
    vb_run_for_us(MS(80)); /* the next RespA is answered normally */
    CHECK(frame_is(0U, 7UL, 16U, W_RESPA, 9U));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 1UL);
    return 0;
}

static int checksum_error_rx(void)
{
    vb_fault_t f = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };

    setup();
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(26));
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 1UL);
    CHECK_EQ(count_of(HW1, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL); /* data of a frame with a bad checksum is discarded */
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0xBEEFUL);
    CHECK(!l_flg_tst_LI0_RespA_flag());
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U); /* and the status says so */
    vb_run_for_us(MS(80));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    return 0;
}

static int readback_error_tx(void)
{
    /* a bit error on the wire in data byte 4 of RespA, seen by everybody including the transmitter */
    vb_fault_t f = { 0, -1, 16, 6, 0x08U, 0xFFU, 0, 0xFFFFFFFFU, 1 };
    const vb_frame_t *fr;

    setup();
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(30));
    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);
    fr = vb_frame(0U, 1UL);
    CHECK(fr != NULL);
    if (fr != NULL)
    {
        CHECK_EQ(fr->nbytes, 5UL); /* the transmitter stopped at the bad byte */
    }
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL); /* a truncated frame is not delivered */
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(80));
    CHECK(frame_is(0U, 7UL, 16U, W_RESPA, 9U));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);
    return 0;
}

static int truncated_response(void)
{
    /* the checksum byte never reaches the commander */
    vb_fault_t f = { 0, -1, 16, 10, 0U, 0xFFU, 1, 1U << HW0, 1 };

    setup();
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(30));
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) != 0U); /* the receive timeout reports the short response */
    {
        /* T:partial_response_error (LP-11.4c): the error comes no earlier than T_Response_Maximum (1.4 * 10 * 9 bits) after the
           response started, i.e. after the PID, and well inside the slot */
        vb_time_t start = vb_frame(0U, 1UL)->break_start_ns + (34ULL * VB_BIT_NS);
        vb_time_t err = vb_events(HW0)->last_ns[LIN_NO_EVENT];

        CHECK(err >= start + (126ULL * VB_BIT_NS));
        CHECK(err < start + 10000000ULL);
    }
    vb_run_for_us(MS(80));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    return 0;
}

static int no_response_characterization(void)
{
    /* CHARACTERISATION of the open core, not a requirement: a response that never starts raises no driver event, so
       the commander reports no error. */
    setup();
    start_normal();
    vb_set_mute(HW1, 1);
    vb_run_for_us(MS(150));
    CHECK(frame_is(0U, 1UL, 16U, W_RESPA, 0U));
    CHECK(frame_is(0U, 4UL, 17U, W_RESPB, 0U));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);
    CHECK_EQ(l_u16_rd_LI0_RespWord(), 0xBEEFUL);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0xCAFEUL); /* a mute node still listens */
    vb_set_mute(HW1, 0);
    vb_run_for_us(MS(130));
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);
    return 0;
}

static int break_lost(void)
{
    vb_fault_t f = { 0, 2, -1, -1, 0U, 0xFFU, 0, 0xFFFFFFFFU, 1 };
    unsigned long n;

    setup();
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(100));
    n = vb_frame_count(0U);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL); /* the commander notices its own break did not happen */
    CHECK_EQ(count_of(HW1, LIN_PID_OK), n - 1UL);
    CHECK(frame_is(0U, 2UL, 0xFFU, W_CMDB, 0U)); /* no id seen on the wire */
    CHECK(frame_is(0U, 3UL, 40U, W_SPAREA, 2U)); /* the schedule goes on */
    CHECK_EQ(vb_frame(0U, 3UL)->break_start_ns, 32000000ULL);
    return 0;
}

static int sleep_and_wake(void)
{
    const vb_frame_t *fr;
    unsigned long n;
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_flg_clr_LI1_CmdA_flag();
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        fr = vb_frame(0U, i);
        if ((fr != NULL) && (fr->id == 60U))
        {
            found++;
            CHECK(frame_is(0U, i, 60U, W_GTS, 9U));
        }
    }
    CHECK_EQ(found, 1UL);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK((l_ifc_read_status(LI1) & GO_TO_SLEEP_SET) != 0U);
    vb_run_for_us(MS(200));
    CHECK_EQ(vb_frame_count(0U), n); /* the NULL schedule sends nothing */
    /* the responder wakes the bus; both nodes are awake afterwards */
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(5));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    /* the commander resumes: the first schedule entries arrive again */
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(100));
    CHECK(vb_frame_count(0U) > n + 6UL);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

static int wake_by_break(void)
{
    /* T:wake_by_break (LP-8.5): the commander keeps sending headers to a sleeping responder. The responder wakes on the first
       break and frames flow within T_wake; the header that woke it may be processed or lost: both are allowed and neither is asserted
       (run under both settings of the bench's first-header switch, see docs/BENCH.md). */
    unsigned long frames_before;
    unsigned long rx_before;

    setup();
    start_normal();
    vb_run_for_us(MS(20));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U); /* what the responder application does before sleeping */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    frames_before = vb_frame_count(0U);
    rx_before = count_of(HW1, LIN_RX_COMPLETED);
    wake_on_first_break_and_flow(HW1, frames_before, rx_before);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(l_flg_tst_LI1_CmdA_flag()); /* a CmdA frame came through within T_wake whichever way the first header went */
    return 0;
}

/* LP-8.3, V-19 (revision 7, RV-B-09): the standard measures the idle window from the LAST TRANSITION of the bus signal, and its conformance test is
   strict at both ends: 4 s < t < 10 s (ISO 17987-6 PT-CT 64). The core measures from its own restart, when the driver reports an event. The two
   scenarios that check the window therefore take the model's last transition as their origin: they put one complete frame on the bus and read
   vb_last_transition_ns(), the end of the last byte the model has put on the wire. The model reports every byte to the node at its end (LP-11.9: a port
   raises an event for every byte it receives while the node is idle), so on this driver the core restarts at the transition and the sleep falls
   (n*U, (n+1)*U] after it, plus the 50 us of the polling below. Three kinds of last frame, each at every phase the caller gives:
     0  a frame the node takes part in: the header of its own id 16, which it answers (8 data bytes and the checksum);
     1  a frame of another node, one data byte: id 40, answered by the scripted node of setup();
     2  a frame of another node, eight data bytes: id 50, answered by the scripted node of this scenario.
   Kinds 1 and 2 are the response bytes of a frame the core answered IGNORE for: without the idle-byte events of the model (RV-F-29) the core's
   last event was the PID, up to about 5 ms before the end of the frame, and a node at 4000 ms slept before 4 s from the last transition.
   A UART byte's last edge is up to a stop bit earlier than the model's origin: the model's origin makes the upper end of the check a little stricter
   and the lower end a little less strict than the standard's; the two configurations built for the ends (4000 and 9999 ms at 500 us) have 0 and 0.5 ms
   of margin, the stop bit is 0.052 ms. */
#define IDLE_KINDS 3L
#define IDLE_FRAME_OWN_ID 16U
#define IDLE_FRAME_FOREIGN1_ID 40U
#define IDLE_FRAME_FOREIGN8_ID 50U

static vb_time_t last_transition_after_a_frame(long kind)
{
    static const l_u8 data8[8] = { 0x11U, 0x22U, 0x33U, 0x44U, 0x55U, 0x66U, 0x77U, 0x88U };

    if (kind == 0L)
    {
        vb_script_frame(0U, 0UL, IDLE_FRAME_OWN_ID, NULL, 0U);       /* the header only: the node answers it, a complete frame */
    }
    else if (kind == 1L)
    {
        vb_script_frame(0U, 0UL, IDLE_FRAME_FOREIGN1_ID, NULL, 0U);  /* the header only: the scripted responder of setup() answers it */
    }
    else
    {
        vb_script_frame(0U, 0UL, IDLE_FRAME_FOREIGN8_ID, data8, 8U); /* header and an eight-byte response, both from the script */
    }
    vb_run_for_us(MS(12UL));                              /* the longest of the three lasts about 7 ms */
    CHECK(vb_frame_count(0U) == 1UL);
    CHECK(vb_last_transition_ns(0U) > 0ULL);
    CHECK(vb_last_transition_ns(0U) < vb_now_ns());
    return vb_last_transition_ns(0U);
}

/* advance the model to the instant 'target' (ns of virtual time) */
static void run_until_ns(vb_time_t target)
{
    CHECK(target >= vb_now_ns());
    vb_run_for_us((unsigned long)((target - vb_now_ns()) / 1000ULL));
}

/* run the model until the responder (LI1) is asleep, looking every 50 us, for at most 11 s after 'origin'; returns the time from 'origin' to the instant
   the node was seen asleep (0 if it did not sleep: the callers check the value) */
static vb_time_t sleep_after_ns(vb_time_t origin)
{
    while (!asleep(LI1) && (vb_now_ns() - origin < 11000000000ULL))
    {
        vb_run_for_us(50UL);
    }
    return asleep(LI1) ? (vb_now_ns() - origin) : 0ULL;
}

static int responder_idle_sleep_5s(void)
{
    /* T:responder_idle_sleep_5s (LP-8.3): a responder sleeps after 5 s without bus activity (config default), counted from the last transition of the
       model's bus: awake 4900 ms after it, asleep 5100 ms after it, and strictly inside 4 s < t < 10 s; after a frame it takes part in and after a frame
       of another node with a one-byte and with an eight-byte response */
    long kind;
    vb_time_t origin;
    vb_time_t t;

    for (kind = 0L; kind < IDLE_KINDS; kind++)
    {
        setup();
        origin = last_transition_after_a_frame(kind);
        run_until_ns(origin + 4900000000ULL);                 /* the NULL schedule: no traffic */
        CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
        t = sleep_after_ns(origin);
        printf("  frame kind %ld: asleep %llu us after the last transition\n", kind, (unsigned long long)(t / 1000ULL));
        CHECK(t > 4000000000ULL);                             /* strict at both ends (PT-CT 64) */
        CHECK(t < 10000000000ULL);
        CHECK(t <= 5100000000ULL);
        CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
        CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE); /* the commander does not follow: its counter is the maximum */
    }
    return 0;
}

static int commander_no_idle_sleep(void)
{
    /* T:commander_no_idle_sleep (LP-8.4, gap G-9): a commander parked in the NULL schedule never goes to bus sleep by itself.
       The stock open core supervises every node and its counter tops out at 65535 ticks (32.8 s at 500 us), so there this is
       a strict expected failure; patches/0001-commander-no-idle-sleep.patch restricts the supervision to slaves. After the long
       park the commander must still start a schedule (LP-11.6). */
    setup();
    vb_run_for_us(MS(40000));
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE); /* the responder's own supervision is untouched (5 s) */
    start_normal();
    vb_run_for_us(MS(30));
    CHECK(vb_frame(0U, 0UL) != NULL); /* the first header after the park went out */
    return 0;
}

static int commander_header_from_sleep(void)
{
    /* T:commander_header_from_sleep (LP-11.6): a commander whose bus state is sleep still sends the next header, because the
       break wakes it and the bus. Two ways into sleep: the go-to-sleep schedule, and a long park in the NULL schedule (what the
       idle supervision does on a stock core; forced here so the scenario passes with and without patches/0001). */
    unsigned long n;
    unsigned long i;

    unsigned long rx_before;
    unsigned long wake0;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    n = vb_frame_count(0U);
    l_flg_clr_LI1_CmdA_flag();
    rx_before = count_of(HW1, LIN_RX_COMPLETED);
    l_sch_set(LI0, LI0_Normal, 0U);                    /* no l_ifc_wake_up: the break does it */
    wake_on_first_break_and_flow(HW1, n, rx_before);    /* the responder woke on the commander's first break; frames flow; first header not asserted */
    CHECK(frame_is(0U, n, 1U, W_CMDA, 9U));             /* the commander's own first frame is whole, response included (the sender never loses its header) */
    vb_run_for_us(MS(130));
    CHECK(vb_frame_count(0U) >= n + 12UL);              /* the schedule ran again, two full cycles */
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0xCAFEUL);
    for (i = n; i < vb_frame_count(0U); i++)           /* every header after the park is a whole, correct frame */
    {
        const vb_frame_t *f = vb_frame(0U, i);
        CHECK(f != NULL && f->id != 0xFFU);
    }
    /* a long park, then the commander is put to sleep the way the idle supervision would, then a schedule starts */
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(40000));
    CHECK(lin_lld_set_low_power_mode(LI0) == 0U);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_SLEEP_MODE);
    n = vb_frame_count(0U);
    wake0 = count_of(HW0, LIN_WAKEUP_SIGNAL);
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(50));
    CHECK_EQ(count_of(HW0, LIN_WAKEUP_SIGNAL), wake0 + 1UL);                         /* its own break woke the commander ... */
    CHECK(vb_frame(0U, n) != NULL);
    CHECK(frame_is(0U, n, 1U, W_CMDA, 9U));                                          /* a whole frame, the commander's response included */
    CHECK(vb_frame(0U, n) == NULL ||
          vb_events(HW0)->last_ns[LIN_WAKEUP_SIGNAL] == vb_frame(0U, n)->break_start_ns + (14ULL * VB_BIT_NS)); /* ... on the first one */
    CHECK(vb_frame_count(0U) >= n + 4UL);
    CHECK(lin_lld_get_state(LI0) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK(vb_frame(0U, n) != NULL);
    CHECK(vb_frame(0U, n) == NULL || vb_frame(0U, n)->id == 1U); /* the first header after the park is Fast's first slot */
    return 0;
}

static int wake_pulse_thresholds(void)
{
    /* T:wake_pulse_thresholds (LP-8.5; parameter 0: the pulse length in us). A dominant pulse on a sleeping bus: 250 us to 5 ms
       MUST wake a node (ISO 17987-2 5.3.1 generation range); shorter than 150 us SHOULD NOT (5.3.2: detection needs more than 150 us);
       in between and above 5 ms the bench only reports what the model does. After any pulse the bus must still work: the commander
       starts a schedule and frames flow at the responder within T_wake (an unwoken node is woken by the first break). */
    unsigned long len = (unsigned long)bench_arg(0, 250);
    unsigned long rx_before;
    unsigned long frames_before;
    vb_time_t edge;
    int woke;

    setup();
    start_normal();
    vb_run_for_us(MS(20));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));                           /* the frame in flight ends; the bus is quiet */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_SLEEP_MODE);
    edge = vb_now_ns() + 1000000ULL + ((vb_time_t)len * 1000ULL);
    vb_inject_pulse(0U, 1000UL, len);
    vb_run_for_us(1000UL + len + MS(5));
    woke = (lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), woke ? 1UL : 0UL);
    if (woke)
    {
        CHECK(vb_events(HW1)->last_ns[LIN_WAKEUP_SIGNAL] == edge); /* at the rising edge */
        CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    }
    if ((len >= 250UL) && (len <= 5000UL))
    {
        CHECK(woke);
    }
    else if (len < 150UL)
    {
        CHECK(!woke);                                 /* SHOULD NOT: asserted on the bench, whose model is ours */
    }
    else
    {
        printf("  info: a %lu us pulse %s the sleeping node (%s)\n", len, woke ? "woke" : "did not wake",
               (len > 5000UL) ? "longer than the standard's 5 ms: not a conformance question" : "150..250 us band: not required either way");
    }
    CHECK_EQ(count_of(HW0, LIN_WAKEUP_SIGNAL), 0UL);   /* the awake commander ignores a pulse */
    frames_before = vb_frame_count(0U);
    rx_before = count_of(HW1, LIN_RX_COMPLETED);
    start_normal();
    vb_run_for_us(MS(T_WAKE_MS));
    CHECK(vb_frame_count(0U) > frames_before);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx_before);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    return 0;
}

static int model_first_header_switch(void)
{
    /* The bench model itself, not a requirement on the core: the first-header switch does what it says in both settings, so that
       running wake_by_break and commander_header_from_sleep under both settings really exercises both paths. */
    unsigned long breaks_before;
    unsigned long rx_before;
    unsigned long frames_before;
    unsigned long guard = 0UL;
    int processed;

    setup();                                          /* vb_reset reads VB_FIRST_HEADER */
    processed = (vb_first_header_after_wake() == VB_FIRST_HEADER_PROCESSED);
    start_normal();
    vb_run_for_us(MS(20));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(40));
    l_flg_clr_LI1_CmdA_flag();
    breaks_before = count_of(HW1, LIN_RECV_BREAK_FIELD_OK);
    rx_before = count_of(HW1, LIN_RX_COMPLETED);
    frames_before = vb_frame_count(0U);
    start_normal();                                   /* its first slot is CmdA (id 1) */
    while ((vb_frame_count(0U) <= frames_before) && (guard < 300UL))
    {
        vb_run_for_us(1000UL);
        guard++;
    }
    vb_run_for_us(MS(8));                             /* the header and the response end */
    CHECK_EQ(vb_frame(0U, frames_before)->id, 1UL);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), 1UL);
    CHECK_EQ(count_of(HW1, LIN_RECV_BREAK_FIELD_OK) - breaks_before, processed ? 1UL : 0UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED) - rx_before, processed ? 1UL : 0UL);
    CHECK_EQ(l_flg_tst_LI1_CmdA_flag() ? 1UL : 0UL, processed ? 1UL : 0UL);
    CHECK(lin_lld_get_state(LI1) != LIN_NODE_STATE_SLEEP_MODE);
    vb_run_for_us(MS(70));                            /* the next CmdA comes through either way */
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

static int response_error_set_clear(void)
{
    /* T:response_error_set_clear (LP-7.2) - EXPECTED TO FAIL on track A (gap G-1, accepted deviation): after an error in
       a frame the responder received, the next frame carrying response_error has it set; after that frame has been sent
       without error, the next one has it cleared. */
    vb_fault_t f = { 0, 0, 1, 10, 0x01U, 0xFFU, 0, 1U << HW1, 1 }; /* the first CmdA reaches LI1 with a bad checksum */

    setup();
    l_bool_wr_LI1_RespError(0);
    start_normal();
    vb_add_fault(&f);
    vb_run_for_us(MS(25));
    CHECK_EQ(count_of(HW1, LIN_CHECKSUM_ERROR), 1UL);
    CHECK(vb_frame(0U, 1UL) != NULL);
    CHECK((vb_frame(0U, 1UL)->bytes[0] & 0x02U) != 0U);   /* RespError set in the next RespA */
    vb_run_for_us(MS(70));
    CHECK((vb_frame(0U, 7UL)->bytes[0] & 0x02U) == 0U);   /* and cleared in the one after */
    return 0;
}

static int id61_ignored(void)
{
    /* T:id61_ignored (LP-4.2, C6): ids 61..63 are not used; headers for them are decoded and ignored, no frame is
       received, nobody sleeps, nothing is flagged */
    static const l_u8 d[8] = { 0U, 1U, 2U, 3U, 4U, 5U, 6U, 7U };

    setup();
    vb_script_frame(0U, 1000UL, 61U, d, 8U);
    vb_script_frame(0U, 12000UL, 62U, d, 8U);
    vb_script_frame(0U, 24000UL, 63U, d, 8U);
    vb_run_for_us(MS(45));
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 3UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW1, LIN_TX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW0, LIN_RX_COMPLETED), 0UL);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK((l_ifc_read_status(LI1) & (GO_TO_SLEEP_SET | ERR_BIT)) == 0U);
    no_driver_errors(HW1);
    return 0;
}

static int checksum_vectors(void)
{
    /* T:checksum_classic_enhanced (LP-2.4): the vectors of spec/model.md section 3 against the driver model's checksum
       (which selects the classic form for ids 60 and 61) */
    static const l_u8 data[4] = { 0x4AU, 0x55U, 0x93U, 0xE5U };
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    CHECK_EQ(LIN_MakeChecksumByte(data, 4U, 0x3CU), 0xE6UL);  /* classic */
    CHECK_EQ(LIN_MakeChecksumByte(data, 4U, 0xCFU), 0x17UL);  /* enhanced, id 0x0F */
    CHECK_EQ(LIN_MakeChecksumByte(gts, 8U, 0x3CU), 0x00UL);   /* the go-to-sleep command */
    return 0;
}

static int parity_vectors(void)
{
    /* T:frame_pid_table against the port's LIN_ProcessParity (LP-2.3, the table of spec/model.md section 3): make (typeAction 0) turns an
       id into the PID, check (CHECK_PARITY) turns a PID back into the id, or 0xFF when either parity bit is wrong. */
    static const l_u8 ID[11] = { 0x00U, 0x01U, 0x02U, 0x03U, 0x0FU, 0x10U, 0x3BU, 0x3CU, 0x3DU, 0x3EU, 0x3FU };
    static const l_u8 PID[11] = { 0x80U, 0xC1U, 0x42U, 0x03U, 0xCFU, 0x50U, 0xFBU, 0x3CU, 0x7DU, 0xFEU, 0xBFU };
    unsigned i;
    unsigned id;

    for (i = 0U; i < 11U; i++)
    {
        CHECK_EQ(LIN_ProcessParity(ID[i], 0U), (unsigned long)PID[i]);
        CHECK_EQ(LIN_ProcessParity(PID[i], CHECK_PARITY), (unsigned long)ID[i]);
        CHECK_EQ(LIN_ProcessParity((l_u8)(PID[i] ^ 0x40U), CHECK_PARITY), 0xFFUL);   /* P0 wrong */
        CHECK_EQ(LIN_ProcessParity((l_u8)(PID[i] ^ 0x80U), CHECK_PARITY), 0xFFUL);   /* P1 wrong */
    }
    for (id = 0U; id < 64U; id++)                                                 /* every id round-trips */
    {
        CHECK_EQ(LIN_ProcessParity(LIN_ProcessParity((l_u8)id, 0U), CHECK_PARITY), (unsigned long)id);
    }
    return 0;
}

static int timeout_phase(void)
{
    /* T:timeout_phase_sweep (LP-11.4a): a nominal response with idle bits before it (parameter 1: 0, 4 or 8 bits) is
       received without a timeout at every phase of the timer tick (parameter 0: 0..499 us). Run by the test driver with
       many parameter values. */
    long phase_us = bench_arg(0, 0);
    long space = bench_arg(1, 4);

    setup();
    vb_set_timer_phase_ns((vb_time_t)(phase_us + 1L) * 1000ULL);
    vb_set_response_space_bits((unsigned)space);
    start_normal();
    vb_run_for_us(MS(130));
    CHECK_EQ(count_of(HW0, LIN_NO_EVENT), 0UL);
    CHECK_EQ(count_of(HW1, LIN_NO_EVENT), 0UL);
    no_driver_errors(HW0);
    no_driver_errors(HW1);
    CHECK_EQ(l_u8_rd_LI0_SpareStatus(), 5UL);     /* the one-byte response: the shortest timeout margin */
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0x123UL);  /* an eight-byte response */
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0xCAFEUL);
    CHECK((l_ifc_read_status(LI0) & ERR_BIT) == 0U);
    CHECK((l_ifc_read_status(LI1) & ERR_BIT) == 0U);
    return 0;
}

static int schedule_switch_at_slot_start(void)
{
    /* T:schedule_switch_at_slot_start (LP-3.3): a new schedule becomes active at the next slot start and never interrupts
       a frame in progress; entry n > 1 starts from that entry. Frames are looked up by start time. */
    const vb_frame_t *f;

    setup();
    start_normal();
    vb_run_for_us(MS(17)); /* RespA (12 ms) is on the bus */
    l_sch_set(LI0, LI0_Fast, 0U);
    vb_run_for_us(MS(48)); /* to 65 ms: CmdA is on the bus since 62 ms */
    l_sch_set(LI0, LI0_Normal, 4U); /* from entry 4: SpareA */
    vb_run_for_us(MS(45));
    {
        static const unsigned long at_ms[] = { 2UL, 12UL, 22UL, 32UL, 42UL, 52UL, 62UL, 72UL, 84UL, 94UL, 104UL };
        static const l_u8 id[] = { 1U, 16U, 1U, 16U, 1U, 16U, 1U, 40U, 17U, 59U, 1U };
        unsigned i;

        CHECK_EQ(vb_frame_count(0U), 11UL);
        for (i = 0U; i < 11U; i++)
        {
            f = vb_frame(0U, (unsigned long)i);
            CHECK(f != NULL);
            if (f != NULL)
            {
                CHECK_EQ(f->break_start_ns, (unsigned long long)at_ms[i] * 1000000ULL);
                CHECK_EQ(f->id, id[i]);
            }
        }
    }
    CHECK(frame_is(0U, 1UL, 16U, W_RESPA, 9U)); /* the RespA in progress when Fast was selected was not cut short */
    return 0;
}

static int null_schedule(void)
{
    /* T:null_and_sleep_schedules (LP-3.4): LIN_NULL_SCHEDULE sends no headers; GOTO_SLEEP_SCHEDULE is tested in sleep_and_wake */
    unsigned long n;

    setup();
    start_normal();
    vb_run_for_us(MS(40));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(20));
    n = vb_frame_count(0U);
    vb_run_for_us(MS(200));
    CHECK_EQ(vb_frame_count(0U), n);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    return 0;
}

static int signal_write_in_progress(void)
{
    /* T:signal_atomic_rw, the response half (LP-5.2): while a signal is being written the core answers with the previous
       bytes (the mechanism lin_cfg_sig_wr uses: g_lin_frame_updating_flag_tbl + g_buffer_backup_data). The read half and
       a real preemption need threads or hardware (Phase 5). */
    setup();
    start_normal();
    g_lin_frame_updating_flag_tbl[BL_LI1_RespA_HANDLE] = 0x08U;            /* byte 3 of RespA is being rewritten */
    g_buffer_backup_data[3] = 0x1FU;                                        /* its previous value (RespWord = 0x7E1F) */
    g_lin_frame_data_buffer[BL_LI1_RespA_OFFSET + 3U] = 0xEEU;              /* the half-written byte */
    vb_run_for_us(MS(22));
    CHECK_EQ((l_u8)vb_frame(0U, 1UL)->bytes[3], 0x1FUL);
    g_lin_frame_updating_flag_tbl[BL_LI1_RespA_HANDLE] = 0U;                /* write finished */
    g_lin_frame_data_buffer[BL_LI1_RespA_OFFSET + 3U] = 0x1FU;
    return 0;
}

static int port_return_zero(void)
{
    /* T:port_return_zero (LP-11.1): success is 0 at the seam */
    setup();
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(lin_lld_int_disable(LI0) == 0U);
    CHECK(lin_lld_int_enable(LI0) == 0U);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    CHECK(lin_lld_tx_wake_up(LI1) == 0U);
    return 0;
}

static int frame_times(void)
{
    /* an 8-byte frame is 34 header bits + response space + 10 * 9 bits; it must fit its slot with room to spare */
    const vb_frame_t *f;
    vb_time_t bit_ns = VB_BIT_NS;
    vb_time_t frame_ns = (34ULL + VB_RESPONSE_SPACE_BITS + 90ULL) * bit_ns;

    setup();
    start_normal();
    vb_run_for_us(MS(70));
    f = vb_frame(0U, 1UL);
    CHECK(f != NULL);
    CHECK(frame_ns < 9100000ULL);       /* below 1.4 * nominal at 19.2 kbit/s */
    CHECK(frame_ns < 10000000ULL);      /* inside the 10 ms slot */
    CHECK_EQ(vb_frame_count(0U), 7UL);  /* no header was skipped for a busy bus */
    return 0;
}

/* ---- RV-D2-01..06 ------------------------------------------------------------------------------------------------ */
static int busy_bus_no_idle_sleep(void)
{
    /* RV-D2-01 (A12): bus activity re-arms a responder's idle count; thirty seconds of ordinary traffic and it never sleeps (LP-8.3) */
    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30000));
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), 0UL);
    CHECK(!asleep(LI1));
    CHECK(vb_frame_count(0U) > 2800UL);
    return 0;
}

static int flag_survives_a_later_error(void)
{
    /* RV-D2-03 (A41): a frame flag is cleared only by the application (LP-6.1): a later frame with an error leaves a set flag set */
    vb_fault_t f = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK(vb_add_fault(&f) >= 0);                        /* the next RespA reaches the commander with a bad checksum */
    vb_run_for_us(MS(60));
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 1UL);
    CHECK(l_flg_tst_LI0_RespA_flag());                   /* still set: nobody cleared it */
    return 0;
}

static int commander_signal_write_in_progress(void)
{
    /* RV-D2-04 (A60, LP-5.2): the commander's response is never half of a new value: while a signal write is in progress (its frame's
       updating flag set) the response carries the backup of the previous value */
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
        CHECK_EQ((unsigned long)vb_frame(0U, 0UL)->bytes[3], 0x11UL);
    }
    g_lin_frame_updating_flag_tbl[BL_LI0_CmdA_HANDLE] = 0U;
    return 0;
}

static int lost_sync_byte_returns_to_idle(void)
{
    /* RV-D2-06 (A07): a header that lost its sync byte at one node leaves that node's header state by the core's frame timeout, so it can
       still go to sleep by inactivity (LP-8.3) */
    vb_fault_t f = { 0, 0, -1, 0, 0U, 0xFFU, 1, 1U << HW1, 1 };            /* frame 0, sync byte, never arrives at LI1 */

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(3));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);                              /* no further break: only the node's own timeout can help */
    vb_run_for_us(MS(30));
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(IDLE_MS + 1000UL));
    CHECK(asleep(LI1));
    return 0;
}

static int a_lost_sync_of_another_header_costs_the_commander_no_slot(void)
{
    /* RV-LC-40, RV-LC-38: after a break, the next byte a node receives is the sync field, whatever its place in the frame. Another node's header at 20 ms, between the
       commander's slots, loses its sync byte at every node (the PID still arrives): each node takes the PID as the sync field, reports a sync error and is idle again, so
       the commander's next slot (CmdB, 22 ms) and the one after it go out. The model used to wait for the frame's byte 0 for ever: the commander stayed in its header
       state, refused every header after it, and its schedule ran on with no slot on the bus (for good at U = 1 ms; at 0.5 ms until the core's frame timeout). */
    vb_fault_t drop_sync = { 0, 2, -1, 0, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };   /* frame 2 (the other node's header): its sync, at every node */
    static const l_u8 ids[5] = { 1U, 16U, 55U, 2U, 40U };                    /* CmdA (2 ms), RespA (12 ms), the other header (20 ms), CmdB (22 ms), SpareA (32 ms) */
    unsigned long n;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(20));                                                   /* CmdA and RespA are over */
    CHECK_EQ(vb_frame_count(0U), 2UL);
    CHECK(vb_add_fault(&drop_sync) >= 0);
    vb_script_frame(0U, 0UL, 55U, NULL, 0U);                                  /* from 20 ms to 21.8 ms */
    vb_run_for_us(MS(25));
    CHECK_EQ(count_of(HW0, LIN_SYNC_ERROR), 1UL);                             /* the PID, taken as the sync field */
    CHECK_EQ(count_of(HW1, LIN_SYNC_ERROR), 1UL);
    CHECK(vb_frame_count(0U) >= 5UL);
    for (n = 0UL; (n < 5UL) && (n < vb_frame_count(0U)); n++)
    {
        printf("  frame %lu: id %u at %llu us\n", n, (unsigned)vb_frame(0U, n)->id, (unsigned long long)(vb_frame(0U, n)->break_start_ns / 1000ULL));
        if (n != 2UL)
        {
            CHECK_EQ((unsigned long)vb_frame(0U, n)->id, (unsigned long)ids[n]);
        }
    }
    if (vb_frame_count(0U) >= 5UL)
    {
        CHECK(vb_frame(0U, 3UL)->break_start_ns < 23000000ULL);                  /* CmdB in its own slot at 22 ms */
    }
    return 0;
}

/* ---- RV-D2-07..13: the model checks itself, the core's tables, the status word --------------------------------------- */
static int two_publishers_arbitration(void)
{
    /* RV-D2-07 (C22): two nodes answering one header: the wire is the AND of both (dominant wins) and the node that lost a bit reads back a
       wrong byte and stops (LP-2.6) */
    static const l_u8 other[8] = { 0x01U, 0xFFU, 0x0FU, 0xF0U, 0x55U, 0xAAU, 0x01U, 0x80U };
    const vb_frame_t *fr;
    l_u8 mine;

    setup();
    vb_script_responder(0U, 16U, other, 8U);
    l_sch_set(LI0, LI0_Normal, 0U);
    mine = g_lin_frame_data_buffer[BL_LI1_RespA_OFFSET];
    vb_run_for_us(MS(30));
    fr = vb_frame(0U, 1UL);
    CHECK(fr != NULL);
    if (fr != NULL)
    {
        CHECK_EQ(fr->id, 16UL);
        CHECK(fr->nbytes >= 1U);
        CHECK(((mine & other[0]) != mine) && ((mine & other[0]) != other[0]));
        CHECK_EQ(fr->bytes[0], (unsigned long)(mine & other[0]));
    }
    CHECK(count_of(HW1, LIN_READBACK_ERROR) >= 1UL);
    return 0;
}

static int fault_for_one_listener_only(void)
{
    /* RV-D2-07 (C04): a fault that only one node sees does not touch the other (listener mask) */
    vb_fault_t f = { 0, -1, 16, 1, 0x40U, 0xFFU, 0, 1U << HW1, 1 };

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(26));
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 0UL);
    CHECK_EQ(count_of(HW0, LIN_PID_ERROR), 0UL);
    return 0;
}

static int fault_slots(void)
{
    /* RV-D2-13: the 33rd fault is not silently dropped: vb_add_fault says so, and a fault can be asked how often it hit */
    vb_fault_t f = { 0, -1, 16, 9, 0x00U, 0xFFU, 0, 0xFFFFFFFFU, 100000 };
    vb_fault_t g = { 0, -1, 1, 1, 0x00U, 0xFFU, 0, 0xFFFFFFFFU, 1 };
    int i;
    int first;

    setup();
    first = vb_add_fault(&g);
    CHECK(first >= 0);
    for (i = 1; i < (int)VB_MAX_FAULTS; i++)
    {
        CHECK(vb_add_fault(&f) >= 0);
    }
    CHECK_EQ(vb_add_fault(&f) < 0 ? 1UL : 0UL, 1UL);                         /* the 33rd: refused */
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(30));
    CHECK(vb_fault_hits(first) >= 1UL);                                     /* g (no change to the byte) hit the PID of CmdA at both nodes */
    CHECK_EQ(vb_fault_hits(-1), 0UL);
    return 0;
}

static int sch_tick_return_value(void)
{
    /* RV-D2-08 (A53, LP-3.6, LIN 7.2.4.1): l_sch_tick returns the number of the next schedule entry if the next call starts that entry's
       frame, else 0. Normal: slots of 5, 5, 5, 6, 5, 5 ticks */
    static const unsigned want[] = { 0U, 0U, 0U, 0U, 2U, 0U, 0U, 0U, 0U, 3U, 0U, 0U, 0U, 0U, 4U };
    unsigned i;

    setup_notick();                                      /* no driver tick: this test calls l_sch_tick itself */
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

static int status_word_bits(void)
{
    /* RV-D2-10 (A55, A65, A37, A38; LP-7.4 optional): the bit positions of LIN 2.2A 7.2.5.8 and the read-and-clear: error 0, transfer 1,
       overrun 2, go-to-sleep 3, bus activity 4, last PID 8..15. The responder reads CmdA (a reception) and then publishes RespA (a transmission):
       the transfer bit and the PID are checked after each, separately, and bus activity goes away in silence. */
    vb_fault_t f = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };
    l_u16 st;

    setup();
    (void)l_ifc_read_status(LI1);
    (void)l_ifc_read_status(LI0);
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(11800UL);                              /* CmdA (id 1) has been received by the responder */
    st = l_ifc_read_status(LI1);
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);            /* a reception completed */
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    CHECK((st & ERROR_IN_RESPONSE) == 0U);
    CHECK_EQ((unsigned long)(st >> 8), 0xC1UL);          /* the last PID processed: id 1 is PID 0xC1 */
    CHECK_EQ((unsigned long)(l_ifc_read_status(LI1) & (SUCCESSFULL_TRANSFER | ERROR_IN_RESPONSE | OVERRUN)), 0UL);   /* the read cleared it */
    vb_run_for_us(8200UL);                               /* RespA (id 16) has been transmitted by the responder */
    st = l_ifc_read_status(LI1);
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);            /* a transmission completed */
    CHECK_EQ((unsigned long)(st >> 8), 0x50UL);          /* id 16 is PID 0x50 */
    st = l_ifc_read_status(LI0);                         /* the commander: its status is updated at the tick */
    CHECK((st & SUCCESSFULL_TRANSFER) != 0U);
    CHECK((st & ERROR_IN_RESPONSE) == 0U);
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(80));
    st = l_ifc_read_status(LI0);
    CHECK((st & ERROR_IN_RESPONSE) != 0U);               /* the checksum error of the next RespA */
    CHECK((st & OVERRUN) != 0U);                         /* many frames since the previous read */
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    (void)l_ifc_read_status(LI1);
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI1) & BUS_ACTIVITY_SET) == 0U);   /* silence: no bus activity */
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    st = l_ifc_read_status(LI0);
    CHECK((st & GO_TO_SLEEP_SET) != 0U);
    CHECK((l_ifc_read_status(LI1) & GO_TO_SLEEP_SET) != 0U);
    return 0;
}

/* ======================================================================================================================
 * the commander's bus-activity bit (RV-D1-08, patch 0006): LIN 2.2A 7.2.5.8 bit 4 is set if the node has detected bus activity (2.6.3: a
 * transition between recessive and dominant) and the word is read-reset. A commander updates its word at l_sch_tick only.
 * ====================================================================================================================== */
static void park_and_clear(void)
{
    /* some traffic, then the NULL schedule from the next entry point on; the word is read (cleared) after the last frame has settled */
    start_normal();
    vb_run_for_us(MS(80));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI0);
}

static int commander_silent_bus_no_activity(void)
{
    /* T:commander_silent_bus_no_activity (LP-7.4, LIN 2.2A 7.2.5.8, RV-D1-08, patch 0006): after a read, a commander parked in the NULL schedule on a
       silent bus keeps bit 4 clear on every later read, and nothing else is set in the word either (the last PID stays: it is not a flag). */
    unsigned i;
    unsigned long frames;
    l_u16 st;

    setup();
    park_and_clear();
    frames = vb_frame_count(0U);
    for (i = 0U; i < 3U; i++)
    {
        vb_run_for_us(MS(500));
        st = l_ifc_read_status(LI0);
        printf("  read %u after 500 ms of silence in NULL: 0x%04X (bus activity %s)\n", i + 1U, (unsigned)st, ((st & BUS_ACTIVITY_SET) != 0U) ? "SET" : "clear");
        CHECK((st & BUS_ACTIVITY_SET) == 0U);
        CHECK_EQ((unsigned long)(st & 0x00FFU), 0UL);
    }
    CHECK_EQ(vb_frame_count(0U), frames);                  /* nothing was on the bus */
    return 0;
}

static int commander_header_is_activity(void)
{
    /* T:commander_header_is_activity (patch 0006): a tick that sends a header has produced bus activity: bit 4 is set at that tick, whatever the bus
       does afterwards. With the commander's transmitter muted (the model's dead transceiver: the driver accepts the header, nothing reaches the bus)
       no driver event can follow, so the bit can only come from the header the tick issued. */
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    vb_set_mute(HW0, 1);
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(LIN_LI0_TIME_BASE_US);                   /* the countdown ran out in the park: the first slot starts at the next tick */
    st = l_ifc_read_status(LI0);
    printf("  status after the tick that issued the first header (muted): 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    vb_set_mute(HW0, 0);
    vb_run_for_us(MS(130));                                /* and with the transmitter on: a full cycle of frames, the bit is set after it */
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);
    return 0;
}

static int commander_foreign_traffic_is_activity(void)
{
    /* T:commander_foreign_traffic_is_activity (patch 0006): what a parked commander sees from other nodes is activity, as it was: another node's
       header with the responder's answer, a lone break (a driver event without a frame), and nothing else; the bit is gone after the read. */
    unsigned long frames;
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    frames = vb_frame_count(0U);
    vb_script_frame(0U, 2000UL, 16U, NULL, 0U);           /* another commander's header for RespA, the responder answers it */
    vb_run_for_us(MS(25));
    CHECK_EQ(vb_frame_count(0U), frames + 1UL);
    st = l_ifc_read_status(LI0);
    printf("  status after another node's header and the responder's answer: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    vb_run_for_us(MS(200));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    vb_inject_event(HW0, LIN_RECV_BREAK_FIELD_OK, 0U, 0, 0U);   /* a break the driver reports, no frame behind it */
    vb_run_for_us(MS(5));
    st = l_ifc_read_status(LI0);
    printf("  status after a lone break event: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    vb_run_for_us(MS(200));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

static int commander_wake_pulse_is_activity(void)
{
    /* T:commander_wake_pulse_is_activity (patch 0006): the commander's own wake-up pulse is a transition on the bus: bit 4 is set at the next tick,
       and gone after the read in the silence that follows. */
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    l_ifc_wake_up(LI0);
    vb_run_for_us(MS(5));
    st = l_ifc_read_status(LI0);
    printf("  status after the commander's own wake-up pulse: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);
    vb_run_for_us(MS(200));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

static int commander_timeout_is_not_activity(void)
{
    /* T:commander_timeout_is_not_activity (patch 0006): the driver's LIN_NO_EVENT with the timeout flag (the timer service reporting that a response
       did not come) says that nothing happened: it is the absence of activity, not activity. A parked commander that gets one keeps bit 4 clear;
       a break, in the same place, sets it. */
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    vb_inject_event(HW0, LIN_NO_EVENT, 0U, 1, 0U);
    vb_run_for_us(MS(10));
    st = l_ifc_read_status(LI0);
    printf("  status after a response timeout report: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    vb_inject_event(HW0, LIN_RECV_BREAK_FIELD_OK, 0U, 0, 0U);
    vb_run_for_us(MS(10));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);
    return 0;
}

static int init_clears_commander_activity_flag(void)
{
    /* T:init_clears_commander_activity_flag (patch 0006, RV-D2-15): l_ifc_init clears the commander's "driver event since the last tick" flag. An event
       that no tick has taken yet is on record when the application re-initialises the interface; on the silent bus that follows, the first tick of the
       re-initialised commander must not report bus activity (LIN 2.2A 7.2.5.8). Part A shows that the injected event does count as activity when a tick
       takes it, so that part B is not vacuous. On a core without patch 0006 the bit is set at every tick, so this scenario fails there for that reason,
       not because of the flag: what pins the clearing line itself is a mutation of that line (tests/review/repro_RV-D2-15.py). */
    l_u16 st;

    setup();
    park_and_clear();
    vb_run_for_us(MS(100));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) == 0U);
    vb_inject_event(HW0, LIN_RX_OVERRUN, 0U, 0, 0U);       /* part A: a driver event the application never sees ... */
    vb_run_for_us(MS(5));
    st = l_ifc_read_status(LI0);
    printf("  status after an injected driver event and a tick: 0x%04X\n", (unsigned)st);
    CHECK((st & BUS_ACTIVITY_SET) != 0U);                  /* ... is bus activity at the next tick */
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI0);
    vb_inject_event(HW0, LIN_RX_OVERRUN, 0U, 0, 0U);       /* part B: after the last tick, the flag is set and no tick has taken it */
    CHECK(l_ifc_init(LI0) == 0);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    (void)l_ifc_read_status(LI0);                          /* the word is sticky until read: clear what the traffic before left in it */
    vb_run_for_us(MS(5));
    st = l_ifc_read_status(LI0);
    printf("  status 5 ms after the re-initialisation, silent bus: 0x%04X (bit 4 %s)\n", (unsigned)st, ((st & BUS_ACTIVITY_SET) != 0U) ? "SET" : "clear");
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    return 0;
}

static int responder_activity_is_not_commander_activity(void)
{
    /* T:commander_bus_activity (patch 0006, LIN 2.2A 7.2.5.8: bit 4 of the status word is bus activity on THIS interface's bus). The patch keeps the commander's record of
       "a driver event or my own wake-up pulse since the last tick" in the commander's own block, and every scenario above puts the commander and the responder of the same
       core on one bus. Here the responder is on a bus of its own and the commander's bus is silent (NULL schedule): the responder's driver events, and its own wake-up pulse, are
       the responder's business and must not show as activity on the commander's interface. */
    l_u16 st;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 1U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    (void)l_ifc_read_status(LI0);                          /* the word is sticky until read: clear what the start left in it */
    vb_inject_event(HW1, LIN_RX_OVERRUN, 0U, 0, 0U);       /* a driver event of the responder; nothing is on the commander's bus */
    vb_run_for_us(MS(10));
    st = l_ifc_read_status(LI0);
    printf("  commander status after a responder's driver event: 0x%04X (bit 4 %s)\n", (unsigned)st, ((st & BUS_ACTIVITY_SET) != 0U) ? "SET" : "clear");
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    l_ifc_wake_up(LI1);                                    /* the responder's own wake-up pulse, on its own bus */
    vb_run_for_us(MS(10));
    st = l_ifc_read_status(LI0);
    printf("  commander status after the responder's own wake-up pulse: 0x%04X (bit 4 %s)\n", (unsigned)st, ((st & BUS_ACTIVITY_SET) != 0U) ? "SET" : "clear");
    CHECK((st & BUS_ACTIVITY_SET) == 0U);
    vb_inject_event(HW0, LIN_RX_OVERRUN, 0U, 0, 0U);       /* control: the commander's own driver event is activity on its bus, so the check can fail */
    vb_run_for_us(MS(5));
    CHECK((l_ifc_read_status(LI0) & BUS_ACTIVITY_SET) != 0U);
    return 0;
}

static void trace_phase(const char *name, unsigned long ms, unsigned *n)
{
    /* one line per schedule tick period: the commander's status word read at the end of it (a read clears it) */
    unsigned long t;
    unsigned long per = LIN_LI0_TIME_BASE_US;

    printf("# phase %s\n", name);
    for (t = 0UL; t + per <= ms * 1000UL; t += per)
    {
        vb_run_for_us(per);
        printf("W %u 0x%04X\n", *n, (unsigned)l_ifc_read_status(LI0));
        (*n)++;
    }
}

static int commander_status_trace(void)
{
    /* T:commander_status_trace (patch 0006: "nothing else about the word changes"): the commander's status word after every tick over a mixed
       run (silence, normal schedule, a checksum error, go-to-sleep, wake-up, NULL again). tests/test_bench.py builds this scenario on the stock core and
       on the patched core and compares the two traces with bit 4 masked out: they are identical; bit 4 is set on every line of the stock trace
       and only where there was activity on the patched one. */
    vb_fault_t f = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };
    unsigned n = 0U;

    setup();
    trace_phase("null-silence", 40UL, &n);
    start_normal();
    trace_phase("normal", 150UL, &n);
    CHECK(vb_add_fault(&f) >= 0);
    trace_phase("normal-with-a-checksum-error", 80UL, &n);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    trace_phase("null-after-traffic", 60UL, &n);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    trace_phase("goto-sleep", 40UL, &n);
    trace_phase("asleep-silence", 100UL, &n);
    l_ifc_wake_up(LI0);
    trace_phase("wake-up", 20UL, &n);
    start_normal();
    trace_phase("normal-again", 90UL, &n);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    trace_phase("null-again", 120UL, &n);
    return 0;
}

static int table_properties(void)
{
    /* RV-D2-11: properties of the generated tables that no frame on the bus shows: initial values of subscribed signals, flag offsets inside the
       flag buffer, the baud rate of both interfaces, the length of the go-to-sleep slot (the smallest slot valid for 8 bytes: 5 declared 2 ms bases) */
    unsigned i;
    unsigned ifc;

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
    for (ifc = 0U; ifc < LIN_NUM_OF_IFCS; ifc++)
    {
        const lin_protocol_user_config_t *c = &g_lin_protocol_user_cfg_array[ifc];

        CHECK_EQ(c->lin_user_config_ptr->baudRate, 19200UL);
        for (i = 0U; i < c->number_of_configurable_frames; i++)
        {
            const lin_frame_t *fr = &c->frame_tbl_ptr[c->frame_start + i];

            CHECK((unsigned long)fr->flag_offset + fr->flag_size <= LIN_FLAG_BUF_SIZE);
            CHECK(((unsigned long)fr->frm_offset + fr->frm_len <= LIN_FRAME_BUF_SIZE) || (fr->frm_type == LIN_FRM_DIAG));
        }
    }
    {
        const lin_protocol_user_config_t *c = &g_lin_protocol_user_cfg_array[0];
        const lin_schedule_t *gts = &c->schedule_tbl[c->schedule_start + 1U];

        CHECK(gts->sch_tbl_type == LIN_SCH_TBL_GO_TO_SLEEP);
        CHECK_EQ(gts->num_slots, 1UL);
        CHECK_EQ(gts->ptr_sch_data_ptr[0].delay_integer, 5UL);
        CHECK_EQ(gts->ptr_sch_data_ptr[0].tl_queue_data[0], 0UL);
        CHECK_EQ(gts->ptr_sch_data_ptr[0].tl_queue_data[1], 0xFFUL);
    }
    return 0;
}

static int status_and_events_from_the_model(void)
{
    /* RV-D1-10 and RV-D2-13: the model emits the UART events a real driver does (framing error, receive overrun, a response cut short by the next
       header, sync OK, baud rate adjusted) and the core reacts as the profile says (LP-7.1, 7.3): the error bit, no frame flag, the next frame fine */
    vb_fault_t framing = { 0, -1, 16, 4, 0x00U, 0xFFU, VB_FAULT_FRAMING, 1U << HW0, 1 };
    vb_fault_t overrun = { 0, -1, 1, 5, 0x00U, 0xFFU, VB_FAULT_OVERRUN, 1U << HW1, 1 };
    l_u16 st;
    unsigned long sync_before;

    setup();
    vb_set_baudrate_adjusted_events(1);
    (void)l_ifc_read_status(LI0);
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(24));                               /* CmdA and RespA are done, the commander's flag has appeared at a tick */
    CHECK(l_flg_tst_LI0_RespA_flag());
    l_flg_clr_LI0_RespA_flag();
    CHECK(count_of(HW0, LIN_SYNC_OK) >= 1UL);
    CHECK_EQ(count_of(HW0, LIN_BAUDRATE_ADJUSTED), count_of(HW0, LIN_SYNC_OK));
    (void)l_ifc_read_status(LI0);
    CHECK(vb_add_fault(&framing) >= 0);
    vb_run_for_us(MS(60));                               /* the next RespA (at 74 ms): a framing error at byte 4 at the commander */
    CHECK_EQ(count_of(HW0, LIN_FRAME_ERROR), 1UL);
    st = l_ifc_read_status(LI0);
    CHECK((st & ERROR_IN_RESPONSE) != 0U);
    CHECK(l_flg_tst_LI0_RespA_flag() == 0);              /* an error frame sets no flag */
    vb_run_for_us(MS(62));
    CHECK(l_flg_tst_LI0_RespA_flag());                   /* and the frame after it is fine */
    CHECK(vb_add_fault(&overrun) >= 0);
    l_flg_clr_LI1_CmdA_flag();
    sync_before = count_of(HW1, LIN_SYNC_OK);
    vb_run_for_us(MS(62));                               /* CmdA at the responder loses byte 5 */
    CHECK_EQ(count_of(HW1, LIN_RX_OVERRUN), 1UL);
    CHECK(count_of(HW1, LIN_SYNC_OK) > sync_before);
    CHECK(l_flg_tst_LI1_CmdA_flag() == 0);               /* the frame was not taken */
    vb_run_for_us(MS(62));
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

static int response_cut_short_by_a_header(void)
{
    /* RV-D1-10: a new header while a response is only partly received: the node that was receiving it reports "last response too short"
       (ISO 17987-3 5.4.3.3); the error is recorded (LP-7.1) and the partial data never reaches a signal */
    setup();
    (void)l_ifc_read_status(LI0);
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK(run_until_frame(1UL, MS(30)));                  /* RespA's break is on the bus (about 12.7 ms): its response starts at about 14.5 ms */
    vb_script_frame(0U, 1800UL, 50U, NULL, 0U);           /* another node's break about 1.8 ms later: two response bytes have arrived */
    vb_run_for_us(MS(24));
    CHECK_EQ(count_of(HW0, LIN_LAST_RESPONSE_SHORT_ERROR), 1UL);
    CHECK((l_ifc_read_status(LI0) & ERROR_IN_RESPONSE) != 0U);
    CHECK(l_flg_tst_LI0_RespA_flag() == 0);
    CHECK_EQ(l_u16_rd_LI0_RespCount(), 0xABCUL);          /* still the LDF's initial value: no partial data was taken */
    return 0;
}

static int break_length_parameter(void)
{
    /* RV-D1-10: the break length is a model parameter; a longer break than the minimum is still a break: frames go through unchanged */
    unsigned long n;

    setup();
    vb_set_break_bits(20U);
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(130));
    n = vb_frame_count(0U);
    CHECK(n >= 12UL);
    CHECK(l_flg_tst_LI1_CmdA_flag());
    CHECK(l_flg_tst_LI0_RespA_flag());
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR) + count_of(HW1, LIN_CHECKSUM_ERROR), 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 0UL);
    return 0;
}

static int injected_events(void)
{
    /* RV-D1-10: events the model never produces on its own reach the core's handler as a driver would raise them: a framing error and a
       short response set the error bit, an overrun and a wake-up on an awake node change nothing but restart the idle count */
    l_u16 st;

    setup();
    (void)l_ifc_read_status(LI1);
    vb_inject_event(HW1, LIN_FRAME_ERROR, 1U, 0, 0U);
    st = l_ifc_read_status(LI1);
    CHECK((st & ERROR_IN_RESPONSE) != 0U);
    vb_inject_event(HW1, LIN_LAST_RESPONSE_SHORT_ERROR, 1U, 0, 0U);
    st = l_ifc_read_status(LI1);
    CHECK((st & ERROR_IN_RESPONSE) != 0U);
    vb_inject_event(HW1, LIN_RX_OVERRUN, 1U, 0, 0U);
    vb_inject_event(HW1, LIN_SYNC_ERROR, 0U, 0, 0U);
    vb_inject_event(HW1, LIN_WAKEUP_SIGNAL, 0U, 0, 0U);
    st = l_ifc_read_status(LI1);
    CHECK((st & ERROR_IN_RESPONSE) == 0U);
    CHECK(!asleep(LI1));
    return 0;
}

static int goto_sleep_api(void)
{
    /* l_ifc_goto_sleep(LI0) has the effect of selecting the go-to-sleep schedule (LP-8.2); on a responder it does nothing */
    unsigned long n;
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(100));
    l_ifc_goto_sleep(LI1);
    vb_run_for_us(MS(30));
    CHECK(!asleep(LI1));
    l_ifc_goto_sleep(LI0);
    vb_run_for_us(MS(100));
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        if ((vb_frame(0U, i) != NULL) && (vb_frame(0U, i)->id == 60U))
        {
            found++;
        }
    }
    CHECK_EQ(found, 1UL);
    CHECK(asleep(LI1));
    CHECK(asleep(LI0));
    return 0;
}

static int sch_set_edge_cases(void)
{
    /* LP-3.3, 3.4 (LIN 7.2.4.2): an entry beyond the last is ignored, entry 0 and 1 both start at the beginning, the running schedule selected
       again restarts, NULL parks, and l_sch_set on a responder does nothing */
    unsigned long n;

    setup();
    l_sch_set(LI0, LI0_Fast, 3U);                         /* Fast has 2 slots: entry 3 is beyond the last */
    vb_run_for_us(MS(40));
    CHECK_EQ(vb_frame_count(0U), 0UL);                    /* ignored: the commander is still parked in the NULL schedule */
    l_sch_set(LI0, LI0_Fast, 2U);                         /* entry 2: starts at RespA */
    vb_run_for_us(MS(10));
    CHECK(vb_frame(0U, 0UL) != NULL);
    if (vb_frame(0U, 0UL) != NULL)
    {
        CHECK_EQ(vb_frame(0U, 0UL)->id, 16UL);
    }
    l_sch_set(LI0, LI0_Fast, 1U);                         /* 1 = the beginning */
    vb_run_for_us(MS(60));
    n = vb_frame_count(0U);
    CHECK(n >= 4UL);
    l_sch_set(LI1, LI0_Fast, 0U);                         /* a responder: nothing happens */
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    n = vb_frame_count(0U);
    vb_run_for_us(MS(60));
    CHECK_EQ(vb_frame_count(0U), n);                      /* NULL: no more headers */
    return 0;
}

static int second_gts_to_sleeping_node(void)
{
    /* a second go-to-sleep command to a node that is already asleep: the first header after a wake-up break may be lost, so the node
       is asleep in the end under both settings of the model; one frame, one command */
    unsigned long i;
    unsigned long found = 0UL;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(50));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    CHECK(asleep(LI1));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    for (i = 0UL; i < vb_frame_count(0U); i++)
    {
        if ((vb_frame(0U, i) != NULL) && (vb_frame(0U, i)->id == 60U))
        {
            found++;
        }
    }
    CHECK_EQ(found, 2UL);
    CHECK(asleep(LI0));
    return 0;
}

/* ---- the requirements that need a patch (T:... of spec revision 4) ------------------------------------------------ */
static int flag_implies_data(void)
{
    /* T:flag_implies_data (LP-6.1, G-10, patch 0002). The application polls the commander's frame flag and then reads the signal, between
       l_sch_tick calls as an application's main loop does (its own state handling before l_sch_tick). Whenever the flag is set, the signal holds the
       value that frame carried. The responder's RespCount changes after every frame the commander has taken; parameters: the tick period (us)
       and the offset of the schedule start (us), so that the frame ends at every phase of the tick. */
    long period = bench_arg(0, 2000L);
    long offset = bench_arg(1, 0L);
    unsigned long seen = 0UL;
    unsigned long stale = 0UL;
    unsigned long k;

    setup_notick();
    vb_set_sch_tick(LI0, (unsigned long)period);
    vb_run_for_us((unsigned long)offset);
    l_u16_wr_LI1_RespCount(0x101U);
    l_sch_set(LI0, LI0_Normal, 0U);
    for (k = 0UL; k < 9000UL; k++)                       /* 900 ms in steps of 100 us: about 13 RespA frames */
    {
        vb_run_for_us(100UL);
        if (l_flg_tst_LI0_RespA_flag())
        {
            l_flg_clr_LI0_RespA_flag();
            seen++;
            if (l_u16_rd_LI0_RespCount() != (l_u16)(0x100UL + seen))
            {
                stale++;
            }
            l_u16_wr_LI1_RespCount((l_u16)(0x101UL + seen));    /* the next frame carries the next value */
        }
    }
    printf("  period %ld us, offset %ld us: %lu flags seen, %lu with the previous frame's data\n", period, offset, seen, stale);
    CHECK_EQ(stale, 0UL);
    CHECK(seen >= 10UL);
    return 0;
}

static int commander_sleeps_any_schedule(void)
{
    /* T:commander_sleeps_any_schedule (LP-8.2, G-14, patch 0005): the commander sleeps when its own go-to-sleep frame was transmitted
       successfully, whatever schedule the application selected while the frame was on the bus; responders sleep as before */
    unsigned long n0;
    vb_time_t t0;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(100));
    n0 = vb_frame_count(0U);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    CHECK(run_until_frame(n0, MS(100)));
    t0 = vb_frame(0U, n0)->break_start_ns;
    vb_run_for_us(3000UL);
    l_sch_set(LI0, LI0_Normal, 0U);                       /* the application changes its mind 3 ms into the frame */
    vb_run_for_us((unsigned long)((t0 + 8500000ULL - vb_now_ns()) / 1000ULL));
    CHECK_EQ(vb_frame(0U, n0)->id, 60UL);
    CHECK(vb_frame(0U, n0)->nbytes == 9U);
    CHECK(asleep(LI1));
    CHECK(asleep(LI0));
    return 0;
}

static int failed_gts_does_not_sleep_commander(void)
{
    /* a go-to-sleep frame that failed on the wire is not a completed command: the commander stays awake, the application may repeat it */
    vb_fault_t f = { 0, -1, 60, 10, 0x01U, 0xFFU, 0, 0xFFFFFFFFU, 1 }; /* the checksum byte is corrupted on the wire, for everyone */
    unsigned long n0;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(50));
    CHECK(vb_add_fault(&f) >= 0);
    n0 = vb_frame_count(0U);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    CHECK(run_until_frame(n0, MS(100)));
    vb_run_for_us(MS(40));
    CHECK(!asleep(LI0));
    CHECK(!asleep(LI1));
    CHECK(count_of(HW0, LIN_READBACK_ERROR) >= 1UL);
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);          /* the repeat, with no fault left */
    vb_run_for_us(MS(60));
    CHECK(asleep(LI0));
    CHECK(asleep(LI1));
    return 0;
}

static int own_wake_up_restarts_idle(void)
{
    /* T:own_wake_up_restarts_idle (LP-8.3, LP-11.9, G-13, patch 0005): after an application sleep the node's own wake-up pulse gives it a full
       idle count: it stays awake at least 4 s, and sleeps no later than the configured time plus one tick after the pulse */
    setup();
    vb_run_for_us(MS(IDLE_MS - 1000UL));                  /* silence: the idle count is nearly spent */
    CHECK(!asleep(LI1));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);         /* the application's own decision to sleep */
    vb_run_for_us(MS(100));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(IDLE_MS - 500UL));
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(1000));
    CHECK(asleep(LI1));
    return 0;
}

static int idle_restart_on_any_event(void)
{
    /* T:idle_restart_on_any_event (LP-8.3, G-13): every event restarts the idle count, including ones the core ignores and ones that name an id
       the node does not own, and a header of another node */
    static const lin_event_id_t evs[] = { LIN_RX_OVERRUN, LIN_SYNC_ERROR, LIN_PID_ERROR, LIN_FRAME_ERROR, LIN_WAKEUP_SIGNAL, LIN_RX_COMPLETED };
    unsigned k;

    for (k = 0U; k < sizeof(evs) / sizeof(evs[0]) + 1U; k++)
    {
        setup();
        vb_run_for_us(MS(IDLE_MS - 200UL));
        CHECK(!asleep(LI1));
        if (k < sizeof(evs) / sizeof(evs[0]))
        {
            vb_inject_event(HW1, evs[k], (evs[k] == LIN_RX_COMPLETED) ? 50U : 0xFFU, 0, 0U);
        }
        else
        {
            vb_script_frame(0U, 0UL, 50U, NULL, 0U);       /* a header for another node's frame: break, sync, PID */
        }
        vb_run_for_us(MS(IDLE_MS - 400UL));               /* the unrestarted count would have run out 200 ms in */
        if (asleep(LI1))
        {
            printf("  event %u did not restart the idle count\n", k);
        }
        CHECK(!asleep(LI1));
        vb_run_for_us(MS(1000));
        CHECK(asleep(LI1));
    }
    return 0;
}

static int responder_idle_sleep_window(void)
{
    /* T:responder_idle_sleep_window (LP-8.3, V-19, revision 7): from the last transition of the model's bus (the end of a complete frame: one the node
       takes part in, and another node's with a one-byte and with an eight-byte response) the node sleeps strictly inside 4 s < t < 10 s, after the
       configured time and at most one tick later, at every phase of the timer tick (parameter: the phase in us). Built for 4000, 5000 and 9999 ms at
       500 us: the two ends are accepted configurations that draw the generator's margin warning (0 and 0.5 ms of margin), 5000 ms draws none. */
    unsigned long phase = (unsigned long)bench_arg(0, 0L);
    unsigned long n_ticks = (IDLE_MS * 1000UL + TIME_OUT_UNIT_US - 1UL) / TIME_OUT_UNIT_US;
    vb_time_t limit_ns = ((vb_time_t)(n_ticks + 1UL) * TIME_OUT_UNIT_US + 200UL) * 1000ULL;
    long kind;
    vb_time_t origin;
    vb_time_t t;

    for (kind = 0L; kind < IDLE_KINDS; kind++)
    {
        setup();
        vb_set_timer_phase_ns((vb_time_t)phase * 1000ULL);
        origin = last_transition_after_a_frame(kind);
        t = sleep_after_ns(origin);
        printf("  idle_timeout_ms %lu, timer phase %lu us, frame kind %ld: asleep %llu us after the last transition\n", (unsigned long)IDLE_MS, phase,
               kind, (unsigned long long)(t / 1000ULL));
        CHECK(asleep(LI1));
        CHECK(t > 4000000000ULL);                                   /* LP-8.3, strict at both ends (ISO 17987-6 PT-CT 64) */
        CHECK(t < 10000000000ULL);
        CHECK(t >= (vb_time_t)IDLE_MS * 1000000ULL);                /* never before the configured time */
        CHECK(t <= limit_ns);                                       /* and at most one tick (and 0.2 ms) late */
    }
    return 0;
}

/* ---- patch 0008 (RV-B-14, gap G-20; LP-8.3, LP-11.9): the idle window after a header or a response that is cut off ----------------------------------------------
   A responder's idle count runs from the LAST EVENT the core was told of, whatever the core is doing: waiting for the rest of a header or of a response does not pause it, and
   the core's own response timeout (LIN_NO_EVENT with the timeout flag) does not restart it. Three frames, one scenario each, run at the timer phase given as the parameter (us):
     idle_window_complete      a complete frame the node answers (id 16): the control, which the stock core meets too
     idle_window_cut_header    a header cut off after its sync byte: the PID of id 16 never arrives (VB_FAULT_DROP at every listener; the model still puts it on the wire)
     idle_window_cut_response  a frame cut off after its third data byte: id 1 (CmdA, eight data bytes) with three data bytes, the checksum never arrives
   Origin of the standard's measure (ISO 17987-6 PT-CT 64.4 to 64.7: 4 s < t < 10 s from the last transition), the convention of tests/review/d2/idle_cut.c: the END OF THE LAST
   BYTE THE NODE RECEIVED. The dropped PID or checksum is still on the wire in the model, so vb_last_transition_ns() less one byte time (10 bit times) is used; that is up to one bit time
   (52 us) later than the last edge, so the time measured from it is a lower bound (the upper end of the check is lenient by at most that). The node's last event is the origin itself
   for the built-in driver model, which reports every byte at its end; a port reports activity once per tick that saw a byte, so its last event comes at a tick after the origin
   (vb_is_external), and (c) is measured from that event.
   Checks: (a) strictly less than 10 s from that origin, for every frame; (b) strictly more than 4 s from it, for every frame; (c) from the node's last EVENT (the latest event the model
   delivered to it, not counting the timer service's timeouts) never before the configured time and at most one tick (and 0.2 ms) later: the window V-19 relies on; (d) for the cut
   response the response timeout was reported once (LIN_NO_EVENT with the flag), so the scenario covers both mechanisms of the patch, for the cut header none was.
   The origin of the cut response is the end of the third data byte, and the node's last event is that byte: the model reports every byte of a response the node receives (LP-11.9,
   RV-B-15, fixed). Until then it reported none, the node's last event was the PID, 34 bit times (1.77 ms) before the end of the third data byte, and (b) was not asserted for this frame
   (the core's own response timeout, which restarted the count 2.9 ms after the origin, had hidden that until patch 0008). The line printed says how far from the origin the node's last
   event was. The same fix also made vb_last_transition_ns() the end of the last byte that was or will be put on the wire, not of the last one scheduled: id 1 is a frame the commander (LI0)
   publishes, so it starts its own eight-byte response next to the scripted one, and its read-back error at the dropped checksum cancels the rest, which had left the origin 2.6 ms late. */
#define IDLE_CUT_COMPLETE 0
#define IDLE_CUT_HEADER 1
#define IDLE_CUT_RESPONSE 2

static vb_time_t last_event_ns(unsigned hw)
{
    const vb_events_t *ev = vb_events(hw);
    vb_time_t last = ev->idle_byte_last_ns;
    unsigned k;

    for (k = 0U; k < 16U; k++)
    {
        if ((k != (unsigned)LIN_NO_EVENT) && (ev->last_ns[k] > last))      /* count[LIN_NO_EVENT] and last_ns[LIN_NO_EVENT] are the timer service's timeouts */
        {
            last = ev->last_ns[k];
        }
    }
    return last;
}

static int idle_window_after(int kind, unsigned long phase)
{
    static const l_u8 d3[3] = { 0x11U, 0x22U, 0x33U };
    vb_fault_t drop_pid = { 0, -1, 16, 1, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };   /* bus 0, id 16, byte 1 (the PID) never arrives */
    vb_fault_t drop_sum = { 0, -1, 1, 5, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };    /* id 1, byte 5 (the checksum after three data bytes) never arrives */
    unsigned long n_ticks = (IDLE_MS * 1000UL + TIME_OUT_UNIT_US - 1UL) / TIME_OUT_UNIT_US;
    vb_time_t limit_ns = ((vb_time_t)(n_ticks + 1UL) * TIME_OUT_UNIT_US + 200UL) * 1000ULL;
    vb_time_t origin;
    vb_time_t t_event;
    vb_time_t t;

    setup();
    vb_set_timer_phase_ns((vb_time_t)phase * 1000ULL);
    if (kind == IDLE_CUT_HEADER)
    {
        CHECK(vb_add_fault(&drop_pid) >= 0);
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);
    }
    else if (kind == IDLE_CUT_RESPONSE)
    {
        CHECK(vb_add_fault(&drop_sum) >= 0);
        vb_script_frame(0U, 1000UL, 1U, d3, 3U);
    }
    else
    {
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);                  /* the node's own frame, answered */
    }
    vb_run_for_us(MS(40UL));                                         /* the frame, or what is left of it, and the core's own timeouts are over */
    CHECK(vb_frame_count(0U) == 1UL);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    CHECK_EQ(count_of(HW1, LIN_NO_EVENT), (kind == IDLE_CUT_RESPONSE) ? 1UL : 0UL);     /* the response timeout, reported as the timer service does */
    origin = vb_last_transition_ns(0U);
    CHECK(origin > 0ULL);
    if (kind != IDLE_CUT_COMPLETE)
    {
        origin -= 10ULL * VB_BIT_NS;                                 /* the dropped PID or checksum is still on the wire: see above */
    }
    t_event = last_event_ns(HW1);
    t = sleep_after_ns(origin);
    printf("  idle_timeout_ms %lu, timer phase %lu us, kind %d (%s): asleep %llu us after the origin, %llu us after the node's last event (%lld us from the origin)\n",
           (unsigned long)IDLE_MS, phase, kind, (kind == IDLE_CUT_HEADER) ? "header cut after sync" : ((kind == IDLE_CUT_RESPONSE) ? "frame cut after 3 data bytes" : "complete frame"),
           (unsigned long long)(t / 1000ULL), (unsigned long long)(((origin + t) > t_event) ? ((origin + t) - t_event) / 1000ULL : 0ULL),
           ((long long)t_event - (long long)origin) / 1000LL);
    CHECK(asleep(LI1));
    if (!vb_is_external(HW1))
    {
        CHECK_EQ(t_event, origin);                                   /* the node's last event is the last byte it received (LP-11.9, RV-B-15), which the origin is the end of */
    }
    else
    {
        /* a port reports bus activity once per tick that saw a byte (LP-11.9; vb_is_external): its last event is the first tick after the interrupt that served the last byte it
           received, so never before the origin and at most one tick (and 0.2 ms) after the end of the last byte on the wire (a byte the node was not given included) */
        CHECK(t_event >= origin);
        CHECK(t_event <= vb_last_transition_ns(0U) + ((vb_time_t)TIME_OUT_UNIT_US + 200UL) * 1000ULL);
    }
    CHECK(t < 10000000000ULL);                                       /* (a) PT-CT 64: strict at the upper end */
    CHECK(t > 4000000000ULL);                                        /* (b) and at the lower end, for the cut response too (RV-B-15) */
    CHECK((origin + t) > t_event);
    CHECK(((origin + t) - t_event) >= (vb_time_t)IDLE_MS * 1000000ULL);  /* (c) never before the configured time from the node's last event */
    CHECK(((origin + t) - t_event) <= limit_ns);                     /* and at most one tick (and 0.2 ms) late: nothing the core does itself pauses or restarts the count */
    return 0;
}

static int idle_window_complete(void) { return idle_window_after(IDLE_CUT_COMPLETE, (unsigned long)bench_arg(0, 0L)); }
static int idle_window_cut_header(void) { return idle_window_after(IDLE_CUT_HEADER, (unsigned long)bench_arg(0, 0L)); }
static int idle_window_cut_response(void) { return idle_window_after(IDLE_CUT_RESPONSE, (unsigned long)bench_arg(0, 0L)); }

static int idle_timeout_event_is_not_activity(void)
{
    /* T:idle_timeout_event_is_not_activity (LP-8.3, LP-11.9, patch 0008, the timeout half): in the node state IDLE, where the count always ran, a response-timeout report (LIN_NO_EVENT with
       the timeout flag set: the timer service saying that a response did not come) does not restart the idle count, and LIN_NO_EVENT with the flag clear (the driver's report of a byte or
       an edge) does. Case 0: the timeout report 200 ms before the configured time, the node sleeps on time; case 1: the activity report, the count restarts. */
    unsigned k;

    for (k = 0U; k < 2U; k++)
    {
        setup();
        vb_run_for_us(MS(IDLE_MS - 200UL));
        CHECK(!asleep(LI1));
        vb_inject_event(HW1, LIN_NO_EVENT, 0xFFU, (k == 0U) ? 1 : 0, 0U);
        if (k == 0U)
        {
            vb_run_for_us(MS(300UL));
            if (!asleep(LI1))
            {
                printf("  a response-timeout report restarted the idle count\n");
            }
            CHECK(asleep(LI1));
        }
        else
        {
            vb_run_for_us(MS(IDLE_MS - 400UL));                       /* the unrestarted count would have run out 200 ms in */
            if (asleep(LI1))
            {
                printf("  an activity report did not restart the idle count\n");
            }
            CHECK(!asleep(LI1));
            vb_run_for_us(MS(1000UL));
            CHECK(asleep(LI1));
        }
    }
    return 0;
}

static int idle_count_runs_out_while_waiting(void)
{
    /* T:idle_count_runs_out_while_waiting (LP-8.3, patch 0008, requirement 3): the configured times cannot make the count run out while the core waits for the rest of a header (tens of ms against
       4 s), but the code must not misbehave if it does: the count stays at 0 (it does not wrap to 65535) and the node goes to sleep from IDLE only, at the first tick that finds it there, not from
       the waiting state. Forced here: the PID of id 16 never arrives (the node waits in RECV_PID for about 9 ms) and the count is set to 3 ticks once it waits. */
    vb_fault_t drop_pid = { 0, -1, 16, 1, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };
    vb_time_t t_idle = 0ULL;
    vb_time_t t_sleep = 0ULL;
    vb_time_t t_set;
    int counted_zero = 0;
    unsigned long guard = 0UL;

    setup();
    CHECK(vb_add_fault(&drop_pid) >= 0);
    vb_script_frame(0U, 1000UL, 16U, NULL, 0U);
    while ((lin_lld_get_state(LI1) != LIN_NODE_STATE_RECV_PID) && (guard < 200UL))
    {
        vb_run_for_us(50UL);
        guard++;
    }
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_RECV_PID);        /* the sync byte was taken, the PID never comes */
    vb_run_for_us(2000UL);                                            /* a port reports the bytes it has seen at its next tick: let that report arrive, it would restart the count set below */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_RECV_PID);
    g_lin_protocol_state_array[LI1].idle_timeout_cnt = 3U;
    t_set = vb_now_ns();
    while ((vb_now_ns() - t_set) < 30000000ULL)
    {
        const lin_node_state_t st = lin_lld_get_state(LI1);

        if ((st == LIN_NODE_STATE_IDLE) && (t_idle == 0ULL))
        {
            t_idle = vb_now_ns();
        }
        if ((st == LIN_NODE_STATE_SLEEP_MODE) && (t_sleep == 0ULL))
        {
            t_sleep = vb_now_ns();
        }
        if (((vb_now_ns() - t_set) > 5000000ULL) && (st == LIN_NODE_STATE_RECV_PID) && (g_lin_protocol_state_array[LI1].idle_timeout_cnt == 0U))
        {
            counted_zero = 1;                                         /* still waiting 5 ms on: the count ran out and stayed at 0 */
        }
        vb_run_for_us(50UL);
    }
    printf("  waiting ends (node in IDLE) %llu us after the count was set, asleep %llu us after it\n", (unsigned long long)((t_idle - t_set) / 1000ULL),
           (unsigned long long)((t_sleep - t_set) / 1000ULL));
    CHECK(counted_zero);                                              /* held at 0 while the node was not in IDLE: no wrap, no sleep from the waiting state */
    CHECK(t_idle != 0ULL);                                            /* the node came back to IDLE on its own timeout ... */
    CHECK(t_sleep >= t_idle);                                         /* ... and went to sleep from there, not before */
    CHECK((t_sleep - t_idle) <= ((vb_time_t)TIME_OUT_UNIT_US * 1000ULL + 100000ULL));   /* at the first tick that found it in IDLE */
    return 0;
}

/* T:rx_data_bytes_are_events (LP-11.9, RV-B-15): a port MUST raise an event for every byte it receives. The data bytes of a response the node receives reach the core as
   LIN_NO_EVENT with the timeout flag clear (counted in vb_events_t.idle_bytes, like the bytes received while idle), each at the end of its byte; the checksum has its own event
   (LIN_RX_COMPLETED), so one frame of eight data bytes is eight of them and the last is one byte time before the end-of-response event. The scenario puts the header of id 1 on the
   wire (CmdA, eight data bytes: the commander, LI0, publishes it and the node, LI1, subscribes to it; the response is LI0's) and counts what the node was given. count[LIN_NO_EVENT]
   stays 0: it keeps meaning the timer service's timeouts. Before RV-B-15 the model gave the node the end of the response only, and the core's response timeout (which restarted its idle
   count) hid it until patch 0008 stopped that (idle_window_cut_response). */
static int rx_data_bytes_are_events(void)
{
    const vb_events_t *ev;

    setup();
    ev = vb_events(HW1);
    vb_script_frame(0U, 1000UL, 1U, NULL, 0U);
    vb_run_for_us(MS(20UL));
    CHECK_EQ(vb_frame_count(0U), 1UL);
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 1UL);
    no_driver_errors(HW1);
    printf("  node events: %lu for the data bytes of one response, the last at %llu us, the end of the response at %llu us\n", ev->idle_bytes, (unsigned long long)(ev->idle_byte_last_ns / 1000ULL),
           (unsigned long long)(ev->last_ns[LIN_RX_COMPLETED] / 1000ULL));
    CHECK_EQ(ev->idle_bytes, 8UL);                                      /* one per data byte; the checksum has LIN_RX_COMPLETED */
    CHECK_EQ(count_of(HW1, LIN_NO_EVENT), 0UL);                         /* and none of them is a timer-service timeout */
    CHECK(ev->last_ns[LIN_RX_COMPLETED] > ev->idle_byte_last_ns);
    CHECK_EQ(ev->last_ns[LIN_RX_COMPLETED] - ev->idle_byte_last_ns, 10ULL * VB_BIT_NS);   /* the last data byte's event is one byte time before the checksum's */
    return 0;
}

static void responder_trace_phase(const char *name, unsigned long ms, unsigned *n)
{
    /* one line per timer tick: the responder's node state, its status word (read, so cleared), the number of driver events it has been given, and its idle count; the commander's word */
    unsigned long t;
    unsigned long events;
    unsigned k;
    const vb_events_t *ev = vb_events(HW1);

    printf("# phase %s\n", name);
    for (t = 0UL; t + TIME_OUT_UNIT_US <= ms * 1000UL; t += TIME_OUT_UNIT_US)
    {
        vb_run_for_us(TIME_OUT_UNIT_US);
        events = ev->idle_bytes;
        for (k = 0U; k < 16U; k++)
        {
            events += ev->count[k];
        }
        printf("R %u %d 0x%04X %lu 0x%04X C %u\n", *n, (int)lin_lld_get_state(LI1), (unsigned)l_ifc_read_status(LI1), events, (unsigned)l_ifc_read_status(LI0),
               (unsigned)g_lin_protocol_state_array[LI1].idle_timeout_cnt);
        (*n)++;
    }
}

static int responder_idle_trace(void)
{
    /* T:responder_idle_trace (patch 0008: "nothing else changes"): the responder's state, status word, event count and the commander's word at every timer tick over a mixed run: normal traffic,
       a header of another node cut off for the responder (its PID and the response after it lost at its listener), a frame it subscribes to cut off (a data byte lost), the NULL schedule. Shorter than the idle window, so no
       node sleeps. tests/test_bench.py (BenchResponderTrace) builds this scenario on a core with patches 0001 to 0007 and on the patched core and compares the traces without the last column (the
       idle count, which differs by design: it is not paused in the waiting states and a response timeout does not reload it, so on the patched core it is never above the other). */
    vb_fault_t cut_header = { 0, -1, 40, 1, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 };   /* id 40 (the spare node's), PID lost at the responder only ... */
    vb_fault_t cut_header_rest[2] = { { 0, -1, 40, 2, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 },      /* ... and its response too: a node takes the first byte it gets */
                                      { 0, -1, 40, 3, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 } };   /* after the sync as the PID, so a header is cut off only if no byte follows */
    vb_fault_t cut_response = { 0, -1, 1, 5, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 };  /* id 1 (CmdA), its fourth data byte lost at the responder only */
    unsigned n = 0U;

    setup();
    start_normal();
    responder_trace_phase("normal", 120UL, &n);
    CHECK(vb_add_fault(&cut_header) >= 0);
    CHECK(vb_add_fault(&cut_header_rest[0]) >= 0);
    CHECK(vb_add_fault(&cut_header_rest[1]) >= 0);
    responder_trace_phase("normal-header-cut", 130UL, &n);
    CHECK(vb_add_fault(&cut_response) >= 0);
    responder_trace_phase("normal-response-cut", 130UL, &n);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    responder_trace_phase("null", 60UL, &n);
    CHECK(!asleep(LI1));
    return 0;
}

static int sch_start_latency(void)
{
    /* T:sch_start_latency (LP-3.3, G-11, patch 0005): a schedule selected while the commander is parked starts within one T_act (the break of its
       first header): 0 after the NULL schedule, 1 after go-to-sleep, 2 after l_ifc_init (parameter: the case) */
    long which = bench_arg(0, 0L);
    unsigned long n;
    vb_time_t t_set;
    const vb_frame_t *f;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(100));
    if (which == 0L)
    {
        l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
        vb_run_for_us(MS(80));
    }
    else if (which == 1L)
    {
        l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
        vb_run_for_us(MS(80));
        CHECK(asleep(LI0));
    }
    else
    {
        vb_run_for_us(MS(3));                              /* mid-slot */
        CHECK(l_ifc_init(LI0) == 0);
        vb_run_for_us(MS(80));
    }
    n = vb_frame_count(0U);
    t_set = vb_now_ns();
    l_sch_set(LI0, LI0_Fast, 0U);
    CHECK(run_until_frame(n, MS(60)));
    f = vb_frame(0U, n);
    CHECK(f != NULL);
    if (f != NULL)
    {
        printf("  case %ld: the first header's break started %llu us after l_sch_set (T_act = %u us)\n", which,
               (unsigned long long)((f->break_start_ns - t_set) / 1000ULL), (unsigned)LIN_LI0_TIME_BASE_US);
        CHECK(f->break_start_ns >= t_set);
        CHECK(f->break_start_ns - t_set <= (vb_time_t)LIN_LI0_TIME_BASE_US * 1000ULL);
    }
    return 0;
}

static int null_then_schedule_waits_for_the_slot(void)
{
    /* LIN 7.2.4.2 (LP-3.3): a schedule selected while the slot in progress has not run out starts after that slot, also when the application went through the
       NULL schedule on the way: the new schedule's first header does not start before the end of the slot of the frame that is on the bus (a header sent
       over a frame would be refused by the driver and lost) */
    unsigned long n;
    vb_time_t slot_start;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(15));
    n = vb_frame_count(0U);
    CHECK(run_until_frame(n, MS(30)));                    /* the next frame's break: its slot (5 or 6 ticks of 2 ms) has just begun */
    slot_start = vb_frame(0U, n)->break_start_ns;
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(2000UL);                                /* one tick of silence */
    l_sch_set(LI0, LI0_Fast, 0U);
    CHECK(run_until_frame(n + 1UL, MS(40)));
    CHECK(vb_frame(0U, n + 1UL)->break_start_ns >= slot_start + 10000000ULL);   /* not before the 10 ms slot has run out */
    CHECK(vb_frame(0U, n + 1UL)->break_start_ns <= slot_start + 14000000ULL);   /* and then at the next tick */
    return 0;
}

static int foreign_id_event_ignored(void)
{
    /* T:foreign_id_event_ignored (LP-11.3, G-12, patch 0004): a completion or error event that names an id the node does not own is ignored: no
       table indexed, no flag and no status changed; an error event without an id (0xFF) indexes nothing either */
    static const lin_event_id_t evs[] = { LIN_TX_COMPLETED, LIN_RX_COMPLETED, LIN_CHECKSUM_ERROR, LIN_FRAME_ERROR, LIN_READBACK_ERROR,
                                          LIN_LAST_RESPONSE_SHORT_ERROR };
    l_bool flags_before[LIN_NUM_OF_FRMS];
    unsigned k;
    unsigned hw;
    l_u16 base[2];

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(70));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    memcpy(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before));
    (void)l_ifc_read_status(LI0);
    (void)l_ifc_read_status(LI1);
    base[0] = l_ifc_read_status(LI0);
    base[1] = l_ifc_read_status(LI1);
    for (hw = 0U; hw < 2U; hw++)
    {
        for (k = 0U; k < sizeof(evs) / sizeof(evs[0]); k++)
        {
            vb_inject_event(hw == 0U ? HW0 : HW1, evs[k], 50U, 0, 0U);
        }
    }
    CHECK(memcmp(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before)) == 0);
    CHECK_EQ(l_ifc_read_status(LI0), (unsigned long)base[0]);
    CHECK_EQ(l_ifc_read_status(LI1), (unsigned long)base[1]);
    for (hw = 0U; hw < 2U; hw++)                           /* events without an id must not index the tables either (ASan sees it) */
    {
        vb_inject_event(hw == 0U ? HW0 : HW1, LIN_FRAME_ERROR, 0xFFU, 0, 0U);
        vb_inject_event(hw == 0U ? HW0 : HW1, LIN_CHECKSUM_ERROR, 0xFFU, 0, 0U);
    }
    return 0;
}

static int failed_init_safe(void)
{
    /* T:failed_init_safe (LP-11.10, G-12, patch 0004): a failed l_ifc_init returns non-zero and every other call on that interface is a safe no-op
       (here the model has no hardware instance 0, so the driver's init fails) */
    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) != 0);
    l_sch_set(LI0, LI0_Normal, 0U);
    CHECK_EQ(l_sch_tick(LI0), 0UL);
    l_ifc_goto_sleep(LI0);
    l_ifc_wake_up(LI0);                                    /* LP-11.10 names the wake-up request too: it must not reach a driver that was never initialised */
    vb_run_for_us(MS(20));                                 /* and nothing it started may come back later */
    (void)l_ifc_read_status(LI0);
    l_u8_wr_LI0_CmdByte(0x11U);
    CHECK_EQ(l_u8_rd_LI0_CmdByte(), 0x11UL);
    CHECK(l_flg_tst_LI0_RespA_flag() == 0);
    l_flg_clr_LI0_RespA_flag();
    CHECK(l_ifc_init(LI1) == 0);                           /* the other interface is unaffected */
    return 0;
}

static int reserved_ids_ignored(void)
{
    /* T:reserved_ids_ignored (LIN 2.3.3.5): ids 62 and 63 are reserved and ignored like any foreign id: no response, no flag, no error,
       the nodes stay idle and the traffic goes on; the model needs no checksum rule for them */
    static const l_u8 data[4] = { 0x4AU, 0x55U, 0x93U, 0xE5U };
    unsigned long errors;
    l_bool flags_before[LIN_NUM_OF_FRMS];

    setup();
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(5));
    memcpy(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before));
    (void)l_ifc_read_status(LI0);
    (void)l_ifc_read_status(LI1);
    vb_script_frame(0U, 1000UL, 62U, NULL, 0U);
    vb_script_frame(0U, 15000UL, 63U, NULL, 0U);
    vb_script_frame(0U, 30000UL, 62U, data, 4U);
    vb_script_frame(0U, 60000UL, 63U, data, 4U);
    vb_run_for_us(MS(100));
    CHECK_EQ(vb_frame_count(0U), 4UL);
    errors = count_of(HW0, LIN_CHECKSUM_ERROR) + count_of(HW1, LIN_CHECKSUM_ERROR) + count_of(HW0, LIN_PID_ERROR) + count_of(HW1, LIN_PID_ERROR) +
             count_of(HW0, LIN_FRAME_ERROR) + count_of(HW1, LIN_FRAME_ERROR);
    CHECK_EQ(errors, 0UL);
    CHECK(memcmp(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before)) == 0);
    CHECK_EQ((unsigned long)(l_ifc_read_status(LI1) & (ERROR_IN_RESPONSE | SUCCESSFULL_TRANSFER)), 0UL);
    CHECK(lin_lld_get_state(LI0) == LIN_NODE_STATE_IDLE);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    l_sch_set(LI0, LI0_Normal, 0U);                       /* and a normal schedule is not disturbed */
    vb_run_for_us(MS(70));
    CHECK(l_flg_tst_LI1_CmdA_flag());
    return 0;
}

static int driver_config_untouched(void)
{
    /* T:ids_and_user_config_const (LP-11.12; parameter 0: 1 = the "port" writes the driver configuration it got in LIN_DRV_Init). The driver model keeps a copy
       of the configuration at LIN_DRV_Init and fails the run as soon as control comes back with the configuration changed. With 0 the scenario passes; with 1 it is
       a strict expected failure (the test driver runs it on a build with const_tables = false, where the write is possible; a const build puts the object in flash). */
    setup();
    start_normal();
    vb_run_for_us(MS(100));
    if (bench_arg(0, 0) == 1)
    {
        g_lin_protocol_user_cfg_array[0].lin_user_config_ptr->baudRate += 1U;
        vb_run_for_us(MS(5));
    }
    CHECK(vb_frame_count(0U) > 3UL);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "session", session, 0U },
    { "header_parity_error", header_parity_error, 0U },
    { "checksum_error_rx", checksum_error_rx, 0U },
    { "readback_error_tx", readback_error_tx, 0U },
    { "truncated_response", truncated_response, 0U },
    { "no_response_characterization", no_response_characterization, 0U },
    { "break_lost", break_lost, 0U },
    { "sleep_and_wake", sleep_and_wake, 0U },
    { "wake_by_break", wake_by_break, 0U },
    { "wake_pulse_thresholds", wake_pulse_thresholds, SC_ARGS },
    { "driver_config_untouched", driver_config_untouched, SC_ARGS },
    { "model_first_header_switch", model_first_header_switch, 0U },
    { "responder_idle_sleep_5s", responder_idle_sleep_5s, 0U },
    { "commander_no_idle_sleep", commander_no_idle_sleep, SC_XFAIL_STOCK },
    { "commander_header_from_sleep", commander_header_from_sleep, 0U },
    { "response_error_set_clear", response_error_set_clear, SC_XFAIL },
    { "frame_times", frame_times, 0U },
    { "id61_ignored", id61_ignored, 0U },
    { "checksum_vectors", checksum_vectors, 0U },
    { "parity_vectors", parity_vectors, 0U },
    { "timeout_phase", timeout_phase, SC_ARGS },
    { "schedule_switch_at_slot_start", schedule_switch_at_slot_start, 0U },
    { "null_schedule", null_schedule, 0U },
    { "signal_write_in_progress", signal_write_in_progress, 0U },
    { "port_return_zero", port_return_zero, 0U },
    { "busy_bus_no_idle_sleep", busy_bus_no_idle_sleep, 0U },
    { "flag_survives_a_later_error", flag_survives_a_later_error, 0U },
    { "commander_signal_write_in_progress", commander_signal_write_in_progress, 0U },
    { "lost_sync_byte_returns_to_idle", lost_sync_byte_returns_to_idle, 0U },
    { "a_lost_sync_of_another_header_costs_the_commander_no_slot", a_lost_sync_of_another_header_costs_the_commander_no_slot, 0U },
    { "two_publishers_arbitration", two_publishers_arbitration, 0U },
    { "fault_for_one_listener_only", fault_for_one_listener_only, 0U },
    { "fault_slots", fault_slots, 0U },
    { "sch_tick_return_value", sch_tick_return_value, 0U },
    { "status_word_bits", status_word_bits, 0U },
    { "commander_silent_bus_no_activity", commander_silent_bus_no_activity, SC_NEEDS_BUS_ACTIVITY },
    { "commander_header_is_activity", commander_header_is_activity, SC_NEEDS_BUS_ACTIVITY },
    { "commander_foreign_traffic_is_activity", commander_foreign_traffic_is_activity, SC_NEEDS_BUS_ACTIVITY },
    { "commander_wake_pulse_is_activity", commander_wake_pulse_is_activity, SC_NEEDS_BUS_ACTIVITY },
    { "commander_timeout_is_not_activity", commander_timeout_is_not_activity, SC_NEEDS_BUS_ACTIVITY },
    { "init_clears_commander_activity_flag", init_clears_commander_activity_flag, SC_NEEDS_BUS_ACTIVITY },
    { "responder_activity_is_not_commander_activity", responder_activity_is_not_commander_activity, SC_NEEDS_BUS_ACTIVITY },
    { "commander_status_trace", commander_status_trace, 0U },
    { "table_properties", table_properties, 0U },
    { "status_and_events_from_the_model", status_and_events_from_the_model, 0U },
    { "response_cut_short_by_a_header", response_cut_short_by_a_header, 0U },
    { "break_length_parameter", break_length_parameter, 0U },
    { "injected_events", injected_events, 0U },
    { "goto_sleep_api", goto_sleep_api, 0U },
    { "sch_set_edge_cases", sch_set_edge_cases, 0U },
    { "second_gts_to_sleeping_node", second_gts_to_sleeping_node, 0U },
    { "flag_implies_data", flag_implies_data, SC_ARGS },
    { "commander_sleeps_any_schedule", commander_sleeps_any_schedule, SC_NEEDS_SLEEP_AND_IDLE },
    { "failed_gts_does_not_sleep_commander", failed_gts_does_not_sleep_commander, 0U },
    { "own_wake_up_restarts_idle", own_wake_up_restarts_idle, SC_NEEDS_SLEEP_AND_IDLE },
    { "idle_restart_on_any_event", idle_restart_on_any_event, 0U },
    { "responder_idle_sleep_window", responder_idle_sleep_window, SC_ARGS },
    { "idle_window_complete", idle_window_complete, SC_ARGS },
    { "idle_window_cut_header", idle_window_cut_header, SC_ARGS | SC_NEEDS_IDLE_THROUGH },
    { "idle_window_cut_response", idle_window_cut_response, SC_ARGS | SC_NEEDS_IDLE_THROUGH },
    { "idle_timeout_event_is_not_activity", idle_timeout_event_is_not_activity, SC_NEEDS_IDLE_THROUGH },
    { "idle_count_runs_out_while_waiting", idle_count_runs_out_while_waiting, SC_NEEDS_IDLE_THROUGH },
    { "rx_data_bytes_are_events", rx_data_bytes_are_events, 0U },
    { "responder_idle_trace", responder_idle_trace, 0U },
    { "sch_start_latency", sch_start_latency, SC_ARGS },
    { "null_then_schedule_waits_for_the_slot", null_then_schedule_waits_for_the_slot, 0U },
    { "foreign_id_event_ignored", foreign_id_event_ignored, SC_NEEDS_EVENT_GUARDS },
    { "failed_init_safe", failed_init_safe, SC_NEEDS_EVENT_GUARDS },
    { "reserved_ids_ignored", reserved_ids_ignored, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
