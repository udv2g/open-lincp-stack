/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * board_stub.c - what an application provides to the port (linp_board.h): the pin set-up of a slot, and the transceiver hook where the build asks for it. Empty, for the target build test:
 * the link must find exactly these and nothing else of the application's.
 */
#include "linp_flexcomm_config.h"
#include "linp_board.h"

void linp_board_lin_pins(unsigned slot)
{
    (void)slot;
}

#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
void linp_board_lin_phy(unsigned slot, unsigned on)
{
    (void)slot;
    (void)on;
}
#endif
