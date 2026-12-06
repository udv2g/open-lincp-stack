/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_board.h - the board hook of the LPC55 FLEXCOMM port: everything the port does not know about the board it runs on. The application, or a board file kept outside this directory,
 * implements the functions below; the port holds no pin, no schematic fact and no product name (DESIGN.md section 6). The functions are called from LIN_DRV_Init and
 * LIN_DRV_Deinit with the interrupts masked (the port's critical section): they must be short and must not wait for ever. The numbers (which Flexcomm module a slot uses, the clocks, the
 * NVIC priority) are build macros, linp_flexcomm_config.h.
 *
 * A slot is the number the generator's `hardware` key and LIN_DRV_Init take (0 to 2); LINP_SLOT_FLEXCOMM_OF(slot) is its Flexcomm module.
 */
#ifndef LINP_BOARD_H
#define LINP_BOARD_H

/* Mux the pads of the slot's USART signals: TXD and RXD. For each pad: the function number that routes the Flexcomm signal to it (the data sheet's pin description table), the pull
   resistors (an RXD pad whose net has an external pull-up needs none on the chip), digital input mode on, and the slew and open-drain settings the net needs (LINP_IOCON_* of
   linp_regs_lpc553x.h; the IOCON register of PIOp_n is LINP_IOCON_PIO(p, n)).
   A pad's RESET function may be a debug function with a pull-down: set the function explicitly. The hook enables the clock of the blocks it touches (the IOCON and GPIO blocks have gates
   of their own in SYSCON's AHBCLKCTRL0): the port enables only the Flexcomm and the CTIMER. Called at every LIN_DRV_Init of the slot, before the Flexcomm is touched. */
void linp_board_lin_pins(unsigned slot);

/* The slot's transceiver, if the board has an enable or wake pin for it: on = 1 at the end of the INIT command's sequence (the USART is set up, the line is idle), on = 0 when the slot is
   switched off (LIN_DRV_Deinit). Both run inside the port's critical section. Called only when the application defines LINP_BOARD_HAS_PHY_HOOK as 1; otherwise the port does nothing
   about the transceiver. */
#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK
void linp_board_lin_phy(unsigned slot, unsigned on);
#endif

#endif /* LINP_BOARD_H */
