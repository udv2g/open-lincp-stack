/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_regs_lpc553x.h - the registers of the LPC553x / LPC55S3x family that the FLEXCOMM port touches, written from the LPC553x Reference Manual Rev. 4 (2024-11-21, "RM") and the
 * Data Sheet Rev. 5.0 ("DS"). Only the registers and bits the port uses are here; each block names its chapter. Offsets are from the module's base address (the part table,
 * linp_part_lpc5536.h, gives the bases). The USART's registers take word accesses only (RM 41.3.5): every access in this port is 32 bits wide.
 * [ARM] marks the one block that is not in the manual: the NVIC's registers are the Arm architecture's (Armv8-M), at their architectural addresses; the manual only says that the
 * device has eight priority levels, three bits (RM 5.1.1). The first run on a part reads them back (DESIGN.md section 11).
 */
#ifndef LINP_REGS_LPC553X_H
#define LINP_REGS_LPC553X_H

/* ---- Flexcomm: the function select, at the end of the module's 4 KB window (RM 41.2.5.1) ---- */
#define LINP_FC_PSELID 0xFF8UL            /* PERSEL[2:0], LOCK (3), USARTPRESENT (4, read-only) */
#define LINP_FC_PID 0xFFCUL
#define LINP_PSELID_USART 0x1UL           /* PERSEL = 001b: the USART function (RM 41.2.5.1.2) */

/* ---- the USART function (RM 41.3.5.1.1: offsets) ---- */
#define LINP_FC_CFG 0x000UL
#define LINP_FC_CTL 0x004UL
#define LINP_FC_STAT 0x008UL
#define LINP_FC_INTENSET 0x00CUL
#define LINP_FC_INTENCLR 0x010UL
#define LINP_FC_BRG 0x020UL
#define LINP_FC_INTSTAT 0x024UL
#define LINP_FC_OSR 0x028UL
#define LINP_FC_FIFOCFG 0xE00UL
#define LINP_FC_FIFOSTAT 0xE04UL
#define LINP_FC_FIFOTRIG 0xE08UL
#define LINP_FC_FIFOINTENSET 0xE10UL
#define LINP_FC_FIFOINTENCLR 0xE14UL
#define LINP_FC_FIFOINTSTAT 0xE18UL
#define LINP_FC_FIFOWR 0xE20UL
#define LINP_FC_FIFORD 0xE30UL
#define LINP_FC_FIFORDNOPOP 0xE40UL
#define LINP_FC_FIFOSIZE 0xE48UL

/* CFG (RM 41.3.5.1.2). Only CFG can be written while ENABLE = 0; ENABLE = 0 resets the USART's state machines and disables its interrupts. */
#define LINP_CFG_ENABLE 0x00000001UL
#define LINP_CFG_DATALEN_8 0x00000004UL   /* DATALEN[3:2] = 01b: 8 bit data */
#define LINP_CFG_LINMODE 0x00000100UL     /* LIN break mode: break detect and generate as for the LIN bus (RM 41.3.2.5) */
#define LINP_CFG_LOOP 0x00008000UL

/* CTL (RM 41.3.5.1.3) */
#define LINP_CTL_TXBRKEN 0x00000002UL     /* a break (continuous break, or in LIN mode a 13-bit break after a dummy character: the two texts differ, DESIGN.md O-2) */
#define LINP_CTL_TXDIS 0x00000040UL       /* the transmitter is disabled after the character in progress */

/* STAT (RM 41.3.5.1.4). The flags other than the read-only ones clear by writing 1 to them; write only the bits to clear. */
#define LINP_STAT_RXIDLE 0x00000002UL
#define LINP_STAT_TXIDLE 0x00000008UL
#define LINP_STAT_DELTACTS 0x00000020UL
#define LINP_STAT_TXDISSTAT 0x00000040UL  /* read-only */
#define LINP_STAT_RXBRK 0x00000400UL      /* read-only: the state of the receiver's break detector */
#define LINP_STAT_DELTARXBRK 0x00000800UL /* a change of that state, at both edges; write 1 to clear */
#define LINP_STAT_START 0x00001000UL
#define LINP_STAT_FRAMERRINT 0x00002000UL
#define LINP_STAT_PARITYERRINT 0x00004000UL
#define LINP_STAT_RXNOISEINT 0x00008000UL
#define LINP_STAT_ABERR 0x00010000UL
/* the flags the port clears at INIT (write 1): every W1C bit it does not use as an event */
#define LINP_STAT_CLEAR_ALL (LINP_STAT_DELTACTS | LINP_STAT_DELTARXBRK | LINP_STAT_START | LINP_STAT_FRAMERRINT | LINP_STAT_PARITYERRINT | LINP_STAT_RXNOISEINT | LINP_STAT_ABERR)

/* INTENSET / INTENCLR (RM 41.3.5.1.5, .6): the bit of a STAT flag enables its interrupt */
#define LINP_INTEN_DELTARXBRK 0x00000800UL
#define LINP_INTEN_ALL 0x0001F868UL       /* every implemented enable: ABERR 16, RXNOISE 15, PARITYERR 14, FRAMERR 13, START 12, DELTARXBRK 11, TXDIS 6, DELTACTS 5, TXIDLE 3; written to INTENCLR to switch all off */

/* OSR (RM 41.3.5.1.9): OSRVAL[3:0], the number of function clocks per bit minus one; 0xF = 16, the reset value */
#define LINP_OSR_16 0xFUL

/* FIFOCFG (RM 41.3.5.1.11) */
#define LINP_FIFOCFG_ENABLETX 0x00000001UL
#define LINP_FIFOCFG_ENABLERX 0x00000002UL
#define LINP_FIFOCFG_EMPTYTX 0x00010000UL
#define LINP_FIFOCFG_EMPTYRX 0x00020000UL

/* FIFOSTAT (RM 41.3.5.1.12) */
#define LINP_FIFOSTAT_TXERR 0x00000001UL  /* write 1 to clear */
#define LINP_FIFOSTAT_RXERR 0x00000002UL  /* receive FIFO overflow; write 1 to clear */
#define LINP_FIFOSTAT_TXEMPTY 0x00000010UL
#define LINP_FIFOSTAT_TXNOTFULL 0x00000020UL
#define LINP_FIFOSTAT_RXNOTEMPTY 0x00000040UL
#define LINP_FIFOSTAT_RXFULL 0x00000080UL

/* FIFOTRIG (RM 41.3.5.1.13): RXLVLENA with RXLVL[19:16] = 0 raises the receive-level trigger when the FIFO holds one entry */
#define LINP_FIFOTRIG_RXLVLENA 0x00000002UL

/* FIFOINTENSET / FIFOINTENCLR (RM 41.3.5.1.14, .15) */
#define LINP_FIFOINT_TXERR 0x00000001UL
#define LINP_FIFOINT_RXERR 0x00000002UL
#define LINP_FIFOINT_TXLVL 0x00000004UL
#define LINP_FIFOINT_RXLVL 0x00000008UL
#define LINP_FIFOINT_ALL 0x0100000FUL     /* with RXTIMEOUT (bit 24) */

/* FIFOWR (RM 41.3.5.1.17): TXDATA[8:0]. FIFORD, FIFORDNOPOP (RM 41.3.5.1.18, .19): RXDATA[8:0] and the entry's own flags */
#define LINP_FIFORD_DATA 0x000000FFUL
#define LINP_FIFORD_FRAMERR 0x00002000UL
#define LINP_FIFORD_PARITYERR 0x00004000UL
#define LINP_FIFORD_RXNOISE 0x00008000UL

/* ---- SYSCON (RM 8.5.1.1, base 0x4000_0000; the clock registers of the modules the port uses) ---- */
#ifndef LINP_SYSCON_BASE
#define LINP_SYSCON_BASE LINP_PART_SYSCON_BASE   /* a target build: SYSCON_BASE of the SDK's device header (linp_hal_flexcomm.h) */
#endif
#define LINP_SYSCON_PRESETCTRL1 0x104UL   /* FCn_RST at bit 11 + n (RM 8.5.1.8); SET and CLR registers: writing 1 sets or clears the bit */
#define LINP_SYSCON_PRESETCTRLSET1 0x124UL
#define LINP_SYSCON_PRESETCTRLCLR1 0x144UL
#define LINP_SYSCON_PRESETCTRLSET2 0x128UL   /* CTIMER3 at bit 21, CTIMER4 at bit 22 (RM 8.5.1.9) */
#define LINP_SYSCON_PRESETCTRLCLR2 0x148UL
#define LINP_SYSCON_AHBCLKCTRL1 0x204UL   /* FCn at bit 11 + n; CTIMER0 26, CTIMER1 27, CTIMER2 22 (RM 8.5.1.19) */
#define LINP_SYSCON_AHBCLKCTRL2 0x208UL   /* CTIMER3 21, CTIMER4 22 (RM 8.5.1.20) */
#define LINP_SYSCON_AHBCLKCTRLSET1 0x224UL
#define LINP_SYSCON_AHBCLKCTRLSET2 0x228UL
#define LINP_SYSCON_AHBCLKCTRLCLR1 0x244UL
#define LINP_SYSCON_AHBCLKCTRLCLR2 0x248UL
#define LINP_SYSCON_CTIMERCLKSEL0 0x26CUL /* + 4 n (RM 8.5.1.26 to .30): 0 main clock, 1 PLL0, 2 PLL1, 3 FRO 96 MHz, 4 FRO 1 MHz, 5 MCLK, 6 32 kHz oscillator, 7 none */
#define LINP_SYSCON_FCCLKSEL0 0x2B0UL     /* + 4 n (RM 8.5.1.39 to .46): 0 main clock, 1 see DESIGN.md O-6, 2 FRO 12 MHz, 3 FRO 96 MHz, 4 FRO 1 MHz, 5 MCLK, 6 32 kHz oscillator, 7 none */
#define LINP_SYSCON_CTIMER0CLKDIV 0x3D0UL /* + 4 n (RM 8.5.1.63) */
#define LINP_SYSCON_CLKUNLOCK 0x3FCUL     /* 0 = clock configuration frozen, 1 = update (RM 8.5.1.64; DESIGN.md O-5) */
#define LINP_SYSCON_FLEXCOMM0CLKDIV 0x850UL /* + 4 n (RM 8.5.1.123) */
#define LINP_CLKDIV_DIV 0x000000FFUL      /* the divider is DIV + 1 */
#define LINP_CLKDIV_RESET 0x20000000UL
#define LINP_CLKDIV_HALT 0x40000000UL     /* 1 at reset: the divider is stopped */
#define LINP_CLKDIV_UNSTABLE 0x80000000UL /* read: the divided clock is not stable (REQFLAG / UNSTAB) */

/* ---- CTIMER (RM 33.6.1.1: offsets from the module's base) ---- */
#define LINP_CT_IR 0x00UL                 /* MRnINT at bit n; write 1 to clear (RM 33.6.1.2) */
#define LINP_CT_TCR 0x04UL                /* CEN bit 0, CRST bit 1 (RM 33.6.1.3) */
#define LINP_CT_TC 0x08UL
#define LINP_CT_PR 0x0CUL
#define LINP_CT_PC 0x10UL
#define LINP_CT_MCR 0x14UL                /* MRnI at bit 3 n (interrupt), MRnR at 3 n + 1 (reset TC), MRnS at 3 n + 2 (stop) (RM 33.6.1.7) */
#define LINP_CT_MR0 0x18UL                /* + 4 n, n = 0 to 3 */
#define LINP_TCR_CEN 0x1UL
#define LINP_TCR_CRST 0x2UL
#define LINP_IR_MR(n) (1UL << (n))
#define LINP_MCR_I(n) (1UL << (3UL * (n)))

/* ---- IOCON (RM 7.6.1.1, base 0x4000_1000): the register of PIOp_n is at port * 0x80 + 4 * pin (PIO0_2 at 0x08, PIO1_20 at 0xD0, PIO1_29 at 0xF4) ---- */
#ifndef LINP_IOCON_BASE
#define LINP_IOCON_BASE LINP_PART_IOCON_BASE
#endif
#define LINP_IOCON_PIO(port, pin) (LINP_IOCON_BASE + ((unsigned long)(port) * 0x80UL) + ((unsigned long)(pin) * 4UL))
#define LINP_IOCON_FUNC(f) ((unsigned long)(f) & 0xFUL)
#define LINP_IOCON_MODE_NONE 0x00UL       /* MODE[5:4] (RM 7.6.1.4) */
#define LINP_IOCON_MODE_PULLDOWN 0x10UL
#define LINP_IOCON_MODE_PULLUP 0x20UL
#define LINP_IOCON_SLEW_FAST 0x40UL
#define LINP_IOCON_INVERT 0x80UL
#define LINP_IOCON_DIGIMODE 0x100UL
#define LINP_IOCON_OD 0x200UL

/* ---- NVIC [ARM]: the Armv8-M architecture's addresses; the manual gives the interrupt numbers (RM table 13) and three priority bits (RM 5.1.1) ---- */
#define LINP_NVIC_ISER0 0xE000E100UL      /* + 4 (irq / 32): write 1 to enable */
#define LINP_NVIC_ICER0 0xE000E180UL      /* write 1 to disable */
#define LINP_NVIC_ICPR0 0xE000E280UL      /* write 1 to clear a pending interrupt */
#define LINP_NVIC_IPR0 0xE000E400UL       /* + 4 (irq / 4): four 8-bit priority fields; the three upper bits of a field are implemented */
#define LINP_NVIC_PRIO_BITS 3U

#endif /* LINP_REGS_LPC553X_H */
