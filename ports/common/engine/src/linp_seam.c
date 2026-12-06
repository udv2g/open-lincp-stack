/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_seam.c - the three functions the open core's headers declare for their inline helpers besides the LIN_DRV_* calls (spec/lincp-profile.md
 * LP-11.11, docs/BENCH.md: "The symbols a port must define"): LIN_ProcessParity, LIN_MakeChecksumByte, LIN_AutoBaudCapture. The parity and checksum
 * code is the file the byte engine includes too (linp_proto.h), so the engine's checksum is this function's result.
 */
#include "lin_driver.h"

#include "linp_proto.h"

/* typeAction MAKE_PARITY (0): `x` is an id, return the protected identifier. CHECK_PARITY (1): `x` is a protected identifier, return the 6-bit id
   if both parity bits are right and 0xFF if not (LP-2.3). */
uint8_t LIN_ProcessParity(uint8_t PID, uint8_t typeAction)
{
    if (typeAction == CHECK_PARITY)
    {
        return linp_pid_check(PID);
    }
    return linp_pid_make(PID);
}

/* The checksum byte: inverted sum with end-around carry, enhanced (PID first) except for the PIDs 0x3C and 0x7D, which are classic (LP-2.4). */
uint8_t LIN_MakeChecksumByte(const uint8_t *buffer, uint8_t sizeBuffer, uint8_t PID)
{
    return linp_checksum(buffer, sizeBuffer, PID);
}

/* The profile has no auto-baud (LP-2.1) and the generated configuration installs no timer callback, so the core never calls this; the answer is
   the one the core's own lowlevel/lin_driver.c gives for an instance it cannot serve. */
lin_status_t LIN_AutoBaudCapture(uint32_t instance)
{
    (void)instance;
    return LIN_IFC_NOT_SUPPORT;
}
