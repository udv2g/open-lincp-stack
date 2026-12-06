/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * dc_repro.c - review reproducers for the shared engine in direct-call mode, on the harness of tests/ports/common/c/dc_engine.c (its scripted SCI, its
 * recording hook and its helpers, included here with its own main renamed). One scenario per process: `dc_repro NAME`; exit status 0 = the contract holds.
 * Built by tests/review/ports-common/test_findings.py with the switches of the build named there.
 */
#define main dc_engine_main
#include "dc_engine.c"
#undef main

/* RV-PC-01. LINP_CUT_FE00, a break cuts a received response while an overrun is pending: on_byte posts RX_OVERRUN, cut_frame posts SHORT_RESPONSE, and the FE00
   policy's on_break posts BREAK_OK: three events in one handler. The latch holds two, so BREAK_OK is dropped (counted only with LINP_COUNTERS 2) and the core,
   which never sees the break, does not decide on the header that follows. Contract S4 (at most two per handler) and H10 (FE00: the character is the break). */
static void r_fe00_overrun_cut(void)
{
    reset();
    on_pid = decide_recv;
    header(0x10U);
    rx(0x01U, 0U);
    nrec = 0U;
    rx(0x00U, (linp_u8)(LINP_SR1_FE | LINP_SR1_OR));
    CHECK(linp_sci1.mode == LINP_M_RS);                  /* the engine took the character as the break */
    CHECK(has(0U, LINP_EV_BREAK_OK) >= 0);               /* ... and the core must be told */
    CHECK(DROPS() == 0U);
}

/* RV-PC-02. LINP_CUT_FE00, a break cuts the node's own response: the echo of the byte in flight is 0x00 with FE inside the frame window. The engine reports a
   read-back error and goes idle; FE00 says the character is the break, so the header that follows is expected next (contract H10; S08PA design 3.3). */
static void r_fe00_cut_while_sending(void)
{
    reset();
    on_pid = decide_send;
    header(0x21U);
    CHECK(linp_sci1.mode == LINP_M_TX);
    nrec = 0U;
    rx(0x00U, LINP_SR1_FE);
    CHECK(has(0U, LINP_EV_READBACK_ERROR) >= 0);
    CHECK(linp_sci1.mode == LINP_M_RS);
    CHECK(has(0U, LINP_EV_BREAK_OK) >= 0);
}

/* RV-PC-03. An overrun in the header phase (sync byte, after a break) is an error of the header phase; contract S6 gives every header-phase error the id
   LITE_ID_NONE (LINP_NO_ID in direct-call mode). The engine posts RX_OVERRUN with p->id, the id of the previous frame. */
static void r_overrun_id_in_header(void)
{
    int i;

    reset();
    on_pid = decide_recv;
    header(0x10U);
    rx(0x01U, 0U);
    rx(0x02U, 0U);
    rx(linp_checksum((const linp_u8 *)"\x01\x02", 2U, linp_pid_make(0x10U)), 0U);
    brk();
    nrec = 0U;
    rx(0x55U, LINP_SR1_OR);
    i = has(0U, LINP_EV_RX_OVERRUN);
    CHECK(i >= 0);
    CHECK(i >= 0 && rec[i].id == LINP_NO_ID);
}

int main(int argc, char **argv)
{
    if (argc < 2)
    {
        return 2;
    }
    if (strcmp(argv[1], "fe00_overrun_cut") == 0)
    {
        r_fe00_overrun_cut();
    }
    else if (strcmp(argv[1], "fe00_cut_while_sending") == 0)
    {
        r_fe00_cut_while_sending();
    }
    else if (strcmp(argv[1], "overrun_id_in_header") == 0)
    {
        r_overrun_id_in_header();
    }
    else
    {
        printf("no scenario %s\n", argv[1]);
        return 2;
    }
    printf("%s: %s\n", argv[1], failures ? "FAIL" : "ok");
    return failures ? 1 : 0;
}
