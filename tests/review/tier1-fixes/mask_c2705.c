/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Review of the Tier 1 fixes, C2705 (lite/src/lite_core.c:931): the old and new mask expressions give the same byte for every value of pend, with the
   header's LITE_P_ACT, for every byte-sized mask constant, and with the int promotion of a 16-bit int (the HC12 and HCS08 compilers) as of a 32-bit one.
   Build: cc -std=c99 -Wall -Ilite/include tests/review/tier1-fixes/mask_c2705.c -o build/mask && build/mask */
#include <stdio.h>
#include <stdint.h>
#include "lite_types.h"
#include "lite_core.h"

int main(void)
{
    unsigned pend;
    unsigned m;
    unsigned long bad = 0UL;

    for (pend = 0U; pend < 256U; pend++)
    {
        l_u8 p = (l_u8)pend;
        /* the expression as written, with the header's constant (this compiler's int) */
        l_u8 a = (l_u8)(p & (l_u8)~LITE_P_ACT);
        l_u8 b = (l_u8)(p & (l_u8)(0xFFU ^ LITE_P_ACT));
        bad += (a != b);
        for (m = 0U; m < 256U; m++)
        {
            /* 32-bit and 16-bit unsigned int: ~m and 0xFF ^ m computed in that width, then cast to a byte */
            l_u8 a32 = (l_u8)(p & (l_u8)(~(uint32_t)m));
            l_u8 b32 = (l_u8)(p & (l_u8)((uint32_t)0xFFU ^ (uint32_t)m));
            l_u8 a16 = (l_u8)(p & (l_u8)(uint16_t)(~(uint16_t)m));
            l_u8 b16 = (l_u8)(p & (l_u8)(uint16_t)((uint16_t)0xFFU ^ (uint16_t)m));
            bad += (a32 != b32) + (a16 != b16) + (a32 != a16);
        }
    }
    printf("LITE_P_ACT 0x%02X: (l_u8)~ = 0x%02X, (l_u8)(0xFF ^) = 0x%02X; %lu differences over 256 x 256 x 2 widths\n", (unsigned)LITE_P_ACT,
           (unsigned)(l_u8)~LITE_P_ACT, (unsigned)(l_u8)(0xFFU ^ LITE_P_ACT), bad);
    return bad != 0UL;
}
