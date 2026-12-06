/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_proto.h - the LIN rules the byte engine (XGATE) and the CPU-side seam functions both need: protected identifier, its parity check
 * and the checksum. One source for both sides, so the engine's checksum IS the result of LIN_MakeChecksumByte (docs/BENCH.md item 5).
 * Written from LIN 2.2A 2.3.1.3 (parity equations) and 2.3.1.5 (checksum) as the repository's spec states them (spec/lincp-profile.md
 * LP-2.3, LP-2.4). Restricted C (DESIGN.md section 2): unsigned char/short arithmetic only, no division, no multiplication.
 *
 * Each translation unit that includes this file defines its own copies (static): the engine's object lives in XGATE code, the CPU's in flash.
 */
#ifndef LINP_PROTO_H
#define LINP_PROTO_H

#include "linp_shared.h"

#if defined(__GNUC__)
#define LINP_UNUSED __attribute__((unused))
#else
#define LINP_UNUSED
#endif

/* P0 = ID0 ^ ID1 ^ ID2 ^ ID4 in bit 6, P1 = ~(ID1 ^ ID3 ^ ID4 ^ ID5) in bit 7 (LP-2.3). id is taken modulo 64. */
static LINP_UNUSED linp_u8 linp_pid_make(linp_u8 id)
{
    linp_u8 x;
    linp_u8 p0;
    linp_u8 p1;

    x = (linp_u8)(id & 0x3FU);
    p0 = (linp_u8)((x ^ (x >> 1) ^ (x >> 2) ^ (x >> 4)) & 1U);
    p1 = (linp_u8)(((x >> 1) ^ (x >> 3) ^ (x >> 4) ^ (x >> 5)) & 1U);
    p1 = (linp_u8)(p1 ^ 1U);
    return (linp_u8)(x | (linp_u8)(p0 << 6) | (linp_u8)(p1 << 7));
}

/* The 6-bit id if both parity bits are right, 0xFF if not (LIN_ProcessParity with typeAction CHECK_PARITY). */
static LINP_UNUSED linp_u8 linp_pid_check(linp_u8 pid)
{
    if (linp_pid_make(pid) == pid)
    {
        return (linp_u8)(pid & 0x3FU);
    }
    return 0xFFU;
}

/* Inverted sum with end-around carry. Classic (data only) for the PIDs 0x3C and 0x7D, enhanced (the PID first) for every other (LP-2.4). */
static LINP_UNUSED linp_u8 linp_checksum(const linp_u8 *buf, linp_u8 n, linp_u8 pid)
{
    linp_u16 sum;
    linp_u8 i;

    sum = ((pid == 0x3CU) || (pid == 0x7DU)) ? 0U : (linp_u16)pid;
    for (i = 0U; (i < n) && (i < 9U); i++)                                   /* a response is at most 8 bytes of data: the constant bound the XGATE subset asks of every loop */
    {
        sum = (linp_u16)(sum + buf[i]);
        sum = (linp_u16)((sum & 0xFFU) + (sum >> 8));
    }
    return (linp_u8)(0xFFU - (sum & 0xFFU));
}

#endif /* LINP_PROTO_H */
