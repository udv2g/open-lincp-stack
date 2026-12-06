/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08_repro.c (tests/review/s08pa-sci/c) - reproducers of the review of the S08PA SCI port on the port's own bit-level harness: the port's five sources, the
 * MC9S08PA16 model and its CPU, and the lite core's stand-in of tests/ports/s08pa-sci/c/port_tests.c, which this file includes (its main renamed) so that every
 * helper is the suite's own. Run `s08_repro NAME`; "PASS name" or "FAIL name: line N: what"; exit 1 when the case fails.
 */
#define main s08_port_tests_main
#include "port_tests.c"
#undef main

/* The node sends its wake-up pulse (0x80, 8 bit times dominant) and the commander's break starts two bit times into it (LP-8.9: the node still receives and
   recognises that break and processes the header). The echo of the pulse is then a 0x00 with FE. */

static int setup_pulse_under_break(unsigned opts)
{
    fresh();
    s08m_set_options(opts);
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    CHECK(BLOCK->mode == LINP_M_WK);
    ext_hold(1, 2U * BIT);                                                     /* two bit times into the pulse */
    ext_hold(0, 13U * BIT);                                                    /* the commander's break: the bus is low 15 bit times from the pulse's start */
    ext_hold(1, BIT);                                                          /* delimiter */
    ext_byte(0x55U);
    ext_byte(pid_of(0x10U));
    idle_bits(30U);
    return 0;
}

/* LP-8.9: the header that the break starts is processed. */
static int t_pulse_meets_break_header(void)
{
    core.dec_kind[0x10] = 0;
    if (setup_pulse_under_break(0U) != 0)
    {
        return 1;
    }
    CHECKV(count(LITE_EV_PID_OK) == 1U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

/* Whatever A1 is: after that header, the node is listening again. The next header, 30 bit times later, is processed. */
static int next_header_after(unsigned opts)
{
    if (setup_pulse_under_break(opts) != 0)
    {
        return 1;
    }
    header(0x11U);
    idle_bits(30U);
    CHECKV(BLOCK->mode != LINP_M_WK, "mode %u", (unsigned)BLOCK->mode);
    CHECKV(last_index(LITE_EV_PID_OK) >= 0 && core.id[last_index(LITE_EV_PID_OK)] == 0x11U, "%d", last_index(LITE_EV_PID_OK));
    return 0;
}

static int t_pulse_meets_break_next_header(void)
{
    return next_header_after(0U);
}

static int t_pulse_meets_break_next_header_option_a1(void)
{
    return next_header_after(S08M_OPT_LBKDE_COUNTS_ONGOING_LOW);
}

/* Another node's wake-up pulse (1 ms) overlaps ours: the echo is a 0x00 with FE. The commander's header that follows 50 bit times later is processed. */
static int t_pulse_meets_pulse_next_header(void)
{
    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    ext_hold(1, BIT);
    ext_hold(0, (LINP_BUS_HZ / 1000UL));                                       /* 1 ms */
    idle_bits(50U);
    header(0x11U);
    idle_bits(30U);
    CHECKV(BLOCK->mode != LINP_M_WK, "mode %u", (unsigned)BLOCK->mode);
    CHECKV(count(LITE_EV_PID_OK) == 1U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

/* After such an echo, ten more frames of the commander (header and a two-byte response of another node, no byte 0x80): the node answers none, while the tick
   keeps reporting bus activity, so the lite core's idle timeout (LP-8.3), the only other way out, never runs out. */
static int t_deaf_through_traffic(void)
{
    unsigned i, n11;
    unsigned long act;

    if (setup_pulse_under_break(0U) != 0)
    {
        return 1;
    }
    act = core.activity;
    for (i = 0U; i < 10U; i++)
    {
        header(0x11U);
        ext_byte(0x12U);
        ext_byte(0x34U);
        ext_byte(checksum(pid_of(0x11U), (const unsigned char *)"\x12\x34", 2U));
        idle_bits(200U);
    }
    n11 = 0U;
    for (i = 0U; (i < core.n) && (i < MAXEV); i++)                             /* the ten frames of id 0x11 (the header of the setup, 0x10, is RV-S08-02's) */
    {
        if ((core.ev[i] == LITE_EV_PID_OK) && (core.id[i] == 0x11U))
        {
            n11++;
        }
    }
    CHECKV(n11 == 10U, "%u", n11);
    (void)act;                                                                 /* activity is counted per byte received, by a deaf port and a listening one alike: not a pass criterion */
    return 0;
}

/* Control: the clean wake-up pulse, then a header: processed (the harness itself works). */
static int t_control_clean_pulse_then_header(void)
{
    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    idle_bits(20U);
    CHECK(BLOCK->mode == LINP_M_IDLE);
    header(0x11U);
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == 1U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

static const case_t repro_cases[] = {
    { "control_clean_pulse_then_header", t_control_clean_pulse_then_header },
    { "pulse_meets_break_header", t_pulse_meets_break_header },
    { "pulse_meets_break_next_header", t_pulse_meets_break_next_header },
    { "pulse_meets_break_next_header_option_a1", t_pulse_meets_break_next_header_option_a1 },
    { "pulse_meets_pulse_next_header", t_pulse_meets_pulse_next_header },
    { "deaf_through_traffic", t_deaf_through_traffic },
};

int main(int argc, char **argv)
{
    unsigned i;

    (void)cases;
    if (argc < 2)
    {
        return 2;
    }
    for (i = 0U; i < sizeof(repro_cases) / sizeof(repro_cases[0]); i++)
    {
        if (strcmp(argv[1], repro_cases[i].name) == 0)
        {
            return run_one(&repro_cases[i]) ? 1 : 0;
        }
    }
    printf("FAIL %s: no such case\n", argv[1]);
    return 2;
}
