/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * port_bench_sci.c - the CPU-engine S12 port's own scenarios (ports/s12-sci/): what the bench's scenarios cannot say about a port because they never see a UART, a timer or an
 * interrupt controller. Same conventions as tests/ports/s12x-xgate/c/port_bench.c, whose scenarios that do not depend on the XGATE are used as they are (the file is included, its main
 * renamed, and the scenarios this table does not list are compiled and not run: they name the XGATE and have a CPU-engine counterpart below); each scenario names the bring-up failure,
 * the requirement or the design rule it shows. One program per PART (XET256, G96: the part table and the models of each), a commander on LI0 and a responder on LI1 on one virtual bus.
 */

#include "bench_common.h"

#include "linp_diag.h"
#include "linp_hal.h"
#include "sim.h"

/* The XGATE port's scenarios about the XGATE itself call these; they are compiled with the file and not run here. */
static void sim_set_xgate_enabled(int on) { (void)on; }
static void sim_set_xgie(int on) { (void)on; }
static void sim_set_addr_skew(unsigned long skew) { (void)skew; }
static unsigned long sim_xgate_runs(unsigned ch) { (void)ch; return 0UL; }
static void sim_run_xgate_now(void) { sim_irq_now(); }
#ifndef LINP_CH_SWT0
#define LINP_CH_SWT0 0x39U                      /* the XGATE's software trigger channel: named by scenarios that are not run here */
#endif

#define main xgate_port_bench_main                  /* the XGATE port's table and main are not used */
#define scenarios xgate_port_scenarios
#include "../../s12x-xgate/c/port_bench.c"
#undef scenarios
#undef main

/* ======================================================================================================================================================================== */
/* The CPU-engine port's own scenarios                                                                                                                                      */
/* ======================================================================================================================================================================== */

/* ---- the part table, from the reference manuals, typed here and not read from the macros ----------------------------------------------------------------------------- */
static int part_table_matches_the_manual(void)
{
    /* The port's macros and the models read the same table, so a wrong base address or vector is wrong in both and every other scenario agrees with itself. These are the numbers of the
       MC9S12XE reference manual (Rev. 1.25: device overview, memory map and interrupt vector table; INT; PIT) and of the MC9S12G reference manual (Rev. 1.28: the same), typed out here. */
    static const struct { const char *name; unsigned long got; unsigned long want; } k[] = {
#if defined(LINP_PART_XET256)
        { "SCI0 base", LINP_SCI0_BASE, 0x00C8UL }, { "SCI1 base", LINP_SCI1_BASE, 0x00D0UL }, { "SCI2 base", LINP_SCI2_BASE, 0x00B8UL },
        { "SCI0 vector", LINP_SCI0_VECTOR, 0x00D6UL }, { "SCI1 vector", LINP_SCI1_VECTOR, 0x00D4UL }, { "SCI2 vector", LINP_SCI2_VECTOR, 0x008AUL },
        { "channel of the SCI0 vector", LINP_CH_SCI0, 0x6BUL }, { "channel of the SCI1 vector", LINP_CH_SCI1, 0x6AUL }, { "channel of the SCI2 vector", LINP_CH_SCI2, 0x45UL },
        { "tick: PIT channel 0 vector", LINP_TICK_VECTOR, 0x007AUL }, { "tick: PIT channel 0 channel", LINP_CH_PIT0, 0x3DUL },
        { "doorbell: PIT channel 1 vector", LINP_DOORBELL_VECTOR, 0x0078UL }, { "doorbell: PIT channel 1 channel", LINP_CH_DOORBELL, 0x3CUL },
        { "ECT TCNT", LINP_TCNT_ADDR, 0x0044UL }, { "PIT base", LINP_PIT_BASE, 0x0340UL },
        { "INT_CFADDR", LINP_INT_CFADDR_ADDR, 0x0127UL }, { "INT_CFDATA0", LINP_INT_CFDATA_ADDR, 0x0128UL },
        { "levels exist", LINP_PART_HAS_INT_LEVELS, 1UL },
#else
        { "SCI0 base", LINP_SCI0_BASE, 0x00C8UL }, { "SCI1 base", LINP_SCI1_BASE, 0x00D0UL }, { "SCI2 base", LINP_SCI2_BASE, 0x00E8UL },
        { "SCI0 vector", LINP_SCI0_VECTOR, 0x00D6UL }, { "SCI1 vector", LINP_SCI1_VECTOR, 0x00D4UL }, { "SCI2 vector", LINP_SCI2_VECTOR, 0x00C2UL },
        { "channel of the SCI0 vector", LINP_CH_SCI0, 0x6BUL }, { "channel of the SCI1 vector", LINP_CH_SCI1, 0x6AUL }, { "channel of the SCI2 vector", LINP_CH_SCI2, 0x61UL },
        { "tick: TIM channel 0 vector", LINP_TICK_VECTOR, 0x00EEUL }, { "tick: TIM channel 0 channel", LINP_CH_PIT0, 0x77UL },
        { "TIM TCNT", LINP_TCNT_ADDR, 0x0044UL }, { "TIM base", LINP_TIM_BASE, 0x0040UL },
        { "levels exist", LINP_PART_HAS_INT_LEVELS, 0UL },
#endif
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
    CHECK_EQ(LINP_SCI_VECTOR_OF(0U), 2UL * LINP_CH_SCI0);                /* the channel of a vector is its address divided by two */
    CHECK_EQ(LINP_SCI_VECTOR_OF(1U), 2UL * LINP_CH_SCI1);
    CHECK_EQ(LINP_SCI_VECTOR_OF(2U), 2UL * LINP_CH_SCI2);
    CHECK_EQ(LINP_TICK_VECTOR, 2UL * LINP_CH_PIT0);
    return 0;
}

/* The S12SCIV5 registers: the same numbers for both parts (the two chapters 20 are word for word the same, revision 05.05); typed from RM chapter 20, tables 20-6 to 20-12. */
static int sci_block_constants_match_the_manual(void)
{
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

static int sci_registers_after_init_part(void)
{
    const unsigned long want_sbr = (LINP_BUS_HZ == 48000000UL) ? 156UL : 78UL;      /* bus / (16 * 19200): 156.25 at 48 MHz, 78.1 at 24 MHz (RM 20.3.2.1): +0.16 % in both */

    setup();
    vb_run_for_us(MS(1));
    CHECK_EQ(sim_sci_regs(HW0, SIM_REG_SBR), want_sbr);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SBR), want_sbr);
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_CR2), (unsigned long)(LINP_CR2_TE | LINP_CR2_RE | LINP_CR2_RIE));    /* only RIE: no TDRE, TC or idle interrupt */
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_SR2) & (LINP_SR2_AMAP | LINP_SR2_BRK13), (unsigned long)(LINP_SR2_AMAP | LINP_SR2_BRK13));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR2), (unsigned long)(LINP_ACR2_BKDFE | (LINP_BERRM << 1)));
    CHECK_EQ(sim_sci_regs(HW1, SIM_REG_ACR1), (unsigned long)(LINP_ACR1_BKDIE | LINP_ACR1_BERRIE));
    return 0;
}

static int diag_part(void)
{
    linp_diag_t d0;
    linp_diag_t d1;
    linp_diag_t dx;
    linp_trace_t t;

    setup();
    start_normal();
    vb_run_for_us(MS(250));
    d0 = diag(HW0);
    d1 = diag(HW1);
    CHECK_EQ(d0.enabled, 1UL);
    CHECK(d0.mode >= LINP_M_IDLE && d0.mode <= LINP_M_TX);
#if defined(LINP_PART_XET256)
    CHECK_EQ(d0.xgprio, (unsigned long)LINP_SCI_IRQ_LEVEL);              /* the level of this SCI's vector as the interrupt module has it */
#else
    CHECK_EQ(d0.xgprio, 0UL);                                            /* the S12G has no priority levels: the field says so */
#endif
    CHECK_EQ(d0.xgie, 1UL);
    CHECK_EQ(d0.shared_even, 1UL);
    CHECK(d0.xg.brk >= 20U);
    CHECK(d0.xg.tx_ok >= 8U);
    CHECK(d0.xg.rx_ok >= 8U);
    CHECK_EQ(d0.xg.fe + d0.xg.ovr + d0.xg.nf + d0.xg.csum + d0.xg.rdbk + d0.xg.berr + d0.xg.hdr + d0.xg.evdrop, 0UL);   /* a clean run counts nothing */
    CHECK_EQ(d1.xg.fe + d1.xg.ovr + d1.xg.nf + d1.xg.csum + d1.xg.rdbk + d1.xg.berr + d1.xg.hdr + d1.xg.evdrop, 0UL);
    CHECK_EQ(d0.tick_lost + d0.tick_merged + d1.tick_lost + d1.tick_merged, 0UL);
    CHECK(d0.tick >= 490U && d0.tick <= 501U);                           /* 250 ms of 500 us ticks */
    CHECK(d0.xg.dec_n >= 20U);
    CHECK_EQ(LINP_DiagGet(5U, &dx), 1UL);
    CHECK_EQ(dx.enabled, 0UL);
    CHECK(LINP_DiagTrace(1U, 0U, &t) >= 30U);                            /* the CPU side's trace ring has what the core was told */
    return 0;
}

/* Bring-up failure 1: the clock the software believes is not the clock the part has (the S12G's 24 MHz under a divisor computed for 48, or the other way round). */
static void phys_half(void)
{
    sim_config()->phys_bus_hz = LINP_BUS_HZ / 2UL;
}

static int wrong_clock_part(void)
{
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    linp_diag_t dg;
    unsigned long rx_ok_before;
    unsigned i;

    vb_reset();
    phys_half();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 10U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(MS(120));
    dg = diag(HW1);
    CHECK(dg.xg.fe >= 10U);                                            /* half the rate: the bad stop bits are counted ... */
    CHECK_EQ(dg.xg.rx_ok, 0UL);                                        /* ... nothing is decoded ... */
    CHECK_EQ(count_of(HW1, LIN_RX_COMPLETED), 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    sim_config()->phys_bus_hz = LINP_BUS_HZ;                           /* ... and the node recovers when the clock is right */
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

/* ---- the interrupt module ------------------------------------------------------------------------------------------------------------------------------------------------ */
static int interrupt_levels_are_programmed(void)
{
    /* S12XINTV2 (RM 6.3.2.4): INT_CFDATA of each vector, RQST = 0 (the CPU takes it) and PRIOLVL = the build's level; the vector an application's XGATE set-up routed to the XGATE earlier is taken
       back. The S12G's S12SINTV1 has no such register and the model stops the run if the port touches one. */
    setup();
    vb_run_for_us(MS(1));
#if defined(LINP_PART_XET256)
    CHECK_EQ(sim_int_cfdata(LINP_CH_SCI2), (unsigned long)LINP_SCI_IRQ_LEVEL);
    CHECK_EQ(sim_int_cfdata(LINP_CH_SCI1), (unsigned long)LINP_SCI_IRQ_LEVEL);
    CHECK_EQ(sim_int_cfdata(LINP_CH_PIT0), (unsigned long)LINP_TICK_IRQ_LEVEL);
#if LINP_RAISED
    CHECK_EQ(sim_int_cfdata(LINP_CH_DOORBELL), (unsigned long)LINP_RTI_IRQ_LEVEL);
#endif
    CHECK_EQ(diag(HW1).xgprio, (unsigned long)LINP_SCI_IRQ_LEVEL);
#else
    CHECK_EQ(sim_bus_reads(0x127U) + sim_bus_writes(0x127U) + sim_bus_reads(0x128U) + sim_bus_writes(0x128U), 0UL);
    CHECK_EQ(diag(HW1).xgprio, 0UL);
#endif
    return 0;
}

static void stale_routes(void)
{
    sim_route_to_xgate(LINP_CH_SCI1);
    sim_route_to_xgate(LINP_CH_SCI2);
    sim_route_to_xgate(LINP_CH_PIT0);
}

static int a_stale_xgate_route_is_taken_back(void)
{
    /* An application's XGATE set-up routes LIN channels to the XGATE (RQST = 1); a CPU-engine build that still runs it would see no interrupt at all. LIN_DRV_Init writes the vector's
       configuration with RQST clear, whatever it found. Only a part with the S12XINTV2 can have a stale route; on the S12G the scenario is the plain run. */
    unsigned long rx;

    setup_with(stale_routes);
    start_normal();
    vb_run_for_us(MS(300));
    rx = count_of(HW1, LIN_RX_COMPLETED);
    vb_run_for_us(MS(150));
    CHECK(count_of(HW1, LIN_RX_COMPLETED) > rx + 5UL);
    CHECK_EQ(sim_xgate_requests(LINP_CH_SCI1) + sim_xgate_requests(LINP_CH_SCI2) + sim_xgate_requests(LINP_CH_PIT0), 0UL);
#if defined(LINP_PART_XET256)
    CHECK_EQ(sim_int_cfdata(LINP_CH_SCI1) & 0x80UL, 0UL);
    CHECK_EQ(sim_int_cfdata(LINP_CH_PIT0) & 0x80UL, 0UL);
#endif
    return 0;
}

static void unroute_responder_vector(void)
{
    sim_unroute(chan_of(HW1));
}

static int a_vector_the_table_does_not_name_is_a_deaf_interface(void)
{
    /* Bring-up failure 5 ("no frames at all"): the application's CPU vector table does not name the port's routine for the SCI, so its interrupt goes to the default handler and the engine never
       runs. The commander side works; the responder never hears anything. The models count the request that found no routine. */
    setup_with(unroute_responder_vector);
    start_normal();
    vb_run_for_us(MS(150));
    CHECK_EQ(sim_cpu_isr_runs(chan_of(HW1)), 0UL);
    CHECK(sim_cpu_vector_hits(chan_of(HW1)) > 0UL);
    CHECK_EQ(count_of(HW1, LIN_PID_OK), 0UL);
    CHECK(sim_cpu_isr_runs(chan_of(HW0)) > 20UL);
    return 0;
}

/* ---- where the engine and the core run ---------------------------------------------------------------------------------------------------------------------------------- */
static int callbacks_run_in_the_expected_interrupts(void)
{
    /* DESIGN.md section 3: at the RTI's level the interrupt that ran the engine hands the core its events at once, in the same interrupt (and the tick interrupt runs the core's timeout service); above
       it the engine's interrupts hand over nothing and the DOORBELL, at the RTI's level, does: the core never runs on top of l_sch_tick. No event reaches the core outside an interrupt. */
    unsigned long in_sci;
    unsigned long in_tick;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    CHECK(asleep(LI1));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(10));
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(200));
    in_sci = sim_events_in_isr((int)LINP_CH_SCI0) + sim_events_in_isr((int)LINP_CH_SCI1) + sim_events_in_isr((int)LINP_CH_SCI2);
    in_tick = sim_events_in_isr((int)LINP_CH_PIT0);
    CHECK_EQ(sim_events_in_isr(-1), 0UL);
#if LINP_RAISED
    CHECK_EQ(in_sci + in_tick, 0UL);
    CHECK(sim_events_in_isr((int)LINP_CH_DOORBELL) > 50UL);
    CHECK(sim_cpu_isr_runs(LINP_CH_DOORBELL) > 50UL);
#else
    CHECK(in_sci > 50UL);
    (void)in_tick;
#endif
    return 0;
}

static int the_engine_is_never_entered_unmasked(void)
{
    /* The engine is entered by an interrupt (the I bit is set on entry) or by the command producer inside its critical section: nothing else. The model stops the run if it is entered with the I bit
       clear; the count is the report. */
    setup();
    start_normal();
    vb_run_for_us(MS(300));
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    vb_run_for_us(MS(80));
    l_ifc_wake_up(LI1);
    vb_run_for_us(MS(30));
    CHECK(l_ifc_init(LI1) == 0);
    CHECK(LIN_DRV_GoToSleepMode(HW1) == 0);
    CHECK(LIN_DRV_GotoIdleState(HW1) == 0);
    vb_run_for_us(MS(30));
    CHECK_EQ(sim_engine_entries_unmasked(), 0UL);
    CHECK(sim_ownership_checks() > 100UL);
    return 0;
}

static unsigned long cs_points;
static unsigned long cs_violations;

static unsigned long all_isr_runs(void)
{
    return sim_cpu_isr_runs(LINP_CH_SCI0) + sim_cpu_isr_runs(LINP_CH_SCI1) + sim_cpu_isr_runs(LINP_CH_SCI2) + sim_cpu_isr_runs(LINP_CH_PIT0)
#if LINP_RAISED
           + sim_cpu_isr_runs(LINP_CH_DOORBELL)
#endif
        ;
}

static void tp_interrupts_now(unsigned n)
{
    unsigned long before = all_isr_runs();

    (void)n;
    cs_points++;
    sim_irq_now();                          /* the interrupts that are requested are taken now if the CPU would take them: inside a critical section or an interrupt it does not */
    if (all_isr_runs() != before)
    {
        cs_violations++;
    }
}

static int an_interrupt_never_enters_a_critical_section(void)
{
    /* DESIGN.md section 4: the producer of a ring and the engine's command entry run with the I bit set; at every test point of the CPU side (a command written and not yet published, published,
       before and after a callback) the model offers every pending interrupt to the CPU, and none starts. The run is the same as without the offers. */
    unsigned long frames;
    unsigned long rx;

    setup();
    sim_set_testpoint(tp_interrupts_now);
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
    CHECK(cs_points > 200UL);
    CHECK_EQ(cs_violations, 0UL);
    return 0;
}

/* ---- the cost of an RTI pass, and what raising the level buys ------------------------------------------------------------------------------------------------------------ */
static int holdoff_by_the_rti(unsigned long hold_us, unsigned long *ovr, unsigned long *rx_ok, unsigned long *isr_during, unsigned long *events_during)
{
    /* A scripted third-party commander sends frames back to back; the application's RTI pass (code at the RTI's level 1, with the I bit clear as RTI_ISR_ALLOW_NESTING makes it) holds from 27.0 ms,
       in the middle of the response of the third frame (its data bytes end at 27.29, 27.81 ms ...), for `hold_us`. */
    static const l_u8 d[8] = { 1U, 2U, 3U, 4U, 5U, 6U, 7U, 8U };
    unsigned i;
    unsigned long isr0;
    unsigned long ev0;

    vb_reset();
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI1) == 0);
    for (i = 0U; i < 6U; i++)
    {
        vb_script_frame(0U, 5000UL + (unsigned long)i * 10000UL, 1U, d, 8U);
    }
    vb_run_for_us(27000UL);
    isr0 = sim_cpu_isr_runs(chan_of(HW1));
    ev0 = sim_events_in_isr((int)chan_of(HW1)) + sim_events_in_isr((int)LINP_CH_PIT0)
#if LINP_RAISED
          + sim_events_in_isr((int)LINP_CH_DOORBELL)
#endif
        ;
    sim_cpu_busy_until(vb_now_ns() + hold_us * 1000ULL);
    vb_run_for_us(hold_us - 1UL);
    *isr_during = sim_cpu_isr_runs(chan_of(HW1)) - isr0;
    *events_during = sim_events_in_isr((int)chan_of(HW1)) + sim_events_in_isr((int)LINP_CH_PIT0)
#if LINP_RAISED
                     + sim_events_in_isr((int)LINP_CH_DOORBELL)
#endif
                     - ev0;
    vb_run_for_us(MS(60));
    *ovr = diag(HW1).xg.ovr;
    *rx_ok = diag(HW1).xg.rx_ok;
    return 0;
}

static int an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised(void)
{
    /* The reason the XGATE took the byte engine off the CPU, and the one-variable question of the CPU-engine variant: the SCI interrupt at the RTI's level waits
       for an RTI pass in progress; a hold-off of more than one byte time (521 us) from the first byte it delays overruns the next byte. At a level above the RTI's the SCI interrupt is taken
       during the pass (the RTI clears I), the engine goes on, and only the core's callbacks wait for the pass to end. A part without levels (the S12G) waits like the first case. */
    unsigned long ovr;
    unsigned long rx_ok;
    unsigned long isr_during;
    unsigned long events_during;

    (void)holdoff_by_the_rti(600UL, &ovr, &rx_ok, &isr_during, &events_during);          /* ends before the second byte does: costs nothing at any level */
    CHECK_EQ(ovr, 0UL);
    CHECK_EQ(rx_ok, 6UL);
    (void)holdoff_by_the_rti(1100UL, &ovr, &rx_ok, &isr_during, &events_during);         /* two bytes end inside the hold-off (the scripted response starts 4 bit times after the PID: 27.50, 28.02 ms) */
#if LINP_RAISED
    CHECK_EQ(ovr, 0UL);
    CHECK_EQ(rx_ok, 6UL);
    CHECK(isr_during >= 2UL);                                                            /* the engine's interrupts ran during the pass ... */
    CHECK_EQ(events_during, 0UL);                                                        /* ... and the core was told nothing until it was over */
#else
    CHECK(ovr > 0UL);
    CHECK(rx_ok < 6UL);
    CHECK_EQ(isr_during, 0UL);                                                           /* the interrupt waited for the end of the pass */
#endif
    return 0;
}

/* ---- the tick ---------------------------------------------------------------------------------------------------------------------------------------------------------- */
static int a_held_off_tick_is_counted_and_the_rate_comes_back(void)
{
    /* A 1.2 ms pass at the RTI's level holds the tick interrupt off for two periods. The PIT (the TIM's compare, the next one a counter wrap away) cannot raise two interrupts: the engine's counter,
       which compares the counter's time stamps, counts the period that is gone as merged (tick_merged, part of tick_lost: the core's timeouts ran slow by that many); the CPU side replays nothing,
       because it cannot. Above the RTI's level the tick interrupt is taken and only the core's service waits, so nothing is merged and the CPU side replays. Either way the rate is back after it.
       (The engine's lateness detector works on the 16-bit counter: a pass of 1.36 ms or more aliases and is not counted; DESIGN.md section 6.) */
    linp_diag_t d;
    unsigned long t0;
    unsigned long dt;

    setup();
    start_normal();
    vb_run_for_us(MS(100));
    sim_cpu_busy_until(vb_now_ns() + 1200000ULL);
    vb_run_for_us(MS(100));
    d = diag(HW1);
#if LINP_RAISED
    CHECK_EQ(d.tick_merged, 0UL);
    CHECK_EQ(d.tick_lost, 0UL);
    CHECK(d.tick_replayed >= 1UL);
#else
    CHECK(d.tick_merged >= 1UL);
    CHECK_EQ(d.tick_lost, (unsigned long)d.tick_merged);
#if defined(LINP_PART_XET256)
    CHECK(sim_tick_hw_merges() >= 1UL);                                                  /* the PIT's time-out flag was still set: the hardware merged them */
#endif
#endif
    t0 = d.tick;
    vb_run_for_us(MS(100));
    dt = (unsigned long)(diag(HW1).tick - t0);
    CHECK(dt >= 199UL && dt <= 201UL);                                                   /* 2000 ticks a second again */
    return 0;
}

static int the_tick_period_is_what_the_registers_say(void)
{
    /* PIT: (PITMTLD0 + 1) * (PITLD0 + 1) / f_bus (RM 18.4) with the load the port computes from LINP_BUS_HZ; TIM: a compare TCn advanced by LINP_TCNT_PER_TICK counts of the 24 MHz counter. 500 us, to the
       count: the registers are read back from the model. */
    linp_diag_t d;

    setup();
    vb_run_for_us(MS(1));
#if defined(LINP_PART_XET256)
    CHECK_EQ(sim_bus_peek8(0x340U) & 0x80U, 0x80U);                                      /* PITCFLMT.PITE */
    CHECK_EQ(sim_bus_peek8(0x342U) & 0x01U, 0x01U);                                      /* PITCE: channel 0 */
    CHECK_EQ(sim_bus_peek8(0x344U) & 0x01U, 0x01U);                                      /* PITINTE: channel 0 */
    CHECK_EQ(sim_bus_peek8(0x346U), 0x00U);                                              /* PITMTLD0 */
    CHECK_EQ(((unsigned long)sim_bus_peek8(0x348U) << 8) | sim_bus_peek8(0x349U), (LINP_BUS_HZ / 2000UL) - 1UL);      /* 23999 at 48 MHz */
#else
    CHECK_EQ(sim_bus_peek8(0x40U) & 0x01U, 0x01U);                                       /* TIOS: channel 0 is an output compare */
    CHECK_EQ(sim_bus_peek8(0x4CU) & 0x01U, 0x01U);                                       /* TIE: its interrupt */
    CHECK_EQ(sim_bus_peek8(0x6CU) & 0x01U, 0x01U);                                       /* OCPD: its pin is disconnected */
#endif
    vb_run_for_us(MS(100));
    d = diag(HW1);
    CHECK(d.tick >= 199U && d.tick <= 203U);                                             /* 101 ms of 500 us ticks */
    return 0;
}

static void application_registers(void)
{
#if defined(LINP_PART_XET256)
    sim_bus_poke8(0x344U, 0x04U);                                                        /* PITINTE: another channel's interrupt, the application's */
    sim_bus_poke8(0x342U, 0x04U);                                                        /* PITCE: another channel enabled */
#else
    sim_bus_poke8(0x40U, 0x42U);                                                         /* TIOS: the application's channels 1 and 6 are output compares */
    sim_bus_poke8(0x4CU, 0x42U);                                                         /* TIE: and their interrupts are on */
    sim_bus_poke8(0x6CU, 0x42U);                                                         /* OCPD: and their pins disconnected */
    sim_tim_flag_set(0x40U);                                                             /* the application's channel 6 compare has matched and its flag waits for its interrupt */
#endif
}

static int the_tick_timer_leaves_the_applications_bits_alone(void)
{
    /* The timer module is the application's; the port owns one channel. Setting its bits is one BSET each (the other bits are not read back and written over), and a flag that clears by writing 1 is
       written with a plain store of its own bit: a read-modify-write of TFLG1 would clear every other pending flag. */
    setup_with(application_registers);
    start_normal();
    vb_run_for_us(MS(200));
#if defined(LINP_PART_XET256)
    CHECK_EQ(sim_bus_peek8(0x344U) & 0x04U, 0x04U);
    CHECK_EQ(sim_bus_peek8(0x342U) & 0x04U, 0x04U);
    CHECK_EQ(sim_bus_peek8(0x344U) & 0x01U, 0x01U);
#else
    CHECK_EQ(sim_bus_peek8(0x40U), 0x43U);                                               /* the application's bits and ours */
    CHECK_EQ(sim_bus_peek8(0x4CU), 0x43U);
    CHECK_EQ(sim_bus_peek8(0x6CU), 0x43U);
    CHECK_EQ(sim_tim_flags() & 0x40U, 0x40U);                                            /* its pending flag is still pending after 400 of the port's ticks */
#endif
    CHECK(diag(HW1).tick >= 390U);
    return 0;
}

static int the_timer_rate_that_is_not_500_us_is_visible(void)
{
    /* Bring-up failure 9: a tick source slower than configured (a periodic interrupt of 1.083 ms, say, where 500 us is meant, or, on the S12G, a counter that does not run at 24 MHz) makes the responder sleep late; the
       tick counter in the diagnostics shows it. Same scenario as the XGATE port's wrong_timer_period, with the S12G's timer being the counter itself. */
    return wrong_timer_period();
}

static int bit_error_counted_part(void)
{
    /* two nodes answer one header with different data: the loser's bit-error detector fires (SCIASR1.BERRIF, RM 20.4.5.5), its transmission stops and the engine reports a read-back error. The
       scripted node answers 4 bit times after the PID; the port's answer is its interrupt's latency (the engine's, and above the RTI's level the doorbell's too: half each). */
    static const l_u8 other[8] = { 0x01U, 0xFFU, 0x0FU, 0xF0U, 0x55U, 0xAAU, 0x01U, 0x80U };
    linp_diag_t d;

    setup();
#if LINP_RAISED
    sim_config()->cpu_latency_ns = 104166ULL;
#else
    sim_config()->cpu_latency_ns = 208332ULL;
#endif
    vb_script_responder(0U, 16U, other, 8U);
    start_normal();
    vb_run_for_us(MS(30));
    d = diag(HW1);
    CHECK(d.xg.berr >= 1U);
    CHECK(d.xg.rdbk >= 1U);
    CHECK(count_of(HW1, LIN_READBACK_ERROR) >= 1UL);
    return 0;
}

static int sleep_beats_older_events_in_the_doorbell(void)
{
    /* Above the RTI's level the engine's events wait for the doorbell, so an event can be in flight when the node is put to sleep (the sleep-in-the-callback hazard, docs/reviews/parts/d1-report.md): the events posted
       before the engine took the command carry the old epoch and are dropped, and the node stays asleep. At the RTI's level the events are handed over in the interrupt that posted them, so there is
       nothing in flight and the scenario is the plain sleep. */
    unsigned long wakes;

    setup();
    sim_config()->doorbell_latency_ns = 400000ULL;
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

static const scenario_t scenarios[] = {
    /* the XGATE port's scenarios that do not name the XGATE, as they are */
    { "init_results", init_results, SC_ARGS },
    { "seam_vectors", seam_vectors, 0U },
    { "driver_calls_return_zero", driver_calls_return_zero, 0U },
    { "cpu_never_touches_the_sci", cpu_never_touches_the_sci, 0U },
    { "errors_are_counted", errors_are_counted, 0U },
    { "bit_error_counted", bit_error_counted_part, 0U },
    { "real_overrun", real_overrun, 0U },
    { "break_length", break_length, 0U },
    { "wake_pulse_uart", wake_pulse_uart, SC_ARGS },
    { "init_from_sleep", init_from_sleep, 0U },
    { "ownership_checker_trips", ownership_checker_trips, SC_ARGS },
    { "counters_saturate_and_totals_carry", counters_saturate_and_totals_carry, 0U },
    { "totals_pass_an_hours_traffic", totals_pass_an_hours_traffic, 0U },
    { "a_lone_break_restarts_the_idle_count", a_lone_break_restarts_the_idle_count, 0U },
    { "a_lone_byte_restarts_the_idle_count", a_lone_byte_restarts_the_idle_count, 0U },
    { "orphan_means_no_frame_at_all", orphan_means_no_frame_at_all, 0U },
    { "a_header_that_finds_no_response_yet_is_no_short_response", a_header_that_finds_no_response_yet_is_no_short_response, 0U },
    { "a_bit_error_with_no_echo_in_the_pid_is_a_readback_error", a_bit_error_with_no_echo_in_the_pid_is_a_readback_error, 0U },
    { "a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error", a_bit_error_with_no_echo_in_a_response_byte_is_a_readback_error, 0U },
    { "a_framing_error_in_the_pid_abandons_the_header", a_framing_error_in_the_pid_abandons_the_header, 0U },
    { "a_response_cut_off_after_one_byte_is_a_partial_response", a_response_cut_off_after_one_byte_is_a_partial_response, 0U },
    { "the_node_is_idle_after_a_response_timeout", the_node_is_idle_after_a_response_timeout, 0U },
    { "the_engine_is_told_to_abort_after_a_response_timeout", the_engine_is_told_to_abort_after_a_response_timeout, 0U },
    { "transmit_status_of_a_two_byte_response", transmit_status_of_a_two_byte_response, 0U },
    { "transmit_status_of_an_eight_byte_response", transmit_status_of_an_eight_byte_response, 0U },
    /* this port's */
    { "part_table_matches_the_manual", part_table_matches_the_manual, 0U },
    { "sci_block_constants_match_the_manual", sci_block_constants_match_the_manual, 0U },
    { "sci_registers_after_init_part", sci_registers_after_init_part, 0U },
    { "diag_part", diag_part, 0U },
    { "wrong_clock_part", wrong_clock_part, 0U },
    { "the_timer_rate_that_is_not_500_us_is_visible", the_timer_rate_that_is_not_500_us_is_visible, 0U },
    { "interrupt_levels_are_programmed", interrupt_levels_are_programmed, 0U },
    { "a_stale_xgate_route_is_taken_back", a_stale_xgate_route_is_taken_back, 0U },
    { "a_vector_the_table_does_not_name_is_a_deaf_interface", a_vector_the_table_does_not_name_is_a_deaf_interface, 0U },
    { "callbacks_run_in_the_expected_interrupts", callbacks_run_in_the_expected_interrupts, 0U },
    { "the_engine_is_never_entered_unmasked", the_engine_is_never_entered_unmasked, 0U },
    { "an_interrupt_never_enters_a_critical_section", an_interrupt_never_enters_a_critical_section, 0U },
    { "an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised", an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised, 0U },
    { "a_held_off_tick_is_counted_and_the_rate_comes_back", a_held_off_tick_is_counted_and_the_rate_comes_back, 0U },
    { "the_tick_period_is_what_the_registers_say", the_tick_period_is_what_the_registers_say, 0U },
    { "the_tick_timer_leaves_the_applications_bits_alone", the_tick_timer_leaves_the_applications_bits_alone, 0U },
    { "sleep_beats_older_events_in_the_doorbell", sleep_beats_older_events_in_the_doorbell, 0U },
};

/* The XGATE port's scenarios that name the XGATE or depend on it are compiled with the file above and not run: this reference keeps them from being reported unused. */
static const scenario_t not_run_xgate_only[] = {
    { "bit_error_counted_xgate", bit_error_counted, 0U }, { "sleep_beats_older_events", sleep_beats_older_events, 0U }, { "sci_registers_after_init", sci_registers_after_init, 0U }, { "diag_and_trace", diag_and_trace, 0U }, { "wrong_clock", wrong_clock, 0U },
    { "decision_latency", decision_latency, 0U }, { "holdoff_overflow", holdoff_overflow, 0U }, { "tick_replay", tick_replay, 0U },
    { "race_at_every_testpoint", race_at_every_testpoint, 0U }, { "stale_decision", stale_decision, 0U }, { "xgate_off_init_fails_safe", xgate_off_init_fails_safe, 0U },
    { "channel_not_routed", channel_not_routed, 0U }, { "rx_event_carries_all_eight_bytes", rx_event_carries_all_eight_bytes, 0U },
    { "stale_decision_puts_nothing_on_the_bus", stale_decision_puts_nothing_on_the_bus, 0U }, { "sleep_drops_the_events_still_in_the_ring", sleep_drops_the_events_still_in_the_ring, 0U },
    { "the_tick_backlog_is_counted", the_tick_backlog_is_counted, 0U }, { "a_late_xgate_tick_thread_is_counted", a_late_xgate_tick_thread_is_counted, 0U },
    { "a_timeout_armed_during_a_replay_ignores_older_ticks", a_timeout_armed_during_a_replay_ignores_older_ticks, 0U }, { "xgie_off_init_fails_safe", xgie_off_init_fails_safe, 0U },
    { "shared_blocks_at_odd_addresses_are_refused", shared_blocks_at_odd_addresses_are_refused, 0U }, { "hal_constants_match_the_manual", hal_constants_match_the_manual, 0U },
};

int main(int argc, char **argv)
{
    (void)IDS;
    (void)frame_is;
    (void)not_run_xgate_only;
    (void)blk;
    (void)total;
    return run_main(argc, argv, scenarios, (unsigned)(sizeof(scenarios) / sizeof(scenarios[0])));
}
