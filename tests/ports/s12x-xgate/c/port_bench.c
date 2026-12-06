/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * port_bench.c - the S12X port's own scenarios (ports/s12x-xgate/): what the bench's scenarios cannot say about a port because they never see a UART.
 * Same conventions as tests/bench/bench_pair.c: one scenario per process, a commander on LI0 and a responder on LI1 generated from one LDF on one virtual bus,
 * now with the port's real engine, CPU side and seam over the register-level models of tests/ports/s12x-xgate/sim/. Built against tests/fixtures/bench_pair.toml
 * (LI0 on SCI2, LI1 on SCI1) and against tests/ports/s12x-xgate/fixtures/pair_sci01.toml (SCI0 and SCI1): a scenario names
 * its interfaces by HW0 and HW1 (the generated hardware instance of LI0 and LI1), never by an SCI number. Each scenario names the bring-up failure, the
 * requirement or the design rule it shows.
 */
#include "bench_common.h"

#include "linp_diag.h"
#include "linp_hal.h"
#include "sim.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

#ifndef IDLE_MS
#define IDLE_MS 5000UL
#endif

static const l_u8 IDS[6] = { 1U, 16U, 2U, 40U, 17U, 59U };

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

/* reset the bus and the models, apply `tweak` to the models, bring both interfaces up */
static void setup_with(void (*tweak)(void))
{
    static const l_u8 spare[1] = { 0xF7U };

    vb_reset();
    if (tweak != NULL)
    {
        tweak();
    }
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_responder(0U, 40U, spare, 1U);
    publish();
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
}

static void setup(void)
{
    setup_with(NULL);
}

static void start_normal(void)
{
    l_sch_set(LI0, LI0_Normal, 0U);
}

static unsigned long count_of(unsigned hw, lin_event_id_t ev)
{
    return vb_events(hw)->count[ev];
}

static int asleep(l_ifc_handle ifc)
{
    return lin_lld_get_state(ifc) == LIN_NODE_STATE_SLEEP_MODE;
}

static linp_diag_t diag(unsigned char sci)
{
    linp_diag_t d;

    CHECK_EQ(LINP_DiagGet(sci, &d), 0UL);
    return d;
}

/* the XGATE channel of an SCI */
static unsigned chan_of(unsigned sci)
{
    return (sci == 0U) ? LINP_CH_SCI0 : ((sci == 1U) ? LINP_CH_SCI1 : LINP_CH_SCI2);
}

/* ---- the seam: parity and checksum (LP-2.3, LP-2.4, LP-11.11) ---------------------------------------------------------------------------- */
/* An independent reference: the parity bits one equation at a time, the checksum as the inverted sum modulo 255. */
static l_u8 ref_pid(l_u8 id)
{
    unsigned b[6];
    unsigned i;
    unsigned p0;
    unsigned p1;

    for (i = 0U; i < 6U; i++)
    {
        b[i] = (id >> i) & 1U;
    }
    p0 = (b[0] + b[1] + b[2] + b[4]) & 1U;
    p1 = ((b[1] + b[3] + b[4] + b[5]) & 1U) ? 0U : 1U;
    return (l_u8)((id & 0x3FU) | (p0 << 6) | (p1 << 7));
}

static l_u8 ref_checksum(const l_u8 *d, unsigned n, l_u8 pid)
{
    unsigned long sum = ((pid == 0x3CU) || (pid == 0x7DU)) ? 0UL : pid;
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        sum += d[i];
    }
    if (sum == 0UL)
    {
        return 0xFFU;
    }
    sum %= 255UL;
    if (sum == 0UL)
    {
        sum = 255UL;
    }
    return (l_u8)(255UL - sum);
}

static int seam_vectors(void)
{
    static const struct { l_u8 id; l_u8 pid; } vec[] = { { 0x00U, 0x80U }, { 0x01U, 0xC1U }, { 0x02U, 0x42U }, { 0x03U, 0x03U }, { 0x0FU, 0xCFU }, { 0x10U, 0x50U },
                                                          { 0x3BU, 0xFBU }, { 0x3CU, 0x3CU }, { 0x3DU, 0x7DU }, { 0x3EU, 0xFEU }, { 0x3FU, 0xBFU } };
    static const l_u8 d4[4] = { 0x4AU, 0x55U, 0x93U, 0xE5U };
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };
    unsigned i;
    unsigned n;
    unsigned seed = 12345U;
    l_u8 buf[8];

    for (i = 0U; i < sizeof(vec) / sizeof(vec[0]); i++)
    {
        CHECK_EQ(LIN_ProcessParity(vec[i].id, MAKE_PARITY), vec[i].pid);
        CHECK_EQ(LIN_ProcessParity(vec[i].pid, CHECK_PARITY), vec[i].id);
    }
    for (i = 0U; i < 64U; i++)
    {
        l_u8 pid = ref_pid((l_u8)i);

        CHECK_EQ(LIN_ProcessParity((l_u8)i, MAKE_PARITY), pid);
        CHECK_EQ(LIN_ProcessParity(pid, CHECK_PARITY), i);
        CHECK_EQ(LIN_ProcessParity((l_u8)(pid ^ 0x40U), CHECK_PARITY), 0xFFUL);   /* either parity bit wrong ... */
        CHECK_EQ(LIN_ProcessParity((l_u8)(pid ^ 0x80U), CHECK_PARITY), 0xFFUL);
        CHECK_EQ(LIN_ProcessParity((l_u8)(pid ^ 0xC0U), CHECK_PARITY), 0xFFUL);   /* ... or both */
    }
    for (i = 0U; i < 256U; i++)                       /* every byte as a PID: valid iff it equals the reference's */
    {
        l_u8 want = (ref_pid((l_u8)(i & 0x3FU)) == (l_u8)i) ? (l_u8)(i & 0x3FU) : (l_u8)0xFFU;

        CHECK_EQ(LIN_ProcessParity((l_u8)i, CHECK_PARITY), want);
    }
    CHECK_EQ(LIN_MakeChecksumByte(d4, 4U, 0x3CU), 0xE6UL);                       /* classic */
    CHECK_EQ(LIN_MakeChecksumByte(d4, 4U, 0xCFU), 0x17UL);                       /* enhanced */
    CHECK_EQ(LIN_MakeChecksumByte(gts, 8U, 0x3CU), 0x00UL);
    for (n = 1U; n <= 8U; n++)                       /* random data, every length, every PID */
    {
        for (i = 0U; i < 64U; i++)
        {
            unsigned k;
            l_u8 pid = ref_pid((l_u8)i);

            for (k = 0U; k < n; k++)
            {
                seed = seed * 1103515245U + 12345U;
                buf[k] = (l_u8)(seed >> 16);
            }
            CHECK_EQ(LIN_MakeChecksumByte(buf, (l_u8)n, pid), ref_checksum(buf, n, pid));
        }
    }
    CHECK_EQ(LIN_MakeChecksumByte(buf, 8U, 0x7DU), ref_checksum(buf, 8U, 0x7DU));
    CHECK_EQ(LIN_AutoBaudCapture(0U), (unsigned long)LIN_IFC_NOT_SUPPORT);
    return 0;
}

/* ---- the contract's return values and the register-level facts ---------------------------------------------------------------------------- */
static int driver_calls_return_zero(void)
{
    uint8_t rem = 99U;
    static const uint8_t data[2] = { 1U, 2U };
    uint8_t rx[2];

    setup();
    /* BENCH.md item 1: success is 0 for every status function (LP-11.1: a port that returns LIN_SUCCESS, 2, makes l_ifc_init fail) */
    CHECK_EQ((unsigned long)LIN_DRV_DisableIRQ(HW1), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_EnableIRQ(HW1), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_GetReceiveStatus(HW1, &rem), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_GetTransmitStatus(HW1, &rem), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_AbortTransferData(HW1), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_GotoIdleState(HW1), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_GoToSleepMode(HW1), 0UL);
    CHECK(LIN_DRV_GetCurrentNodeState(HW1) == LIN_NODE_STATE_SLEEP_MODE);
    CHECK_EQ((unsigned long)LIN_DRV_SendWakeupSignal(HW1), 0UL);
    CHECK(LIN_DRV_GetCurrentNodeState(HW1) == LIN_NODE_STATE_IDLE);
    vb_run_for_us(MS(5));
    CHECK_EQ((unsigned long)LIN_DRV_MasterSendHeader(HW0, 5U), 0UL);
    vb_run_for_us(MS(5));
    /* a send or receive without a PID to answer is a no-op that still returns zero (the engine drops it as stale) */
    CHECK_EQ((unsigned long)LIN_DRV_SendFrameData(HW1, data, 2U), 0UL);
    CHECK_EQ((unsigned long)LIN_DRV_ReceiveFrameData(HW1, rx, 2U), 0UL);
    LIN_SetTimeoutCounter(HW1, 5U);
    LIN_DRV_TimeoutService(HW1);
    CHECK_EQ((unsigned long)LIN_DRV_Deinit(HW1), 0UL);
    CHECK(LIN_DRV_GetCurrentNodeState(HW1) == LIN_NODE_STATE_UNINIT);
    vb_run_for_us(MS(1));
    /* the SCI is silent: transmitter, receiver and every enable the engine uses are off (what an application's unplug routine has to do by hand today) */
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CR2), 0UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR1), 0UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR2), 0UL);
    return 0;
}

static int sci_registers_after_init(void)
{
    setup();
    vb_run_for_us(MS(1));
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_SBR), 156UL);                     /* 48 MHz / (16 * 19200) = 156.25 (RM 20.3.2.1): 19230.8 bit/s, +0.16 % */
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SBR), 156UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CR2), (unsigned long)(LINP_CR2_TE | LINP_CR2_RE | LINP_CR2_RIE));    /* only RIE: no TDRE, TC or idle interrupts */
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SR2) & (LINP_SR2_AMAP | LINP_SR2_BRK13), (unsigned long)(LINP_SR2_AMAP | LINP_SR2_BRK13));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR2), (unsigned long)(LINP_ACR2_BKDFE | (LINP_BERRM << 1)));      /* break detect, bit-error detect at the 13th time tick */
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR1), (unsigned long)(LINP_ACR1_BKDIE | LINP_ACR1_BERRIE));
    return 0;
}

static int cpu_never_touches_the_sci(void)
{
    /* DESIGN.md 3.1: after the one-time setup only the engine reads and writes SCI registers; the CPU side works through the rings */
    unsigned s;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(100));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(50));
    CHECK(l_ifc_init(LI1) == 0);
    vb_run_for_us(MS(50));
    for (s = 0U; s < 3U; s++)                                           /* every SCI of the part, used or not */
    {
        CHECK_EQ(sim_cpu_register_accesses(s), 0UL);
    }
    CHECK(sim_ownership_checks() > 100UL);                              /* and the single-writer check ran at every thread */
    return 0;
}

static int diag_and_trace(void)
{
    linp_diag_t d0;
    linp_diag_t d1;
    linp_diag_t dx;
    linp_trace_t t;
    unsigned i;
    unsigned seen = 0U;
    unsigned last_tick = 0U;
    int monotonic = 1;
    int have_last = 0;

    setup();
    start_normal();
    vb_run_for_us(MS(250));
    d0 = diag(HW0);
    d1 = diag(HW1);
    CHECK_EQ(d0.enabled, 1UL);
    CHECK(d0.mode >= LINP_M_IDLE && d0.mode <= LINP_M_TX);               /* a commander mid-header or idle: never off or asleep during the run */
    CHECK_EQ(d0.xgprio, 1UL);
    CHECK(d0.xg.brk >= 20U);
    CHECK(d0.xg.tx_ok >= 8U);
    CHECK(d0.xg.rx_ok >= 8U);
    CHECK_EQ(d0.xg.fe + d0.xg.ovr + d0.xg.nf + d0.xg.csum + d0.xg.rdbk + d0.xg.berr + d0.xg.hdr + d0.xg.evdrop, 0UL);   /* a clean run counts nothing */
    CHECK_EQ(d1.xg.fe + d1.xg.ovr + d1.xg.nf + d1.xg.csum + d1.xg.rdbk + d1.xg.berr + d1.xg.hdr + d1.xg.evdrop, 0UL);
    CHECK(d0.tick >= 490U && d0.tick <= 501U);                          /* 250 ms of 500 us ticks */
    CHECK(d0.xg.dec_n >= 20U);
    CHECK_EQ(LINP_DiagGet(5U, &dx), 1UL);                              /* an SCI that is not part of the build */
    CHECK_EQ(dx.enabled, 0UL);
    for (i = 0U; i < 64U; i++)
    {
        unsigned n = LINP_DiagTrace(1U, (unsigned char)i, &t);

        if ((i < n) && (t.kind != 0U))
        {
            seen++;
            if ((t.kind & 15U) > 14U)
            {
                monotonic = 0;
            }
            if (have_last && (((last_tick + 256U - t.tick) & 255U) < 128U) && (t.tick != last_tick))
            {
                monotonic = 0;                                          /* entries are oldest first: the tick count must not run backwards (modulo 256) */
            }
            last_tick = t.tick;
            have_last = 1;
        }
    }
    CHECK(seen >= 30U);
    CHECK(monotonic);
    CHECK_EQ(LINP_DiagTrace(0U, 200U, &t), (unsigned long)LINP_TRACE_DEPTH);   /* an index past the ring: the ring size comes back */
    return 0;
}

/* ---- bring-up failure 1: the clock the software believes is not the clock the part has -------------------------- */
static void phys24(void)
{
    sim_config()->phys_bus_hz = 24000000UL;
}

static int wrong_clock(void)
{
    /* A bus clock of 24 MHz under a divisor computed for 48 MHz is 9615 bit/s, half the rate: every frame is a framing error. Here the responder's SCI is the
       slow one; a scripted commander talks to it at 19.2 kbit/s. The engine counts the errors, decodes nothing, and the node recovers when the clock is right. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_diag_t dg;
    unsigned long rx_ok_before;
    unsigned i;

    vb_reset();
    phys24();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 10U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(120));
    dg = diag(HW1);
    CHECK(dg.xg.fe >= 10U);                                            /* the bad stop bits are counted ... */
    CHECK_EQ(dg.xg.rx_ok, 0UL);                                        /* ... nothing is decoded ... */
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    sim_config()->phys_bus_hz = LINP_BUS_HZ;                           /* the clock is fixed (what a bring-up finds on the bench: the divisor against the clock) */
    CHECK(l_ifc_init(LI1) == 0);
    rx_ok_before = diag(HW1).xg.rx_ok;
    for (i = 0U; i < 5U; i++)
    {
        vb_script_frame(0U, 1000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(60));
    CHECK(diag(HW1).xg.rx_ok > rx_ok_before + 2UL);
    return 0;
}

static void pit217(void)
{
    sim_config()->pit_period_pct = 217U;                               /* a 1.083 ms timer where 500 us is configured (the RTI's period) */
}

static int wrong_timer_period(void)
{
    /* Bring-up failure 9: the core counts ticks of TIME_OUT_UNIT_US; a tick source that is slower makes the responder sleep late (5 s of ticks = 10.8 s).
       The tick counter in the diagnostics shows it: against a clock that is right the node would have counted 10000 ticks in 5 s. */
    linp_diag_t dg;

    setup_with(pit217);
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    vb_run_for_us(MS(6000));
    CHECK(!asleep(LI1));                                               /* with a right timer it would be asleep by 5.2 s */
    dg = diag(HW1);
    CHECK(dg.tick > 5500U && dg.tick < 6100U);                          /* 6.16 s / 1.085 ms */
    vb_run_for_us(MS(5500));
    CHECK(asleep(LI1));                                                /* 10.8 s */
    return 0;
}

/* ---- error counters, from the wire to the diagnostics ----------------------------------------------------------------------------------- */
static int errors_are_counted(void)
{
    vb_fault_t framing = { 0, -1, 16, 4, 0U, 0xFFU, VB_FAULT_FRAMING, 1U << HW0, 1 };
    vb_fault_t overrun = { 0, -1, 16, 5, 0U, 0xFFU, VB_FAULT_OVERRUN, 1U << HW0, 1 };
    vb_fault_t csum = { 0, -1, 16, 10, 0x01U, 0xFFU, 0, 1U << HW0, 1 };
    vb_fault_t parity = { 0, -1, -1, 1, 0x40U, 0xFFU, 0, 1U << HW1, 1 };
    linp_diag_t d;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    CHECK(vb_add_fault(&framing) >= 0);
    vb_run_for_us(MS(70));
    d = diag(HW0);
    CHECK_EQ(d.xg.fe, 1UL);
    CHECK_EQ(count_of(HW0, LIN_FRAME_ERROR), 1UL);
    CHECK(vb_add_fault(&overrun) >= 0);
    vb_run_for_us(MS(70));
    d = diag(HW0);
    CHECK_EQ(d.xg.ovr, 1UL);
    CHECK_EQ(count_of(HW0, LIN_RX_OVERRUN), 1UL);
    CHECK(vb_add_fault(&csum) >= 0);
    vb_run_for_us(MS(70));
    d = diag(HW0);
    CHECK_EQ(d.xg.csum, 1UL);
    CHECK_EQ(count_of(HW0, LIN_CHECKSUM_ERROR), 1UL);
    CHECK(vb_add_fault(&parity) >= 0);
    vb_run_for_us(MS(70));
    d = diag(HW1);
    CHECK_EQ(d.xg.hdr, 1UL);
    CHECK_EQ(count_of(HW1, LIN_PID_ERROR), 1UL);
    CHECK_EQ(diag(HW0).xg.evdrop + diag(HW1).xg.evdrop, 0UL);
    return 0;
}

static int bit_error_counted(void)
{
    /* two nodes answer one header with different data: the loser's bit-error detector fires (SCIASR1.BERRIF, RM 20.4.5.5), its transmission stops and the
       engine reports a read-back error; the counters tell the BERR from a plain echo mismatch */
    static const l_u8 other[8] = { 0x01U, 0xFFU, 0x0FU, 0xF0U, 0x55U, 0xAAU, 0x01U, 0x80U };
    linp_diag_t d;

    setup();
    sim_config()->cpu_latency_ns = 208332ULL;                           /* the scripted node answers 4 bit times after the PID: align the port's answer with it */
    vb_script_responder(0U, 16U, other, 8U);
    start_normal();
    vb_run_for_us(MS(30));
    d = diag(HW1);
    CHECK(d.xg.berr >= 1U);
    CHECK(d.xg.rdbk >= 1U);
    CHECK(count_of(HW1, LIN_READBACK_ERROR) >= 1UL);
    return 0;
}

static int real_overrun(void)
{
    /* The XGATE thread late by more than a byte time (521 us): the SCI's one-byte buffer is overwritten for real, SCISR1.OR sets, bytes are lost and counted;
       the frame fails and the link recovers by itself when the thread is on time again (the soak counters must show zero: this is what they would
       show otherwise). A scripted commander sends back to back, as a third-party master may; the port's own nodes space their bytes by their latency. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_diag_t before;
    linp_diag_t d1;
    unsigned long ok;
    unsigned i;

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(70));
    before = diag(HW1);
    CHECK_EQ(before.xg.rx_ok, 6UL);
    CHECK_EQ(before.xg.ovr, 0UL);
    sim_config()->xg_latency_ns = 700000ULL;
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(70));
    d1 = diag(HW1);
    CHECK(d1.xg.ovr > 0U);
    CHECK(sim_sci_lost_bytes(HW1) > 0UL);
    CHECK(d1.xg.rx_ok < before.xg.rx_ok + 6UL);                          /* frames that lost a byte do not count as received */
    sim_config()->xg_latency_ns = 0ULL;
    ok = diag(HW1).xg.rx_ok;
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(70));
    CHECK_EQ(diag(HW1).xg.rx_ok, ok + 6UL);                               /* whole again, every one */
    CHECK_EQ(l_u8_rd_LI1_CmdNibble() != 0xFFU, 1UL);
    return 0;
}

static int break_length(void)
{
    /* The SCI's break detector fires after 10 dominant bit times for 8-bit frames (RM 20.4.5.3), the standard asks for 13 from a commander and 11 of a
       slave's detector: the port takes 10 and up. A shorter low reads as a byte of zeros with a framing error: no header, the commander's read-back fails. */
    unsigned long rx;

    setup();
    vb_set_break_bits(9U);
    start_normal();
    vb_run_for_us(MS(150));
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW0, LIN_RECV_BREAK_FIELD_OK), 0UL);
    CHECK(count_of(HW0, LIN_READBACK_ERROR) >= 5UL);
    vb_set_break_bits(10U);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(150));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    return 0;
}

/* ---- wake-up pulses seen by a UART (LP-8.5) ------------------------------------------------------------------------------------------- */
static int wake_pulse_uart(void)
{
    /* A dominant pulse arrives at the SCI as a byte 0xF0 .. 0x00 when it is shorter than 10 bit times (the byte completes 9.5 bit times after the falling
       edge, later than the pulse's end for the shortest) and as a break when it is longer. The port wakes for a byte whose low nibble is zero (a pulse above
       234 us) and for a break: the standard's 250 us .. 5 ms is covered, under 150 us does not wake. Parameter 0: the pulse length in us. */
    unsigned long len = (unsigned long)bench_arg(0, 250);
    vb_time_t start;
    vb_time_t woke_at;
    int woke;
    unsigned long frames_before;
    unsigned long rx_before;
    int ok;

    setup();
    start_normal();
    vb_run_for_us(MS(20));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(30));
    CHECK(asleep(LI1));
    start = vb_now_ns() + 1000000ULL;
    vb_inject_pulse(0U, 1000UL, len);
    vb_run_for_us(1000UL + len + MS(3));
    woke = !asleep(LI1);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), woke ? 1UL : 0UL);
    if (woke)
    {
        woke_at = vb_events(HW1)->last_ns[LIN_WAKEUP_SIGNAL];
        /* never before the pulse is over or the SCI has seen 9.5 bit times of it, never later than 10 bit times after its start (plus the pulse's own length when longer) */
        ok = (woke_at >= start + 100000ULL) && (woke_at <= start + (vb_time_t)len * 1000ULL + 520834ULL);
        CHECK(ok);
    }
    if ((len >= 250UL) && (len <= 5000UL))
    {
        CHECK(woke);
    }
    else if (len < 150UL)
    {
        CHECK(!woke);
    }
    CHECK_EQ(count_of(HW0, LIN_WAKEUP_SIGNAL), 0UL);
    vb_run_for_us(MS(15));                                                      /* a pulse that read as a break waits for a header: the core's header timeout ends it */
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE || !woke);
    frames_before = vb_frame_count(0U);
    rx_before = count_of(HW1, LIN_RX_COMPLETED);
    start_normal();
    vb_run_for_us(MS(160));
    CHECK(vb_frame_count(0U) > frames_before);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx_before);
    return 0;
}

static int init_from_sleep(void)
{
    /* An application calls l_ifc_init on a node that went to sleep and expects it idle with receiver and
       transmitter enabled (on the bench a slept node stayed deaf to every header) */
    unsigned long rx;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    CHECK(asleep(LI1));
    vb_run_for_us(MS(30));
    CHECK(l_ifc_init(LI1) == 0);
    CHECK(lin_lld_get_state(LI1) == LIN_NODE_STATE_IDLE);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(130));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CR2), (unsigned long)(LINP_CR2_TE | LINP_CR2_RE | LINP_CR2_RIE));
    return 0;
}

/* ---- the hand-off ----------------------------------------------------------------------------------------------------------------------- */
static int decision_latency(void)
{
    /* Nothing in the engine waits for the CPU. The time from the PID event to the CPU's decision reaching the engine is measured (what the old engine's spin
       figure measured, there as a busy wait): here it equals the CPU leg's latency plus the XGATE thread's start. */
    linp_diag_t d;
    double us;

    setup();
    sim_config()->xg_latency_ns = 20000ULL;
    sim_config()->cpu_latency_ns = 150000ULL;
    start_normal();
    vb_run_for_us(MS(120));
    d = diag(HW1);
    us = (double)d.xg.dec_max * 41.6667 / 1000.0;                       /* TCNT ticks of 41.67 ns */
    CHECK(d.xg.dec_n >= 10U);
    CHECK(us >= 169.0 && us <= 172.0);
    CHECK_EQ(d.xg.stale, 0UL);
    CHECK_EQ(d.xg.rdbk + d.xg.csum + d.xg.fe, 0UL);
    return 0;
}

static int holdoff_overflow(void)
{
    /* The CPU leg held off for 40 ms (a long interrupt of the same level): the engine goes on, the event ring (7 entries) fills and drops the NEW events,
       counted; nothing is corrupted; when the CPU is back the link recovers on its own */
    linp_diag_t d;
    unsigned long rx;
    unsigned s;
    unsigned long drops = 0UL;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_cpu_busy_until(vb_now_ns() + 40000000ULL);
    vb_run_for_us(MS(45));
    for (s = 0U; s < 2U; s++)
    {
        d = diag((unsigned char)((s == 0U) ? HW0 : HW1));
        drops += d.xg.evdrop;
    }
    CHECK(drops > 0UL);
    CHECK(sim_cpu_register_accesses(HW0) == 0UL);
    vb_run_for_us(MS(120));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(200));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 5UL);
    CHECK_EQ(l_u16_rd_LI1_CmdWord(), 0xCAFEUL);
    return 0;
}

static int tick_replay(void)
{
    /* The CPU leg held off by 3 ms every 100 ms (6 ticks of the engine's counter): the lost interrupts are replayed (the engine counts the ticks, lossless), so the
       core's own timeouts run at the right rate: the responder sleeps 5 s after the last event, not later */
    linp_diag_t d;
    unsigned i;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(40));
    for (i = 0U; i < 49U; i++)                                            /* 4.9 s */
    {
        sim_cpu_busy_until(vb_now_ns() + 3000000ULL);
        vb_run_for_us(MS(100));
    }
    CHECK(!asleep(LI1));
    d = diag(HW1);
    CHECK(d.tick_replayed >= 49UL * 4UL);
    CHECK_EQ(d.tick_lost, 0UL);
    CHECK(d.lag_max >= 5U);
    vb_run_for_us(MS(400));
    CHECK(asleep(LI1));                                                   /* 5 s from the last event, within a tick or two */
    return 0;
}

static unsigned tp_count;
static void tp_run_xgate(unsigned n)
{
    (void)n;
    tp_count++;
    sim_run_xgate_now();                    /* the XGATE runs, now, in the middle of the CPU side's code: the worst interleaving at every test point */
}

static int race_at_every_testpoint(void)
{
    /* DESIGN.md 3.2/3.3: at each of the CPU side's four test points (a command written but not published, published but the trigger not yet set, before and
       after a callback) the XGATE runs everything it has been asked to. The rings and the single-writer rule make every interleaving the same result as the
       plain run; the models stop the run with status 3 if a field is written from the wrong side. */
    unsigned long frames;
    unsigned long rx;

    setup();
    sim_set_testpoint(tp_run_xgate);
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    CHECK(asleep(LI1));
    CHECK(asleep(LI0));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(10));
    l_sch_set(LI0, LI0_Normal, 0U);
    frames = vb_frame_count(0U);
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(200));
    CHECK(vb_frame_count(0U) > frames + 6UL);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);
    CHECK_EQ(diag(HW0).xg.fe + diag(HW0).xg.csum + diag(HW0).xg.rdbk + diag(HW1).xg.fe + diag(HW1).xg.csum + diag(HW1).xg.rdbk, 0UL);
    CHECK(tp_count > 200U);
    return 0;
}

static int sleep_beats_older_events(void)
{
    /* A sleep requested while the engine has events for the CPU in flight: the events posted before the engine took the command carry the old epoch and are
       dropped, so the node stays asleep (the driver must not set IDLE after a callback that asked for sleep: docs/reviews/parts/d1-report.md) */
    unsigned long wakes;

    setup();
    sim_config()->cpu_latency_ns = 400000ULL;
    start_normal();
    vb_run_for_us(MS(60));
    wakes = count_of(HW1, LIN_WAKEUP_SIGNAL);
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(40));
    CHECK(asleep(LI1));
    CHECK_EQ(diag(HW1).mode, (unsigned long)LINP_M_SLEEP);
    CHECK_EQ(count_of(HW1, LIN_WAKEUP_SIGNAL), wakes);
    return 0;
}

static int stale_decision(void)
{
    /* A decision that arrives after the frame it belongs to is over (the CPU leg held off for 12 ms, longer than a frame slot): the engine has seen the next
       break, the frame sequence no longer matches, the late SEND is dropped and counted; the link recovers */
    linp_diag_t d;
    unsigned long rx;

    setup();
    start_normal();
    vb_run_for_us(MS(12));
    sim_cpu_busy_until(vb_now_ns() + 12000000ULL);
    vb_run_for_us(MS(80));
    d = diag(HW1);
    CHECK(d.xg.stale >= 1U);                                           /* the engine's own count of the decisions it refused, not whichever of three counters moved */
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(200));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 5UL);
    return 0;
}

/* ---- failure modes of the setup ------------------------------------------------------------------------------------------------------------- */
static void xgate_off(void)
{
    sim_set_xgate_enabled(0);
}

static int xgate_off_init_fails_safe(void)
{
    /* the XGATE is not enabled when the interface is initialised (XGMCTL.XGE = 0): the driver says no (LP-11.10), every call on the interface is safe */
    vb_reset();
    xgate_off();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) != 0);
    l_u16_wr_LI1_RespCount(0x123U);
    CHECK_EQ(l_u16_rd_LI1_RespCount(), 0x123UL);
    CHECK(l_flg_tst_LI1_CmdA_flag() == 0);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(50));
    CHECK_EQ(sim_xgate_runs(chan_of(HW1)), 0UL);
    return 0;
}

static void unroute_responder(void)
{
    sim_unroute(chan_of(HW1));
}

static int channel_not_routed(void)
{
    /* Bring-up failure 5 (symptom list "no frames at all"): the SCI's interrupt is not routed to the XGATE, so it goes to the CPU's own vector and the engine never
       runs. The commander side works; the responder never hears anything. The models count the interrupt that reached the CPU vector instead. */
    setup_with(unroute_responder);
    start_normal();
    vb_run_for_us(MS(150));
    CHECK_EQ(sim_xgate_runs(chan_of(HW1)), 0UL);
    CHECK(sim_cpu_vector_hits(chan_of(HW1)) > 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    CHECK(sim_xgate_runs(chan_of(HW0)) > 20UL);
    return 0;
}

static int ownership_checker_trips(void)
{
    /* the dynamic single-writer check is not decoration: a CPU-side write to a field the engine owns stops the run with status 3 at the next XGATE thread */
    setup();
    start_normal();
    vb_run_for_us(MS(20));
    sim_cpu_write_xg_field_for_test(0U);
    vb_run_for_us(MS(20));
    CHECK(0);                                                              /* not reached: the models exit(3) */
    return 0;
}

static int init_results(void)
{
    /* printed for tests/ports/s12x-xgate/port_own.py: the divisor's error against the nominal rate decides (LP-2.1: a commander within 0.5 %, a responder within 1.5 %) */
    int r0;
    int r1;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    r0 = (int)l_ifc_init(LI0);
    r1 = (int)l_ifc_init(LI1);
    vb_run_for_us(1000UL);                                  /* the engine programs the SCI when it takes the INIT command */
    printf("init_results LI0=%d LI1=%d sbr0=%lu sbr1=%lu\n", r0, r1, (unsigned long)sim_sci_regs(HW0, SIM_REG_SBR), (unsigned long)sim_sci_regs(HW1, SIM_REG_SBR));
    return 0;
}


/* ---- the shared blocks, read and (where a scenario says so) set from the test ---------------------------------------------------------------- */
static linp_inst_t *blk(unsigned sci)
{
    return (sci == 0U) ? &linp_sci0 : ((sci == 1U) ? &linp_sci1 : &linp_sci2);
}

/* the frame total of a block's counter set, whole */
static unsigned long total(const linp_u32 *c)
{
    return ((unsigned long)c->hi << 16) | (unsigned long)c->lo;
}

#define ERR_BIT 0x0001U                                   /* the status word's error bit (LIN 2.2A 7.2.5.8) */

/* ---- counters: 16-bit ones saturate, the frame totals carry into a second word ------------------------------------------------------------- */
static int counters_saturate_and_totals_carry(void)
{
    /* The error counters are 16 bit and stop at 65535 (all that matters of one is that it is not zero); the frame totals brk, rx_ok, tx_ok and dec_n are 32 bit and neither
       stop nor wrap there. No other scenario comes near a ceiling, so a counter that stops one short, one that wraps, and a total that loses its carry all look right.
       The test is the writer of the engine's counters for a moment (the models' ownership check is off), sets them to 65534 and lets the bus run. */
    vb_fault_t framing = { 0, -1, 16, 4, 0U, 0xFFU, VB_FAULT_FRAMING, 1U << HW0, 3 };       /* three frame errors in the commander's reception of RespA */
    linp_inst_t *p0;
    linp_inst_t *p1;
    int slot;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_config()->check_ownership = 0;
    p0 = blk(HW0);
    p1 = blk(HW1);
    p0->cnt.fe = 0xFFFEU;
    p0->cnt.hdr = 0xFFFEU;
    p0->cnt.wake = 0xFFFFU;
    p1->cnt.brk.hi = 0U;
    p1->cnt.brk.lo = 0xFFFEU;
    p1->cnt.rx_ok.hi = 0U;
    p1->cnt.rx_ok.lo = 0xFFFEU;
    p1->cnt.tx_ok.hi = 0U;
    p1->cnt.tx_ok.lo = 0xFFFEU;
    p1->cnt.dec_n.hi = 0U;
    p1->cnt.dec_n.lo = 0xFFFEU;
    slot = vb_add_fault(&framing);
    CHECK(slot >= 0);
    vb_run_for_us(MS(300));
    CHECK_EQ(vb_fault_hits(slot), 3UL);
    CHECK_EQ(p0->cnt.fe, 0xFFFFUL);                                      /* 65534, then three more: stops at 65535 (not 65534, not 0) */
    CHECK_EQ(p0->cnt.wake, 0xFFFFUL);                                    /* already there: stays */
    CHECK_EQ(total(&p1->cnt.brk) >> 16, 1UL);                            /* the carry went into the high word ... */
    CHECK(total(&p1->cnt.brk) > 0x10010UL && total(&p1->cnt.brk) < 0x10200UL);
    CHECK_EQ(total(&p1->cnt.rx_ok) >> 16, 1UL);
    CHECK_EQ(total(&p1->cnt.tx_ok) >> 16, 1UL);
    CHECK_EQ(total(&p1->cnt.dec_n) >> 16, 1UL);
    CHECK(diag(HW1).xg.brk > 0x10010UL);                                 /* and the instrument reads the whole number */
    return 0;
}

static int totals_pass_an_hours_traffic(void)
{
    /* 360,000 frames is an hour at 100 a second. Almost six hundred thousand are set into the totals, as an hour and a half of soak would have left them, and the reading
       of them keeps counting: the first version's 16-bit totals read 65535 after ten minutes and could no longer show one break per frame. */
    linp_inst_t *p1;
    unsigned long before;
    unsigned long after;

    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_config()->check_ownership = 0;
    p1 = blk(HW1);
    p1->cnt.brk.hi = 9U;                                                 /* 9 * 65536 + 0x1234 = 594,484 */
    p1->cnt.brk.lo = 0x1234U;
    before = diag(HW1).xg.brk;
    CHECK_EQ(before, 594484UL);
    vb_run_for_us(MS(200));
    after = diag(HW1).xg.brk;
    CHECK(after > before + 15UL);
    CHECK(after < before + 60UL);
    return 0;
}

/* ---- what the CPU side gets from the engine, byte for byte ------------------------------------------------------------------------------------ */
static int rx_event_carries_all_eight_bytes(void)
{
    /* A response of eight data bytes reaches the CPU side whole. The repository's own eight-byte frames end in padding, so nothing they carry depends on the last data byte
       and a copy that stops one short goes unseen. A scripted commander sends CmdA with eight distinct bytes; the entry the engine posted is still in the ring afterwards. */
    static const l_u8 d[8] = { 0x11U, 0x22U, 0x33U, 0x44U, 0x55U, 0x66U, 0x77U, 0x88U };
    const linp_evt_t *e;
    linp_inst_t *p = blk(HW1);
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

/* ---- the response decision, the sequence it belongs to ------------------------------------------------------------------------------------------- */
static void hold_off_the_cpu(void)
{
    setup();
    start_normal();
    vb_run_for_us(MS(12));
    sim_cpu_busy_until(vb_now_ns() + 12000000ULL);
    vb_run_for_us(MS(80));
}

static int stale_decision_puts_nothing_on_the_bus(void)
{
    /* The CPU leg is held off for 12 ms, longer than a frame slot: the decision for the frame of id 16 reaches the engine when it is already waiting for the decision of the
       next frame. The engine must drop it BY ITS SEQUENCE NUMBER. stale_decision only asks that some counter moved and that the link recovered; a late SEND that is applied to
       the newer frame (a sequence that never advances, a decision accepted for any sequence) leaves the counters as they are and puts a response on the bus that nobody asked for.
       The bus log shows it: no frame may carry more bytes after its PID than its own data and checksum. */
    static const struct { l_u8 id; unsigned max_bytes; } limit[] = { { 1U, 9U }, { 2U, 4U }, { 16U, 9U }, { 17U, 3U }, { 40U, 2U }, { 59U, 5U } };     /* bus.ldf: data + 1 */
    unsigned long n;
    unsigned long i;
    unsigned k;

    hold_off_the_cpu();
    vb_run_for_us(MS(60));
    CHECK(diag(HW0).xg.stale >= 1U);                                     /* the engine's own count of decisions it refused */
    CHECK(diag(HW1).xg.stale >= 1U);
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
                    printf("  frame %lu (id %u) carries %u bytes after its PID, at most %u belong to it\n", i, (unsigned)f->id, (unsigned)f->nbytes, limit[k].max_bytes);
                }
                CHECK(f->nbytes <= limit[k].max_bytes);
            }
        }
    }
    return 0;
}

/* ---- idle supervision restarts on every byte and every break (LP-11.9) ----------------------------------------------------------------------------- */
static int idle_restart_by(unsigned long pulse_us)
{
    /* A whole frame has both a break and bytes, so no scenario of the bench can tell a missing break count from a missing byte count. A dominant pulse of 10 bit times
       or more is a break with no byte, a short one is a byte with no break (0xF8 at 200 us). The responder is idle on a silent bus for 4 s, gets the pulse and must still be
       awake 2.5 s later (it would not be, 6.5 s after the last frame, without it) and asleep a few seconds after that. */
    setup();
    start_normal();
    vb_run_for_us(MS(100));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(3900));
    vb_inject_pulse(0U, 1000UL, pulse_us);
    vb_run_for_us(MS(2500));
    CHECK(!asleep(LI1));
    vb_run_for_us(MS(4000));
    CHECK(asleep(LI1));
    return 0;
}

static int a_lone_break_restarts_the_idle_count(void)
{
    return idle_restart_by(700UL);
}

static int a_lone_byte_restarts_the_idle_count(void)
{
    return idle_restart_by(200UL);
}

static int orphan_means_no_frame_at_all(void)
{
    /* A stray byte is one that comes with no frame under way. The response bytes of a frame this node ignores (the third node of the LDF answers id 40; neither LI0 nor
       LI1 publishes it) are another node's, and a clean bus must leave `orphan` at 0 for the soak criterion of INTEGRATION.md section 6 to hold on a bus with more than the two
       nodes of the bench. A byte on the idle bus does count. */
    unsigned long frames;

    setup();
    start_normal();
    vb_run_for_us(MS(400));
    frames = vb_frame_count(0U);
    CHECK(frames > 30UL);
    CHECK_EQ(diag(HW0).xg.orphan, 0UL);
    CHECK_EQ(diag(HW1).xg.orphan, 0UL);
    CHECK_EQ(diag(HW1).xg.fe + diag(HW1).xg.ovr + diag(HW1).xg.nf + diag(HW1).xg.csum + diag(HW1).xg.rdbk + diag(HW1).xg.berr + diag(HW1).xg.hdr + diag(HW1).xg.shrt +
             diag(HW1).xg.evdrop + diag(HW1).xg.stale, 0UL);
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(60));
    vb_inject_pulse(0U, 1000UL, 200UL);                                  /* a dominant pulse that reaches an awake SCI as one byte and no break */
    vb_run_for_us(MS(20));
    CHECK_EQ(diag(HW1).xg.orphan, 1UL);
    return 0;
}

/* ---- the header and the response under faults the bench's own faults do not make --------------------------------------------------------------------- */
static int a_header_that_finds_no_response_yet_is_no_short_response(void)
{
    /* A header that arrives while the receiver is waiting for a response and has seen no byte of it is no short response: only one cut off after at least one byte is
       (the core's rule, rxSize against bytesRemaining). Two header-only frames of id 1 (CmdA, eight data bytes expected by LI1) 3 ms apart: the second break finds LI1
       receiving with nothing received. */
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
    CHECK_EQ(diag(HW1).xg.shrt, 0UL);
    return 0;
}

static int a_bit_error_with_no_echo_in_the_pid_is_a_readback_error(void)
{
    /* The SCI aborts a transmission whose bit it finds changed on the line (SCIASR1.BERRIF) and delivers NO echo byte. The bench's faults change a byte, so the echo comes
       and the byte compare reports the error; none takes the echo away. Here the commander's PID loses its echo: the header is a read-back error. */
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW0, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW0, LIN_READBACK_ERROR), 1UL);
    CHECK(diag(HW0).xg.berr >= 1U);
    return 0;
}

static int a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error(void)
{
    /* The same for a byte of the response: the responder's fourth byte of RespA (id 16) loses its echo. */
    vb_fault_t f = { 0, -1, 16, 3, 0U, 0xFFU, VB_FAULT_DROP, 1U << HW1, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);
    CHECK(diag(HW1).xg.berr >= 1U);
    return 0;
}

static int a_framing_error_in_the_pid_abandons_the_header(void)
{
    /* A framing error in the PID byte ends the header (FRAME_ERROR to the core, no PID event), as one in the sync byte or in a response does; errors_are_counted
       injects it into a response byte only. The byte's value is right, only its stop bit is not. */
    vb_fault_t f = { 0, -1, -1, 1, 0U, 0xFFU, VB_FAULT_FRAMING, 1U << HW1, 1 };

    setup();
    start_normal();
    CHECK(vb_add_fault(&f) >= 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(vb_fault_hits(0), 1UL);
    CHECK_EQ(count_of(HW1, LIN_FRAME_ERROR), 1UL);
    CHECK_EQ(diag(HW1).xg.fe, 1UL);
    return 0;
}

static int a_response_cut_off_after_one_byte_is_a_partial_response(void)
{
    /* The core compares rxSize with the bytes still missing (LIN_DRV_GetReceiveStatus) and reports a partial response in the status word. truncated_response of the bench
       cuts the checksum off, after eight bytes; here everything after the FIRST data byte is lost, so the remaining count must say eight missing, not nine. */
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

/* ---- sleep, timeouts, and what the CPU tells the engine afterwards ---------------------------------------------------------------------------------- */
static int sleep_drops_the_events_still_in_the_ring(void)
{
    /* A sleep starts a new epoch, so the events the engine posted before it took the command are stale and dropped, and the node stays asleep. sleep_beats_older_events
       depends on a frame being in flight at the moment of the request; here the CPU leg is held off, the commander parked, the last frames' events sit in the ring, and only
       then the node is put to sleep. */
    setup();
    start_normal();
    vb_run_for_us(MS(60));
    sim_cpu_busy_until(vb_now_ns() + 30000000ULL);
    vb_run_for_us(MS(5));
    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);
    vb_run_for_us(MS(15));
    CHECK(blk(HW1)->evt_head != blk(HW1)->evt_tail);                     /* events are waiting for the CPU */
    CHECK(lin_lld_set_low_power_mode(LI1) == 0U);
    vb_run_for_us(MS(1));
    CHECK_EQ(diag(HW1).mode, (unsigned long)LINP_M_SLEEP);
    vb_run_for_us(MS(40));
    CHECK(asleep(LI1));
    CHECK(diag(HW1).evt_stale >= 1U);
    return 0;
}

static int the_node_is_idle_after_a_response_timeout(void)
{
    /* A commander sends a header (CmdA, eight bytes expected) and falls silent. The response times out, the node is idle again, and 5 s later it sleeps: the core's idle
       supervision counts only in the idle states, so a node left in the receive state would never sleep. */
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

static int the_engine_is_told_to_abort_after_a_response_timeout(void)
{
    /* After a timeout the engine must be back at idle too: the next header must not find it still receiving the cut-off response and report it as a short response a
       second time. A response of two bytes where eight are expected times out; 40 ms later a whole frame arrives. */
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
    CHECK_EQ(diag(HW1).mode, (unsigned long)LINP_M_IDLE);
    return 0;
}

static int the_tick_backlog_is_counted(void)
{
    /* A hold-off of 12 ms leaves a backlog of 24 ticks. The CPU side replays up to LINP_TICK_REPLAY_MAX of them (the first is the one the interrupt was for) and counts
       the rest as lost: tick_replay shows that a short hold-off loses nothing, holdoff_overflow never reads tick_lost. */
    linp_diag_t d;

    hold_off_the_cpu();
    d = diag(HW1);
    CHECK(d.lag_max > LINP_TICK_REPLAY_MAX);
    CHECK_EQ(d.tick_replayed, (unsigned long)(LINP_TICK_REPLAY_MAX - 1U));
    CHECK_EQ(d.tick_lost, (unsigned long)(d.lag_max - LINP_TICK_REPLAY_MAX));
    CHECK_EQ(d.tick_merged, 0UL);                                        /* the engine's own ticks were on time: only the CPU was late */
    return 0;
}

static int a_late_xgate_tick_thread_is_counted(void)
{
    /* The PIT's time-out flag is one bit: when the XGATE thread of the tick starts more than a period late, two time-outs merge into one interrupt. The first version counted 999 ticks
       in a second of 2000 and reported nothing. The engine now compares the time between two runs of its tick thread with the period and counts the ones that merged; the
       diagnostics add them to tick_lost ("the core's timeouts run slow by this many"), so tick + tick_lost accounts for the elapsed time. */
    linp_diag_t d;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    sim_config()->xg_latency_ns = 700000ULL;
    vb_run_for_us(MS(1000));
    d = diag(HW1);
    CHECK(d.tick < 1100U);                                               /* roughly every second time-out reached a thread */
    CHECK(d.tick_merged > 800U);
    CHECK_EQ(d.tick_lost, (unsigned long)d.tick_merged);
    CHECK((unsigned long)d.tick + (unsigned long)d.tick_lost >= 1990UL);
    CHECK((unsigned long)d.tick + (unsigned long)d.tick_lost <= 2010UL);
    return 0;
}

static int a_timeout_armed_during_a_replay_ignores_older_ticks(void)
{
    /* A timeout counter is armed when the core decides, and only the ticks AFTER that count against it. When the CPU is held off over a response and the decision is
       made late, the ticks the engine counted before it are replayed afterwards: they are older than the arming and must not run the counter down. The CPU is held off from
       11 ms to 15 ms; the PID of RespA (id 16) is handled after the hold-off. A counter that runs down during the replay times out a response that is whole on the wire:
       the response is lost and the status word reports an error. */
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

static int transmit_status_counts_down(unsigned id, unsigned n_data)
{
    /* LIN_DRV_GetTransmitStatus counts the bytes of the response still to go, checksum included, as the bench's driver model does: n + 1 - k. The responder's response is
       polled every 100 us while it is sent. The J3068 frames all carry eight data bytes; a test that stops at seven leaves out the one length the products use. */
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
            CHECK_EQ(rem, (unsigned long)(p->n + 1U - p->k));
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

static int transmit_status_of_a_two_byte_response(void)
{
    return transmit_status_counts_down(17U, 2U);
}

static int transmit_status_of_an_eight_byte_response(void)
{
    return transmit_status_counts_down(16U, 8U);
}

/* ---- what init refuses ------------------------------------------------------------------------------------------------------------------------ */
static int xgie_off_init_fails_safe(void)
{
    /* The XGATE-to-CPU interrupts are enabled by XGMCTL.XGIE (RM 10.3.1.1), apart from the XGATE itself (XGE): with XGIE clear the engine runs and counts, and the CPU never
       hears an event or a tick: no PID, no response, no timeout, no idle sleep, and nothing says why. l_ifc_init says no, as it does for a stopped XGATE. */
    vb_reset();
    sim_set_xgie(0);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) != 0);
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(50));
    CHECK_EQ(sim_xgate_runs(chan_of(HW1)), 0UL);                          /* nothing was routed */
    CHECK_EQ(diag(HW1).xgie, 0UL);                                       /* and the diagnostics say which enable was missing */
    sim_set_xgie(1);
    CHECK(l_ifc_init(LI1) == 0);                                         /* the same call works once it is set */
    return 0;
}

static int shared_blocks_at_odd_addresses_are_refused(void)
{
    /* The XGATE's word loads and stores need an even address and the HC12 compiler packs objects (RV-F-03). The models can move the blocks by one byte: the first l_ifc_init
       then refuses every interface, routes nothing, starts no PIT, and the diagnostics say that the blocks are not even. The same call with the blocks where they are works. */
    vb_reset();
    sim_set_addr_skew(1UL);
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) != 0);
    CHECK(l_ifc_init(LI1) != 0);
    vb_run_for_us(MS(20));
    CHECK_EQ(sim_xgate_runs(chan_of(HW1)) + sim_xgate_runs(LINP_CH_PIT0) + sim_xgate_runs(LINP_CH_SWT0), 0UL);
    CHECK_EQ(diag(HW1).shared_even, 0UL);
    CHECK_EQ(diag(HW1).tick, 0UL);                                       /* the PIT never started */
    sim_set_addr_skew(0UL);
    vb_reset();                                                          /* a cold start, the blocks as the linker placed them */
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    CHECK_EQ(diag(HW1).shared_even, 1UL);
    return 0;
}

/* ---- the hardware layer against the reference manual, written out here and not taken from the macros ----------------------------------------------- */
static int hal_constants_match_the_manual(void)
{
    /* The engine and the models include the same macros, so a wrong bit or channel number is wrong in both and every other scenario agrees with itself. These are the
       numbers of the MC9S12XE reference manual (SCI chapter 20, tables 20-6 to 20-12; interrupt vectors, device overview table 1-14: the XGATE channel of a vector is its
       address divided by two), typed out here. */
    static const struct { const char *name; unsigned long got; unsigned long want; } k[] = {
        { "SCIASR1 offset", LINP_SCI_ASR1, 0x00UL }, { "SCIACR1 offset", LINP_SCI_ACR1, 0x01UL }, { "SCIACR2 offset", LINP_SCI_ACR2, 0x02UL },
        { "SCIBDH offset", LINP_SCI_BDH, 0x00UL }, { "SCIBDL offset", LINP_SCI_BDL, 0x01UL }, { "SCICR1 offset", LINP_SCI_CR1, 0x02UL },
        { "SCICR2 offset", LINP_SCI_CR2, 0x03UL }, { "SCISR1 offset", LINP_SCI_SR1, 0x04UL }, { "SCISR2 offset", LINP_SCI_SR2, 0x05UL },
        { "SCIDRH offset", LINP_SCI_DRH, 0x06UL }, { "SCIDRL offset", LINP_SCI_DRL, 0x07UL },
        { "CR2.TIE", LINP_CR2_TIE, 0x80UL }, { "CR2.TCIE", LINP_CR2_TCIE, 0x40UL }, { "CR2.RIE", LINP_CR2_RIE, 0x20UL }, { "CR2.ILIE", LINP_CR2_ILIE, 0x10UL },
        { "CR2.TE", LINP_CR2_TE, 0x08UL }, { "CR2.RE", LINP_CR2_RE, 0x04UL }, { "CR2.RWU", LINP_CR2_RWU, 0x02UL }, { "CR2.SBK", LINP_CR2_SBK, 0x01UL },
        { "SR1.TDRE", LINP_SR1_TDRE, 0x80UL }, { "SR1.TC", LINP_SR1_TC, 0x40UL }, { "SR1.RDRF", LINP_SR1_RDRF, 0x20UL }, { "SR1.IDLE", LINP_SR1_IDLE, 0x10UL },
        { "SR1.OR", LINP_SR1_OR, 0x08UL }, { "SR1.NF", LINP_SR1_NF, 0x04UL }, { "SR1.FE", LINP_SR1_FE, 0x02UL }, { "SR1.PF", LINP_SR1_PF, 0x01UL },
        { "SR2.AMAP", LINP_SR2_AMAP, 0x80UL }, { "SR2.BRK13", LINP_SR2_BRK13, 0x04UL },
        { "ASR1.RXEDGIF", LINP_ASR1_RXEDGIF, 0x80UL }, { "ASR1.BERRV", LINP_ASR1_BERRV, 0x04UL }, { "ASR1.BERRIF", LINP_ASR1_BERRIF, 0x02UL }, { "ASR1.BKDIF", LINP_ASR1_BKDIF, 0x01UL },
        { "ACR1.BERRIE", LINP_ACR1_BERRIE, 0x02UL }, { "ACR1.BKDIE", LINP_ACR1_BKDIE, 0x01UL }, { "ACR2.BKDFE", LINP_ACR2_BKDFE, 0x01UL },
        { "channel of the SCI0 vector 0xD6", LINP_CH_SCI0, 0xD6UL / 2UL }, { "channel of the SCI1 vector 0xD4", LINP_CH_SCI1, 0xD4UL / 2UL },
        { "channel of the SCI2 vector 0x8A", LINP_CH_SCI2, 0x8AUL / 2UL }, { "channel of the PIT0 vector 0x7A", LINP_CH_PIT0, 0x7AUL / 2UL },
        { "channel of the XGATE software trigger 0 vector 0x72", LINP_CH_SWT0, 0x72UL / 2UL },
    };
    unsigned i;

    for (i = 0U; i < sizeof(k) / sizeof(k[0]); i++)
    {
        if (k[i].got != k[i].want)
        {
            printf("  %s: the port has 0x%lX, the manual 0x%lX\n", k[i].name, k[i].got, k[i].want);
        }
        CHECK_EQ(k[i].got, k[i].want);
    }
    return 0;
}


/* ---- LP-11.10: an instance that is not initialised is left alone (T:port_uninitialised_instance_safe) ------------------------------------------------ */
/* An SCI of the part that no interface of this configuration uses. */
#define UNUSED_SCI ((HW0 != 0U && HW1 != 0U) ? 0U : ((HW0 != 1U && HW1 != 1U) ? 1U : 2U))

/* Every LIN_DRV_* call, on `sci`, with the arguments an application would give. Each that can say no says no; none may change anything. */
static void call_everything_on(unsigned sci)
{
    static const uint8_t data[2] = { 1U, 2U };
    uint8_t rx[2];
    uint8_t rem = 77U;

    CHECK((unsigned long)LIN_DRV_MasterSendHeader(sci, 5U) != 0UL);
    CHECK((unsigned long)LIN_DRV_SendFrameData(sci, data, 2U) != 0UL);
    CHECK((unsigned long)LIN_DRV_ReceiveFrameData(sci, rx, 2U) != 0UL);
    CHECK((unsigned long)LIN_DRV_AbortTransferData(sci) != 0UL);
    CHECK((unsigned long)LIN_DRV_GetReceiveStatus(sci, &rem) != 0UL);
    CHECK((unsigned long)LIN_DRV_GetTransmitStatus(sci, &rem) != 0UL);
    CHECK((unsigned long)LIN_DRV_GoToSleepMode(sci) != 0UL);
    CHECK((unsigned long)LIN_DRV_GotoIdleState(sci) != 0UL);
    CHECK((unsigned long)LIN_DRV_SendWakeupSignal(sci) != 0UL);
    CHECK((unsigned long)LIN_DRV_EnableIRQ(sci) != 0UL);
    CHECK((unsigned long)LIN_DRV_DisableIRQ(sci) != 0UL);
    CHECK(LIN_DRV_InstallCallback(sci, (lin_callback_t)0x1) == (lin_callback_t)0);          /* nothing is installed, nothing comes back */
    CHECK(LIN_DRV_GetCurrentNodeState(sci) == LIN_NODE_STATE_UNINIT);
    LIN_SetTimeoutCounter(sci, 5U);
    LIN_DRV_TimeoutService(sci);
    CHECK((unsigned long)LIN_DRV_Deinit(sci) != 0UL);
    CHECK_EQ(rem, 77UL);                                                  /* and nothing was stored through the pointer */
}

/* the same bytes, before and after: the instance's block (rings, counters, state) is one thing, the registers another: the models stop the run if an SCI that was never bound is read or written */
static void check_left_alone(unsigned sci, const linp_inst_t *before)
{
    CHECK(memcmp(before, blk(sci), sizeof(linp_inst_t)) == 0);
    CHECK_EQ(sim_xgate_runs(chan_of(sci)), 0UL);                          /* its channel was never routed, no thread ran for it */
    CHECK_EQ(sim_cpu_register_accesses(sci), 0UL);
}

static int port_uninitialised_instance_safe(void)
{
    /* LP-11.10 (revision 7): every LIN_DRV_* call on an instance whose LIN_DRV_Init failed or was never called MUST return an error and have no other effect: no hardware, no ring, no
       counter. Three situations: (1) the port itself is cold, nothing initialised anywhere: the calls must not even start the PIT or route a channel; (2) one instance is not initialised
       while the interfaces beside it run: they must not notice; (3) an Init that fails (a baud rate no divisor gives, an instance not on a bus) leaves no trace either, the one-time
       setup (blocks cleared, the tick and trigger channels routed, the PIT started) included, and a later Init that is right works. */
    static lin_state_t st;
    lin_user_config_t cfg;
    linp_inst_t before;
    unsigned u = UNUSED_SCI;
    unsigned long rx;

    /* (1) a cold port */
    vb_reset();
    memcpy(&before, blk(u), sizeof(before));
    call_everything_on(u);
    call_everything_on(HW1);
    vb_run_for_us(MS(20));
    check_left_alone(u, &before);
    CHECK_EQ(sim_xgate_runs(LINP_CH_PIT0) + sim_xgate_runs(LINP_CH_SWT0), 0UL);        /* no tick, no command thread: nothing was routed */
    CHECK_EQ(diag((unsigned char)u).tick, 0UL);

    /* (3) an Init that fails: a baud rate that no divisor gives; nothing of the port starts */
    memset(&cfg, 0, sizeof(cfg));
    cfg.baudRate = 1UL;
    CHECK((unsigned long)LIN_DRV_Init(u, &cfg, &st) != 0UL);
    cfg.baudRate = 0UL;
    CHECK((unsigned long)LIN_DRV_Init(u, &cfg, &st) != 0UL);
    CHECK((unsigned long)LIN_DRV_Init(u, (lin_user_config_t *)0, &st) != 0UL);
    CHECK((unsigned long)LIN_DRV_Init(u, &cfg, (lin_state_t *)0) != 0UL);
    CHECK((unsigned long)LIN_DRV_Init(7U, &cfg, &st) != 0UL);                            /* an instance the part does not have */
    call_everything_on(u);
    vb_run_for_us(MS(20));
    check_left_alone(u, &before);
    CHECK_EQ(sim_xgate_runs(LINP_CH_PIT0) + sim_xgate_runs(LINP_CH_SWT0), 0UL);        /* the failed Inits did not start the PIT or route the trigger */
    CHECK_EQ(diag((unsigned char)u).tick, 0UL);

    /* (2) one instance left uninitialised beside two that run */
    setup();
    start_normal();
    vb_run_for_us(MS(40));
    memcpy(&before, blk(u), sizeof(before));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    call_everything_on(u);
    vb_run_for_us(MS(300));                                                              /* CmdA, the one frame the responder receives, comes once in 62 ms */
    check_left_alone(u, &before);
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 3UL);                                   /* the interfaces that run did not notice */
    CHECK_EQ(diag(HW0).xg.fe + diag(HW0).xg.csum + diag(HW0).xg.rdbk + diag(HW1).xg.fe + diag(HW1).xg.csum + diag(HW1).xg.rdbk + diag(HW1).xg.stale, 0UL);
    cfg.baudRate = 1UL;
    CHECK((unsigned long)LIN_DRV_Init(u, &cfg, &st) != 0UL);                             /* a failed Init beside them: still nothing */
    call_everything_on(u);
    vb_run_for_us(MS(40));
    check_left_alone(u, &before);
    /* a Deinit of an instance that was initialised leaves it uninitialised for every call that follows */
    CHECK_EQ((unsigned long)LIN_DRV_Deinit(HW1), 0UL);
    call_everything_on(HW1);
    return 0;
}

/* ---- LP-2.3: the commander's break in time (T:commander_break_length) --------------------------------------------------------------------------------- */
static int commander_break_length(void)
{
    /* A commander's break should be 13 NOMINAL bit times or more (13 / 19200 = 677.08 us) and at most 26.6 (LP-2.3, revision 7: LIN 2.3.1.1, ISO 17987-3 5.2.2.3, ISO 17987-6
       PT-CT 4). The XGATE build sends 13 of the SCI's OWN bit times (SCISR2.BRK13, SCICR2.SBK, RM 20.4.5.3), and its bit is 16 * SBR / f_bus long: at 48 MHz with
       the divisor 156 that is 52.0 us against the nominal 52.083 us, so 676.0 us, 12.979 nominal bit times, 1.08 us (0.16 %) SHORT. The SHOULD cannot be met by sending more local bits
       in this build: the shared S12SCIV5 sequences (ports/common/hal/linp_sci_v5.h) also have a 14-bit break (LINP_BREAK_BITS 14, the 9-bit frame around the break
       character), but the XGATE build keeps the 13-bit one (it does not set 9-bit mode around the break), so the shortfall is recorded as a known deviation (INTEGRATION.md) and this scenario reports it and fails only if the break is outside what the divisor's own
       tolerance (LP-2.1: 0.5 % for a commander) allows, or longer than the standard's bound. The time is derived from what the engine really programmed (the divisor and BRK13 read
       back from the SCI model) and the bus clock the port was built for; the models' bus carries the nominal bit, so the wire's own figure is the bench's to measure with a scope. */
    unsigned long long sbr;
    unsigned long long local_ps;           /* one local bit in picoseconds */
    unsigned long long brk_ns;
    unsigned long long nominal_ns = 13ULL * 1000000000ULL / 19200ULL;
    unsigned long long short_ns;
    unsigned long hundredths;

    setup();
    vb_run_for_us(MS(2));
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_SR2) & LINP_SR2_BRK13, (unsigned long)LINP_SR2_BRK13);     /* 13 bits, not the SCI's default of 10 */
    sbr = sim_sci_regs(HW0, SIM_REG_SBR);
    CHECK(sbr != 0ULL);
    local_ps = (16ULL * sbr * 1000000000000ULL) / (unsigned long long)LINP_BUS_HZ;
    brk_ns = (13ULL * local_ps) / 1000ULL;
    short_ns = (brk_ns < nominal_ns) ? (nominal_ns - brk_ns) : 0ULL;
    hundredths = (unsigned long)((brk_ns * 100ULL + 26041ULL) / (1000000000ULL / 19200ULL));                   /* rounded */
    printf("  commander break: 13 local bits of %llu ps = %llu ns = %lu.%02lu nominal bit times (nominal 13 = %llu ns); shortfall %llu ns (%llu.%02llu %%)\n", local_ps, brk_ns,
           hundredths / 100UL, hundredths % 100UL, nominal_ns, short_ns, ((short_ns * 10000ULL + nominal_ns / 2ULL) / nominal_ns) / 100ULL, ((short_ns * 10000ULL + nominal_ns / 2ULL) / nominal_ns) % 100ULL);
    CHECK(brk_ns * 1000ULL >= nominal_ns * 995ULL);                      /* no shorter than the commander's divisor tolerance (0.5 %) allows */
    CHECK(brk_ns <= (26ULL * 1000000000ULL / 19200ULL) + (6ULL * 1000000000ULL / 19200ULL) / 10ULL);   /* and no longer than 26.6 nominal bit times */
    /* and what the engine sends goes out as a break the bus model recognises: the frames of a run start with one of the length the model carries */
    start_normal();
    vb_run_for_us(MS(30));
    CHECK(vb_frame_count(0U) >= 2UL);
    CHECK(count_of(HW1, LIN_RECV_BREAK_FIELD_OK) >= 2UL);
    return 0;
}

/* ---- LP-8.3, LP-11.9: the idle window from the last transition of the bus (T:idle_window_from_transition) ------------------------------------------ */
#ifndef IDLE_MS
#define IDLE_MS 5000UL
#endif

static vb_time_t sleep_time_after(vb_time_t origin)
{
    while (vb_now_ns() < origin + 1000000ULL)                             /* the origin may still be ahead: the frame or the dominant level is scheduled, not yet over */
    {
        vb_run_for_us(50UL);
    }
    while (!asleep(LI1) && (vb_now_ns() - origin < 11000000000ULL))
    {
        vb_run_for_us(50UL);
    }
    return asleep(LI1) ? (vb_now_ns() - origin) : 0ULL;
}

#if defined(SIM_HAS_INJECT_DOMINANT)
#define INJECT_DOMINANT(sci, after, len) sim_inject_dominant((sci), (after), (len))
#else
/* a model without a UART-only dominant level: the three kinds that hold the bus dominant (2, 4, 6) cannot be shown on it and say so */
#define INJECT_DOMINANT(sci, after, len) (printf("  this model cannot hold a dominant level: kind not shown\n"), exit(0))
#endif

static int idle_window_from_transition(void)
{
    /* The standard measures the responder's idle window from the LAST TRANSITION of the bus signal and requires 4 s < t < 10 s from it (ISO 17987-6 PT-CT 64 and 65). The port
       reports an event late (`L`, the tick the CPU leg gives the core and its latency, a UART byte's stop bit) and, for a dominant stretch, early (`E`, a break at 10 bit times, a pulse
       at its start); the kinds of last event are those of the tests (LP-11.9): 0 a complete frame; 1 a wake-up pulse of 5 bit times, then recessive; 2 the same pulse, then the bus held
       dominant for 10 s (the node sleeps 4 to 10 s after the START of the dominant level and wakes on a later pulse that follows 1 ms of recessive); 3 a break and sync field, then
       recessive; 4 the same, then dominant; 5 a frame cut off after its third data byte, then recessive; 6 the same, then dominant; 7 a power-up, then a wake-up pulse after 100 ms.
       Parameters: the kind, the phase of the 500 us tick in us. Built for the configured idle time in IDLE_MS (4000, 5000, 9999). */
    static const l_u8 d3[3] = { 0x11U, 0x22U, 0x33U };
    long kind = bench_arg(0, 0L);
    unsigned long phase = (unsigned long)bench_arg(1, 0L);
    vb_fault_t drop_pid = { 0, -1, 16, 1, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };      /* the PID byte of the header never arrives: break and sync, no more */
    vb_fault_t drop_sum = { 0, -1, 1, 5, 0U, 0xFFU, VB_FAULT_DROP, 0xFFFFFFFFU, 1 };       /* the checksum of id 1 never arrives: three data bytes and no more */
    vb_time_t origin = 0ULL;
    vb_time_t t;
    int dominant_from_origin = 0;
    unsigned long n_ticks = ((unsigned long)IDLE_MS * 1000UL + TIME_OUT_UNIT_US - 1UL) / TIME_OUT_UNIT_US;

    setup();
    vb_set_timer_phase_ns((vb_time_t)phase * 1000ULL);
    if (kind == 0L)
    {
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);                       /* the header of RespA: the node answers it, a complete frame */
        vb_run_for_us(MS(15));
        origin = vb_last_transition_ns(0U);
    }
    else if ((kind == 1L) || (kind == 2L))
    {
        vb_inject_pulse(0U, 1000UL, 260UL);                               /* 5 bit times */
        vb_run_for_us(MS(3));
        origin = vb_last_transition_ns(0U);
        if (kind == 2L)
        {
            origin = vb_now_ns() + 1000000ULL;                            /* 1 ms of recessive, then the level goes dominant and stays: the last transition is its start */
            INJECT_DOMINANT(HW1, 1000UL, 10000000UL);
            dominant_from_origin = 1;
        }
    }
    else if ((kind == 3L) || (kind == 4L))
    {
        CHECK(vb_add_fault(&drop_pid) >= 0);
        vb_script_frame(0U, 1000UL, 16U, NULL, 0U);
        origin = vb_last_transition_ns(0U) - 10ULL * VB_BIT_NS;           /* the model put the PID on the bus: the sync byte ended one byte time earlier */
        dominant_from_origin = (kind == 4L);
    }
    else if ((kind == 5L) || (kind == 6L))
    {
        CHECK(vb_add_fault(&drop_sum) >= 0);
        vb_script_frame(0U, 1000UL, 1U, d3, 3U);
        origin = vb_last_transition_ns(0U) - 10ULL * VB_BIT_NS;           /* likewise the checksum */
        dominant_from_origin = (kind == 6L);
    }
    else
    {
        vb_inject_pulse(0U, 100000UL, 400UL);                             /* the bus has been silent since power-up; the pulse comes after 100 ms */
        vb_run_for_us(MS(102));
        origin = vb_last_transition_ns(0U);
    }
    if (dominant_from_origin && (kind != 2L))
    {
        INJECT_DOMINANT(HW1, (unsigned long)((origin - vb_now_ns()) / 1000ULL), 10000000UL);
    }
    CHECK(origin > 0ULL);
    t = sleep_time_after(origin);
    printf("  idle_timeout_ms %lu (%lu ticks), timer phase %lu us, kind %ld: asleep %llu us after the last transition\n", (unsigned long)IDLE_MS, n_ticks, phase, kind,
           (unsigned long long)(t / 1000ULL));
    CHECK(asleep(LI1));
    CHECK(t > 4000000000ULL);                                             /* strict at both ends (PT-CT 64) */
    CHECK(t < 10000000000ULL);
    if (kind == 2L)
    {
        /* the bus is released after 10 s of dominant; 1 ms later a wake-up pulse: the node that slept with the bus held dominant wakes on it */
        vb_run_for_us(MS(10050) - (unsigned long)((vb_now_ns() - origin) / 1000ULL));
        CHECK(asleep(LI1));
        vb_inject_pulse(0U, 1000UL, 400UL);
        vb_run_for_us(MS(5));
        CHECK(!asleep(LI1));
        CHECK(count_of(HW1, LIN_WAKEUP_SIGNAL) >= 1UL);
    }
    return 0;
}

static const scenario_t scenarios[] = {
    { "init_results", init_results, SC_ARGS },
    { "seam_vectors", seam_vectors, 0U },
    { "driver_calls_return_zero", driver_calls_return_zero, 0U },
    { "sci_registers_after_init", sci_registers_after_init, 0U },
    { "cpu_never_touches_the_sci", cpu_never_touches_the_sci, 0U },
    { "diag_and_trace", diag_and_trace, 0U },
    { "wrong_clock", wrong_clock, 0U },
    { "wrong_timer_period", wrong_timer_period, 0U },
    { "errors_are_counted", errors_are_counted, 0U },
    { "bit_error_counted", bit_error_counted, 0U },
    { "real_overrun", real_overrun, 0U },
    { "break_length", break_length, 0U },
    { "wake_pulse_uart", wake_pulse_uart, SC_ARGS },
    { "init_from_sleep", init_from_sleep, 0U },
    { "decision_latency", decision_latency, 0U },
    { "holdoff_overflow", holdoff_overflow, 0U },
    { "tick_replay", tick_replay, 0U },
    { "race_at_every_testpoint", race_at_every_testpoint, 0U },
    { "sleep_beats_older_events", sleep_beats_older_events, 0U },
    { "stale_decision", stale_decision, 0U },
    { "xgate_off_init_fails_safe", xgate_off_init_fails_safe, 0U },
    { "channel_not_routed", channel_not_routed, 0U },
    { "ownership_checker_trips", ownership_checker_trips, SC_ARGS },
    { "counters_saturate_and_totals_carry", counters_saturate_and_totals_carry, 0U },
    { "totals_pass_an_hours_traffic", totals_pass_an_hours_traffic, 0U },
    { "rx_event_carries_all_eight_bytes", rx_event_carries_all_eight_bytes, 0U },
    { "stale_decision_puts_nothing_on_the_bus", stale_decision_puts_nothing_on_the_bus, 0U },
    { "a_lone_break_restarts_the_idle_count", a_lone_break_restarts_the_idle_count, 0U },
    { "a_lone_byte_restarts_the_idle_count", a_lone_byte_restarts_the_idle_count, 0U },
    { "orphan_means_no_frame_at_all", orphan_means_no_frame_at_all, 0U },
    { "a_header_that_finds_no_response_yet_is_no_short_response", a_header_that_finds_no_response_yet_is_no_short_response, 0U },
    { "a_bit_error_with_no_echo_in_the_pid_is_a_readback_error", a_bit_error_with_no_echo_in_the_pid_is_a_readback_error, 0U },
    { "a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error", a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error, 0U },
    { "a_framing_error_in_the_pid_abandons_the_header", a_framing_error_in_the_pid_abandons_the_header, 0U },
    { "a_response_cut_off_after_one_byte_is_a_partial_response", a_response_cut_off_after_one_byte_is_a_partial_response, 0U },
    { "sleep_drops_the_events_still_in_the_ring", sleep_drops_the_events_still_in_the_ring, 0U },
    { "the_node_is_idle_after_a_response_timeout", the_node_is_idle_after_a_response_timeout, 0U },
    { "the_engine_is_told_to_abort_after_a_response_timeout", the_engine_is_told_to_abort_after_a_response_timeout, 0U },
    { "the_tick_backlog_is_counted", the_tick_backlog_is_counted, 0U },
    { "a_late_xgate_tick_thread_is_counted", a_late_xgate_tick_thread_is_counted, 0U },
    { "a_timeout_armed_during_a_replay_ignores_older_ticks", a_timeout_armed_during_a_replay_ignores_older_ticks, 0U },
    { "transmit_status_of_a_two_byte_response", transmit_status_of_a_two_byte_response, 0U },
    { "transmit_status_of_an_eight_byte_response", transmit_status_of_an_eight_byte_response, 0U },
    { "xgie_off_init_fails_safe", xgie_off_init_fails_safe, 0U },
    { "shared_blocks_at_odd_addresses_are_refused", shared_blocks_at_odd_addresses_are_refused, 0U },
    { "hal_constants_match_the_manual", hal_constants_match_the_manual, 0U },
    { "port_uninitialised_instance_safe", port_uninitialised_instance_safe, 0U },
    { "commander_break_length", commander_break_length, 0U },
    { "idle_window_from_transition", idle_window_from_transition, SC_ARGS },
};

int main(int argc, char **argv)
{
    (void)IDS;
    (void)frame_is;
    return run_main(argc, argv, scenarios, (unsigned)(sizeof(scenarios) / sizeof(scenarios[0])));
}
