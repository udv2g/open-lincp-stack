/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * port_f.c - review scenarios for the S12X/XGATE port (docs/reviews/parts/f2-port-host-claims.md). Same conventions as
 * tests/ports/s12x-xgate/c/port_bench.c (one scenario per process, a commander on LI0 = SCI0 and a responder on LI1 = SCI1 on one virtual bus, the port's
 * real engine over the register-level models); built and run by tests/review/port/repro_RV-F-A*.py through portlib.py. A scenario FAILS (status 1) while
 * the defect it names is present.
 */
#include "bench_common.h"

#include "lin_driver.h"
#include "linp_diag.h"
#include "linp_hal.h"
#include "linp_shared.h"
#include "sim.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

static void setup(void)
{
    static const l_u8 spare[1] = { 0xF7U };    /* the third LDF node "Spare" answers id 40; neither LI0 nor LI1 publishes it */

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    vb_script_responder(0U, 40U, spare, 1U);
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
}

/* RV-F-A4: INTEGRATION.md section 6 check 10 says that on a clean bus the engine's counters `fe ovr nf csum rdbk berr hdr shrt orphan evdrop stale` are all 0.
   `orphan` is documented as "bytes that arrived with nothing to say (no break)" (linp_shared.h, DESIGN.md 4). The engine also counts, as orphan, every response
   byte of a frame the node ignores (on_byte, the idle branch): a third node's response on a perfectly clean bus makes the soak criterion fail. */
static int orphan_semantics(void)
{
    linp_diag_t d1;
    linp_diag_t d0;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    vb_run_for_us(MS(400));
    CHECK_EQ(LINP_DiagGet(0U, &d0), 0UL);
    CHECK_EQ(LINP_DiagGet(1U, &d1), 0UL);
    printf("clean bus, id 40 answered by a third node: LI1 orphan = %u (breaks %u, frames received %u, sent %u), LI0 orphan = %u; fe/ovr/nf/csum/rdbk/berr/hdr/shrt/evdrop/stale of LI1 = %u/%u/%u/%u/%u/%u/%u/%u/%u/%u\n",
           (unsigned)d1.xg.orphan, (unsigned)d1.xg.brk, (unsigned)d1.xg.rx_ok, (unsigned)d1.xg.tx_ok, (unsigned)d0.xg.orphan,
           (unsigned)d1.xg.fe, (unsigned)d1.xg.ovr, (unsigned)d1.xg.nf, (unsigned)d1.xg.csum, (unsigned)d1.xg.rdbk, (unsigned)d1.xg.berr, (unsigned)d1.xg.hdr,
           (unsigned)d1.xg.shrt, (unsigned)d1.xg.evdrop, (unsigned)d1.xg.stale);
    CHECK_EQ(d1.xg.fe + d1.xg.ovr + d1.xg.nf + d1.xg.csum + d1.xg.rdbk + d1.xg.berr + d1.xg.hdr + d1.xg.shrt + d1.xg.evdrop + d1.xg.stale, 0UL);   /* the other counters are 0, as documented */
    CHECK_EQ(d1.xg.orphan, 0UL);                       /* the documented soak criterion: fails while response bytes of ignored frames are counted */
    return 0;
}

/* RV-F-A5: LIN_DRV_GetTransmitStatus returns 0 bytes remaining for a response of 8 data bytes (linp_cpu.c: `(c->sh->n < 8U)` should be `<= 8U`; n is 0xFF before the
   decision and 1..8 after it). The J3068 frames all carry 8 data bytes. The core does not call the function (BENCH.md lists 17 functions without it): a NIT, but a
   function of the port's contract that is wrong for the one frame length J3068 uses. */
static int get_transmit_status_8(void)
{
    unsigned long guard;
    uint8_t rem = 0xEEU;
    uint8_t seen_n = 0U;
    uint8_t seen_k = 0U;
    int found = 0;

    setup();
    l_sch_set(LI0, LI0_Normal, 0U);
    for (guard = 0UL; (guard < 600UL) && !found; guard++)
    {
        vb_run_for_us(100UL);
        if ((linp_sci1.mode == LINP_M_TX) && (linp_sci1.n == 8U) && (linp_sci1.k >= 1U) && (linp_sci1.k <= 4U) &&
            (LIN_DRV_GetCurrentNodeState(HW1) == LIN_NODE_STATE_SEND_DATA))
        {
            seen_n = linp_sci1.n;
            seen_k = linp_sci1.k;
            CHECK_EQ((unsigned long)LIN_DRV_GetTransmitStatus(HW1, &rem), 0UL);
            found = 1;
        }
    }
    CHECK(found);
    printf("responder mid-response: n = %u data bytes, %u of the 9 bytes (data + checksum) already echoed, GetTransmitStatus says %u remaining (expected %u)\n",
           (unsigned)seen_n, (unsigned)seen_k, (unsigned)rem, (unsigned)(9U - seen_k));
    CHECK_EQ(rem, 9UL - (unsigned long)seen_k);
    return 0;
}


/* RV-F-A9: DESIGN.md 3.6 calls the engine's tick counter lossless ("however late the CPU is"). That holds for the CPU leg. If the XGATE thread of the PIT channel starts later than one
   period after the time-out, the PIT's flag (one bit, PITTF) has merged two time-outs and the engine counts one: the counter runs slow, every core timeout (response timeout, idle
   sleep, header timeout) runs long by the same factor, and nothing counts it: `tick_lost` (the instrument "timeouts of the core run slow by this many") counts only the CPU side's
   replays beyond LINP_TICK_REPLAY_MAX. The model applies its XGATE start latency to every thread, which is a harsher case than a single late thread but shows the mechanism. */
static int tick_loss_is_silent(void)
{
    linp_diag_t d;

    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    sim_config()->xg_latency_ns = 700000ULL;
    vb_run_for_us(MS(1000));
    CHECK_EQ(LINP_DiagGet(1U, &d), 0UL);
    printf("XGATE threads start 700 us late: after 1.000 s the engine counted %u ticks of 2000, tick_lost = %u, tick_replayed = %u (nothing reports the %u missing ticks)\n",
           (unsigned)d.tick, (unsigned)d.tick_lost, (unsigned)d.tick_replayed, (unsigned)(2000U - d.tick));
    CHECK((unsigned long)d.tick + (unsigned long)d.tick_lost >= 1990UL);      /* fixed when the missing ticks are accounted for somewhere */
    return 0;
}

static const scenario_t scenarios[] = {
    { "orphan_semantics", orphan_semantics, 0U },
    { "get_transmit_status_8", get_transmit_status_8, 0U },
    { "tick_loss_is_silent", tick_loss_is_silent, 0U },
};

int main(int argc, char **argv)
{
    (void)frame_is;
    return run_main(argc, argv, scenarios, (unsigned)(sizeof(scenarios) / sizeof(scenarios[0])));
}
