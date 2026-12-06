/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_board.h (ports/s08pa-sci) - the board hook: what the port calls and the application implements (docs/PORT-CONTRACT.md section 7). The pins of the SCI, any
 * inversion in the path to the transceiver and the transceiver's enable are board facts; the port names none of them.
 */
#ifndef LINP_BOARD_H
#define LINP_BOARD_H

/* Route the SCI's TxD and RxD to the pins the board wires to its LIN-CP transceiver, and set up those pins. Called at every init of the interface (slot 0), before the
   SCI is touched; an inverting path is set here too (TXINV in SCIx_C3, RXINV in SCIx_S2, which the port keeps). A board with nothing to route defines it empty. */
void linp_board_lin_pins(unsigned slot);

/* The transceiver's enable, if the board has one under software control: on = 1 at the end of the init sequence, on = 0 when the interface is switched off. Called
   only when the application defines LINP_BOARD_HAS_PHY_HOOK as 1; otherwise the port does nothing about the transceiver (an enable tied high). */
#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
void linp_board_lin_phy(unsigned slot, unsigned on);
#endif

#endif /* LINP_BOARD_H */
