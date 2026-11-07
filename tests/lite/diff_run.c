/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * diff_run.c - one randomised run of the commander-and-responder pair on the virtual bus, written so that the SAME source builds against the open core (with its
 * patches, over the open core's driver model in vbus.c) and against the lin-cp-lite core (over the seam driver model in lite_uart.c): spec/lite-core.md section 8, the
 * differential run. It uses the application's names only. From a seed it plays a random application (schedule changes, signal writes, flag tests and clears, wake-up
 * requests, forced sleeps, re-initialisations) and a random bus (corrupted, dropped, framing-error and overrun bytes, foreign frames, wake-up pulses, a muted node), steps
 * time in whole ticks of the commander's schedule timer, and after every step prints what the application can see: the status words, the node states, every frame flag, every
 * readable signal. At the end it prints the frame log of the bus. tests/test_lite_diff.py runs it on both cores and compares the traces. Ours.
 *
 * usage: diff_run SEED STEPS [PROFILE]     PROFILE: a number, the bits of PF_* below (default: all)
 */
#include "bench_common.h"

#define HW0 LIN_LI0_HARDWARE_INSTANCE
#define HW1 LIN_LI1_HARDWARE_INSTANCE

#define PF_FAULTS 1U        /* corrupted, dropped, framing-error and overrun bytes */
#define PF_SLEEP 2U         /* the go-to-sleep schedule, forced sleeps, wake-up pulses and requests */
#define PF_FOREIGN 4U       /* frames of other nodes, reserved ids */
#define PF_MUTE 8U          /* a node that stops driving the bus for a while */
#define PF_REINIT 16U       /* l_ifc_init in the middle of a run */
#define PF_ALL 31U

static unsigned long rng_state;

static unsigned rnd(unsigned n)
{
    rng_state = (rng_state * 1103515245UL + 12345UL) & 0x7FFFFFFFUL;
    return (unsigned)((rng_state >> 8) % (unsigned long)n);
}

static unsigned chance(unsigned percent)
{
    return rnd(100U) < percent;
}

static void publish(void)
{
    l_bool_wr_LI0_CmdFlag(1);
    l_u8_wr_LI0_CmdNibble(0xCU);
    l_u8_wr_LI0_CmdByte(0x3CU);
    l_u16_wr_LI0_CmdWord(0xCAFEU);
    l_bool_wr_LI1_RespFlag(0);
    l_u16_wr_LI1_RespCount(0x123U);
    l_u16_wr_LI1_RespWord(0x7E1FU);
    l_u8_wr_LI1_RespMirror(0x77U);
}

static void random_writes(unsigned long step)
{
    unsigned which = rnd(9U);
    unsigned v = rnd(65536U);

    printf("A %lu write %u %u t=%llu\n", step, which, v, (unsigned long long)vb_now_ns());
    switch (which)
    {
        case 0: l_bool_wr_LI0_CmdFlag((l_bool)(v & 1U)); break;
        case 1: l_u8_wr_LI0_CmdNibble((l_u8)(v & 15U)); break;
        case 2: l_u8_wr_LI0_CmdByte((l_u8)(v & 255U)); break;
        case 3: l_u16_wr_LI0_CmdWord((l_u16)v); break;
        case 4: l_bool_wr_LI1_RespFlag((l_bool)(v & 1U)); break;
        case 5: l_u16_wr_LI1_RespCount((l_u16)(v & 4095U)); break;
        case 6: l_u16_wr_LI1_RespWord((l_u16)v); break;
        case 7: l_u8_wr_LI1_RespMirror((l_u8)(v & 255U)); break;
        default: l_u8_wr_LI0_CmdByte_CmdC((l_u8)(v & 255U)); break;
    }
}

static void random_fault(unsigned long step, unsigned profile)
{
    static const int ids[] = { 1, 2, 16, 17, 40, 59, 60, -1 };
    static const unsigned long listeners[] = { 1UL << 2, 1UL << 1, 0xFFFFFFFFUL, (1UL << 2) | (1UL << 1) };
    vb_fault_t f;
    unsigned kind = rnd(6U);

    if (((kind == 5U) || (kind == 3U)) && ((profile & PF_MUTE) != 0U))
    {
        kind = 0U;       /* with a muted commander a byte that never arrives or is lost leaves the frame to a timeout, and the two cores end such a frame at different instants (and the open core does not always report it): a declared difference, not exercised together with muting */
    }
    if ((kind == 5U) && ((profile & PF_SLEEP) != 0U))
    {
        kind = 3U;       /* a lost byte (overrun) is an error in the response at once in the lite core (LP-7.2, "as soon as"); the open core's error comes when the frame ends, and with a sleep ending the frame it never does: a declared difference, not exercised together with sleeping */
    }

    f.bus = 0;
    f.frame_no = -1;
    f.id = ids[rnd(8U)];
    f.byte_index = (int)rnd(12U) - 1;                     /* -1 the break, 0 sync, 1 PID, 2.. response */
    f.xor_mask = 0U;
    f.and_mask = 0xFFU;
    f.drop = 0;
    f.listeners = listeners[rnd(4U)];
    f.remaining = 1 + (int)rnd(2U);
    if (f.byte_index < 0)
    {
        f.id = -1;
    }
    if (kind <= 2U)
    {
        f.xor_mask = (l_u8)(1U << rnd(8U));
    }
    else if (kind == 3U)
    {
        f.drop = VB_FAULT_DROP;
    }
    else if (kind == 4U)
    {
        f.drop = VB_FAULT_FRAMING;
    }
    else
    {
        f.drop = VB_FAULT_OVERRUN;
    }
    printf("A %lu fault id=%d byte=%d xor=%02X drop=%d listeners=%lX remaining=%d\n", step, f.id, f.byte_index, (unsigned)f.xor_mask, f.drop, (unsigned long)f.listeners, f.remaining);
    (void)vb_add_fault(&f);
}

static long foreign_us = -1000000L;   /* when the last foreign frame was scheduled */
static long park_ns = -1L;      /* the commander was parked (NULL schedule requested) at this virtual time; -1: it is running a schedule */

/* A frame of another node's making is a second master's frame, which LIN does not have; it is exercised only while the commander is parked and its last slot is over (the
   scripted responder of id 40 and the faults cover a third node's answers and a disturbed bus while the schedule runs). */
static int foreign_allowed(void)
{
    return (park_ns >= 0L) && ((long)(vb_now_ns() / 1000ULL) - park_ns > 30000L);
}

static void random_foreign(void)
{
    static const l_u8 d[8] = { 0x10U, 0x21U, 0x32U, 0x43U, 0x54U, 0x65U, 0x76U, 0x87U };
    /* frames of another commander for ids none of this configuration's nodes owns (the reserved 61, 62, 63 included): ids the commander publishes (1, 2, 59) make two commanders
       answer on one bus (the open core then answers with a stale response buffer), and for ids it subscribes to (16, 17, 40) the open core's commander takes the response for the
       frame of its own last header (a wrong length: an error and no data) where the lite core looks the frame up by its identifier (a declared difference) */
    static const l_u8 ids[] = { 50U, 61U, 62U, 63U, 3U, 21U, 33U, 50U };
    l_u8 id = ids[rnd(8U)];
    l_u8 len = (l_u8)(chance(50U) ? 0U : 1U + rnd(8U));


    foreign_us = (long)(vb_now_ns() / 1000ULL);
    vb_script_frame(0U, 1000UL + 100UL * rnd(30U), id, d, len);
}

static l_u16 sched_for(unsigned profile)
{
    unsigned r = rnd(10U);

    if ((r == 0U) && ((profile & PF_SLEEP) != 0U))
    {
        return LI0_GOTO_SLEEP_SCHEDULE;
    }
    if (r <= 2U)
    {
        return LI0_LIN_NULL_SCHEDULE;
    }
    return (r <= 5U) ? LI0_Fast : LI0_Normal;
}

static void flags_bits(unsigned long *out)
{
    unsigned long w = 0UL;

    w |= (unsigned long)(l_flg_tst_LI0_CmdA_flag() ? 1U : 0U) << 0;
    w |= (unsigned long)(l_flg_tst_LI0_CmdB_flag() ? 1U : 0U) << 1;
    w |= (unsigned long)(l_flg_tst_LI0_RespA_flag() ? 1U : 0U) << 2;
    w |= (unsigned long)(l_flg_tst_LI0_RespB_flag() ? 1U : 0U) << 3;
    w |= (unsigned long)(l_flg_tst_LI0_SpareA_flag() ? 1U : 0U) << 4;
    w |= (unsigned long)(l_flg_tst_LI0_CmdC_flag() ? 1U : 0U) << 5;
    w |= (unsigned long)(l_flg_tst_LI1_CmdA_flag() ? 1U : 0U) << 6;
    w |= (unsigned long)(l_flg_tst_LI1_CmdB_flag() ? 1U : 0U) << 7;
    w |= (unsigned long)(l_flg_tst_LI1_RespA_flag() ? 1U : 0U) << 8;
    w |= (unsigned long)(l_flg_tst_LI1_RespB_flag() ? 1U : 0U) << 9;
    w |= (unsigned long)(l_flg_tst_LI1_CmdC_flag() ? 1U : 0U) << 10;
    *out = w;
}

static void flags_random_clear(unsigned long w)
{
    if ((w & (1UL << 0)) && chance(60U)) { l_flg_clr_LI0_CmdA_flag(); }
    if ((w & (1UL << 1)) && chance(60U)) { l_flg_clr_LI0_CmdB_flag(); }
    if ((w & (1UL << 2)) && chance(60U)) { l_flg_clr_LI0_RespA_flag(); }
    if ((w & (1UL << 3)) && chance(60U)) { l_flg_clr_LI0_RespB_flag(); }
    if ((w & (1UL << 4)) && chance(60U)) { l_flg_clr_LI0_SpareA_flag(); }
    if ((w & (1UL << 5)) && chance(60U)) { l_flg_clr_LI0_CmdC_flag(); }
    if ((w & (1UL << 6)) && chance(60U)) { l_flg_clr_LI1_CmdA_flag(); }
    if ((w & (1UL << 7)) && chance(60U)) { l_flg_clr_LI1_CmdB_flag(); }
    if ((w & (1UL << 8)) && chance(60U)) { l_flg_clr_LI1_RespA_flag(); }
    if ((w & (1UL << 9)) && chance(60U)) { l_flg_clr_LI1_RespB_flag(); }
    if ((w & (1UL << 10)) && chance(60U)) { l_flg_clr_LI1_CmdC_flag(); }
}

static void sample(unsigned long step)
{
    unsigned long fl;
    unsigned st0 = (unsigned)l_ifc_read_status(LI0);
    unsigned st1 = (unsigned)l_ifc_read_status(LI1);

    flags_bits(&fl);
    /* the response_error signal (RespError) is the lite core's own (LP-7.2) and the open core's is the application's: not part of the comparison, and printed apart */
    printf("S %lu t=%llu st=%04X,%04X state=%u,%u flags=%03lX sig=%X,%X,%X,%X,%X,%X,%X,%X,%X,%X,%X,%X re=%u,%u\n", step, (unsigned long long)vb_now_ns(), st0, st1,
           (unsigned)lin_lld_get_state(LI0), (unsigned)lin_lld_get_state(LI1), fl,
           (unsigned)l_u16_rd_LI0_RespCount(), (unsigned)l_u16_rd_LI0_RespWord(), (unsigned)l_bool_rd_LI0_RespFlag_RespA(), (unsigned)l_bool_rd_LI0_RespFlag_RespB(),
           (unsigned)l_u8_rd_LI0_RespMirror_RespA(), (unsigned)l_u8_rd_LI0_RespMirror_RespB(), (unsigned)l_u8_rd_LI0_SpareStatus(),
           (unsigned)l_bool_rd_LI1_CmdFlag(), (unsigned)l_u8_rd_LI1_CmdNibble(), (unsigned)l_u8_rd_LI1_CmdByte_CmdA(), (unsigned)l_u8_rd_LI1_CmdByte_CmdC(),
           (unsigned)l_u16_rd_LI1_CmdWord(), (unsigned)l_bool_rd_LI0_RespError(), (unsigned)l_bool_rd_LI1_RespError());
    flags_random_clear(fl);
}

int main(int argc, char **argv)
{
    static const l_u8 spare[1] = { 0xF7U };
    unsigned long seed = (argc > 1) ? strtoul(argv[1], NULL, 10) : 1UL;
    unsigned long steps = (argc > 2) ? strtoul(argv[2], NULL, 10) : 300UL;
    unsigned profile = (argc > 3) ? (unsigned)strtoul(argv[3], NULL, 10) : PF_ALL;
    unsigned long step;
    unsigned long n;
    unsigned long i;
    unsigned muted0 = 0U;
    unsigned long phase_us;
    unsigned space_bits;
    unsigned break_bits;

    rng_state = seed * 2654435761UL + 12345UL;
    vb_reset();
    vb_attach(HW0, 0U);
    vb_attach(HW1, 0U);
    (void)l_sys_init();
    (void)l_ifc_init(LI0);
    (void)l_ifc_init(LI1);
    vb_script_responder(0U, 40U, spare, 1U);
    publish();
    vb_set_sch_tick(LI0, LIN_LI0_TIME_BASE_US);
    /* the bench's free parameters, drawn from the seed: the phase of the driver tick against the bus, the response space, the break length */
    phase_us = rnd(TIME_OUT_UNIT_US);
    space_bits = 2U + rnd(8U);
    break_bits = 13U + rnd(3U);          /* up to 15: the identifier is complete 1.875 ms after the header starts, before the action instant of 1.9 ms */
    vb_set_timer_phase_ns((vb_time_t)phase_us * 1000ULL);
    vb_set_response_space_bits(space_bits);
    vb_set_break_bits(break_bits);
    printf("# seed %lu steps %lu profile %u tick_us %u phase_us %lu space_bits %u break_bits %u\n", seed, steps, profile, (unsigned)LIN_LI0_TIME_BASE_US, phase_us, space_bits, break_bits);
    l_sch_set(LI0, LI0_Normal, 0U);
    for (step = 0UL; step < steps; step++)
    {
        /* the application acts 100 us before a tick instant: after the response of the frame the tick before started has been decided (the PID event comes 34 bit
           times, 1.77 ms, after the header starts), so that the two cores read the signals a response carries at the same moment (the open core copies the
           commander's response when the tick sends the header, the lite core when the identifier is complete: both allowed, LP-5.2) */
        n = 1UL + rnd(3U);
        vb_run_for_us((unsigned long)LIN_LI0_TIME_BASE_US * n - 100UL);
        if (chance(10U))
        {
            l_schedule_handle sh = (l_schedule_handle)sched_for(profile);
            l_u8 en = (l_u8)rnd(8U);

            if (((long)(vb_now_ns() / 1000ULL) - foreign_us < 30000L) && (sh != LI0_LIN_NULL_SCHEDULE))
            {
                sh = LI0_LIN_NULL_SCHEDULE;             /* a foreign frame is (or may still be) on the bus: the commander does not start a slot over it */
            }

            if ((sh == LI0_LIN_NULL_SCHEDULE) || (sh == LI0_GOTO_SLEEP_SCHEDULE))
            {
                en = 0U;                             /* the open core ignores a request for NULL with entry 1 or more (it has no entries) and one for GTS beyond entry 1; the lite core parks and sleeps: declared difference, not exercised */
            }

            printf("A %lu l_sch_set %u %u\n", step, (unsigned)sh, (unsigned)en);
            l_sch_set(LI0, sh, en);
            park_ns = (sh == LI0_LIN_NULL_SCHEDULE) ? (long)(vb_now_ns() / 1000ULL) : -1L;
        }
        for (i = 0UL; i < 2UL; i++)
        {
            if (chance(18U))
            {
                random_writes(step);
            }
        }
        if (((profile & PF_FAULTS) != 0U) && chance(7U))
        {
            random_fault(step, profile);
        }
        if (((profile & PF_FOREIGN) != 0U) && chance(25U) && foreign_allowed())
        {
            random_foreign();
        }
        if (((profile & PF_SLEEP) != 0U) && chance(10U))
        {
            unsigned which = rnd(5U);
            unsigned long after_us = 500UL + 100UL * rnd(20U);
            unsigned long len_us = 100UL + 50UL * rnd(100U);

            printf("A %lu sleepact %u pulse_after=%lu len=%lu\n", step, which, after_us, len_us);
            switch (which)
            {
                case 0:
                    if (muted0 == 0U)         /* a muted commander's wake-up call: the built-in model says "sent" and counts the pulse as activity, the lite model's port says "not sent": not exercised */
                    {
                        l_ifc_wake_up(LI0);
                    }
                    break;
                case 1: l_ifc_wake_up(LI1); break;
                case 2:
                    if (foreign_allowed())     /* the application puts a node to sleep when no frame is in progress: while the commander is parked and its last slot is over. What a sleep in the middle of a frame does is not specified, and the instants at which the two cores finish an unfinished frame differ (their timeouts), so the harness does not depend on them */
                    {
                        (void)lin_lld_set_low_power_mode(LI1);
                    }
                    break;
                case 3: vb_inject_pulse(0U, after_us, len_us); break;
                default:
                    if (foreign_allowed())
                    {
                        (void)lin_lld_set_low_power_mode(LI0);
                    }
                    break;
            }
        }
        if (((profile & PF_MUTE) != 0U) && chance(3U))
        {
            /* the commander's transmitter goes dead: the driver accepts a header and nothing reaches the bus (the bench's model of a node that does not drive). A muted
               RESPONDER is not exercised: a response the node believes it sent and that never reached the bus completes with no event in the open core's model, while the
               lite core times it out and counts it as an error (its own response_error then shows on the wire): a declared difference */
            muted0 = !muted0;
            vb_set_mute(HW0, (int)muted0);
        }
        vb_run_for_us(100UL);
        sample(step);
        if (((profile & PF_REINIT) != 0U) && chance(2U) && (foreign_allowed() || ((profile & ~PF_REINIT) == 0U)))
        {
            /* with other things going on only while the commander is parked and quiet (a frame the re-initialisation cuts short is finished by a timeout of the open core before
               the lite core's: the error shows in one core and not in the other). After the tick (and the sample): a frame that completed since the tick before is then committed in both cores. The open core drops a frame that
               completed between the tick before and a re-initialisation, the lite core has delivered it at completion: a declared difference */
            l_ifc_handle which_ifc = chance(50U) ? LI0 : LI1;

            printf("A %lu l_ifc_init %u\n", step, (unsigned)which_ifc);
            (void)l_ifc_init(which_ifc);
        }

    }
    n = vb_frame_count(0U);
    for (i = 0UL; i < n; i++)
    {
        const vb_frame_t *f = vb_frame(0U, i);
        unsigned k;

        if (f == NULL)
        {
            continue;
        }
        printf("F %lu start=%llu id=%u n=%u bytes=", i, (unsigned long long)f->break_start_ns, (unsigned)f->id, (unsigned)f->nbytes);
        for (k = 0U; k < f->nbytes; k++)
        {
            printf("%02X", (unsigned)f->bytes[k]);
        }
        printf("\n");
    }
    (void)bench_arg;
    (void)run_main;
    (void)frame_is;
    return 0;
}
