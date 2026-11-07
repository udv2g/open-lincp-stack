/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_part_xet256.h - the MC9S12XET256 (and the rest of the XE family: same SCI chapter, same interrupt module, same timers) as this port needs it: which SCIs it has and
 * where (register block base and interrupt vector), the timer that counts the 500 us tick, the free-running counter that time-stamps, the interrupt module that sets
 * the CPU level. Sources: MC9S12XE-Family Reference Manual Rev. 1.25 (cited as RM): device overview 1 (Table 1-1 memory map, Table 1-14 vectors, appendix D Table D-2),
 * INT 6 (S12XINTV2), PIT 18 (S12PIT24B4CV2: the XET256 has four channels), ECT 14. Part facts: docs/platforms/s12-s12x.md.
 *
 * Constants only here (they are the part table and are also what the host models read); the register code that uses them is src/linp_hal_s12sci.c.
 */
#ifndef LINP_PART_XET256_H
#define LINP_PART_XET256_H

#define LINP_PART_NAME "MC9S12XET256"
#define LINP_PART_HAS_INT_LEVELS 1            /* S12XINTV2: PRIOLVL[2:0] per vector, 1 to 7 (RM 6.3.2.4, table 6-9) */
#define LINP_PART_MAX_BUS_HZ 50000000UL        /* the family's bus clock limit (RM-XE chapter 1 features: 50 MHz CPU bus); a typical board runs 48 MHz */

/* SCI register block bases (RM-XE Table 1-1, appendix E) and interrupt vectors (RM table 1-14). The XET256 has four SCIs (table D-2); the boards use SCI0, SCI1, SCI2 for LIN and
   SCI4 for the console; the XE has eight in the family (SCI3 at 0x00C0 vector 0x88, SCI4 0x0130 vector 0x86, SCI5 0x0138 vector 0x84, SCI6 0x0330 vector
   0xC2, SCI7 0x0338 vector 0x56): the shared blocks of linp_shared.h are three (instances 0 to 2), a fourth is a row here and a block there. */
#define LINP_SCI0_BASE 0x00C8U
#define LINP_SCI1_BASE 0x00D0U
#define LINP_SCI2_BASE 0x00B8U
#define LINP_SCI0_VECTOR 0x00D6U
#define LINP_SCI1_VECTOR 0x00D4U
#define LINP_SCI2_VECTOR 0x008AU
/* a "channel" is the vector address divided by two (RM table 1-14): the numbering the XGATE port uses, kept as the name of an interrupt source */
#define LINP_CH_SCI0 0x6BU
#define LINP_CH_SCI1 0x6AU
#define LINP_CH_SCI2 0x45U

/* The 500 us tick: PIT channel 0 (vector 0x7A, channel 0x3D), micro timer 0 with a load of 0, 16-bit load = bus cycles per tick - 1 (RM 18.4: time-out = (PITMTLD + 1) * (PITLD + 1) / f_bus).
   Free-running time stamp: ECT TCNT at 0x0044 (RM appendix E), 24 MHz in a typical build (TSCR2 prescale /2 at 48 MHz). */
#define LINP_CH_PIT0 0x3DU
#define LINP_TICK_VECTOR 0x007AU
#define LINP_TCNT_ADDR 0x0044U
#define LINP_PIT_BASE 0x0340U                 /* PITCFLMT 0, PITFLT 1, PITCE 2, PITMUX 3, PITINTE 4, PITTF 5, PITMTLD0 6, PITMTLD1 7, PITLD0 8..9, PITLD1 0xC..0xD (RM 18.3, appendix E) */
/* The doorbell (only a build that raises the LIN level above the RTI's uses it, DESIGN.md section 5): PIT channel 1, vector 0x78 (channel 0x3C), free unless the application uses it. */
#define LINP_CH_DOORBELL 0x3CU
#define LINP_DOORBELL_VECTOR 0x0078U

/* The vector of an SCI instance and of the timers, for the interrupt module's configuration registers (INT_CFADDR = vector & 0xF0, INT_CFDATA[(vector & 0x0F) >> 1], RM 6.3.2.3/4). */
/* the interrupt module's registers (RM 6.3.1): INT_CFADDR 0x0127, INT_CFDATA0..7 0x0128..0x012F */
#define LINP_INT_CFADDR_ADDR 0x0127U
#define LINP_INT_CFDATA_ADDR 0x0128U

#define LINP_SCI_VECTOR_OF(s) (((s) == 0U) ? LINP_SCI0_VECTOR : (((s) == 1U) ? LINP_SCI1_VECTOR : LINP_SCI2_VECTOR))
#define LINP_SCI_BASE_OF(s) (((s) == 0U) ? LINP_SCI0_BASE : (((s) == 1U) ? LINP_SCI1_BASE : LINP_SCI2_BASE))

#endif /* LINP_PART_XET256_H */
