/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08pa_model.h (tests/ports/s08pa-sci/sim) - register-level host models of the MC9S08PA16 parts the S08PA SCI port uses: the two SCI modules (chapter 15 of the
 * MC9S08PA16 Reference Manual, Rev. 3, 04/2020: "RM" below), the 8-bit modulo timer MTIM0 (RM chapter 13) for the 500 us tick, the clock gates of both (RM 8.7) and the
 * device identification registers (RM 6.6.3, 6.6.4). The models sit on a register bus that refuses every address the PA16 does not give these modules, and run in bus
 * clocks. A LIN bus is attached to each SCI: bus = (TxD pin) AND (what an external node drives), RxD = bus (a separate, non-inverting LIN transceiver board that echoes the
 * bus), so the port's read-back of its own bytes is shown as it happens on the part.
 *
 * The register facts are typed from the RM and checked by tests/ports/s08pa-sci/c/model_tests.c. What is modelled and what is not, and
 * the readings of the RM that only a part can confirm (the S08M_OPT_* switches): tests/ports/s08pa-sci/README.md and ports/s08pa-sci/DESIGN.md section 10.
 */
#ifndef S08PA_MODEL_H
#define S08PA_MODEL_H

/* ---- the memory map (RM 4.1, figure 4-1; RM 4.3, tables 4-2 to 4-4) ---- */
#define S08M_RAM_FIRST 0x0040U            /* 2048 bytes of RAM: 0x0040 .. 0x083F; the direct page ends at 0x00FF, so 192 bytes of RAM are reachable with direct addressing */
#define S08M_RAM_LAST 0x083FU
#define S08M_DIRECT_PAGE_LAST 0x00FFU
#define S08M_FLASH_FIRST 0xC000U          /* 16 384 bytes of flash: 0xC000 .. 0xFFFF, of which 0xFF6E .. 0xFF7F are trim, back-door key and protection bytes (RM table 4-5) */
#define S08M_FLASH_LAST 0xFFFFU
#define S08M_NV_FIRST 0xFF6EU
#define S08M_NV_LAST 0xFF7FU
#define S08M_VECTORS_FIRST 0xFFB0U        /* the vector table: 0xFFB0 .. 0xFFFF (RM table 4-1) */

/* ---- vectors the port uses (RM table 4-1; the same addresses in the MC9S08PA60 Reference Manual for PA32 and PA60) ---- */
#define S08M_VEC_SCI1_TX 0xFFC6U
#define S08M_VEC_SCI1_RX 0xFFC8U
#define S08M_VEC_SCI1_ERR 0xFFCAU
#define S08M_VEC_SCI0_TX 0xFFCCU
#define S08M_VEC_SCI0_RX 0xFFCEU
#define S08M_VEC_SCI0_ERR 0xFFD0U
#define S08M_VEC_MTIM0 0xFFD8U
#define S08M_VEC_RESET 0xFFFEU

/* ---- SCI (RM 15.3): two instances on the PA16 ---- */
#define S08M_NSCI 2U
#define S08M_SCI0_BASE 0x3080U
#define S08M_SCI1_BASE 0x3088U
#define S08M_SCI_BDH 0U     /* reset 0x00 */
#define S08M_SCI_BDL 1U     /* reset 0x04 */
#define S08M_SCI_C1 2U      /* reset 0x00 */
#define S08M_SCI_C2 3U      /* reset 0x00 */
#define S08M_SCI_S1 4U      /* reset 0xC0, read-only */
#define S08M_SCI_S2 5U      /* reset 0x00 */
#define S08M_SCI_C3 6U      /* reset 0x00 */
#define S08M_SCI_D 7U       /* reset 0x00 */
/* BDH */
#define S08M_BDH_LBKDIE 0x80U
#define S08M_BDH_RXEDGIE 0x40U
#define S08M_BDH_SBNS 0x20U
#define S08M_BDH_SBR 0x1FU   /* SBR12..SBR8; the working value changes only when BDL is written (RM 15.3.1) */
/* C1 */
#define S08M_C1_LOOPS 0x80U
#define S08M_C1_SCISWAI 0x40U
#define S08M_C1_RSRC 0x20U
#define S08M_C1_M 0x10U
#define S08M_C1_WAKE 0x08U
#define S08M_C1_ILT 0x04U
#define S08M_C1_PE 0x02U
#define S08M_C1_PT 0x01U
/* C2 */
#define S08M_C2_TIE 0x80U
#define S08M_C2_TCIE 0x40U
#define S08M_C2_RIE 0x20U
#define S08M_C2_ILIE 0x10U
#define S08M_C2_TE 0x08U
#define S08M_C2_RE 0x04U
#define S08M_C2_RWU 0x02U
#define S08M_C2_SBK 0x01U
/* S1 */
#define S08M_S1_TDRE 0x80U
#define S08M_S1_TC 0x40U
#define S08M_S1_RDRF 0x20U
#define S08M_S1_IDLE 0x10U
#define S08M_S1_OR 0x08U
#define S08M_S1_NF 0x04U
#define S08M_S1_FE 0x02U
#define S08M_S1_PF 0x01U
/* S2: LBKDIF and RXEDGIF are cleared by writing 1; bit 5 is reserved and reads 0; RAF is read-only. There is NO bit-error flag anywhere in the SCI (no BERRIF, BKDFE or
   BERRM as on the S12SCIV5): read-back of the node's own bytes is the software's (RM 15.3.5, 15.3.6). */
#define S08M_S2_LBKDIF 0x80U
#define S08M_S2_RXEDGIF 0x40U
#define S08M_S2_RXINV 0x10U
#define S08M_S2_RWUID 0x08U
#define S08M_S2_BRK13 0x04U
#define S08M_S2_LBKDE 0x02U
#define S08M_S2_RAF 0x01U
/* C3 */
#define S08M_C3_R8 0x80U
#define S08M_C3_T8 0x40U
#define S08M_C3_TXDIR 0x20U
#define S08M_C3_TXINV 0x10U
#define S08M_C3_ORIE 0x08U
#define S08M_C3_NEIE 0x04U
#define S08M_C3_FEIE 0x02U
#define S08M_C3_PEIE 0x01U

/* ---- MTIM0 (RM 13.6), in the direct page ---- */
#define S08M_MTIM0_SC 0x0018U    /* reset 0x10 (TSTP) */
#define S08M_MTIM0_CLK 0x0019U   /* reset 0x00 */
#define S08M_MTIM0_CNT 0x001AU   /* reset 0x00, read-only */
#define S08M_MTIM0_MOD 0x001BU   /* reset 0x00 */
#define S08M_MTIM_SC_TOF 0x80U
#define S08M_MTIM_SC_TOIE 0x40U
#define S08M_MTIM_SC_TRST 0x20U   /* write-only, reads 0 */
#define S08M_MTIM_SC_TSTP 0x10U
#define S08M_MTIM_CLK_CLKS 0x30U  /* 00 bus clock; the others (XCLK, TCLK) are not modelled: the counter stands still */
#define S08M_MTIM_CLK_PS 0x0FU    /* 0..8: divide by 1 .. 256; other values divide by 256 */

/* ---- clock gates (RM 8.7.1, 8.7.3) and device id (RM 6.6.3, 6.6.4) ---- */
#define S08M_SCG_C1 0x300CU      /* reset 0xA3: bit 1 MTIM0 */
#define S08M_SCG_C3 0x300EU      /* reset 0x36: bit 4 SCI0, bit 5 SCI1 */
#define S08M_SCG_C1_MTIM0 0x02U
#define S08M_SCG_C3_SCI0 0x10U
#define S08M_SCG_C3_SCI1 0x20U
#define S08M_SYS_SDIDH 0x3002U
#define S08M_SYS_SDIDL 0x3003U
#define S08M_SDID_PA16 0x042U    /* MC9S08PA16 (and PA8): "hard coded to the value 0x42" (RM 6.6.3) */
#define S08M_SDID_PA60 0x040U    /* MC9S08PA60 and PA32: 0x40 (MC9S08PA60 Reference Manual 6.6.3); the bench unit's record names the value read */

/* ---- readings of the RM that only a part can settle (ports/s08pa-sci/DESIGN.md section 10). Default 0 = the conservative reading. ---- */
#define S08M_OPT_LBKDE_COUNTS_ONGOING_LOW 0x01U  /* LBKDE set while RxD is still low after a 0x00-with-FE character: the detector counts the low already seen (A1) */
#define S08M_OPT_LBKDIF_WITHOUT_LBKDE 0x02U      /* LBKDIF is also set, at the 10-bit break length, while LBKDE = 0 (A3) */
#define S08M_OPT_LBKDE_REFILL_AFTER_FE 0x04U     /* LBKDE set: a character with a 0 stop bit (FE prevented from setting) still refills the edge search, so a low that goes on is a new start (A7) */

/* ---- control ---- */
void s08m_reset(unsigned long bus_hz, unsigned sdid);     /* power-on reset of every model; bus_hz is the bus clock (BUSCLK), sdid the device id the part reports */
void s08m_set_options(unsigned opts);
unsigned long s08m_bus_hz(void);
unsigned long long s08m_now(void);                         /* bus cycles since reset */
void s08m_run(unsigned long cycles);                       /* advance every model by `cycles` bus clocks */

/* the register bus: every access of the port goes through these two (an address the models do not have is counted, read as 0 and ignored) */
unsigned s08m_rd8(unsigned addr);
void s08m_wr8(unsigned addr, unsigned v);
unsigned long s08m_bad_accesses(void);                     /* accesses to an address the PA16 does not give these modules */
unsigned s08m_last_bad_address(void);
unsigned long s08m_reads(unsigned addr);
unsigned long s08m_writes(unsigned addr);

/* the LIN bus of an SCI (instance 0 or 1) */
void s08m_ext_drive(unsigned sci, int level);              /* what the other nodes drive from now on: 1 recessive, 0 dominant */
void s08m_set_echo(unsigned sci, int on);                  /* 0: RxD stays recessive whatever the bus does (a transceiver board without receive path, or RxD not wired) */
int s08m_bus_level(unsigned sci);                          /* the bus now */
int s08m_txd_pin(unsigned sci);                            /* the TxD pin now (after TXINV) */
/* the external node: hold a level for a number of bus cycles while the models run; send a byte as an 8N1 character with a bit time of `bit_cycles` bus cycles */
void s08m_ext_hold(unsigned sci, int level, unsigned long cycles);
void s08m_ext_byte(unsigned sci, unsigned byte, unsigned long bit_cycles);
/* bus monitor: the dominant stretches the bus has seen, in bus cycles, oldest first (the last S08M_MON entries) */
#define S08M_MON 64U
unsigned s08m_mon_count(unsigned sci);
unsigned long s08m_mon_low(unsigned sci, unsigned i);      /* length of the i-th dominant stretch */
unsigned long long s08m_mon_start(unsigned sci, unsigned i);
void s08m_mon_clear(unsigned sci);

/* interrupt request lines (RM 15.4.4: three vectors per SCI; RM 13.6.1) */
int s08m_sci_rx_irq(unsigned sci);                         /* RDRF & RIE | IDLE & ILIE | RXEDGIF & RXEDGIE | LBKDIF & LBKDIE */
int s08m_sci_tx_irq(unsigned sci);                         /* TDRE & TIE | TC & TCIE */
int s08m_sci_err_irq(unsigned sci);                        /* OR & ORIE | NF & NEIE | FE & FEIE | PF & PEIE */
int s08m_mtim_irq(void);                                   /* TOF & TOIE */

/* rule checks: each counts an access that the RM says has no effect or must not be made */
unsigned long s08m_tx_writes_ignored(unsigned sci);        /* SCI_D written without a read of SCI_S1 with TDRE set first: the byte is not sent (RM 15.4.2 note) */
unsigned long s08m_rx_lost_fe(unsigned sci);               /* characters that could not be transferred while FE stayed set (RM 15.4.3.1) */
unsigned long s08m_rx_lost_or(unsigned sci);               /* characters lost to overrun */
unsigned long s08m_toie_with_tof(void);                    /* TOIE written to 1 while TOF was 1 (RM 13.6.1: "Do not set TOIE if TOF = 1") */
unsigned long s08m_gated_accesses(void);                   /* accesses to a module whose bus clock is gated off (RM 8.7) */
unsigned s08m_unmodelled(unsigned sci);                    /* a mask of the C1/C2/S2 bits set at some time that the model does not model (LOOPS, RSRC, WAKE, ILT, PE, RWU, ILIE, RWUID, TXDIR) */
unsigned long s08m_mtim_overflows(void);                   /* every overflow of the counter (TOF set, merged or not) */

/* a bench of byte slots (tests/ports/s08pa-sci/c/s08_hybrid.c): the receiver of an SCI takes its input from s08m_rx_feed only, `samples` RT samples at `level`
   (1 recessive), run through the same RT receiver, RXEDGIF and RXINV as the line's, without advancing time; the transmitter and MTIM0 run in s08m_run as before */
void s08m_set_rx_external(unsigned sci, int on);
void s08m_rx_feed(unsigned sci, int level, unsigned long samples);
void s08m_rx_force_lbkdif(unsigned sci);                   /* LBKDIF set now, as the RM's other reading of A3 may set it (a low of 10 bit times with LBKDE 0) */
void s08m_rx_force_overrun(unsigned sci);                  /* a character lost on top of an unread one, as a bench fault gives it: OR set, the data kept,
                                                              the receive line asserted as the unread character's RDRF holds it */
unsigned long s08m_rt_cycles(unsigned sci);                /* bus clocks per RT sample (BR); 0 when the divisor is 0 */
unsigned long s08m_mtim_cycles_to_overflow(void);          /* bus clocks until TOF is next set; 0 when MTIM0 is not counting */

#endif /* S08PA_MODEL_H */
