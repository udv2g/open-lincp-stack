/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * Host harness for the generated configuration of tests/fixtures/bus.ldf with tests/fixtures/dual.toml
 * (LI0 = commander "Cmdr", LI1 = responder "Resp", one LDF on both). It links the generated lin_cfg.c, the
 * open core's coreapi/, transport/ and diagnostic/ sources, and the driver test double in tests/stubs/.
 * Expected bytes come from harness_expect.h, which the Python test writes from an independent bit-level
 * reference model. Exit status 0 means every check passed.
 */
#include <stdio.h>

#include "lin_common_api.h"
#include "lin_app_names.h"
#include "lin_lld_stub.h"
#include "harness_expect.h"

static int failures;

#define CHECK(cond)                                                          \
    do                                                                       \
    {                                                                        \
        if (!(cond))                                                         \
        {                                                                    \
            printf("FAIL line %d: %s\n", __LINE__, #cond);                   \
            failures++;                                                      \
        }                                                                    \
    } while (0)

static int same(const l_u8 *a, const l_u8 *b, unsigned n)
{
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        if (a[i] != b[i])
        {
            printf("  byte %u: got 0x%02X expected 0x%02X\n", i, (unsigned)a[i], (unsigned)b[i]);
            return 0;
        }
    }
    return 1;
}

static void pid_ok(l_ifc_handle ifc, l_u8 id)
{
    lin_pid_resp_callback_handler(ifc, LIN_LLD_PID_OK, id);
}

static void tx_done(l_ifc_handle ifc, l_u8 id)
{
    lin_pid_resp_callback_handler(ifc, LIN_LLD_TX_COMPLETED, id);
}

static void feed(l_ifc_handle ifc, l_u8 id, const l_u8 *data, l_u8 len)
{
    l_u8 i;
    l_u8 *buf;

    buf = stub_response_buffer(ifc);
    for (i = 0U; i < len; i++)
    {
        buf[i] = data[i];
    }
    lin_pid_resp_callback_handler(ifc, LIN_LLD_RX_COMPLETED, id);
}

static l_u8 tick(l_ifc_handle ifc)
{
    stub_tick++;
    return l_sch_tick(ifc);
}

/* Play the bus for one commander tick: send what the schedule asks for and answer it like a responder. */
static void play_header(l_u8 id)
{
    pid_ok(LI0, id);
    switch (id)
    {
        case 1U:
            CHECK(stub_set_response_len[LI0] == 8U);
            CHECK(same(stub_set_response_data[LI0], EXP_LI0_CMDA, 8U));
            tx_done(LI0, id);
            break;
        case 2U:
            CHECK(stub_set_response_len[LI0] == 3U);
            CHECK(same(stub_set_response_data[LI0], EXP_LI0_CMDB, 3U));
            tx_done(LI0, id);
            break;
        case 59U:
            CHECK(stub_set_response_len[LI0] == 4U);
            CHECK(same(stub_set_response_data[LI0], EXP_LI0_CMDC, 4U));
            tx_done(LI0, id);
            break;
        case 16U:
            CHECK(stub_rx_response_len[LI0] == 8U);
            feed(LI0, id, FEED_LI0_RESPA, 8U);
            break;
        case 17U:
            CHECK(stub_rx_response_len[LI0] == 2U);
            feed(LI0, id, FEED_LI0_RESPB, 2U);
            break;
        case 40U:
            CHECK(stub_rx_response_len[LI0] == 1U);
            feed(LI0, id, FEED_LI0_SPAREA, 1U);
            break;
        default:
            printf("FAIL: unexpected header id %u\n", (unsigned)id);
            failures++;
            break;
    }
}

int main(void)
{
    unsigned i;
    unsigned seen;
    static const l_u8 gts[8] = { 0x00U, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU };

    stub_reset();
    CHECK(l_sys_init() == 0);
    CHECK(l_ifc_init(LI0) == 0);
    CHECK(l_ifc_init(LI1) == 0);
    CHECK(stub_init_count[LI0] == 1U);
    CHECK(stub_init_count[LI1] == 1U);

    /* initial values from the LDF, on both interfaces (a signal packed across bytes, one in two frames) */
    CHECK(l_bool_rd_LI0_CmdFlag() == 0);
    CHECK(l_u8_rd_LI0_CmdNibble() == 5U);
    CHECK(l_u8_rd_LI0_CmdByte_CmdA() == 0xA5U);
    CHECK(l_u8_rd_LI0_CmdByte_CmdC() == 0xA5U);
    CHECK(l_u8_rd_LI0_CmdByte() == 0xA5U);
    CHECK(l_u16_rd_LI0_CmdWord() == 0x1234U);
    CHECK(l_u16_rd_LI0_RespCount() == 0xABCU);
    CHECK(l_u16_rd_LI0_RespWord() == 0xBEEFU);
    CHECK(l_u8_rd_LI0_SpareStatus() == 2U);
    CHECK(l_u8_rd_LI0_RespMirror_RespA() == 0x5AU);
    CHECK(l_u16_rd_LI1_CmdWord() == 0x1234U);
    CHECK(l_u16_rd_LI1_RespCount() == 0xABCU);
    CHECK(l_bool_rd_LI1_RespFlag_RespB() == 1);
    CHECK(l_u8_rd_LI1_CmdByte_CmdC() == 0xA5U);

    /* a multi-frame signal this node subscribes to: the plain name writes every instance (a start value) */
    l_u8_wr_LI0_RespMirror(0x11U);
    CHECK(l_u8_rd_LI0_RespMirror_RespA() == 0x11U);
    CHECK(l_u8_rd_LI0_RespMirror_RespB() == 0x11U);
    CHECK(l_u16_rd_LI0_RespWord() == 0xBEEFU);
    l_u8_wr_LI0_RespMirror(0x5AU);

    /* frame flags are clear until a frame has been received or transmitted */
    CHECK(l_flg_tst_LI0_CmdA_flag() == 0);
    CHECK(l_flg_tst_LI0_RespA_flag() == 0);
    CHECK(l_flg_tst_LI1_CmdA_flag() == 0);

    /* commander: the schedule runner sends the slots in order, at the LDF's delays / time base */
    l_sch_set(LI0, LI0_Normal, 0U);
    for (i = 0U; i < 70U; i++)
    {
        (void)tick(LI0);
    }
    CHECK(stub_header_count >= EXP_SEQ_N);
    for (i = 0U; (i < EXP_SEQ_N) && (i < stub_header_count); i++)
    {
        if ((stub_headers[i].id != EXP_SEQ_IDS[i]) || (stub_headers[i].tick != EXP_SEQ_TICKS[i]))
        {
            printf("FAIL: header %u is id %u at tick %lu, expected id %u at tick %lu\n", i,
                   (unsigned)stub_headers[i].id, stub_headers[i].tick, (unsigned)EXP_SEQ_IDS[i],
                   EXP_SEQ_TICKS[i]);
            failures++;
        }
        CHECK(stub_headers[i].ifc == LI0);
    }

    /* commander: restart the schedule, publish new values, answer every header like the bus would */
    l_sch_set(LI0, LI0_Normal, 0U);
    l_bool_wr_LI0_CmdFlag(1);
    l_u8_wr_LI0_CmdNibble(0xCU);
    l_u8_wr_LI0_CmdByte(0x3CU); /* published in two frames: the plain name writes both */
    l_u16_wr_LI0_CmdWord(0xCAFEU);
    seen = stub_header_count;
    for (i = 0U; i < 40U; i++)
    {
        (void)tick(LI0);
        while (seen < stub_header_count)
        {
            play_header(stub_headers[seen].id);
            seen++;
        }
    }
    CHECK(l_u16_rd_LI0_RespCount() == FEED_RESPCOUNT);
    CHECK(l_u16_rd_LI0_RespWord() == FEED_RESPWORD);
    CHECK(l_bool_rd_LI0_RespError() == 1);
    CHECK(l_bool_rd_LI0_RespFlag_RespA() == 0);
    CHECK(l_bool_rd_LI0_RespFlag_RespB() == 1);
    CHECK(l_u8_rd_LI0_RespMirror_RespA() == FEED_MIRROR_A);
    CHECK(l_u8_rd_LI0_RespMirror_RespB() == FEED_MIRROR_B);
    CHECK(l_u8_rd_LI0_SpareStatus() == FEED_SPARESTATUS);
    CHECK(l_flg_tst_LI0_CmdA_flag() != 0);  /* transmitted */
    CHECK(l_flg_tst_LI0_RespA_flag() != 0); /* received */
    CHECK(l_flg_tst_LI0_SpareA_flag() != 0);
    l_flg_clr_LI0_RespA_flag();
    CHECK(l_flg_tst_LI0_RespA_flag() == 0);
    CHECK(l_flg_tst_LI0_RespB_flag() != 0);
    CHECK(l_flg_tst_LI1_CmdA_flag() == 0); /* the other interface saw nothing */
#ifdef HARNESS_SIGNAL_FLAGS /* signal flags are an extension (signal_flags = "subscribed") */
    CHECK(l_flg_tst_LI0_RespCount_flag() != 0);
    CHECK(l_flg_tst_LI0_SpareStatus_flag() != 0);
    CHECK(l_flg_tst_LI0_RespMirror_RespB_flag() != 0);
    l_flg_clr_LI0_RespCount_flag();
    CHECK(l_flg_tst_LI0_RespCount_flag() == 0);
    CHECK(l_flg_tst_LI0_SpareStatus_flag() != 0);
#endif
    CHECK(g_lin_frame_updating_flag_tbl[0] == 0U);

    /* responder on LI1 with the same LDF: receive, flags, no cross-talk with LI0 */
    pid_ok(LI1, 1U);
    CHECK(stub_rx_response_count[LI1] == 1U);
    CHECK(stub_rx_response_len[LI1] == 8U);
    feed(LI1, 1U, FEED_LI1_CMDA, 8U);
    CHECK(l_bool_rd_LI1_CmdFlag() == FEED_LI1_FLAG);
    CHECK(l_u8_rd_LI1_CmdNibble() == FEED_LI1_NIBBLE);
    CHECK(l_u8_rd_LI1_CmdByte_CmdA() == FEED_LI1_BYTE_A);
    CHECK(l_u16_rd_LI1_CmdWord() == FEED_LI1_WORD);
    CHECK(l_flg_tst_LI1_CmdA_flag() != 0);
    l_flg_clr_LI1_CmdA_flag();
    CHECK(l_flg_tst_LI1_CmdA_flag() == 0);
    CHECK(l_flg_tst_LI0_CmdA_flag() != 0);
#ifdef HARNESS_SIGNAL_FLAGS
    CHECK(l_flg_tst_LI1_CmdWord_flag() != 0);
    l_flg_clr_LI1_CmdWord_flag();
    CHECK(l_flg_tst_LI1_CmdWord_flag() == 0);
#endif
    pid_ok(LI1, 59U);
    CHECK(stub_rx_response_len[LI1] == 4U);
    feed(LI1, 59U, FEED_LI1_CMDC, 4U);
    CHECK(l_u8_rd_LI1_CmdByte_CmdC() == FEED_LI1_BYTE_C);
    CHECK(l_u8_rd_LI1_CmdByte_CmdA() == FEED_LI1_BYTE_A);
    CHECK(l_u16_rd_LI0_CmdWord() == 0xCAFEU);

    l_u16_wr_LI1_RespCount(0x0F0U);
    l_u16_wr_LI1_RespWord(0x1357U);
    l_u8_wr_LI1_RespMirror(0x99U); /* two frames */
    l_bool_wr_LI1_RespError(1);
    l_bool_wr_LI1_RespFlag(0); /* two frames */
    pid_ok(LI1, 16U);
    CHECK(stub_set_response_count[LI1] == 1U);
    CHECK(stub_set_response_len[LI1] == 8U);
    CHECK(same(stub_set_response_data[LI1], EXP_LI1_RESPA, 8U));
    pid_ok(LI1, 17U);
    CHECK(stub_set_response_len[LI1] == 2U);
    CHECK(same(stub_set_response_data[LI1], EXP_LI1_RESPB, 2U));
    CHECK(l_u16_rd_LI0_RespWord() == FEED_RESPWORD);
    pid_ok(LI1, 40U); /* SpareA is not in the responder's table: ignored */
    CHECK(stub_ignore_count[LI1] == 1U);

    /* go to sleep, commander side: one slot with the go-to-sleep command, then the NULL schedule */
    seen = stub_header_count;
    l_sch_set(LI0, LI0_GOTO_SLEEP_SCHEDULE, 0U);
    for (i = 0U; (i < 20U) && (stub_header_count == seen); i++) /* the running slot finishes first */
    {
        (void)tick(LI0);
    }
    CHECK(stub_header_count == seen + 1U);
    CHECK(stub_headers[seen].id == 60U);
    pid_ok(LI0, 60U);
    CHECK(stub_set_response_len[LI0] == 8U);
    CHECK(same(stub_set_response_data[LI0], gts, 8U));
    tx_done(LI0, 60U);
    CHECK(stub_low_power_count[LI0] == 1U);
    for (i = 0U; i < 40U; i++)
    {
        (void)tick(LI0);
    }
    CHECK(stub_header_count == seen + 1U);

    /* go to sleep, responder side */
    pid_ok(LI1, 60U);
    CHECK(stub_rx_response_len[LI1] == 8U);
    feed(LI1, 60U, gts, 8U);
    CHECK(stub_low_power_count[LI1] == 1U);

    l_sys_irq_disable(LI0);
    l_sys_irq_restore(LI0);
    l_ifc_wake_up(LI0);
    CHECK(stub_wake_count[LI0] == 1U);

    if (failures)
    {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("all checks passed\n");
    return 0;
}
