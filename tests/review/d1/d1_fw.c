/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * d1_fw.c - audit scenarios: a real application's calling pattern against the open core. The commander is ticked from one
 * timer interrupt at 1.0833 ms which, every 10th time, first runs the application's state machine
 * (test a frame flag, read the signals, clear the flag) and then calls l_sch_tick. This reproduces that
 * loop on the bench pair at the same tick (LDF tests/review/d1/fixtures/bus_1083.ldf: declared time base 1.083 ms, slots of
 * 10 and 12 ticks; the configuration is tests/fixtures/bench_pair.toml) and counts how often the signal read at the moment a frame flag is consumed is NOT the data of the
 * frame that set the flag.
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE
#define TICK_US 1083UL
#define LINCP_EVERY 10UL
#define RUN_TICKS 18000UL     /* about 19.5 s: 300 RespA frames */

static unsigned long consumed;
static unsigned long stale;
static unsigned long fresh;
static unsigned long other;

static void setup(void)
{
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    l_u16_wr_LI1_RespCount(0x100U);
    l_u16_wr_LI1_RespWord(0x7E1FU);
    l_u8_wr_LI1_RespMirror(0x77U);
    l_bool_wr_LI1_RespFlag(0);
    l_bool_wr_LI1_RespError(0);
    l_u8_wr_LI0_CmdByte(0x3CU);
    l_u16_wr_LI0_CmdWord(0xCAFEU);
}

/* RespCount as it was on the wire in the latest complete RespA frame (12 bits at offset 6) */
static int wire_count_of_latest_respa(unsigned long *out)
{
    unsigned long n = vb_frame_count(0U);
    unsigned long i;

    for (i = n; i > 0UL; i--)
    {
        const vb_frame_t *f = vb_frame(0U, i - 1UL);

        if ((f != NULL) && (f->id == 16U) && (f->nbytes == 9U))
        {
            *out = (((unsigned long)f->bytes[0] >> 6) | ((unsigned long)f->bytes[1] << 2) | ((unsigned long)f->bytes[2] << 10)) & 0xFFFUL;
            return 1;
        }
    }
    return 0;
}

/* what the application's state machine does for a frame it consumes: test the flag, read the signal, clear the flag */
static void lincp_pass(void)
{
    if (l_flg_tst_LI0_RespA_flag())
    {
        unsigned long got = (unsigned long)l_u16_rd_LI0_RespCount();
        unsigned long wire = 0UL;

        l_flg_clr_LI0_RespA_flag();
        consumed++;
        if (wire_count_of_latest_respa(&wire))
        {
            if (got == wire)
            {
                fresh++;
            }
            else if (got == ((wire + 0xFFFUL) & 0xFFFUL))
            {
                stale++;                                        /* the previous frame's value */
            }
            else
            {
                other++;
            }
        }
    }
}

static void run_loop(int tick_first)
{
    unsigned long k;
    unsigned long seq = 0x100UL;

    consumed = stale = fresh = other = 0UL;
    l_sch_set(LI0, LI0_Normal, 0U);
    for (k = 1UL; k <= RUN_TICKS; k++)
    {
        vb_run_for_us(TICK_US);
        if (l_flg_tst_LI1_RespA_flag())                         /* the responder application publishes the next value after each send */
        {
            l_flg_clr_LI1_RespA_flag();
            seq = (seq + 1UL) & 0xFFFUL;
            l_u16_wr_LI1_RespCount((l_u16)seq);
        }
        if (tick_first)
        {
            (void)l_sch_tick(LI0);
            if ((k % LINCP_EVERY) == 0UL)
            {
                lincp_pass();
            }
        }
        else
        {
            if ((k % LINCP_EVERY) == 0UL)
            {
                lincp_pass();
            }
            (void)l_sch_tick(LI0);
        }
    }
}

static int firmware_order_lincp_then_tick(void)
{
    /* RV-D1-01 as an application meets it: an application that tests a flag before it ticks, in one timer interrupt (the state machine runs before l_sch_tick) */
    setup();
    run_loop(0);
    printf("  frames consumed %lu: current data %lu, previous frame's data %lu (%.1f %%), other %lu\n", consumed, fresh, stale,
           consumed ? (100.0 * (double)stale / (double)consumed) : 0.0, other);
    CHECK(consumed > 200UL);
    if (stale)
    {
        printf("  REASON: %lu of %lu consumed frames were read together with the previous frame's data: the commander sets the frame flag at RX\n"
               "  completion, the data reaches the signal buffer at the next l_sch_tick, which runs after the state machine in the same interrupt\n",
               stale, consumed);
    }
    CHECK_EQ(stale, 0UL);
    CHECK_EQ(other, 0UL);
    return 0;
}

static int firmware_order_tick_then_lincp(void)
{
    /* the same loop with l_sch_tick first: at interrupt granularity the flag and the data are then always consistent (the window
       of a hardware preemption between the two calls remains) */
    setup();
    run_loop(1);
    printf("  frames consumed %lu: current data %lu, previous frame's data %lu, other %lu\n", consumed, fresh, stale, other);
    CHECK(consumed > 200UL);
    CHECK_EQ(stale, 0UL);
    CHECK_EQ(other, 0UL);
    return 0;
}

static const scenario_t SCENARIOS[] = {
    { "firmware_order_lincp_then_tick", firmware_order_lincp_then_tick, 0 },        /* fixed by patch 0002 (was SC_XFAIL) */
    { "firmware_order_tick_then_lincp", firmware_order_tick_then_lincp, 0U },
};

int main(int argc, char **argv)
{
    return run_main(argc, argv, SCENARIOS, (unsigned)(sizeof(SCENARIOS) / sizeof(SCENARIOS[0])));
}
