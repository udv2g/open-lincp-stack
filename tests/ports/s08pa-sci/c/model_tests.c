/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * model_tests.c (tests/ports/s08pa-sci/c) - the tests of the MC9S08PA16 register models (tests/ports/s08pa-sci/sim/s08pa_model.c): register facts typed from the reference
 * manual ("RM", MC9S08PA16 Reference Manual, Rev. 3, 04/2020), framing, the break detector (LBKDE/LBKDIF), the break generator (SBK, BRK13), the read-back of the node's
 * own bytes in software, wake-up pulse shapes, and the MTIM0 tick. Run `model_tests NAME` for one case or `model_tests all`; one line per case, "PASS name" or
 * "FAIL name: line N: what"; the exit status is the number of failed cases (capped at 100). tests/ports/s08pa-sci/s08_model_tests.py runs every case on its own.
 */
#include <stdio.h>
#include <string.h>

#include "s08pa_model.h"

static const char *cur;
static int failed_line;
static char failed_what[160];

#define CHECK(cond)                                                                 \
    do                                                                              \
    {                                                                               \
        if (!(cond))                                                                \
        {                                                                           \
            failed_line = __LINE__;                                                 \
            snprintf(failed_what, sizeof(failed_what), "%s", #cond);                \
            return 1;                                                               \
        }                                                                           \
    } while (0)

#define CHECKV(cond, fmt, val)                                                      \
    do                                                                              \
    {                                                                               \
        if (!(cond))                                                                \
        {                                                                           \
            failed_line = __LINE__;                                                 \
            snprintf(failed_what, sizeof(failed_what), "%s (" fmt ")", #cond, val); \
            return 1;                                                               \
        }                                                                           \
    } while (0)

#define S0 S08M_SCI0_BASE
#define BAUD 19200UL

static unsigned long g_br;
static unsigned long g_bit;     /* bus cycles per bit */

static unsigned long br_for(unsigned long bus)
{
    return (bus + 8UL * BAUD) / (16UL * BAUD);           /* the nearest divisor: BR = BUSCLK / (16 x baud) (RM 15.3.1) */
}

static unsigned rd(unsigned off)
{
    return s08m_rd8(S0 + off);
}

static void wr(unsigned off, unsigned v)
{
    s08m_wr8(S0 + off, v);
}

/* the SCI0 at 19200 baud from `bus`, receiver and/or transmitter on, S2 as given (LBKDE, BRK13 ...) */
static void setup(unsigned long bus, unsigned c2, unsigned s2)
{
    s08m_reset(bus, S08M_SDID_PA16);
    g_br = br_for(bus);
    g_bit = 16UL * g_br;
    wr(S08M_SCI_BDH, (unsigned)((g_br >> 8) & 0x1FUL));
    wr(S08M_SCI_BDL, (unsigned)(g_br & 0xFFUL));
    wr(S08M_SCI_S2, s2);
    wr(S08M_SCI_C2, c2);
    s08m_run(2UL * g_bit);                                 /* settle (and let a preamble start) */
}

static int rx_get(unsigned *data, unsigned *s1)
{
    *s1 = rd(S08M_SCI_S1);
    if ((*s1 & S08M_S1_RDRF) == 0U)
    {
        return 0;
    }
    *data = rd(S08M_SCI_D);
    return 1;
}

static void tx_put(unsigned v)
{
    (void)rd(S08M_SCI_S1);
    wr(S08M_SCI_D, v);
}

/* run until the bus is dominant (at most `limit` cycles); returns the cycles waited */
static unsigned long until_low(unsigned long limit)
{
    unsigned long n = 0UL;
    while (s08m_bus_level(0U) && n < limit)
    {
        s08m_run(1UL);
        n++;
    }
    return n;
}

/* ------------------------------------------------------------ register facts ------------------------------------------------------------ */

static int t_reset_values(void)
{
    unsigned i;
    s08m_reset(16000000UL, S08M_SDID_PA16);
    for (i = 0U; i < S08M_NSCI; i++)
    {
        unsigned b = (i == 0U) ? S08M_SCI0_BASE : S08M_SCI1_BASE;
        CHECK(s08m_rd8(b + S08M_SCI_BDH) == 0x00U);
        CHECK(s08m_rd8(b + S08M_SCI_BDL) == 0x04U);
        CHECK(s08m_rd8(b + S08M_SCI_C1) == 0x00U);
        CHECK(s08m_rd8(b + S08M_SCI_C2) == 0x00U);
        CHECK(s08m_rd8(b + S08M_SCI_S1) == 0xC0U);
        CHECK(s08m_rd8(b + S08M_SCI_S2) == 0x00U);
        CHECK(s08m_rd8(b + S08M_SCI_C3) == 0x00U);
        CHECK(s08m_rd8(b + S08M_SCI_D) == 0x00U);
    }
    CHECK(s08m_rd8(S08M_MTIM0_SC) == 0x10U);
    CHECK(s08m_rd8(S08M_MTIM0_CLK) == 0x00U);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 0x00U);
    CHECK(s08m_rd8(S08M_MTIM0_MOD) == 0x00U);
    CHECK(s08m_rd8(S08M_SCG_C1) == 0xA3U);              /* MTIM0's clock on at reset */
    CHECK(s08m_rd8(S08M_SCG_C3) == 0x36U);              /* SCI0 and SCI1 clocks on at reset */
    CHECK((s08m_rd8(S08M_SCG_C1) & S08M_SCG_C1_MTIM0) != 0U);
    CHECK((s08m_rd8(S08M_SCG_C3) & (S08M_SCG_C3_SCI0 | S08M_SCG_C3_SCI1)) == (S08M_SCG_C3_SCI0 | S08M_SCG_C3_SCI1));
    CHECK(s08m_rd8(S08M_SYS_SDIDH) == 0x00U);
    CHECK(s08m_rd8(S08M_SYS_SDIDL) == 0x42U);
    CHECK(s08m_bad_accesses() == 0UL);
    return 0;
}

static int t_memory_map(void)
{
    /* RM 4.1, figure 4-1 and table 4-5: the map the image is built and budgeted for */
    CHECK(S08M_RAM_LAST - S08M_RAM_FIRST + 1U == 2048U);
    CHECK(S08M_DIRECT_PAGE_LAST - S08M_RAM_FIRST + 1U == 192U);
    CHECK(S08M_FLASH_LAST - S08M_FLASH_FIRST + 1U == 16384U);
    CHECK(S08M_NV_LAST - S08M_NV_FIRST + 1U == 18U);
    CHECK(S08M_VECTORS_FIRST == 0xFFB0U);
    CHECK(S08M_VEC_SCI0_RX == 0xFFCEU && S08M_VEC_SCI1_RX == 0xFFC8U && S08M_VEC_MTIM0 == 0xFFD8U && S08M_VEC_RESET == 0xFFFEU);
    CHECK(S08M_VEC_SCI0_ERR - S08M_VEC_SCI0_TX == 4U && S08M_VEC_SCI1_ERR - S08M_VEC_SCI1_TX == 4U);
    return 0;
}

static int t_address_map(void)
{
    unsigned a;
    s08m_reset(16000000UL, S08M_SDID_PA16);
    for (a = 0x3080U; a <= 0x308FU; a++)
    {
        (void)s08m_rd8(a);
    }
    for (a = 0x0018U; a <= 0x001BU; a++)
    {
        (void)s08m_rd8(a);
    }
    CHECK(s08m_bad_accesses() == 0UL);
    (void)s08m_rd8(0x3090U);                             /* SCI2 exists on the PA60 and PA32, not on the PA16 */
    CHECK(s08m_bad_accesses() == 1UL && s08m_last_bad_address() == 0x3090U);
    s08m_wr8(0x001CU, 0x00U);                            /* MTIM1: PA60 and PA32 only */
    CHECK(s08m_bad_accesses() == 2UL && s08m_last_bad_address() == 0x001CU);
    (void)s08m_rd8(0x3060U);                             /* CRC: on the part, not a register of these models */
    CHECK(s08m_bad_accesses() == 3UL);
    return 0;
}

static int t_status_registers(void)
{
    setup(16000000UL, 0U, 0U);
    wr(S08M_SCI_S1, 0x00U);
    CHECK(rd(S08M_SCI_S1) == 0xC0U);                     /* read-only */
    wr(S08M_SCI_S2, 0xFFU);
    CHECK(rd(S08M_SCI_S2) == (S08M_S2_RXINV | S08M_S2_RWUID | S08M_S2_BRK13 | S08M_S2_LBKDE));   /* bit 5 reserved (0), RAF read-only, the flags w1c */
    wr(S08M_SCI_S2, 0x00U);
    CHECK(rd(S08M_SCI_S2) == 0x00U);
    return 0;
}

static int t_bdh_latched_by_bdl(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    wr(S08M_SCI_BDH, 0x01U);                             /* SBR12..8 = 1, not working until BDL is written */
    wr(S08M_SCI_C2, S08M_C2_TE);
    s08m_run(16UL * 4UL * 12UL);                         /* the preamble at BR = 4 */
    s08m_mon_clear(0U);
    tx_put(0xFFU);                                       /* only the start bit is dominant */
    s08m_run(16UL * 4UL * 12UL);
    CHECKV(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == 64UL, "%lu", s08m_mon_low(0U, 0U));
    wr(S08M_SCI_BDL, 0x00U);                             /* BR = 0x100 now */
    s08m_mon_clear(0U);
    tx_put(0xFFU);
    s08m_run(16UL * 256UL * 12UL);
    CHECKV(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == 4096UL, "%lu", s08m_mon_low(0U, 0U));
    return 0;
}

static int t_baud_divisors(void)
{
    static const unsigned long bus[3] = { 8000000UL, 16000000UL, 20000000UL };
    static const unsigned long want[3] = { 26UL, 52UL, 65UL };
    unsigned i;
    for (i = 0U; i < 3U; i++)
    {
        double rate, err;
        setup(bus[i], S08M_C2_TE, 0U);
        CHECK(g_br == want[i]);
        rate = (double)bus[i] / (16.0 * (double)g_br);
        err = (rate - 19200.0) / 19200.0;
        CHECKV(err > -0.002 && err < 0.002, "%f", err);  /* +0.16 % at all three: inside the 1.5 % of a responder (LP-2.1) before the clock's own error */
        s08m_run(12UL * g_bit);
        s08m_mon_clear(0U);
        tx_put(0xFFU);
        s08m_run(12UL * g_bit);
        CHECK(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == g_bit);
    }
    /* BR = 0: the generator is off and nothing moves */
    setup(16000000UL, S08M_C2_TE, 0U);
    wr(S08M_SCI_BDH, 0U);
    wr(S08M_SCI_BDL, 0U);
    s08m_mon_clear(0U);
    tx_put(0x00U);
    s08m_run(20UL * 832UL);
    CHECK(s08m_mon_count(0U) == 0U && s08m_bus_level(0U) == 1);
    /* after reset BDL = 4, but the generator stays off until RE or TE is first set (RM 15.3.2) */
    s08m_reset(16000000UL, S08M_SDID_PA16);
    s08m_ext_byte(0U, 0x55U, 64UL);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);
    return 0;
}

/* ------------------------------------------------------------ framing ------------------------------------------------------------ */

static int t_rx_byte(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK(rx_get(&d, &s1));
    CHECK(d == 0x55U && (s1 & (S08M_S1_FE | S08M_S1_NF | S08M_S1_OR)) == 0U);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);       /* S1 then D cleared it */
    s08m_ext_byte(0U, 0xA3U, g_bit);
    (void)rd(S08M_SCI_D);                                /* D without S1 first: RDRF stays (RM 15.3.5) */
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) != 0U);
    CHECK(rd(S08M_SCI_D) == 0xA3U);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);
    return 0;
}

static int t_rx_framing_error(void)
{
    unsigned d = 0U, s1 = 0U, k;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_hold(0U, 0, g_bit);
    for (k = 0U; k < 8U; k++)
    {
        s08m_ext_hold(0U, (int)((0xA5U >> k) & 1U), g_bit);
    }
    s08m_ext_hold(0U, 0, g_bit);                         /* the stop bit dominant */
    /* after a framing error the edge search is filled with three 1s (RM 15.4.3.1): the rest of the dominant stop bit (RT11..RT16) is taken as a new start bit, and that
       character (0xFF on an idle line) cannot transfer while FE is set */
    s08m_ext_hold(0U, 1, 12UL * g_bit);
    s1 = rd(S08M_SCI_S1);
    CHECK((s1 & (S08M_S1_RDRF | S08M_S1_FE)) == (S08M_S1_RDRF | S08M_S1_FE));
    CHECK(s08m_rx_lost_fe(0U) == 1UL);
    s08m_ext_byte(0U, 0x33U, g_bit);                     /* FE still set: this one cannot transfer either */
    CHECK(s08m_rx_lost_fe(0U) == 2UL);
    d = rd(S08M_SCI_D);
    CHECK(d == 0xA5U);
    CHECK((rd(S08M_SCI_S1) & (S08M_S1_RDRF | S08M_S1_FE)) == 0U);
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    s08m_ext_byte(0U, 0x33U, g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x33U && (s1 & S08M_S1_FE) == 0U);
    return 0;
}

static int t_rx_overrun(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_byte(0U, 0x11U, g_bit);
    s08m_ext_byte(0U, 0x22U, g_bit);
    CHECK(rx_get(&d, &s1));
    CHECK(d == 0x11U && (s1 & S08M_S1_OR) != 0U && s08m_rx_lost_or(0U) == 1UL);
    CHECK((rd(S08M_SCI_S1) & (S08M_S1_OR | S08M_S1_RDRF)) == 0U);
    return 0;
}

static int t_rx_noise(void)
{
    unsigned d = 0U, s1 = 0U;
    unsigned long t0;
    setup(16000000UL, S08M_C2_RE, 0U);
    /* 0xFF: only the start bit is dominant; a glitch one RT period long inside data bit 0's RT8..RT10 window hits exactly one of the three samples */
    s08m_ext_hold(0U, 0, g_bit);
    t0 = g_bit;
    s08m_ext_hold(0U, 1, 23UL * g_br + g_br / 2UL - t0);
    s08m_ext_hold(0U, 0, g_br);
    s08m_ext_hold(0U, 1, 10UL * g_bit);
    CHECK(rx_get(&d, &s1));
    CHECKV(d == 0xFFU, "0x%02X", d);                     /* the majority of three */
    CHECK((s1 & S08M_S1_NF) != 0U && (s1 & S08M_S1_FE) == 0U);
    return 0;
}

static int t_rx_start_glitch(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_hold(0U, 0, 3UL * g_br);                    /* RT1 .. RT3 low, RT5 and RT7 high: one 0 of three, not a start bit */
    s08m_ext_hold(0U, 1, 12UL * g_bit);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RAF) == 0U);
    s08m_ext_byte(0U, 0x5AU, g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x5AU);
    return 0;
}

static int t_rx_tolerance(void)
{
    unsigned d = 0U, s1 = 0U;
    unsigned long fast3 = g_bit, slow3, fast6, slow8;
    setup(16000000UL, S08M_C2_RE, 0U);
    fast3 = g_bit * 97UL / 100UL;
    slow3 = g_bit * 103UL / 100UL;
    fast6 = g_bit * 94UL / 100UL;
    slow8 = g_bit * 108UL / 100UL;
    /* 0x00 has no edge inside the character: the worst case of RM 15.4.5 */
    s08m_ext_byte(0U, 0x00U, fast3);
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x00U && (s1 & S08M_S1_FE) == 0U);
    s08m_ext_byte(0U, 0x00U, slow3);
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x00U && (s1 & S08M_S1_FE) == 0U);
    s08m_ext_byte(0U, 0x00U, fast6);                     /* 6 % fast: bit 7 is sampled in the sender's stop bit */
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x80U);
    s08m_ext_byte(0U, 0x00U, slow8);                     /* 8 % slow: the stop bit is sampled in the sender's bit 7 */
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    CHECK(rx_get(&d, &s1) && (s1 & S08M_S1_FE) != 0U);
    return 0;
}

static int t_rx_inverted(void)
{
    unsigned d = 0U, s1 = 0U, k;
    setup(16000000UL, S08M_C2_RE, S08M_S2_RXINV);
    s08m_ext_hold(0U, 0, 4UL * g_bit);                   /* an inverted line idles low */
    (void)rx_get(&d, &s1);                               /* what the receiver made of the high bus seen inverted while RXINV was set before the line was */
    s08m_ext_hold(0U, 0, 12UL * g_bit);
    (void)rx_get(&d, &s1);
    s08m_ext_hold(0U, 1, g_bit);                         /* start */
    for (k = 0U; k < 8U; k++)
    {
        s08m_ext_hold(0U, (int)(((0x96U >> k) & 1U) ^ 1U), g_bit);
    }
    s08m_ext_hold(0U, 0, 3UL * g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x96U && (s1 & S08M_S1_FE) == 0U);
    return 0;
}

static int t_rxedgif(void)
{
    setup(16000000UL, S08M_C2_RE, S08M_S2_LBKDE);
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);       /* LBKDE hides the byte ... */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXEDGIF) != 0U);    /* ... but not its edges: what the tick polls as activity */
    CHECK(!s08m_sci_rx_irq(0U));
    wr(S08M_SCI_BDH, S08M_BDH_RXEDGIE);
    CHECK(s08m_sci_rx_irq(0U));
    wr(S08M_SCI_S2, S08M_S2_RXEDGIF | S08M_S2_LBKDE);    /* write 1 to clear, LBKDE kept */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXEDGIF) == 0U && (rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);
    CHECK(!s08m_sci_rx_irq(0U));
    wr(S08M_SCI_C2, 0U);                                 /* RE = 0: no edge flag (RM 15.4.4) */
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXEDGIF) == 0U);
    return 0;
}

static int t_raf(void)
{
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_hold(0U, 0, g_bit);
    s08m_ext_hold(0U, 1, 3UL * g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RAF) != 0U);        /* inside the character */
    s08m_ext_hold(0U, 1, 12UL * g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RAF) == 0U);        /* an idle line clears it */
    return 0;
}

/* ------------------------------------------------------------ the break detector ------------------------------------------------------------ */

static int t_lbkde_threshold(void)
{
    unsigned long n, t;
    /* LBKDE = 1, M = 0, SBNS = 0: a break is 11 dominant bit times (RM 15.3.6), the threshold of LP-2.3 */
    setup(16000000UL, S08M_C2_RE, S08M_S2_LBKDE);
    s08m_ext_byte(0U, 0x00U, g_bit);                     /* 9 bit times: a data byte 0x00 */
    s08m_ext_hold(0U, 1, 3UL * g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) == 0U && (rd(S08M_SCI_S1) & (S08M_S1_RDRF | S08M_S1_FE)) == 0U);
    s08m_ext_hold(0U, 0, 10UL * g_bit);                  /* 10: still not a break with LBKDE (it would be one without) */
    s08m_ext_hold(0U, 1, 3UL * g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) == 0U && (rd(S08M_SCI_S1) & (S08M_S1_RDRF | S08M_S1_FE)) == 0U);
    s08m_ext_drive(0U, 0);                               /* 13: the flag comes between 10.3 and 10.7 bit times after the falling edge */
    for (t = 0UL, n = 0UL; t < 13UL * g_bit; t += g_br)
    {
        s08m_run(g_br);
        if (n == 0UL && (rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0UL)
        {
            n = t + g_br;
        }
    }
    s08m_ext_hold(0U, 1, 3UL * g_bit);
    CHECKV(n * 10UL > 103UL * g_bit && n * 10UL <= 107UL * g_bit, "%lu", n);
    CHECK(s08m_sci_rx_irq(0U) == 0);
    wr(S08M_SCI_BDH, S08M_BDH_LBKDIE);
    CHECK(s08m_sci_rx_irq(0U) == 1);
    CHECK((rd(S08M_SCI_S1) & (S08M_S1_RDRF | S08M_S1_FE)) == 0U);   /* no data and no framing error from the break */
    return 0;
}

static int t_lbkde_lengths(void)
{
    unsigned m1, sb;
    for (m1 = 0U; m1 < 2U; m1++)
    {
        for (sb = 0U; sb < 2U; sb++)
        {
            unsigned th = 11U + m1 + sb;                 /* 11, 12, 12, 13 (RM 15.3.6, LBKDE = 1) */
            setup(16000000UL, S08M_C2_RE, S08M_S2_LBKDE);
            wr(S08M_SCI_C1, m1 ? S08M_C1_M : 0U);
            wr(S08M_SCI_BDH, sb ? S08M_BDH_SBNS : 0U);
            wr(S08M_SCI_BDL, (unsigned)g_br);
            s08m_ext_hold(0U, 0, (unsigned long)(th - 1U) * g_bit);
            s08m_ext_hold(0U, 1, 4UL * g_bit);
            CHECKV((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) == 0U, "%u", th);
            s08m_ext_hold(0U, 0, (unsigned long)th * g_bit);
            s08m_ext_hold(0U, 1, 4UL * g_bit);
            CHECKV((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0U, "%u", th);
        }
    }
    return 0;
}

static int t_lbkde_inhibits_rdrf(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, S08M_S2_LBKDE);
    s08m_ext_byte(0U, 0x55U, g_bit);
    s08m_ext_hold(0U, 0, g_bit);                          /* a character with a dominant stop bit */
    s08m_ext_hold(0U, 1, g_bit);
    CHECK((rd(S08M_SCI_S1) & (S08M_S1_RDRF | S08M_S1_FE)) == 0U);   /* RM 15.3.6: RDRF and FE are prevented from setting */
    wr(S08M_SCI_S2, 0U);
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x55U);
    return 0;
}

static int t_break_without_lbkde(void)
{
    unsigned d = 0xFFU, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_hold(0U, 0, 13UL * g_bit);
    s08m_ext_hold(0U, 1, g_bit);
    CHECK(rx_get(&d, &s1));
    CHECK(d == 0x00U && (s1 & S08M_S1_FE) != 0U);        /* a break character: 0x00 with a framing error */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) == 0U);     /* the LIN detector is off (the conservative reading, A3) */
    CHECK(s08m_rx_lost_fe(0U) == 0UL && s08m_rx_lost_or(0U) == 0UL);   /* one character for the whole low, nothing for its remainder */
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK(rx_get(&d, &s1) && d == 0x55U && (s1 & S08M_S1_FE) == 0U);
    /* the other reading of the RM, as an option: LBKDIF also set at the 10-bit length without LBKDE */
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_set_options(S08M_OPT_LBKDIF_WITHOUT_LBKDE);
    s08m_ext_hold(0U, 0, 13UL * g_bit);
    s08m_ext_hold(0U, 1, g_bit);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0U);
    return 0;
}

/* the responder's header: LBKDE on while idle; at LBKDIF the port clears LBKDE (one write) and receives sync and PID */
static int header_after_break(unsigned long delimiter)
{
    unsigned d = 0U, s1 = 0U;
    unsigned long t;
    int armed = 1;
    setup(16000000UL, S08M_C2_RE, S08M_S2_LBKDE | S08M_S2_BRK13);
    s08m_ext_drive(0U, 0);
    for (t = 0UL; t < 13UL * g_bit; t += g_br)
    {
        s08m_run(g_br);
        if (armed && (rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0U)
        {
            wr(S08M_SCI_S2, S08M_S2_LBKDIF | S08M_S2_BRK13);   /* clear the flag, LBKDE off: the frame window */
            armed = 0;
        }
    }
    CHECK(!armed);
    s08m_ext_hold(0U, 1, delimiter);
    s08m_ext_byte(0U, 0x55U, g_bit);
    CHECK(rx_get(&d, &s1));
    CHECKV(d == 0x55U && (s1 & (S08M_S1_FE | S08M_S1_OR)) == 0U, "0x%02X", d);   /* no 0x00-with-FE for the rest of the break (A2) */
    s08m_ext_byte(0U, 0xC1U, g_bit);                     /* PID of id 1 */
    CHECK(rx_get(&d, &s1) && d == 0xC1U);
    CHECK(s08m_rx_lost_fe(0U) == 0UL && s08m_rx_lost_or(0U) == 0UL);
    return 0;
}

static int t_header_after_lbkdif(void)
{
    return header_after_break(832UL);            /* a one-bit delimiter */
}

static int t_short_delimiter(void)
{
    return header_after_break(9UL * 52UL);               /* 9/16 of a bit (LP-2.9) */
}

/* a break that cuts a frame: LBKDE is off (frame window), the break arrives as 0x00 with FE; the port sets LBKDE again at once */
static int cut_frame(unsigned opts, int expect_lbkdif)
{
    unsigned d = 0xFFU, s1 = 0U;
    unsigned long t;
    int relocked = 0;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_set_options(opts);
    s08m_ext_drive(0U, 0);
    for (t = 0UL; t < 13UL * g_bit; t += g_br)
    {
        s08m_run(g_br);
        if (!relocked && rx_get(&d, &s1))
        {
            wr(S08M_SCI_S2, S08M_S2_LBKDE);
            relocked = 1;
        }
    }
    CHECK(relocked && d == 0x00U && (s1 & S08M_S1_FE) != 0U);
    s08m_ext_hold(0U, 1, g_bit);
    CHECK(((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0U) == expect_lbkdif);
    return 0;
}

static int t_cut_frame_conservative(void)
{
    return cut_frame(0U, 0);                             /* A1, the default reading: the detector does not see a low it did not start on */
}

static int t_cut_frame_option(void)
{
    return cut_frame(S08M_OPT_LBKDE_COUNTS_ONGOING_LOW, 1);
}

/* ------------------------------------------------------------ the transmitter ------------------------------------------------------------ */

static int t_tx_byte(void)
{
    unsigned i;
    setup(16000000UL, 0U, 0U);
    wr(S08M_SCI_C2, S08M_C2_TE);                         /* a preamble of one character of 1s is queued */
    s08m_mon_clear(0U);
    tx_put(0x55U);
    CHECK((rd(S08M_SCI_S1) & (S08M_S1_TDRE | S08M_S1_TC)) == 0U);
    s08m_run(9UL * g_bit);
    CHECK(s08m_mon_count(0U) == 0U);                     /* still the preamble */
    s08m_run(3UL * g_bit);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_TDRE) != 0U);       /* the byte is in the shifter */
    s08m_run(10UL * g_bit);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_TC) != 0U);
    CHECK(s08m_mon_count(0U) == 5U);                     /* 0x55 LSB first: start, b1, b3, b5, b7 dominant, one bit each */
    for (i = 0U; i < 5U; i++)
    {
        CHECK(s08m_mon_low(0U, i) == g_bit);
        if (i > 0U)
        {
            CHECK(s08m_mon_start(0U, i) - s08m_mon_start(0U, i - 1U) == 2ULL * g_bit);
        }
    }
    return 0;
}

static int t_tx_needs_s1_read(void)
{
    setup(16000000UL, S08M_C2_TE, 0U);
    s08m_run(12UL * g_bit);
    s08m_mon_clear(0U);
    wr(S08M_SCI_D, 0x00U);                               /* no read of S1 first */
    s08m_run(12UL * g_bit);
    CHECK(s08m_tx_writes_ignored(0U) == 1UL && s08m_mon_count(0U) == 0U);
    return 0;
}

static int t_brk13_lengths(void)
{
    static const unsigned want[8] = { 10U, 11U, 11U, 12U, 13U, 14U, 14U, 15U };   /* RM table 15-3, rows BRK13, M, SBNS */
    unsigned row;
    for (row = 0U; row < 8U; row++)
    {
        unsigned brk13 = (row >> 2) & 1U, m1 = (row >> 1) & 1U, sb = row & 1U;
        setup(16000000UL, S08M_C2_TE, brk13 ? S08M_S2_BRK13 : 0U);
        wr(S08M_SCI_C1, m1 ? S08M_C1_M : 0U);
        wr(S08M_SCI_BDH, sb ? S08M_BDH_SBNS : 0U);
        wr(S08M_SCI_BDL, (unsigned)g_br);
        s08m_run(14UL * g_bit);
        s08m_mon_clear(0U);
        (void)rd(S08M_SCI_S1);
        wr(S08M_SCI_C2, S08M_C2_TE | S08M_C2_SBK);       /* write 1, then 0: one break */
        wr(S08M_SCI_C2, S08M_C2_TE);
        CHECK((rd(S08M_SCI_S1) & S08M_S1_TC) == 0U);
        s08m_run(20UL * g_bit);
        CHECKV(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == (unsigned long)want[row] * g_bit, "row %u", row);
        CHECK((rd(S08M_SCI_S1) & S08M_S1_TC) != 0U);
    }
    return 0;
}

static int t_sbk_held(void)
{
    setup(16000000UL, S08M_C2_TE, S08M_S2_BRK13);
    s08m_run(14UL * g_bit);
    s08m_mon_clear(0U);
    wr(S08M_SCI_C2, S08M_C2_TE | S08M_C2_SBK);
    s08m_run(5UL * g_bit);                               /* SBK still 1 when the first break moved into the shifter: a second is queued */
    wr(S08M_SCI_C2, S08M_C2_TE);
    s08m_run(40UL * g_bit);
    CHECKV(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == 26UL * g_bit, "%lu", s08m_mon_low(0U, 0U));
    return 0;
}

static int t_txinv_holds_bus(void)
{
    setup(16000000UL, S08M_C2_TE, 0U);
    CHECK(s08m_bus_level(0U) == 1);
    wr(S08M_SCI_C3, S08M_C3_TXINV);
    s08m_run(g_bit);
    CHECK(s08m_txd_pin(0U) == 0 && s08m_bus_level(0U) == 0);   /* idle inverted: a non-inverting transceiver board holds the bus dominant */
    return 0;
}

/* ------------------------------------------------------------ read-back in software ------------------------------------------------------------ */

static int t_echo_readback(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_TE | S08M_C2_RE, 0U);
    s08m_run(12UL * g_bit);
    tx_put(0x3CU);
    s08m_run(12UL * g_bit);
    CHECK(rx_get(&d, &s1));
    CHECK(d == 0x3CU && (s1 & (S08M_S1_FE | S08M_S1_NF | S08M_S1_OR)) == 0U);   /* the compare of the sent and the read byte agrees */
    return 0;
}

static int t_echo_bit_error(void)
{
    unsigned d = 0U, s1 = 0U, s2;
    setup(16000000UL, S08M_C2_TE | S08M_C2_RE, 0U);
    s08m_run(12UL * g_bit);
    tx_put(0xFFU);
    (void)until_low(20UL * g_bit);                       /* our start bit */
    s08m_run(4UL * g_bit);                               /* into data bit 3 */
    s08m_ext_hold(0U, 0, g_bit);                         /* another node drives it dominant */
    s08m_ext_hold(0U, 1, 8UL * g_bit);
    CHECK(rx_get(&d, &s1));
    CHECKV(d == 0xF7U, "0x%02X", d);                     /* the echo differs from 0xFF: only the compare sees it */
    s2 = rd(S08M_SCI_S2);
    CHECK((s1 & (S08M_S1_FE | S08M_S1_OR | S08M_S1_PF)) == 0U && (s2 & 0x20U) == 0U);   /* no hardware bit-error flag exists */
    return 0;
}

static int t_echo_stop_collision(void)
{
    unsigned d = 0U, s1 = 0U;
    setup(16000000UL, S08M_C2_TE | S08M_C2_RE, 0U);
    s08m_run(12UL * g_bit);
    tx_put(0x5AU);
    (void)until_low(20UL * g_bit);
    s08m_run(9UL * g_bit);                               /* the stop bit */
    s08m_ext_hold(0U, 0, g_bit);
    s08m_ext_hold(0U, 1, 4UL * g_bit);
    CHECK(rx_get(&d, &s1) && (s1 & S08M_S1_FE) != 0U);
    return 0;
}

static int t_no_echo(void)
{
    setup(16000000UL, S08M_C2_TE | S08M_C2_RE, 0U);
    s08m_set_echo(0U, 0);                                /* a transceiver board without receive path */
    s08m_run(12UL * g_bit);
    tx_put(0x3CU);
    s08m_run(14UL * g_bit);
    CHECK(s08m_mon_count(0U) > 0U);                      /* the byte went out ... */
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U && (rd(S08M_SCI_S2) & S08M_S2_RXEDGIF) == 0U);   /* ... and nothing came back: the port's read-back must time out */
    return 0;
}

/* ------------------------------------------------------------ wake-up ------------------------------------------------------------ */

static int t_wake_pulse_tx(void)
{
    unsigned long us;
    setup(16000000UL, S08M_C2_TE, 0U);
    s08m_run(12UL * g_bit);
    s08m_mon_clear(0U);
    tx_put(0x80U);                                       /* start + seven 0 bits: 8 bit times */
    s08m_run(12UL * g_bit);
    CHECK(s08m_mon_count(0U) == 1U && s08m_mon_low(0U, 0U) == 8UL * g_bit);
    us = s08m_mon_low(0U, 0U) / 16UL;                    /* 16 bus cycles per us at 16 MHz */
    CHECKV(us >= 250UL && us <= 5000UL, "%lu", us);      /* LP-8.5: 250 us to 5 ms (416 us) */
    return 0;
}

/* a sleeping node (LBKDE off): a dominant pulse of `us` arrives as one character; the shared engine's rule takes FE or a value <= 0xF0 as a wake-up */
static int pulse_wakes(unsigned long us, int *wakes)
{
    unsigned d = 0xFFU, s1 = 0U;
    setup(16000000UL, S08M_C2_RE, 0U);
    s08m_ext_hold(0U, 0, us * 16UL);
    s08m_ext_hold(0U, 1, 12UL * g_bit);
    if (!rx_get(&d, &s1))
    {
        *wakes = 0;
        return 0;
    }
    *wakes = ((s1 & S08M_S1_FE) != 0U) || d <= 0xF0U;
    return 0;
}

static int t_wake_pulse_rx(void)
{
    static const unsigned long us[] = { 150UL, 200UL, 230UL, 240UL, 250UL, 400UL, 520UL, 1000UL, 5000UL };
    static const int want[] = { 0, 0, 0, 1, 1, 1, 1, 1, 1 };   /* the threshold is about 4.5 bit times (234 us): every pulse of 250 us or more wakes */
    unsigned i;
    int w = -1;
    for (i = 0U; i < sizeof(us) / sizeof(us[0]); i++)
    {
        CHECK(pulse_wakes(us[i], &w) == 0);
        CHECKV(w == want[i], "%lu us", us[i]);
    }
    return 0;
}

/* ------------------------------------------------------------ MTIM0 ------------------------------------------------------------ */

static void mtim_start(unsigned ps, unsigned mod)
{
    s08m_wr8(S08M_MTIM0_CLK, ps);                        /* CLKS = 00: the bus clock */
    s08m_wr8(S08M_MTIM0_MOD, mod);                       /* resets the count, clears TOF */
    s08m_wr8(S08M_MTIM0_SC, 0x00U);                      /* TSTP = 0: run */
}

static int t_mtim_reset_stopped(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    s08m_run(100000UL);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 0U && s08m_mtim_overflows() == 0UL);   /* TSTP = 1 out of reset */
    return 0;
}

static int t_mtim_tick_500us(void)
{
    static const unsigned long bus[3] = { 8000000UL, 16000000UL, 20000000UL };
    static const unsigned ps[3] = { 4U, 5U, 6U };        /* /16, /32, /64 */
    static const unsigned mod[3] = { 249U, 249U, 155U };
    static const unsigned long period[3] = { 4000UL, 8000UL, 9984UL };   /* 500 us, 500 us, 499.2 us */
    unsigned i;
    for (i = 0U; i < 3U; i++)
    {
        unsigned long p = (1UL << ps[i]) * ((unsigned long)mod[i] + 1UL);
        CHECK(p == period[i]);
        CHECK(p * 1000000UL / bus[i] >= 499UL && p * 1000000UL / bus[i] <= 500UL);
        s08m_reset(bus[i], S08M_SDID_PA16);
        mtim_start(ps[i], mod[i]);
        s08m_run(p - 1UL);
        CHECK(s08m_mtim_overflows() == 0UL);
        s08m_run(1UL);
        CHECK(s08m_mtim_overflows() == 1UL && (s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) != 0U);
        s08m_run(9UL * p);
        CHECK(s08m_mtim_overflows() == 10UL);
    }
    return 0;
}

static int t_mtim_tof_clear(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    mtim_start(5U, 249U);
    s08m_run(8000UL);
    s08m_wr8(S08M_MTIM0_SC, 0x00U);                      /* write 0 without the read: no clear */
    CHECK((s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) != 0U);
    s08m_wr8(S08M_MTIM0_SC, 0x00U);                      /* the read above, then this write: cleared */
    CHECK((s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) == 0U);
    s08m_run(8000UL);
    (void)s08m_rd8(S08M_MTIM0_SC);
    s08m_run(8000UL);                                    /* another overflow between the read and the write */
    s08m_wr8(S08M_MTIM0_SC, 0x00U);
    CHECK((s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) != 0U);   /* RM 13.7: the second one is not lost */
    return 0;
}

static int t_mtim_mod_and_trst(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    mtim_start(0U, 200U);
    s08m_run(150UL);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 150U);
    s08m_wr8(S08M_MTIM0_MOD, 100U);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 0U);
    s08m_run(101UL);
    CHECK((s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) != 0U);
    s08m_wr8(S08M_MTIM0_MOD, 100U);                      /* writing MOD clears TOF too */
    CHECK((s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TOF) == 0U);
    s08m_run(50UL);
    s08m_wr8(S08M_MTIM0_SC, S08M_MTIM_SC_TRST);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 0U && (s08m_rd8(S08M_MTIM0_SC) & S08M_MTIM_SC_TRST) == 0U);   /* TRST is write-only */
    s08m_wr8(S08M_MTIM0_CNT, 0x55U);
    CHECK(s08m_rd8(S08M_MTIM0_CNT) == 0U);              /* CNT is read-only */
    return 0;
}

static int t_mtim_free_running(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    mtim_start(0U, 0U);                                  /* MOD = 0: free-running, overflow every 256 counts */
    s08m_run(255UL);
    CHECK(s08m_mtim_overflows() == 0UL);
    s08m_run(1UL);
    CHECK(s08m_mtim_overflows() == 1UL);
    s08m_reset(16000000UL, S08M_SDID_PA16);
    mtim_start(0x0FU, 0U);                               /* PS values above 8 divide by 256 */
    s08m_run(256UL * 256UL - 1UL);
    CHECK(s08m_mtim_overflows() == 0UL);
    s08m_run(1UL);
    CHECK(s08m_mtim_overflows() == 1UL);
    return 0;
}

static int t_mtim_toie_rule(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA16);
    mtim_start(0U, 9U);
    s08m_run(10UL);
    CHECK(!s08m_mtim_irq());
    s08m_wr8(S08M_MTIM0_SC, S08M_MTIM_SC_TOF | S08M_MTIM_SC_TOIE);   /* TOIE set while TOF = 1: the RM forbids it */
    CHECK(s08m_toie_with_tof() == 1UL && s08m_mtim_irq());
    (void)s08m_rd8(S08M_MTIM0_SC);
    s08m_wr8(S08M_MTIM0_SC, S08M_MTIM_SC_TOIE);          /* the interrupt routine's clear keeps TOIE: not counted */
    CHECK(!s08m_mtim_irq() && s08m_toie_with_tof() == 1UL);
    s08m_run(10UL);
    CHECK(s08m_mtim_irq());
    return 0;
}

/* ------------------------------------------------------------ gates, lines, id ------------------------------------------------------------ */

static int t_clock_gates(void)
{
    setup(16000000UL, S08M_C2_TE, 0U);
    s08m_run(12UL * g_bit);
    s08m_wr8(S08M_SCG_C3, 0x36U & ~S08M_SCG_C3_SCI0);
    s08m_mon_clear(0U);
    tx_put(0x00U);
    s08m_run(12UL * g_bit);
    CHECK(s08m_mon_count(0U) == 0U && s08m_gated_accesses() > 0UL);   /* SCI0 has no clock: nothing moves */
    s08m_wr8(S08M_SCG_C1, 0xA3U & ~S08M_SCG_C1_MTIM0);
    mtim_start(0U, 0U);
    s08m_run(1000UL);
    CHECK(s08m_mtim_overflows() == 0UL);
    return 0;
}

static int t_irq_lines(void)
{
    setup(16000000UL, S08M_C2_TE | S08M_C2_RE, 0U);
    s08m_run(12UL * g_bit);
    CHECK(!s08m_sci_rx_irq(0U) && !s08m_sci_tx_irq(0U) && !s08m_sci_err_irq(0U));
    wr(S08M_SCI_C2, S08M_C2_TE | S08M_C2_RE | S08M_C2_TIE);
    CHECK(s08m_sci_tx_irq(0U));                          /* TDRE & TIE */
    wr(S08M_SCI_C2, S08M_C2_TE | S08M_C2_RE | S08M_C2_RIE);
    CHECK(!s08m_sci_tx_irq(0U));
    s08m_ext_hold(0U, 0, g_bit);                         /* a byte with a framing error */
    s08m_ext_hold(0U, 1, 8UL * g_bit);
    s08m_ext_hold(0U, 0, g_bit);
    s08m_ext_hold(0U, 1, 2UL * g_bit);
    CHECK(s08m_sci_rx_irq(0U) && !s08m_sci_err_irq(0U));
    wr(S08M_SCI_C3, S08M_C3_FEIE);
    CHECK(s08m_sci_err_irq(0U));                         /* the third vector (RM 15.4.4) */
    CHECK(s08m_unmodelled(0U) == 0U);                    /* none of the bits the model does not model was set */
    wr(S08M_SCI_C1, S08M_C1_LOOPS);
    CHECK(s08m_unmodelled(0U) == 0x001U);
    return 0;
}

static int t_sdid(void)
{
    s08m_reset(16000000UL, S08M_SDID_PA60);
    CHECK(((s08m_rd8(S08M_SYS_SDIDH) << 8) | s08m_rd8(S08M_SYS_SDIDL)) == 0x040U);   /* the PA32/PA60 class reports 0x40: the bench record names it */
    s08m_wr8(S08M_SYS_SDIDL, 0x00U);
    CHECK(s08m_rd8(S08M_SYS_SDIDL) == 0x40U);
    return 0;
}

/* ------------------------------------------------------------ the table ------------------------------------------------------------ */

typedef struct
{
    const char *name;
    int (*fn)(void);
} test_t;

static const test_t tests[] = {
    { "reset_values", t_reset_values },
    { "memory_map", t_memory_map },
    { "address_map", t_address_map },
    { "status_registers", t_status_registers },
    { "bdh_latched_by_bdl", t_bdh_latched_by_bdl },
    { "baud_divisors", t_baud_divisors },
    { "rx_byte", t_rx_byte },
    { "rx_framing_error", t_rx_framing_error },
    { "rx_overrun", t_rx_overrun },
    { "rx_noise", t_rx_noise },
    { "rx_start_glitch", t_rx_start_glitch },
    { "rx_tolerance", t_rx_tolerance },
    { "rx_inverted", t_rx_inverted },
    { "rxedgif", t_rxedgif },
    { "raf", t_raf },
    { "lbkde_threshold", t_lbkde_threshold },
    { "lbkde_lengths", t_lbkde_lengths },
    { "lbkde_inhibits_rdrf", t_lbkde_inhibits_rdrf },
    { "break_without_lbkde", t_break_without_lbkde },
    { "header_after_lbkdif", t_header_after_lbkdif },
    { "short_delimiter", t_short_delimiter },
    { "cut_frame_conservative", t_cut_frame_conservative },
    { "cut_frame_option", t_cut_frame_option },
    { "tx_byte", t_tx_byte },
    { "tx_needs_s1_read", t_tx_needs_s1_read },
    { "brk13_lengths", t_brk13_lengths },
    { "sbk_held", t_sbk_held },
    { "txinv_holds_bus", t_txinv_holds_bus },
    { "echo_readback", t_echo_readback },
    { "echo_bit_error", t_echo_bit_error },
    { "echo_stop_collision", t_echo_stop_collision },
    { "no_echo", t_no_echo },
    { "wake_pulse_tx", t_wake_pulse_tx },
    { "wake_pulse_rx", t_wake_pulse_rx },
    { "mtim_reset_stopped", t_mtim_reset_stopped },
    { "mtim_tick_500us", t_mtim_tick_500us },
    { "mtim_tof_clear", t_mtim_tof_clear },
    { "mtim_mod_and_trst", t_mtim_mod_and_trst },
    { "mtim_free_running", t_mtim_free_running },
    { "mtim_toie_rule", t_mtim_toie_rule },
    { "clock_gates", t_clock_gates },
    { "irq_lines", t_irq_lines },
    { "sdid", t_sdid },
};

int main(int argc, char **argv)
{
    unsigned i, n = (unsigned)(sizeof(tests) / sizeof(tests[0]));
    int fails = 0, ran = 0;
    const char *want = (argc > 1) ? argv[1] : "all";
    if (strcmp(want, "list") == 0)
    {
        for (i = 0U; i < n; i++)
        {
            printf("%s\n", tests[i].name);
        }
        return 0;
    }
    for (i = 0U; i < n; i++)
    {
        if (strcmp(want, "all") != 0 && strcmp(want, tests[i].name) != 0)
        {
            continue;
        }
        cur = tests[i].name;
        ran++;
        if (tests[i].fn() != 0)
        {
            printf("FAIL %s: line %d: %s\n", cur, failed_line, failed_what);
            fails++;
        }
        else
        {
            printf("PASS %s\n", cur);
        }
    }
    if (ran == 0)
    {
        printf("FAIL %s: no such case\n", want);
        return 1;
    }
    return fails > 100 ? 100 : fails;
}
