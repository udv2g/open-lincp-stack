/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * port_tests.c (tests/ports/s08pa-sci/c) - the S08PA SCI port (ports/s08pa-sci/) on the MC9S08PA16 model's bit-level line, with no bench in between: the port's
 * five sources, the model (tests/ports/s08pa-sci/sim/s08pa_model.c) and its CPU (s08_host.c), and a stand-in for the lite core that records the events and
 * decides each header by a table, from inside the PID event as the core does. The other node is driven bit by bit on the model's line (19200 bit/s on the bus
 * clock). Built for one bus clock and one SCI (LINP_BUS_HZ, LINP_S08PA_SCI); every case adapts to them.
 *
 * Run `port_tests NAME`, `port_tests all` or `port_tests list`; one line per case, "PASS name" or "FAIL name: line N: what".
 */
#include <stdio.h>
#include <string.h>

#include "lite_seam.h"
#include "s08pa_model.h"
#include "s08_host.h"

#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"

static int failed_line;
static char failed_what[200];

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

#define SCI ((unsigned)LINP_S08PA_SCI)
#define BASE ((SCI == 0U) ? S08M_SCI0_BASE : S08M_SCI1_BASE)
#define OTHER_BASE ((SCI == 0U) ? S08M_SCI1_BASE : S08M_SCI0_BASE)
#define BIT ((unsigned long)((LINP_BUS_HZ + 9600UL) / 19200UL))      /* the other node's bit time in bus clocks: 19200 bit/s, nominal */
#define OURBIT (16UL * ((LINP_BUS_HZ + 8UL * 19200UL) / (16UL * 19200UL)))   /* our own bit time: 16 RT of the divisor (it differs from BIT by the divisor's error) */
#define US(n) ((unsigned long)(((unsigned long long)LINP_BUS_HZ * (n)) / 1000000ULL))   /* n microseconds in bus clocks */
#define TICK tick_cycles()                                            /* MTIM0's period, LINP_TICK_US (500 us) as the prescaler and modulo give it */

/* MTIM0's prescaler and modulo for LINP_TICK_US at LINP_BUS_HZ, by the RM's counter (13.6) and the design's rule (DESIGN.md section 4): the smallest PS with
   the tick's bus clocks at most 256 << PS, MOD the nearest count less one */
static unsigned mtim_ps(void)
{
    unsigned long cyc = US(LINP_TICK_US);
    unsigned ps = 0U;

    while ((ps < 8U) && (cyc > (256UL << ps)))
    {
        ps++;
    }
    return ps;
}

static unsigned mtim_mod(void)
{
    unsigned ps = mtim_ps();

    return (unsigned)(((US(LINP_TICK_US) + ((1UL << ps) / 2UL)) >> ps) - 1UL);
}

static unsigned long tick_cycles(void)
{
    return ((unsigned long)mtim_mod() + 1UL) << mtim_ps();
}
#if LINP_S08PA_SCI == 0
#define BLOCK (&linp_sci0)
#else
#define BLOCK (&linp_sci1)
#endif

/* ---- the lite core's stand-in ---- */
#define MAXEV 64U
static struct
{
    unsigned n;
    unsigned char ev[MAXEV], id[MAXEV], len[MAXEV];
    unsigned char data[MAXEV][8];
    unsigned long ticks;
    unsigned long in_isr_violations;
    int in_event;
    unsigned long nested;
    /* the decision for a PID: 0 ignore, 1 receive n, 2 send n bytes of `out`, 3 no decision at all */
    int dec_kind[64];
    unsigned char dec_n[64];
    unsigned char out[8];
    unsigned char dec_ret;
    unsigned long pins;
    unsigned long activity;
} core;

void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    unsigned i = core.n;

    (void)ifc;
    if (core.in_event)
    {
        core.nested++;
    }
    if (!s08h_in_isr())
    {
        core.in_isr_violations++;
    }
    core.in_event = 1;
    if (ev == LITE_EV_ACTIVITY)
    {
        core.activity++;
    }
    else if (i < MAXEV)
    {
        core.ev[i] = ev;
        core.id[i] = id;
        core.len[i] = n;
        if ((data != 0) && (n <= 8U))
        {
            memcpy(core.data[i], data, n);
        }
        core.n = i + 1U;
    }
    if (ev == LITE_EV_PID_OK)
    {
        unsigned k = id & 0x3FU;

        if (core.dec_kind[k] == 0)
        {
            core.dec_ret = lite_port_ignore(0U);
        }
        else if (core.dec_kind[k] == 1)
        {
            core.dec_ret = lite_port_receive(0U, core.dec_n[k]);
        }
        else if (core.dec_kind[k] == 2)
        {
            core.dec_ret = lite_port_send(0U, core.dec_n[k], core.out);
        }
    }
    core.in_event = 0;
}

void lite_timeout_tick(void)
{
    core.ticks++;
}

void linp_board_lin_pins(unsigned slot)
{
    (void)slot;
    core.pins++;
}

static unsigned count(unsigned char ev)
{
    unsigned i;
    unsigned c = 0U;

    if (ev == LITE_EV_ACTIVITY)
    {
        return (unsigned)core.activity;
    }
    for (i = 0U; i < core.n && i < MAXEV; i++)
    {
        if (core.ev[i] == ev)
        {
            c++;
        }
    }
    return c;
}

static int last_index(unsigned char ev)
{
    int i;

    for (i = (int)core.n - 1; i >= 0; i--)
    {
        if (core.ev[i] == ev)
        {
            return i;
        }
    }
    return -1;
}

/* ---- the part and the other node ---- */
static void fresh(void)
{
    memset(&core, 0, sizeof(core));
    s08h_set_hooks(0);
    s08h_set_entry_cycles(LINP_BUS_HZ / 50000UL);              /* 20 us from a request to the routine's work (DESIGN.md section 3.4: at least the 3 RT the receiver needs) */
    s08h_reset(LINP_BUS_HZ);
}

static unsigned rd(unsigned off)
{
    return s08m_rd8(BASE + off);
}

static unsigned char init_port(void)
{
    return lite_port_init(0U, (l_u8)SCI, 19200U, LITE_ROLE_RESPONDER);
}

static void ext_hold(int level, unsigned long cycles)
{
    s08m_ext_drive(SCI, level);
    s08h_run(cycles);
}

static void ext_byte(unsigned v)
{
    unsigned k;

    ext_hold(0, BIT);
    for (k = 0U; k < 8U; k++)
    {
        ext_hold((int)((v >> k) & 1U), BIT);
    }
    ext_hold(1, BIT);
}

static void ext_break(unsigned bits)
{
    ext_hold(0, bits * BIT);
    ext_hold(1, BIT);
}

static unsigned pid_of(unsigned id)
{
    unsigned p0 = ((id >> 0) ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U;
    unsigned p1 = (~((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5))) & 1U;

    return (id & 0x3FU) | (p0 << 6) | (p1 << 7);
}

static unsigned checksum(unsigned pid, const unsigned char *d, unsigned n)
{
    unsigned s = pid;
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        s += d[i];
        if (s > 0xFFU)
        {
            s -= 0xFFU;
        }
    }
    return (~s) & 0xFFU;
}

static void header(unsigned id)
{
    ext_break(13U);
    ext_byte(0x55U);
    ext_byte(pid_of(id));
}

static void idle_bits(unsigned bits)
{
    ext_hold(1, bits * BIT);
}

/* one bit of idle line before a check: our receiver ends a character at RT10 of its stop bit, which is later than the other node's stop bit ends when our
   divisor is slow against it, and the routine starts 20 us after the request (fresh) */
static void settle(void)
{
    idle_bits(1U);
}

/* ---- cases ---- */
static int t_block_size(void)
{
    CHECKV(sizeof(linp_inst_t) == 22U + ((LINP_COUNTERS == 1) ? 28U : 0U), "%u", (unsigned)sizeof(linp_inst_t));
    return 0;
}

static int t_init_registers(void)
{
    unsigned long sbr = (LINP_BUS_HZ + 8UL * 19200UL) / (16UL * 19200UL);
    unsigned ps = mtim_ps();
    unsigned mod = mtim_mod();

    fresh();
    CHECK(BLOCK->mode == LINP_M_OFF);
    CHECK(init_port() == 0U);
    CHECKV(rd(S08M_SCI_BDH) == (S08M_BDH_LBKDIE | (unsigned)(sbr >> 8)), "%#x", rd(S08M_SCI_BDH));
    CHECKV(rd(S08M_SCI_BDL) == (unsigned)(sbr & 0xFFUL), "%u", rd(S08M_SCI_BDL));
    CHECKV(rd(S08M_SCI_C1) == 0U, "%#x", rd(S08M_SCI_C1));
    CHECKV(rd(S08M_SCI_C2) == (S08M_C2_TE | S08M_C2_RE | S08M_C2_RIE), "%#x", rd(S08M_SCI_C2));
    CHECKV(rd(S08M_SCI_C3) == 0U, "%#x", rd(S08M_SCI_C3));
    CHECKV((rd(S08M_SCI_S2) & 0x1EU) == (S08M_S2_BRK13 | S08M_S2_LBKDE), "%#x", rd(S08M_SCI_S2));
    CHECKV(s08m_rd8(S08M_MTIM0_CLK) == ps, "%u", s08m_rd8(S08M_MTIM0_CLK));
    CHECKV(s08m_rd8(S08M_MTIM0_MOD) == mod, "%u", s08m_rd8(S08M_MTIM0_MOD));
    CHECK((LINP_BUS_HZ != 8000000UL || (ps == 4U && mod == 249U)) && (LINP_BUS_HZ != 16000000UL || (ps == 5U && mod == 249U)) &&
          (LINP_BUS_HZ != 20000000UL || (ps == 6U && mod == 155U)));                     /* the design's figures (DESIGN.md section 4) */
    CHECKV((s08m_rd8(S08M_MTIM0_SC) & (S08M_MTIM_SC_TOIE | S08M_MTIM_SC_TSTP)) == S08M_MTIM_SC_TOIE, "%#x", s08m_rd8(S08M_MTIM0_SC));
    CHECK(s08m_writes(S08M_SCG_C1) == 0UL && s08m_writes(S08M_SCG_C3) == 0UL);    /* the gates are only read */
    CHECK(s08m_reads(S08M_SCG_C1) >= 1UL && s08m_reads(S08M_SCG_C3) >= 1UL);
    CHECK(core.pins == 1UL);                                                       /* the board hook, once, before the SCI */
    CHECK(BLOCK->mode == LINP_M_IDLE);
    CHECK(s08m_toie_with_tof() == 0UL && s08m_unmodelled(SCI) == 0U && s08m_bad_accesses() == 0UL);
    CHECK(core.n == 0U);                                                           /* an operation delivers nothing (lite_seam.h rule 2) */
    return 0;
}

static int t_init_refusals(void)
{
    fresh();
    CHECK(lite_port_init(1U, (l_u8)SCI, 19200U, LITE_ROLE_RESPONDER) != 0U);
    CHECK(lite_port_init(0U, (l_u8)(SCI ^ 1U), 19200U, LITE_ROLE_RESPONDER) != 0U);
    CHECK(lite_port_init(0U, (l_u8)SCI, 9600U, LITE_ROLE_RESPONDER) != 0U);
    CHECK(lite_port_init(0U, (l_u8)SCI, 19200U, LITE_ROLE_COMMANDER) != 0U);
    CHECK(BLOCK->mode == LINP_M_OFF);
    s08m_wr8(S08M_SCG_C3, 0x36U & ~((SCI == 0U) ? S08M_SCG_C3_SCI0 : S08M_SCG_C3_SCI1));     /* the application gated the SCI off */
    CHECK(init_port() != 0U);
    s08m_wr8(S08M_SCG_C3, 0x36U);
    s08m_wr8(S08M_SCG_C1, 0xA3U & ~S08M_SCG_C1_MTIM0);
    CHECK(init_port() != 0U);
    CHECK(BLOCK->mode == LINP_M_OFF);
    CHECK(s08m_gated_accesses() == 0UL);                                           /* refused before anything gated was touched */
    s08m_wr8(S08M_SCG_C1, 0xA3U);
    CHECK(init_port() == 0U);
    CHECK(lite_port_header(0U, 5U) != 0U);                                        /* a responder sends no header */
    CHECK(lite_port_send(0U, 1U, core.out) != 0U);                                /* no decision outside a PID event */
    CHECK(lite_port_receive(0U, 2U) != 0U);
    CHECK(core.n == 0U);
    return 0;
}

static int t_header_and_window(void)
{
    fresh();
    CHECK(init_port() == 0U);
    idle_bits(4U);
    ext_hold(0, 11U * BIT + BIT / 2U);                                             /* past the 11-bit threshold: LBKDIF, and the frame window opens */
    CHECK(count(LITE_EV_BREAK_OK) == 1U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) == 0U);
    ext_hold(0, BIT + BIT / 2U);
    ext_hold(1, BIT);
    ext_byte(0x55U);
    ext_byte(pid_of(0x10U));
    settle();
    CHECK(core.n == 3U);
    CHECK(core.ev[0] == LITE_EV_BREAK_OK && core.id[0] == LITE_ID_NONE);
    CHECK(core.ev[1] == LITE_EV_SYNC_OK && core.id[1] == LITE_ID_NONE);
    CHECK(core.ev[2] == LITE_EV_PID_OK && core.id[2] == 0x10U);
    CHECK(core.dec_ret == 0U);                                                     /* ignored: the detector is on again at the decision */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);
    CHECK(BLOCK->mode == LINP_M_IDLE && BLOCK->ign == 1U);
    CHECK(core.in_isr_violations == 0UL && core.nested == 0UL);
    return 0;
}

static int t_short_low_is_no_break(void)
{
    fresh();
    CHECK(init_port() == 0U);
    idle_bits(4U);
    ext_hold(0, 10U * BIT + BIT / 4U);                                             /* a low of 10.25 bit times: no break for this detector (10.5 would
                                                                                      fall on the 11th bit's sample, which only an exact rate decides) */
    ext_hold(1, 4U * BIT);
    CHECK(core.n == 0U);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_RDRF) == 0U);                                /* and no byte either: LBKDE hides it */
    return 0;
}

static int t_receive_frame(void)
{
    unsigned char d[3] = { 0x12U, 0x34U, 0x56U };
    int i;

    fresh();
    core.dec_kind[0x21] = 1;
    core.dec_n[0x21] = 3U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x21U);
    settle();
    CHECK(core.dec_ret == 0U && BLOCK->mode == LINP_M_RX);
    idle_bits(1U);
    ext_byte(d[0]);
    ext_byte(d[1]);
    ext_byte(d[2]);
    ext_byte(checksum(pid_of(0x21U), d, 3U));
    settle();
    i = last_index(LITE_EV_RX_COMPLETED);
    CHECK(i >= 0);
    CHECK(core.id[i] == 0x21U && core.len[i] == 3U && memcmp(core.data[i], d, 3U) == 0);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U && BLOCK->mode == LINP_M_IDLE);
    return 0;
}

/* RV-S08-09: a break flag in the frame window (LBKDE 0), as the RM's other reading of A3 may set it for a 0x00 data byte, is only cleared: the frame runs on */
static int t_stray_flag_in_window(void)
{
    unsigned char d[3] = { 0x12U, 0x34U, 0x56U };
    unsigned brk;
    int i;

    fresh();
    core.dec_kind[0x21] = 1;
    core.dec_n[0x21] = 3U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x21U);
    settle();
    CHECK(BLOCK->mode == LINP_M_RX && (rd(S08M_SCI_S2) & S08M_S2_LBKDE) == 0U);
    brk = count(LITE_EV_BREAK_OK);
    idle_bits(1U);
    ext_byte(d[0]);
    s08m_rx_force_lbkdif(SCI);
    ext_byte(d[1]);
    ext_byte(d[2]);
    ext_byte(checksum(pid_of(0x21U), d, 3U));
    settle();
    i = last_index(LITE_EV_RX_COMPLETED);
    CHECK(i >= 0 && core.id[i] == 0x21U && memcmp(core.data[i], d, 3U) == 0);
    CHECK(count(LITE_EV_BREAK_OK) == brk && count(LITE_EV_SHORT_RESPONSE) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) == 0U);
    return 0;
}

static int t_checksum_error(void)
{
    unsigned char d[2] = { 0x01U, 0x02U };

    fresh();
    core.dec_kind[0x22] = 1;
    core.dec_n[0x22] = 2U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x22U);
    ext_byte(d[0]);
    ext_byte(d[1]);
    ext_byte(checksum(pid_of(0x22U), d, 2U) ^ 0x01U);
    settle();
    CHECK(count(LITE_EV_CHECKSUM_ERROR) == 1U && count(LITE_EV_RX_COMPLETED) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);
    return 0;
}

static int t_send_with_readback(void)
{
    unsigned long writes;
    int i;

    fresh();
    core.dec_kind[0x30] = 2;
    core.dec_n[0x30] = 2U;
    core.out[0] = 0xA5U;
    core.out[1] = 0x3CU;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    writes = s08m_writes(BASE + S08M_SCI_D);
    header(0x30U);
    settle();
    CHECK(core.dec_ret == 0U && BLOCK->mode == LINP_M_TX);
    CHECK(s08m_writes(BASE + S08M_SCI_D) == writes + 1UL);                         /* one byte in flight: the next waits for this one's echo */
    idle_bits(40U);
    i = last_index(LITE_EV_TX_COMPLETED);
    CHECK(i >= 0 && core.id[i] == 0x30U);
    CHECK(s08m_writes(BASE + S08M_SCI_D) == writes + 3UL);                         /* two data bytes and the checksum */
    CHECK(s08m_tx_writes_ignored(SCI) == 0UL);                                     /* SCIx_S1 was read before each write */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U && BLOCK->mode == LINP_M_IDLE);
    return 0;
}

static int t_bit_error_in_the_echo(void)
{
    unsigned long writes;

    fresh();
    core.dec_kind[0x31] = 2;
    core.dec_n[0x31] = 2U;
    core.out[0] = 0xFFU;                                                           /* all recessive: a dominant bit from the other node flips it */
    core.out[1] = 0x00U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    writes = s08m_writes(BASE + S08M_SCI_D);
    header(0x31U);
    s08h_run(BIT * 3U);                                                           /* into the node's byte: the start bit and two data bits */
    ext_hold(0, BIT);                                                              /* a dominant bit under data bit 2 or 3 */
    ext_hold(1, BIT * 30U);
    CHECK(count(LITE_EV_READBACK_ERROR) == 1U && count(LITE_EV_TX_COMPLETED) == 0U);
    CHECK(s08m_writes(BASE + S08M_SCI_D) == writes + 1UL);                         /* nothing more was written after the bad echo */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U && BLOCK->mode == LINP_M_IDLE);
    return 0;
}

static int t_no_echo(void)
{
    unsigned long writes, w0, k;

    fresh();
    core.dec_kind[0x32] = 2;
    core.dec_n[0x32] = 1U;
    core.out[0] = 0x5AU;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    w0 = s08m_writes(BASE + S08M_SCI_D);
    header(0x32U);
    for (k = 0UL; (k < 2UL * BIT) && (s08m_writes(BASE + S08M_SCI_D) == w0); k++)
    {
        s08h_run(1UL);                                                             /* the routine's first write (after the PID's stop bit when our divisor is slow) */
    }
    writes = s08m_writes(BASE + S08M_SCI_D);
    CHECK(writes == w0 + 1UL);
    s08m_set_echo(SCI, 0);                                                         /* a transceiver that does not return the bus, from before the byte's start bit */
    idle_bits(30U);
    CHECK(count(LITE_EV_TX_COMPLETED) == 0U && count(LITE_EV_READBACK_ERROR) == 0U);
    CHECK(s08m_writes(BASE + S08M_SCI_D) == writes);                               /* stuck at the first byte, as the core's response timeout then ends it */
    CHECK(BLOCK->mode == LINP_M_TX);
    s08m_set_echo(SCI, 1);
    CHECK(lite_port_abort(0U) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U && BLOCK->mode == LINP_M_IDLE);
    return 0;
}

static int t_ignored_frame_is_hidden(void)
{
    unsigned long runs;

    fresh();
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x15U);                                                                 /* ignored (the table's default) */
    settle();
    runs = s08h_runs(S08H_SRC_SCI0_RX) + s08h_runs(S08H_SRC_SCI1_RX);
    ext_byte(0x11U);
    ext_byte(0x22U);
    ext_byte(0x33U);
    CHECK(s08h_runs(S08H_SRC_SCI0_RX) + s08h_runs(S08H_SRC_SCI1_RX) == runs);      /* the other node's response gives no interrupt at all */
    idle_bits(2U);
    header(0x16U);                                                                 /* and the next header is found at 11 bit times */
    settle();
    CHECK(count(LITE_EV_PID_OK) == 2U);
    return 0;
}

static int cut_frame(unsigned opts, int kept)
{
    unsigned char d[1] = { 0x44U };
    int i;

    fresh();
    s08m_set_options(opts);
    core.dec_kind[0x23] = 1;
    core.dec_n[0x23] = 4U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x23U);
    ext_byte(d[0]);                                                                /* one response byte, then the next header's break cuts the frame */
    header(0x24U);
    idle_bits(4U);
    i = last_index(LITE_EV_SHORT_RESPONSE);
    CHECK(i >= 0 && core.id[i] == 0x23U);
    if (kept)
    {
        CHECK(count(LITE_EV_PID_OK) == 2U);                                        /* A1 the other way: the detector counted the low already on the line */
    }
    else
    {
        CHECK(count(LITE_EV_PID_OK) == 1U);                                        /* the conservative reading: that header is lost, the node is idle for the next */
        CHECK(BLOCK->mode == LINP_M_IDLE);
        idle_bits(2U);
        header(0x25U);
        settle();
        CHECK(count(LITE_EV_PID_OK) == 2U);
    }
    return 0;
}

static int t_cut_frame_conservative(void)
{
    return cut_frame(0U, 0);
}

static int t_cut_frame_option_a1(void)
{
    return cut_frame(S08M_OPT_LBKDE_COUNTS_ONGOING_LOW, 1);
}

static int t_overrun_runs_on(void)
{
    unsigned char d[4] = { 0x01U, 0x02U, 0x03U, 0x04U };
    unsigned char sv;
    int i;

    fresh();
    core.dec_kind[0x26] = 1;
    core.dec_n[0x26] = 4U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x26U);
    settle();
    sv = linp_host_s08_irq_save();                                                 /* the CPU held off for two characters: the second is lost */
    ext_byte(d[0]);
    ext_byte(d[1]);
    linp_host_s08_irq_restore(sv);
    (void)s08h_dispatch();
    i = last_index(LITE_EV_RX_OVERRUN);
    CHECK(i >= 0 && core.id[i] == 0x26U);                                          /* counted at once */
    CHECK(BLOCK->mode == LINP_M_RX);                                               /* and the frame runs on (DESIGN.md section 3.7) */
    ext_byte(d[2]);
    ext_byte(d[3]);
    ext_byte(checksum(pid_of(0x26U), d, 4U));
    settle();
    CHECK(count(LITE_EV_RX_COMPLETED) == 0U && count(LITE_EV_CHECKSUM_ERROR) == 0U);   /* one byte short: it waits for the core's timeout or the next break */
    CHECK(BLOCK->mode == LINP_M_RX);
    CHECK(lite_port_abort(0U) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);
    return 0;
}

static int t_sleep_and_wake_threshold(void)
{
    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) == 0U && BLOCK->mode == LINP_M_SLEEP);
    idle_bits(2U);
    ext_hold(0, US(200UL));                                /* 200 us: below what this port wakes on (DESIGN.md 3.5) */
    idle_bits(12U);
    CHECK(count(LITE_EV_WAKEUP) == 0U && BLOCK->mode == LINP_M_SLEEP);
    ext_hold(0, US(250UL));                                /* 250 us, the shortest valid pulse (LP-8.5) */
    idle_bits(12U);
    CHECK(count(LITE_EV_WAKEUP) == 1U && BLOCK->mode == LINP_M_IDLE);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(2U);
    ext_break(13U);                                                                /* a break wakes it too */
    idle_bits(12U);
    CHECK(count(LITE_EV_WAKEUP) == 2U);
    return 0;
}

static int t_wake_pulse_out(void)
{
    unsigned n;

    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    s08m_mon_clear(SCI);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    CHECK(BLOCK->mode == LINP_M_WK);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) != 0U);                                /* the detector stays on: no echo, a break that meets the pulse is flagged */
    idle_bits(14U);
    n = s08m_mon_count(SCI);
    CHECKV(n == 1U, "%u", n);
    CHECKV(s08m_mon_low(SCI, 0U) == 8UL * 16UL * s08m_rt_cycles(SCI), "%lu", s08m_mon_low(SCI, 0U));   /* 0x80: start bit and seven 0 bits, 417 us */
    s08h_run(TICK + 10UL);                                                         /* WK ends at the first tick that finds TC set */
    CHECK(BLOCK->mode == LINP_M_IDLE && count(LITE_EV_WAKEUP) == 0U);
    return 0;
}

/* RV-S08-10: a tick that falls due while the wake-up op runs in the main context. The op enters WK, then writes the pulse's byte; a tick between the two
   would find TC still set from idle and end WK before the pulse starts. MTIM0's request is brought up just before the op (its entry time not yet over), and
   the CPU is let take it at any register access of the main context while the engine is in WK (the hooks below): the op masks interrupts, so the tick
   runs only when the op's mask ends, finds TC clear (the pulse is going out) and leaves WK as it is. */
static int wk_window_taken;

static void tick_in_wk_window(void)
{
    if (s08h_can_take() && (BLOCK->mode == LINP_M_WK) && ((s08h_pending() & (1U << S08H_SRC_MTIM0)) != 0U))
    {
        wk_window_taken++;
        s08h_take(S08H_SRC_MTIM0);
    }
}

static void tick_when_takeable(void)
{
    if (s08h_can_take() && ((s08h_pending() & (1U << S08H_SRC_MTIM0)) != 0U))
    {
        s08h_take(S08H_SRC_MTIM0);
    }
}

static int t_wake_pulse_tick_inside_the_op(void)
{
    s08h_hooks_t hk;
    unsigned long runs;
    unsigned long guard = 0UL;

    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    s08m_mon_clear(SCI);
    while (((s08h_pending() & (1U << S08H_SRC_MTIM0)) == 0U) && (guard++ < 2UL * TICK))
    {
        s08m_run(1UL);                                                             /* the model only: the request comes up and is not yet taken */
    }
    CHECK((s08h_pending() & (1U << S08H_SRC_MTIM0)) != 0U);
    CHECK((rd(S08M_SCI_S1) & S08M_S1_TC) != 0U);                                   /* idle: TC set, as the tick would find it inside the op */
    runs = s08h_runs(S08H_SRC_MTIM0);
    memset(&hk, 0, sizeof(hk));
    hk.sync = tick_in_wk_window;
    hk.kick = tick_when_takeable;
    wk_window_taken = 0;
    s08h_set_hooks(&hk);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    s08h_set_hooks(0);
    CHECKV(wk_window_taken == 0, "a tick ran between WK and the pulse's byte (%d)", wk_window_taken);
    CHECKV(s08h_runs(S08H_SRC_MTIM0) == runs + 1UL, "%lu", s08h_runs(S08H_SRC_MTIM0) - runs);   /* the tick ran once, after the op */
    CHECKV(BLOCK->mode == LINP_M_WK, "mode %u", (unsigned)BLOCK->mode);
    idle_bits(14U);
    CHECKV(s08m_mon_count(SCI) == 1U, "%u", s08m_mon_count(SCI));
    s08h_run(TICK + 10UL);
    CHECK(BLOCK->mode == LINP_M_IDLE && count(LITE_EV_WAKEUP) == 0U);
    return 0;
}

/* LP-8.9: the commander's break starts d half bit times into our wake-up pulse (13 bit times, then the delimiter and the header of 0x10). d = 0, 8 (4 bit times)
   and 17 (8.5) fall inside the pulse's 8 dominant bit times: with the detector on in WK the break is flagged and its header taken, also when LBKDIF sets
   with LBKDE 0 (A3, cleared in the frame window). d = 18 (9) starts in our stop bit: whether the receiver refills its edge search after that framing error
   while LBKDE hides FE is a reading only a part settles (A7): with the refill the header is taken, without it (the default) it is lost. Either way the next
   header is taken. */
static int pulse_then_break(unsigned long d_half, unsigned opts, unsigned first)
{
    fresh();
    s08m_set_options(opts);
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    core.dec_kind[0x10] = 0;
    core.dec_kind[0x11] = 0;
    CHECK(lite_port_wake_pulse(0U) == 0U);
    if (d_half != 0UL)
    {
        ext_hold(1, d_half * OURBIT / 2UL);                                    /* d in our own bit time: the pulse is ours */
    }
    ext_hold(0, 13UL * BIT);
    ext_hold(1, BIT);
    ext_byte(0x55U);
    ext_byte(pid_of(0x10U));
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == first && (first == 0U || core.id[last_index(LITE_EV_PID_OK)] == 0x10U), "%u", count(LITE_EV_PID_OK));
    CHECKV(BLOCK->mode != LINP_M_WK, "mode %u", (unsigned)BLOCK->mode);
    header(0x11U);
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == first + 1U && core.id[last_index(LITE_EV_PID_OK)] == 0x11U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

/* A break-length low where the sync byte is due, after a plain break (not one that met our own pulse): a 0x00 with FE in RS is a framing error there, and
   the header is not restarted from it (the restart is only for a break that met our pulse, RV-S08-11). The next whole header is taken. */
static int t_break_where_sync_is_due(void)
{
    unsigned brk;

    fresh();
    CHECK(init_port() == 0U);
    idle_bits(12U);
    core.dec_kind[0x11] = 0;
    ext_break(13U);
    CHECKV(BLOCK->mode == LINP_M_RS, "mode %u", (unsigned)BLOCK->mode);
    brk = count(LITE_EV_BREAK_OK);
    ext_break(13U);                                                                /* where the sync is due: a 0x00 with FE */
    ext_byte(0x55U);
    ext_byte(pid_of(0x11U));
    idle_bits(30U);
    CHECKV(count(LITE_EV_FRAME_ERROR) == 1U, "%u", count(LITE_EV_FRAME_ERROR));
    CHECKV(count(LITE_EV_PID_OK) == 0U, "%u", count(LITE_EV_PID_OK));
    CHECKV(count(LITE_EV_BREAK_OK) == brk, "%u", count(LITE_EV_BREAK_OK));
    header(0x11U);
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == 1U && core.id[last_index(LITE_EV_PID_OK)] == 0x11U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

/* Init with a stale break flag (an interface switched off and on again after traffic): init clears LBKDIF and RXEDGIF before it turns the receive
   interrupt on, so no break is taken that the line did not give. */
static int t_init_clears_stale_flags(void)
{
    fresh();
    CHECK(init_port() == 0U);
    idle_bits(4U);
    CHECK(lite_port_deinit(0U) == 0U);
    s08m_rx_force_lbkdif(SCI);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDIF) != 0U);
    CHECK(init_port() == 0U);
    CHECK((rd(S08M_SCI_S2) & (S08M_S2_LBKDIF | S08M_S2_RXEDGIF)) == 0U);
    idle_bits(12U);
    CHECKV(count(LITE_EV_BREAK_OK) == 0U, "%u", count(LITE_EV_BREAK_OK));
    CHECKV(BLOCK->mode == LINP_M_IDLE, "mode %u", (unsigned)BLOCK->mode);
    return 0;
}

/* Deinit right after bus activity, before a tick has taken the edge: the SCI is left silent, its receiver and interrupts off and both flags clear
   (LINP_SCI_SEQ_DEINIT in ports/s08pa-sci/include/linp_hal.h); a tick after it reports nothing. */
static int t_deinit_leaves_the_sci_quiet(void)
{
    unsigned long act;

    fresh();
    CHECK(init_port() == 0U);
    idle_bits(12U);
    ext_byte(0x5AU);                                                               /* edges in idle: RXEDGIF set, the byte itself hidden by LBKDE */
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXEDGIF) != 0U);
    CHECK(lite_port_deinit(0U) == 0U);
    CHECKV((rd(S08M_SCI_S2) & (S08M_S2_LBKDIF | S08M_S2_RXEDGIF)) == 0U, "S2 %02X", rd(S08M_SCI_S2));
    CHECK((rd(S08M_SCI_S2) & S08M_S2_LBKDE) == 0U && rd(S08M_SCI_C2) == 0U);
    act = core.activity;
    s08h_run(2UL * TICK);
    CHECK(core.activity == act && BLOCK->mode == LINP_M_OFF);
    return 0;
}

/* RV-S08-11: another node's pulse (1 ms) merges with ours and sets the break flag in WK; the commander's break that follows arrives in RS as 0x00 with FE
   and starts the header again (the RS restart), and the restart's mark ends with RS: after a header with a wrong sync byte the next one is taken plainly */
static int t_wake_pulse_meets_pulse_restart(void)
{
    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    core.dec_kind[0x11] = 0;
    CHECK(lite_port_wake_pulse(0U) == 0U);
    ext_hold(1, BIT);
    ext_hold(0, LINP_BUS_HZ / 1000UL);
    idle_bits(50U);
    header(0x11U);
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == 1U && core.id[last_index(LITE_EV_PID_OK)] == 0x11U, "%u", count(LITE_EV_PID_OK));
    /* the same merge, then a wrong sync byte where the sync is due: RS ends in a sync error, and the mark with it */
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    CHECK(lite_port_wake_pulse(0U) == 0U);
    ext_hold(1, BIT);
    ext_hold(0, LINP_BUS_HZ / 1000UL);
    idle_bits(2U);
    CHECKV(BLOCK->mode == LINP_M_RS, "mode %u", (unsigned)BLOCK->mode);
    CHECKV(BLOCK->ign == 2U, "ign %u", (unsigned)BLOCK->ign);
    ext_byte(0x54U);
    idle_bits(2U);
    CHECKV(BLOCK->mode == LINP_M_IDLE, "mode %u", (unsigned)BLOCK->mode);
    CHECKV(BLOCK->ign == 0U, "ign %u", (unsigned)BLOCK->ign);
    header(0x11U);
    idle_bits(30U);
    CHECKV(count(LITE_EV_PID_OK) == 2U, "%u", count(LITE_EV_PID_OK));
    return 0;
}

static int t_wake_pulse_meets_break_d0(void)
{
    return pulse_then_break(0UL, 0U, 1U) || pulse_then_break(0UL, S08M_OPT_LBKDIF_WITHOUT_LBKDE, 1U);
}

static int t_wake_pulse_meets_break_d4(void)
{
    return pulse_then_break(8UL, 0U, 1U) || pulse_then_break(8UL, S08M_OPT_LBKDIF_WITHOUT_LBKDE, 1U);
}

static int t_wake_pulse_meets_break_d8_5(void)
{
    return pulse_then_break(17UL, 0U, 1U) || pulse_then_break(17UL, S08M_OPT_LBKDIF_WITHOUT_LBKDE, 1U);
}

static int t_wake_pulse_then_break_d9(void)
{
    return pulse_then_break(18UL, 0U, 0U) || pulse_then_break(18UL, S08M_OPT_LBKDE_REFILL_AFTER_FE, 1U);
}

static int t_tick(void)
{
    unsigned char sv;
    unsigned long t;

    fresh();
    CHECK(init_port() == 0U);
    s08h_run(10UL * TICK + LINP_BUS_HZ / 50000UL + 10UL);                         /* ten periods and the routine's entry time */
    CHECKV(core.ticks == 10UL, "%lu", core.ticks);
    CHECK(s08m_toie_with_tof() == 0UL);
    sv = linp_host_s08_irq_save();                                                 /* held off for most of a period: nothing lost */
    s08h_run(TICK - TICK / 10UL);
    linp_host_s08_irq_restore(sv);
    t = core.ticks;
    (void)s08h_dispatch();
    s08h_run(3UL * TICK);
    CHECKV(core.ticks == t + 4UL || core.ticks == t + 3UL, "%lu", core.ticks - t);
    CHECK(s08m_mtim_overflows() >= 13UL);
    return 0;
}

static int t_activity_in_idle(void)
{
    unsigned a;

    fresh();
    CHECK(init_port() == 0U);
    s08h_run(2UL * TICK);
    CHECK(count(LITE_EV_ACTIVITY) == 0U);                                          /* a silent bus: no activity */
    ext_byte(0x0FU);                                                               /* hidden by LBKDE, but its edges are seen: once per tick that saw one */
    s08h_run(2UL * TICK);
    a = count(LITE_EV_ACTIVITY);
    CHECKV((a == 1U) || (a == 2U), "%u", a);                                       /* the byte (521 us) spans one or two ticks */
    s08h_run(3UL * TICK);
    CHECK(count(LITE_EV_ACTIVITY) == a);                                           /* and nothing in the ticks that saw none */
    CHECK(lite_port_sleep(0U) == 0U);
    ext_byte(0xFFU);                                                               /* asleep: a byte that is no wake-up gives no activity event */
    s08h_run(2UL * TICK);
    CHECK(count(LITE_EV_ACTIVITY) == a && count(LITE_EV_WAKEUP) == 0U);
    return 0;
}

static int t_touches_only_its_registers(void)
{
    unsigned off;

    fresh();
    core.dec_kind[0x21] = 1;
    core.dec_n[0x21] = 1U;
    core.dec_kind[0x30] = 2;
    core.dec_n[0x30] = 1U;
    CHECK(init_port() == 0U);
    idle_bits(2U);
    header(0x21U);
    ext_byte(0x77U);
    ext_byte(checksum(pid_of(0x21U), (const unsigned char *)"\x77", 1U));
    header(0x30U);
    idle_bits(30U);
    CHECK(lite_port_deinit(0U) == 0U);
    CHECK(rd(S08M_SCI_C2) == 0U);
    for (off = 0U; off < 8U; off++)
    {
        CHECK(s08m_reads(OTHER_BASE + off) == 0UL && s08m_writes(OTHER_BASE + off) == 0UL);
    }
    CHECK(s08m_writes(S08M_SCG_C1) == 0UL && s08m_writes(S08M_SCG_C3) == 0UL);
    CHECK(s08m_writes(BASE + S08M_SCI_C1) == 1UL);                                 /* C1 once at init: 8N1, LOOPS and RSRC never set */
    CHECK(s08m_unmodelled(SCI) == 0U && s08m_bad_accesses() == 0UL && s08m_gated_accesses() == 0UL && s08h_other_requests() == 0UL);
    CHECK(s08m_tx_writes_ignored(SCI) == 0UL && s08m_toie_with_tof() == 0UL);
    CHECK(core.in_isr_violations == 0UL && core.nested == 0UL);
    return 0;
}

static int t_board_inversion_kept(void)
{
    fresh();
    s08m_wr8(BASE + S08M_SCI_C3, S08M_C3_TXINV);                                   /* what a board hook for an inverting path would set */
    s08m_wr8(BASE + S08M_SCI_S2, S08M_S2_RXINV);
    CHECK(init_port() == 0U);
    CHECK((rd(S08M_SCI_C3) & S08M_C3_TXINV) != 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXINV) != 0U);
    CHECK(lite_port_sleep(0U) == 0U && lite_port_idle(0U) == 0U);
    CHECK((rd(S08M_SCI_S2) & S08M_S2_RXINV) != 0U);
    return 0;
}

typedef struct
{
    const char *name;
    int (*fn)(void);
} case_t;

static const case_t cases[] = {
    { "block_size", t_block_size },
    { "init_registers", t_init_registers },
    { "init_refusals", t_init_refusals },
    { "header_and_window", t_header_and_window },
    { "short_low_is_no_break", t_short_low_is_no_break },
    { "receive_frame", t_receive_frame },
    { "stray_flag_in_window", t_stray_flag_in_window },
    { "checksum_error", t_checksum_error },
    { "send_with_readback", t_send_with_readback },
    { "bit_error_in_the_echo", t_bit_error_in_the_echo },
    { "no_echo", t_no_echo },
    { "ignored_frame_is_hidden", t_ignored_frame_is_hidden },
    { "cut_frame_conservative", t_cut_frame_conservative },
    { "cut_frame_option_a1", t_cut_frame_option_a1 },
    { "overrun_runs_on", t_overrun_runs_on },
    { "sleep_and_wake_threshold", t_sleep_and_wake_threshold },
    { "wake_pulse_out", t_wake_pulse_out },
    { "wake_pulse_tick_inside_the_op", t_wake_pulse_tick_inside_the_op },
    { "wake_pulse_meets_pulse_restart", t_wake_pulse_meets_pulse_restart },
    { "break_where_sync_is_due", t_break_where_sync_is_due },
    { "init_clears_stale_flags", t_init_clears_stale_flags },
    { "deinit_leaves_the_sci_quiet", t_deinit_leaves_the_sci_quiet },
    { "wake_pulse_meets_break_d0", t_wake_pulse_meets_break_d0 },
    { "wake_pulse_meets_break_d4", t_wake_pulse_meets_break_d4 },
    { "wake_pulse_meets_break_d8_5", t_wake_pulse_meets_break_d8_5 },
    { "wake_pulse_then_break_d9", t_wake_pulse_then_break_d9 },
    { "tick", t_tick },
    { "activity_in_idle", t_activity_in_idle },
    { "touches_only_its_registers", t_touches_only_its_registers },
    { "board_inversion_kept", t_board_inversion_kept },
};

static int run_one(const case_t *c)
{
    failed_line = 0;
    failed_what[0] = '\0';
    if (c->fn() != 0)
    {
        unsigned i;

        printf("FAIL %s: line %d: %s; events:", c->name, failed_line, failed_what);
        for (i = 0U; (i < core.n) && (i < MAXEV); i++)
        {
            printf(" %u/%02X", (unsigned)core.ev[i], (unsigned)core.id[i]);
        }
        printf("; mode %u\n", (unsigned)BLOCK->mode);
        return 1;
    }
    printf("PASS %s\n", c->name);
    return 0;
}

int main(int argc, char **argv)
{
    unsigned i;
    int bad = 0;
    int found = 0;

    if (argc < 2)
    {
        printf("usage: port_tests NAME | all | list\n");
        return 2;
    }
    for (i = 0U; i < sizeof(cases) / sizeof(cases[0]); i++)
    {
        if (strcmp(argv[1], "list") == 0)
        {
            printf("%s\n", cases[i].name);
            found = 1;
        }
        else if ((strcmp(argv[1], "all") == 0) || (strcmp(argv[1], cases[i].name) == 0))
        {
            bad += run_one(&cases[i]);
            found = 1;
        }
    }
    if (!found)
    {
        printf("FAIL %s: no such case\n", argv[1]);
        return 1;
    }
    return (bad > 100) ? 100 : bad;
}
