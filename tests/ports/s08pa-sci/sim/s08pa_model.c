/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08pa_model.c (tests/ports/s08pa-sci/sim) - the register-level host models of s08pa_model.h: the MC9S08PA16's SCI0 and SCI1, MTIM0, their clock gates and the device id.
 * Written from the MC9S08PA16 Reference Manual, Rev. 3, 04/2020 ("RM"): chapter 15 (SCI), chapter 13 (MTIM), 8.7 (clock gating), 6.6 (device id), chapter 4 (memory map).
 *
 * Time. Everything runs in bus clocks (BUSCLK). An SCI's receiver and transmitter run on its RT clock, BUSCLK / BR (16 x the baud rate, RM 15.4.1), with BR the 13-bit
 * working divisor; BR = 0, or a baud rate generator not yet enabled after reset (RM 15.3.2), or a gated module clock (RM 8.7) stops the SCI. MTIM0 counts the bus clock
 * through its prescaler (RM 13.7); its other clock sources are not modelled.
 *
 * The receiver (RM 15.4.3, 15.4.3.1): a falling edge is a 0 sample after three 1 samples; RT3, RT5, RT7 must hold at least two 0s (else a false start); every bit is the
 * majority of RT8, RT9, RT10 and any disagreeing sample (RT3..RT10 for the start bit) sets NF; a 0 where a stop bit is expected sets FE. The character is complete at RT10 of
 * its last stop bit. Without LBKDE a character that is all zeros, its stop bits included, is a break character: it is transferred as 0x00 with FE and the receiver then waits
 * for the line to be high (three 1 samples) before it looks for a start bit; after a framing error on any other character the edge search is filled with three 1s, so a new
 * start bit is taken at once. While FE is set nothing is transferred (counted). With LBKDE set, RDRF and FE are never set (RM 15.3.6) and the LIN break detector counts the
 * dominant bit times from the start bit: 11 + M + SBNS of them (sampled like data bits) set LBKDIF, and the receiver then waits for the line to be high.
 * Resynchronisation on edges inside a character (RM 15.4.3.1) is not modelled: a character is sampled on the RT grid of its start edge.
 *
 * The transmitter (RM 15.4.2, 15.4.2.1, table 15-3): TE 0 -> 1 queues a preamble (one character of 1s); SBK 0 -> 1 queues a break of 10 + M + SBNS bit times of 0
 * (13 + M + SBNS with BRK13), and another is queued each time a break moves into the shifter while SBK is still 1; a data write moves to the shifter as soon as it is free
 * and sets TDRE; TC is set when nothing is queued or shifting. When the shifter is free the next item is, in this order, the preamble, a break, the data byte (the RM does not
 * give an order for items queued together; the port never queues two). SCI_D is taken only after a read of SCI_S1 with TDRE set (the RM's note in 15.4.2): a write without
 * it is counted and dropped. TXINV inverts the pin while the SCI drives it; with TE = 0 and nothing left to send the pin is a port pin, modelled as recessive.
 *
 * Not modelled (the bits are stored and read back; setting one is recorded in s08m_unmodelled(), bit 0 LOOPS, 1 RSRC, 2 WAKE, 3 ILT, 4 PE, 5 RWU, 6 ILIE, 7 RWUID, 8 TXDIR):
 * loop and single-wire modes, receiver wake-up, the IDLE flag, parity, stop and wait modes.
 */
#include <stdio.h>
#include <string.h>

#include "s08pa_model.h"

#define RXFLAGS (S08M_S1_RDRF | S08M_S1_IDLE | S08M_S1_OR | S08M_S1_NF | S08M_S1_FE | S08M_S1_PF)

enum { R_SEARCH, R_START, R_BITS, R_WAITHIGH };

typedef struct
{
    /* registers */
    unsigned bdh, bdl, c1, c2, s1, s2, c3, rdr;
    unsigned sbr_hi;               /* the working SBR12..8, latched when BDL is written (RM 15.3.1) */
    unsigned s1_seen;              /* flags SCI_S1 showed at its last read: the next SCI_D read (receive flags) or write (TDRE, TC) clears them */
    int or_forced;                 /* OR from a bench fault (s08m_rx_force_overrun): the receive line stays asserted until OR is cleared */
    int gen_on;                    /* the baud rate generator has been enabled once (RE or TE set) */
    unsigned long rt_div;          /* bus clocks into the current RT period */
    /* the line */
    int ext;                       /* what the other nodes drive */
    int echo;                      /* the transceiver board returns the bus on RxD */
    int prev_in;                   /* the receiver's input at the previous RT sample (after RXINV) */
    int prev_bus;                  /* for the monitor */
    unsigned long long low_t0;
    unsigned mon_n;
    unsigned long mon_len[S08M_MON];
    unsigned long long mon_t0[S08M_MON];
    /* the receiver */
    int rs;
    unsigned ones;                 /* consecutive 1 samples (edge search, wait for high) */
    unsigned rt;                   /* RT number of the current sample inside the current bit (1..16) */
    unsigned bit;                  /* 0 = start bit, then data, then stop bits, then (LBKDE) the bits of a break being counted */
    unsigned v[3];                 /* the samples of RT8, RT9, RT10 */
    unsigned zstart;               /* zeros among RT3, RT5, RT7 */
    unsigned data, r8;
    int noise, fe, allzero;
    unsigned zbits;                /* dominant bit times counted from the start bit while every bit was 0 */
    int counting_break;            /* LBKDE: the character was all zeros, the detector counts on */
    unsigned long char_rt;         /* RT samples since the start edge (for the A1 option) */
    int cont_low;                  /* every sample since the start edge was 0 */
    int brk_seen;                  /* LBKDIF already given for this low */
    unsigned long idle_rt;         /* RT samples of 1 in a row (RAF) */
    /* the transmitter */
    int tx_active;
    unsigned tx_bits[16];
    unsigned tx_n, tx_i, tx_rt;
    int pre_pending, brk_pending, tdr_full, drain;
    unsigned tdr, tdr8;
    int txpin;
    /* the receiver's input from outside the line (s08m_set_rx_external): the receiver samples only what s08m_rx_feed gives it */
    int rx_ext;
    /* counters */
    unsigned long tx_ignored, lost_fe, lost_or;
    unsigned unmodelled;
} sci_t;

static struct
{
    unsigned long bus_hz;
    unsigned long long now;
    unsigned opts;
    unsigned sdid;
    unsigned scg_c1, scg_c3;
    sci_t sci[S08M_NSCI];
    /* MTIM0 */
    unsigned m_sc, m_clk, m_cnt, m_mod;
    int tof_seen;
    unsigned long m_pre;
    unsigned long m_overflows;
    unsigned long toie_with_tof;
    /* the bus */
    unsigned long bad, gated;
    unsigned last_bad;
    unsigned long rd[0x10000];
    unsigned long wr[0x10000];
} m;

static const unsigned sci_base[S08M_NSCI] = { S08M_SCI0_BASE, S08M_SCI1_BASE };
static const unsigned sci_gate[S08M_NSCI] = { S08M_SCG_C3_SCI0, S08M_SCG_C3_SCI1 };

static unsigned nbits(const sci_t *s)        /* start + 8 or 9 data bits + 1 or 2 stop bits */
{
    return 1U + 8U + (((s->c1 & S08M_C1_M) != 0U) ? 1U : 0U) + 1U + (((s->bdh & S08M_BDH_SBNS) != 0U) ? 1U : 0U);
}

static unsigned ndata(const sci_t *s)
{
    return 8U + (((s->c1 & S08M_C1_M) != 0U) ? 1U : 0U);
}

static unsigned extra_len(const sci_t *s)    /* the M and SBNS terms of the break lengths (RM 15.3.6, table 15-3) */
{
    return (((s->c1 & S08M_C1_M) != 0U) ? 1U : 0U) + (((s->bdh & S08M_BDH_SBNS) != 0U) ? 1U : 0U);
}

static unsigned long br_of(const sci_t *s)
{
    return ((unsigned long)s->sbr_hi << 8) | (unsigned long)s->bdl;
}

static int gated_sci(unsigned i)
{
    return (m.scg_c3 & sci_gate[i]) == 0U;
}

static void sci_reset(sci_t *s)
{
    memset(s, 0, sizeof(*s));
    s->bdl = 0x04U;
    s->s1 = S08M_S1_TDRE | S08M_S1_TC;
    s->ext = 1;
    s->echo = 1;
    s->prev_in = 1;
    s->prev_bus = 1;
    s->rs = R_SEARCH;
    s->ones = 3U;                  /* an idle line before reset */
    s->txpin = 1;
}

void s08m_reset(unsigned long bus_hz, unsigned sdid)
{
    unsigned i;
    memset(&m, 0, sizeof(m));
    m.bus_hz = bus_hz;
    m.sdid = sdid & 0x0FFFU;
    m.scg_c1 = 0xA3U;
    m.scg_c3 = 0x36U;
    m.m_sc = S08M_MTIM_SC_TSTP;
    for (i = 0U; i < S08M_NSCI; i++)
    {
        sci_reset(&m.sci[i]);
    }
}

void s08m_set_options(unsigned opts)
{
    m.opts = opts;
}

unsigned long s08m_bus_hz(void)
{
    return m.bus_hz;
}

unsigned long long s08m_now(void)
{
    return m.now;
}

/* ---------------------------------------------------------------- the transmitter ---------------------------------------------------------------- */

static void tx_load(sci_t *s)
{
    unsigned n = nbits(s);
    unsigned k;
    if (!(((s->c2 & S08M_C2_TE) != 0U) || s->drain))
    {
        return;
    }
    if (s->pre_pending)
    {
        for (k = 0U; k < n; k++)
        {
            s->tx_bits[k] = 1U;
        }
        s->tx_n = n;
        s->pre_pending = 0;
    }
    else if (s->brk_pending)
    {
        unsigned len = (((s->s2 & S08M_S2_BRK13) != 0U) ? 13U : 10U) + extra_len(s);
        for (k = 0U; k < len; k++)
        {
            s->tx_bits[k] = 0U;
        }
        s->tx_n = len;
        s->brk_pending = ((s->c2 & S08M_C2_SBK) != 0U) ? 1 : 0;      /* SBK still 1 when the break moves into the shifter: one more is queued */
    }
    else if (s->tdr_full)
    {
        unsigned nd = ndata(s);
        s->tx_bits[0] = 0U;
        for (k = 0U; k < 8U; k++)
        {
            s->tx_bits[1U + k] = (s->tdr >> k) & 1U;
        }
        if (nd == 9U)
        {
            s->tx_bits[9] = s->tdr8;
        }
        for (k = 1U + nd; k < n; k++)
        {
            s->tx_bits[k] = 1U;
        }
        s->tx_n = n;
        s->tdr_full = 0;
        s->s1 |= S08M_S1_TDRE;
    }
    else
    {
        s->drain = 0;
        return;
    }
    s->tx_active = 1;
    s->tx_i = 0U;
    s->tx_rt = 0U;
}

static void tx_rt_tick(sci_t *s)
{
    int bit;
    if (!s->tx_active)
    {
        tx_load(s);
    }
    if (s->tx_active)
    {
        bit = (int)s->tx_bits[s->tx_i];
        if (++s->tx_rt == 16U)
        {
            s->tx_rt = 0U;
            if (++s->tx_i == s->tx_n)
            {
                s->tx_active = 0;
            }
        }
        if ((s->c3 & S08M_C3_TXINV) != 0U)
        {
            bit = !bit;
        }
        s->txpin = bit;
    }
    else if (((s->c2 & S08M_C2_TE) != 0U) || s->drain)
    {
        s->txpin = ((s->c3 & S08M_C3_TXINV) != 0U) ? 0 : 1;       /* idle, driven by the SCI */
    }
    else
    {
        s->txpin = 1;                                                /* a port pin again */
    }
    if (!s->tx_active && !s->pre_pending && !s->brk_pending && !s->tdr_full)
    {
        s->s1 |= S08M_S1_TC;
    }
}

/* ---------------------------------------------------------------- the receiver ---------------------------------------------------------------- */

static unsigned brk_len(const sci_t *s)      /* the LIN break detector's length (RM 15.3.6, LBKDE = 1) */
{
    return 11U + extra_len(s);
}

static void rx_transfer(sci_t *s, unsigned data, unsigned r8, int noise, int fe)
{
    if ((s->s1 & S08M_S1_FE) != 0U)
    {
        s->lost_fe++;              /* RM 15.4.3.1: nothing transfers while FE remains set */
        return;
    }
    if ((s->s1 & S08M_S1_RDRF) != 0U)
    {
        s->s1 |= S08M_S1_OR;       /* the new character and its flags are lost (RM 15.3.5) */
        s->lost_or++;
        return;
    }
    s->rdr = data & 0xFFU;
    s->c3 = (s->c3 & ~S08M_C3_R8) | ((r8 != 0U) ? S08M_C3_R8 : 0U);
    s->s1 |= S08M_S1_RDRF | (noise ? S08M_S1_NF : 0U) | (fe ? S08M_S1_FE : 0U);
}

static void rx_char_done(sci_t *s)
{
    int lbkde = (s->s2 & S08M_S2_LBKDE) != 0U;
    if (lbkde)
    {
        if (s->allzero)
        {
            if (s->zbits >= brk_len(s))        /* (never at the stop bit for the lengths of RM 15.3.6, which are one bit longer than the frame; kept so that the length is the only rule) */
            {
                s->s2 |= S08M_S2_LBKDIF;
                s->brk_seen = 1;
                s->rs = R_WAITHIGH;
                s->ones = 0U;
                return;
            }
            s->counting_break = 1;             /* the detector counts on past the frame */
            return;
        }
        s->rs = R_SEARCH;                      /* RDRF and FE are prevented from setting: the character is dropped */
        s->ones = (s->fe && ((m.opts & S08M_OPT_LBKDE_REFILL_AFTER_FE) != 0U)) ? 3U : 0U;      /* A7: by default no refill, as FE is not set */
        return;
    }
    if (s->allzero)
    {
        rx_transfer(s, 0U, 0U, s->noise, 1);   /* a break character: 0x00 with FE (RM 15.4.2.1) */
        if (((m.opts & S08M_OPT_LBKDIF_WITHOUT_LBKDE) != 0U) && !s->brk_seen)
        {
            s->s2 |= S08M_S2_LBKDIF;
            s->brk_seen = 1;
        }
        s->rs = R_WAITHIGH;
        s->ones = 0U;
        return;
    }
    rx_transfer(s, s->data, s->r8, s->noise, s->fe);
    s->rs = R_SEARCH;
    s->ones = s->fe ? 3U : 0U;                 /* after a framing error the edge search is filled with three 1s (RM 15.4.3.1) */
}

static void rx_bit(sci_t *s, unsigned value)
{
    unsigned nd = ndata(s);
    unsigned n = nbits(s);
    if (value != 0U)
    {
        s->allzero = 0;
    }
    if (s->allzero)
    {
        s->zbits = s->bit + 1U;
    }
    if (s->counting_break)
    {
        if (value != 0U)
        {
            s->counting_break = 0;             /* a recessive bit before the length: not a break */
            s->rs = R_SEARCH;
            s->ones = 1U;
            return;
        }
        if (s->zbits >= brk_len(s))
        {
            s->s2 |= S08M_S2_LBKDIF;
            s->brk_seen = 1;
            s->counting_break = 0;
            s->rs = R_WAITHIGH;
            s->ones = 0U;
        }
        return;
    }
    if (s->bit >= 1U && s->bit <= nd)
    {
        if (s->bit <= 8U)
        {
            s->data |= value << (s->bit - 1U);
        }
        else
        {
            s->r8 = value;
        }
    }
    else if (s->bit > nd && value == 0U)
    {
        s->fe = 1;
    }
    if (s->bit == n - 1U)
    {
        rx_char_done(s);
    }
}

static void rx_rt_tick(sci_t *s, int in)
{
    /* RAF (RM 15.3.6): set by a valid start bit, cleared when the receiver sees an idle line (a character time of 1s) */
    if (in)
    {
        if (++s->idle_rt >= 16UL * nbits(s))
        {
            s->s2 &= ~S08M_S2_RAF;
        }
    }
    else
    {
        s->idle_rt = 0UL;
    }
    switch (s->rs)
    {
    case R_SEARCH:
        if (in)
        {
            if (s->ones < 3U)
            {
                s->ones++;
            }
        }
        else if (s->ones >= 3U)
        {
            s->rs = R_START;
            s->rt = 1U;
            s->zstart = 0U;
            s->noise = 0;
            s->fe = 0;
            s->allzero = 1;
            s->data = 0U;
            s->r8 = 0U;
            s->zbits = 0U;
            s->counting_break = 0;
            s->char_rt = 1UL;
            s->cont_low = 1;
            s->brk_seen = 0;
        }
        else
        {
            s->ones = 0U;
        }
        return;
    case R_START:
        s->rt++;
        s->char_rt++;
        if (in)
        {
            s->cont_low = 0;
        }
        if (s->rt == 3U || s->rt == 5U || s->rt == 7U)
        {
            if (!in)
            {
                s->zstart++;
            }
            else
            {
                s->noise = 1;
            }
            if (s->rt == 7U)
            {
                if (s->zstart < 2U)
                {
                    s->rs = R_SEARCH;          /* a false start: noise, not a character */
                    s->ones = in ? 1U : 0U;
                    return;
                }
                s->s2 |= S08M_S2_RAF;
            }
        }
        else if (s->rt >= 8U && s->rt <= 10U && in)
        {
            s->noise = 1;                      /* the start bit is taken as 0 whatever RT8..RT10 say, but a 1 there is noise */
        }
        if (s->rt == 16U)
        {
            s->rs = R_BITS;
            s->bit = 1U;
            s->rt = 0U;
            s->zbits = 1U;
        }
        return;
    case R_BITS:
        s->rt++;
        s->char_rt++;
        if (in)
        {
            s->cont_low = 0;
        }
        if (s->rt >= 8U && s->rt <= 10U)
        {
            s->v[s->rt - 8U] = in ? 1U : 0U;
            if (s->rt == 10U)
            {
                unsigned sum = s->v[0] + s->v[1] + s->v[2];
                if (sum != 0U && sum != 3U)
                {
                    s->noise = 1;
                }
                rx_bit(s, (sum >= 2U) ? 1U : 0U);
                if (s->rs != R_BITS)
                {
                    return;
                }
            }
        }
        if (s->rt == 16U)
        {
            s->rt = 0U;
            s->bit++;
        }
        return;
    default: /* R_WAITHIGH */
        s->char_rt++;
        if (in)
        {
            s->cont_low = 0;
            if (++s->ones >= 3U)
            {
                s->rs = R_SEARCH;              /* the next 0 sample is a start edge */
            }
            return;
        }
        s->ones = 0U;
        /* A1: LBKDE set while the low that ended a 0x00-with-FE character is still on the line */
        if (((m.opts & S08M_OPT_LBKDE_COUNTS_ONGOING_LOW) != 0U) && ((s->s2 & S08M_S2_LBKDE) != 0U) && s->cont_low && !s->brk_seen &&
            s->char_rt >= 16UL * (brk_len(s) - 1U) + 10UL)
        {
            s->s2 |= S08M_S2_LBKDIF;
            s->brk_seen = 1;
        }
        return;
    }
}

static void rx_sample(sci_t *s, int in)
{
    if ((s->s2 & S08M_S2_RXINV) != 0U)
    {
        in = !in;
    }
    if ((s->c2 & S08M_C2_RE) != 0U)
    {
        if (s->prev_in && !in)
        {
            s->s2 |= S08M_S2_RXEDGIF;          /* the active edge (RM 15.4.4: needs RE) */
        }
        rx_rt_tick(s, in);
    }
    s->prev_in = in;
}

static void sci_rt_tick(unsigned i)
{
    sci_t *s = &m.sci[i];
    int bus, in;
    tx_rt_tick(s);
    if (s->rx_ext)
    {
        return;                                /* the receiver is fed by s08m_rx_feed */
    }
    bus = s->txpin && s->ext;
    in = s->echo ? bus : 1;
    rx_sample(s, in);
}

/* ---------------------------------------------------------------- the clock ---------------------------------------------------------------- */

static unsigned long mtim_div(void)
{
    unsigned ps = m.m_clk & S08M_MTIM_CLK_PS;
    return (ps <= 8U) ? (1UL << ps) : 256UL;
}

static void mtim_count(void)
{
    unsigned limit = (m.m_mod != 0U) ? m.m_mod : 0xFFU;
    if (m.m_cnt == limit)
    {
        m.m_cnt = 0U;
        m.m_sc |= S08M_MTIM_SC_TOF;
        m.tof_seen = 0;                        /* an overflow between the read and the write resets the clearing sequence (RM 13.7) */
        m.m_overflows++;
    }
    else
    {
        m.m_cnt++;
    }
}

static void monitor(unsigned i)
{
    sci_t *s = &m.sci[i];
    int bus = s->txpin && s->ext;
    if (bus == s->prev_bus)
    {
        return;
    }
    if (!bus)
    {
        s->low_t0 = m.now;
    }
    else
    {
        if (s->mon_n == S08M_MON)
        {
            memmove(&s->mon_len[0], &s->mon_len[1], sizeof(s->mon_len[0]) * (S08M_MON - 1U));
            memmove(&s->mon_t0[0], &s->mon_t0[1], sizeof(s->mon_t0[0]) * (S08M_MON - 1U));
            s->mon_n--;
        }
        s->mon_len[s->mon_n] = (unsigned long)(m.now - s->low_t0);
        s->mon_t0[s->mon_n] = s->low_t0;
        s->mon_n++;
    }
    s->prev_bus = bus;
}

void s08m_run(unsigned long cycles)
{
    unsigned i;
    while (cycles-- > 0UL)
    {
        m.now++;
        if (((m.scg_c1 & S08M_SCG_C1_MTIM0) != 0U) && ((m.m_sc & S08M_MTIM_SC_TSTP) == 0U) && ((m.m_clk & S08M_MTIM_CLK_CLKS) == 0U))
        {
            if (++m.m_pre >= mtim_div())
            {
                m.m_pre = 0UL;
                mtim_count();
            }
        }
        for (i = 0U; i < S08M_NSCI; i++)
        {
            sci_t *s = &m.sci[i];
            unsigned long br = br_of(s);
            if (!gated_sci(i) && s->gen_on && br != 0UL)
            {
                if (++s->rt_div >= br)
                {
                    s->rt_div = 0UL;
                    sci_rt_tick(i);
                }
            }
            monitor(i);
        }
    }
}

/* ---------------------------------------------------------------- the register bus ---------------------------------------------------------------- */

static int sci_of(unsigned addr, unsigned *off)
{
    unsigned i;
    for (i = 0U; i < S08M_NSCI; i++)
    {
        if (addr >= sci_base[i] && addr < sci_base[i] + 8U)
        {
            *off = addr - sci_base[i];
            return (int)i;
        }
    }
    return -1;
}

static void bad(unsigned addr)
{
    m.bad++;
    m.last_bad = addr;
}

static unsigned sci_rd(unsigned i, unsigned off)
{
    sci_t *s = &m.sci[i];
    switch (off)
    {
    case S08M_SCI_BDH:
        return s->bdh;
    case S08M_SCI_BDL:
        return s->bdl;
    case S08M_SCI_C1:
        return s->c1;
    case S08M_SCI_C2:
        return s->c2;
    case S08M_SCI_S1:
        s->s1_seen = s->s1;
        return s->s1;
    case S08M_SCI_S2:
        return s->s2 & ~0x20U;
    case S08M_SCI_C3:
        return s->c3;
    default: /* SCI_D */
        s->s1 &= ~(s->s1_seen & RXFLAGS);
        s->s1_seen &= ~RXFLAGS;
        if ((s->s1 & S08M_S1_OR) == 0U)
        {
            s->or_forced = 0;
        }
        return s->rdr;
    }
}

static void sci_wr(unsigned i, unsigned off, unsigned v)
{
    sci_t *s = &m.sci[i];
    unsigned old;
    switch (off)
    {
    case S08M_SCI_BDH:
        s->bdh = v;                            /* LBKDIE, RXEDGIE, SBNS at once; SBR12..8 when BDL is written */
        return;
    case S08M_SCI_BDL:
        s->bdl = v;
        s->sbr_hi = s->bdh & S08M_BDH_SBR;
        return;
    case S08M_SCI_C1:
        s->c1 = v;
        s->unmodelled |= (((v & S08M_C1_LOOPS) != 0U) ? 0x001U : 0U) | (((v & S08M_C1_RSRC) != 0U) ? 0x002U : 0U) | (((v & S08M_C1_WAKE) != 0U) ? 0x004U : 0U) |
                         (((v & S08M_C1_ILT) != 0U) ? 0x008U : 0U) | (((v & S08M_C1_PE) != 0U) ? 0x010U : 0U);
        return;
    case S08M_SCI_C2:
        old = s->c2;
        s->c2 = v;
        s->unmodelled |= (((v & S08M_C2_RWU) != 0U) ? 0x020U : 0U) | (((v & S08M_C2_ILIE) != 0U) ? 0x040U : 0U);
        if ((v & (S08M_C2_TE | S08M_C2_RE)) != 0U)
        {
            s->gen_on = 1;
        }
        if (((v & S08M_C2_TE) != 0U) && ((old & S08M_C2_TE) == 0U))
        {
            s->pre_pending = 1;                /* a preamble is queued (RM 15.4.2) */
            if ((s->s1_seen & S08M_S1_TC) != 0U)
            {
                s->s1 &= ~S08M_S1_TC;
                s->s1_seen &= ~S08M_S1_TC;
            }
        }
        if (((v & S08M_C2_TE) == 0U) && ((old & S08M_C2_TE) != 0U) && (s->tx_active || s->pre_pending || s->brk_pending || s->tdr_full))
        {
            s->drain = 1;                      /* the transmitter keeps the pin until what is queued has gone (RM 15.3.4) */
        }
        if (((v & S08M_C2_SBK) != 0U) && ((old & S08M_C2_SBK) == 0U))
        {
            s->brk_pending = 1;
            if ((s->s1_seen & S08M_S1_TC) != 0U)
            {
                s->s1 &= ~S08M_S1_TC;
                s->s1_seen &= ~S08M_S1_TC;
            }
        }
        if ((v & S08M_C2_RE) == 0U)
        {
            s->rs = R_SEARCH;
            s->ones = 0U;
        }
        return;
    case S08M_SCI_S1:
        return;                                /* read-only: writes have no effect (RM 15.3.5) */
    case S08M_SCI_S2:
        s->s2 &= ~(v & (S08M_S2_LBKDIF | S08M_S2_RXEDGIF));
        s->s2 = (s->s2 & (S08M_S2_LBKDIF | S08M_S2_RXEDGIF | S08M_S2_RAF)) | (v & (S08M_S2_RXINV | S08M_S2_RWUID | S08M_S2_BRK13 | S08M_S2_LBKDE));
        s->unmodelled |= ((v & S08M_S2_RWUID) != 0U) ? 0x080U : 0U;
        return;
    case S08M_SCI_C3:
        s->c3 = (s->c3 & S08M_C3_R8) | (v & ~S08M_C3_R8);
        s->unmodelled |= ((v & S08M_C3_TXDIR) != 0U) ? 0x100U : 0U;
        return;
    default: /* SCI_D */
        if ((s->s1_seen & S08M_S1_TDRE) == 0U)
        {
            s->tx_ignored++;
            return;
        }
        s->tdr = v & 0xFFU;
        s->tdr8 = ((s->c3 & S08M_C3_T8) != 0U) ? 1U : 0U;
        s->tdr_full = 1;
        s->s1 &= ~(S08M_S1_TDRE | (s->s1_seen & S08M_S1_TC));
        s->s1_seen &= ~(S08M_S1_TDRE | S08M_S1_TC);
        return;
    }
}

unsigned s08m_rd8(unsigned addr)
{
    unsigned off;
    int i;
    addr &= 0xFFFFU;
    m.rd[addr]++;
    i = sci_of(addr, &off);
    if (i >= 0)
    {
        if (gated_sci((unsigned)i))
        {
            m.gated++;
        }
        return sci_rd((unsigned)i, off) & 0xFFU;
    }
    switch (addr)
    {
    case S08M_MTIM0_SC:
        if ((m.scg_c1 & S08M_SCG_C1_MTIM0) == 0U)
        {
            m.gated++;
        }
        if ((m.m_sc & S08M_MTIM_SC_TOF) != 0U)
        {
            m.tof_seen = 1;
        }
        return m.m_sc & (S08M_MTIM_SC_TOF | S08M_MTIM_SC_TOIE | S08M_MTIM_SC_TSTP);
    case S08M_MTIM0_CLK:
        return m.m_clk;
    case S08M_MTIM0_CNT:
        return m.m_cnt;
    case S08M_MTIM0_MOD:
        return m.m_mod;
    case S08M_SCG_C1:
        return m.scg_c1;
    case S08M_SCG_C3:
        return m.scg_c3;
    case S08M_SYS_SDIDH:
        return (m.sdid >> 8) & 0x0FU;
    case S08M_SYS_SDIDL:
        return m.sdid & 0xFFU;
    default:
        bad(addr);
        return 0U;
    }
}

void s08m_wr8(unsigned addr, unsigned v)
{
    unsigned off;
    int i;
    addr &= 0xFFFFU;
    v &= 0xFFU;
    m.wr[addr]++;
    i = sci_of(addr, &off);
    if (i >= 0)
    {
        if (gated_sci((unsigned)i))
        {
            m.gated++;
        }
        sci_wr((unsigned)i, off, v);
        return;
    }
    switch (addr)
    {
    case S08M_MTIM0_SC:
        if ((m.scg_c1 & S08M_SCG_C1_MTIM0) == 0U)
        {
            m.gated++;
        }
        if (((v & S08M_MTIM_SC_TOIE) != 0U) && ((m.m_sc & S08M_MTIM_SC_TOIE) == 0U) && ((m.m_sc & S08M_MTIM_SC_TOF) != 0U))
        {
            m.toie_with_tof++;
        }
        if ((v & S08M_MTIM_SC_TRST) != 0U)
        {
            m.m_cnt = 0U;
            m.m_sc &= ~S08M_MTIM_SC_TOF;
            m.tof_seen = 0;
        }
        if (((v & S08M_MTIM_SC_TOF) == 0U) && m.tof_seen)
        {
            m.m_sc &= ~S08M_MTIM_SC_TOF;       /* the second step of the two-step clear (RM 13.6.1) */
        }
        m.tof_seen = 0;
        m.m_sc = (m.m_sc & S08M_MTIM_SC_TOF) | (v & (S08M_MTIM_SC_TOIE | S08M_MTIM_SC_TSTP));
        return;
    case S08M_MTIM0_CLK:
        m.m_clk = v & (S08M_MTIM_CLK_CLKS | S08M_MTIM_CLK_PS);
        return;
    case S08M_MTIM0_CNT:
        return;                                /* read-only */
    case S08M_MTIM0_MOD:
        m.m_mod = v;
        m.m_cnt = 0U;                          /* writing MTIM_MOD resets the count and clears TOF (RM 13.6.4) */
        m.m_sc &= ~S08M_MTIM_SC_TOF;
        m.tof_seen = 0;
        return;
    case S08M_SCG_C1:
        m.scg_c1 = v & 0xA3U;
        return;
    case S08M_SCG_C3:
        m.scg_c3 = v & 0x36U;
        return;
    case S08M_SYS_SDIDH:
    case S08M_SYS_SDIDL:
        return;                                /* read-only */
    default:
        bad(addr);
        return;
    }
}

unsigned long s08m_bad_accesses(void)
{
    return m.bad;
}

unsigned s08m_last_bad_address(void)
{
    return m.last_bad;
}

unsigned long s08m_reads(unsigned addr)
{
    return m.rd[addr & 0xFFFFU];
}

unsigned long s08m_writes(unsigned addr)
{
    return m.wr[addr & 0xFFFFU];
}

/* ---------------------------------------------------------------- the line ---------------------------------------------------------------- */

void s08m_ext_drive(unsigned sci, int level)
{
    m.sci[sci % S08M_NSCI].ext = level ? 1 : 0;
}

void s08m_set_echo(unsigned sci, int on)
{
    m.sci[sci % S08M_NSCI].echo = on ? 1 : 0;
}

int s08m_bus_level(unsigned sci)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return s->txpin && s->ext;
}

int s08m_txd_pin(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].txpin;
}

void s08m_ext_hold(unsigned sci, int level, unsigned long cycles)
{
    s08m_ext_drive(sci, level);
    s08m_run(cycles);
}

void s08m_ext_byte(unsigned sci, unsigned byte, unsigned long bit_cycles)
{
    unsigned k;
    s08m_ext_hold(sci, 0, bit_cycles);
    for (k = 0U; k < 8U; k++)
    {
        s08m_ext_hold(sci, (int)((byte >> k) & 1U), bit_cycles);
    }
    s08m_ext_hold(sci, 1, bit_cycles);
}

unsigned s08m_mon_count(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].mon_n;
}

unsigned long s08m_mon_low(unsigned sci, unsigned i)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return (i < s->mon_n) ? s->mon_len[i] : 0UL;
}

unsigned long long s08m_mon_start(unsigned sci, unsigned i)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return (i < s->mon_n) ? s->mon_t0[i] : 0ULL;
}

void s08m_mon_clear(unsigned sci)
{
    m.sci[sci % S08M_NSCI].mon_n = 0U;
}

/* ---------------------------------------------------------------- interrupt lines and checks ---------------------------------------------------------------- */

int s08m_sci_rx_irq(unsigned sci)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return (((s->s1 & S08M_S1_RDRF) != 0U) && ((s->c2 & S08M_C2_RIE) != 0U)) || (s->or_forced && ((s->s1 & S08M_S1_OR) != 0U) && ((s->c2 & S08M_C2_RIE) != 0U)) ||
           (((s->s1 & S08M_S1_IDLE) != 0U) && ((s->c2 & S08M_C2_ILIE) != 0U)) ||
           (((s->s2 & S08M_S2_RXEDGIF) != 0U) && ((s->bdh & S08M_BDH_RXEDGIE) != 0U)) || (((s->s2 & S08M_S2_LBKDIF) != 0U) && ((s->bdh & S08M_BDH_LBKDIE) != 0U));
}

int s08m_sci_tx_irq(unsigned sci)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return (((s->s1 & S08M_S1_TDRE) != 0U) && ((s->c2 & S08M_C2_TIE) != 0U)) || (((s->s1 & S08M_S1_TC) != 0U) && ((s->c2 & S08M_C2_TCIE) != 0U));
}

int s08m_sci_err_irq(unsigned sci)
{
    const sci_t *s = &m.sci[sci % S08M_NSCI];
    return (((s->s1 & S08M_S1_OR) != 0U) && ((s->c3 & S08M_C3_ORIE) != 0U)) || (((s->s1 & S08M_S1_NF) != 0U) && ((s->c3 & S08M_C3_NEIE) != 0U)) ||
           (((s->s1 & S08M_S1_FE) != 0U) && ((s->c3 & S08M_C3_FEIE) != 0U)) || (((s->s1 & S08M_S1_PF) != 0U) && ((s->c3 & S08M_C3_PEIE) != 0U));
}

int s08m_mtim_irq(void)
{
    return ((m.m_sc & S08M_MTIM_SC_TOF) != 0U) && ((m.m_sc & S08M_MTIM_SC_TOIE) != 0U);
}

unsigned long s08m_tx_writes_ignored(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].tx_ignored;
}

unsigned long s08m_rx_lost_fe(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].lost_fe;
}

unsigned long s08m_rx_lost_or(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].lost_or;
}

unsigned long s08m_toie_with_tof(void)
{
    return m.toie_with_tof;
}

unsigned long s08m_gated_accesses(void)
{
    return m.gated;
}

unsigned s08m_unmodelled(unsigned sci)
{
    return m.sci[sci % S08M_NSCI].unmodelled;
}

unsigned long s08m_mtim_overflows(void)
{
    return m.m_overflows;
}

/* ---------------------------------------------------------------- the receiver fed from outside (a bench of byte slots) ---------------------------------------------------------------- */

void s08m_set_rx_external(unsigned sci, int on)
{
    m.sci[sci % S08M_NSCI].rx_ext = on ? 1 : 0;
}

void s08m_rx_feed(unsigned sci, int level, unsigned long samples)
{
    sci_t *s = &m.sci[sci % S08M_NSCI];
    if (gated_sci(sci % S08M_NSCI) || !s->gen_on || br_of(s) == 0UL)
    {
        return;                                /* no RT clock: the receiver does not run */
    }
    while (samples-- > 0UL)
    {
        rx_sample(s, level ? 1 : 0);
    }
}

void s08m_rx_force_lbkdif(unsigned sci)
{
    m.sci[sci % S08M_NSCI].s2 |= S08M_S2_LBKDIF;
}

void s08m_rx_force_overrun(unsigned sci)
{
    sci_t *s = &m.sci[sci % S08M_NSCI];
    if ((s->c2 & S08M_C2_RE) != 0U)
    {
        s->s1 |= S08M_S1_OR;
        s->or_forced = 1;          /* on the part OR sets only while RDRF holds an unread character, whose receive interrupt is pending; the bench's
                                      unread character was already taken, so the line is asserted for OR until the S1-then-D read clears it */
        s->lost_or++;
    }
}

unsigned long s08m_rt_cycles(unsigned sci)
{
    return br_of(&m.sci[sci % S08M_NSCI]);
}

unsigned long s08m_mtim_cycles_to_overflow(void)
{
    unsigned limit = (m.m_mod != 0U) ? m.m_mod : 0xFFU;
    unsigned long div = mtim_div();
    if (((m.scg_c1 & S08M_SCG_C1_MTIM0) == 0U) || ((m.m_sc & S08M_MTIM_SC_TSTP) != 0U) || ((m.m_clk & S08M_MTIM_CLK_CLKS) != 0U))
    {
        return 0UL;                            /* not counting */
    }
    return (div - m.m_pre) + (unsigned long)(limit - m.m_cnt) * div;
}
