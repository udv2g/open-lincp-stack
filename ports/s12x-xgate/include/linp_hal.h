/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal.h - the thin layer between the byte engine / CPU side and the hardware. All register access of the port is behind the
 * macros of this file, so the engine's logic compiles unchanged for the XGATE, for a CPU interrupt (rung 2a) and for the host models.
 * Register names and offsets are those of the MC9S12XE reference manual (cited at each definition).
 */
#ifndef LINP_HAL_H
#define LINP_HAL_H

#include "linp_shared.h"

/* ---- SCI register offsets (RM chapter 20.3.2, Figure 20-2). With SCISR2.AMAP = 1 the three registers at 0x00..0x02 are the alternate set; the
   engine sets AMAP once at INIT and keeps it, so it never needs SCIBDH/BDL/CR1 again. ---- */
#define LINP_SCI_BDH 0x00U      /* AMAP = 0 */
#define LINP_SCI_BDL 0x01U
#define LINP_SCI_CR1 0x02U
#define LINP_SCI_ASR1 0x00U     /* AMAP = 1 */
#define LINP_SCI_ACR1 0x01U
#define LINP_SCI_ACR2 0x02U
#define LINP_SCI_CR2 0x03U
#define LINP_SCI_SR1 0x04U
#define LINP_SCI_SR2 0x05U
#define LINP_SCI_DRH 0x06U
#define LINP_SCI_DRL 0x07U

/* SCICR2 (Table 20-10) */
#define LINP_CR2_TIE 0x80U
#define LINP_CR2_TCIE 0x40U
#define LINP_CR2_RIE 0x20U
#define LINP_CR2_ILIE 0x10U
#define LINP_CR2_TE 0x08U
#define LINP_CR2_RE 0x04U
#define LINP_CR2_RWU 0x02U
#define LINP_CR2_SBK 0x01U
/* SCISR1 (Table 20-11) */
#define LINP_SR1_TDRE 0x80U
#define LINP_SR1_TC 0x40U
#define LINP_SR1_RDRF 0x20U
#define LINP_SR1_IDLE 0x10U
#define LINP_SR1_OR 0x08U
#define LINP_SR1_NF 0x04U
#define LINP_SR1_FE 0x02U
#define LINP_SR1_PF 0x01U
/* SCISR2 (Table 20-12) */
#define LINP_SR2_AMAP 0x80U
#define LINP_SR2_BRK13 0x04U
/* SCIASR1 (Table 20-6), SCIACR1 (20-7), SCIACR2 (20-8, 20-9) */
#define LINP_ASR1_RXEDGIF 0x80U
#define LINP_ASR1_BERRV 0x04U
#define LINP_ASR1_BERRIF 0x02U
#define LINP_ASR1_BKDIF 0x01U
#define LINP_ACR1_BERRIE 0x02U
#define LINP_ACR1_BKDIE 0x01U
#define LINP_ACR2_BKDFE 0x01U

/* The three register sequences of the engine on an S12SCIV5 (initialise, break, switch off), written in the names above: shared with ports/s12-sci. */
#include "linp_sci_v5.h"

#if defined(LINP_TARGET_HOST)
/* The host models (tests/ports/s12x-xgate/sim/) implement these functions; the engine and the CPU side see no difference. */
#include "linp_host.h"
#define LINP_RD(p, off) linp_host_rd8((p)->base, (off))
#define LINP_WR(p, off, v) linp_host_wr8((p)->base, (off), (linp_u8)(v))
#define LINP_TIME16() linp_host_time16()
#define LINP_XG_NOTIFY_CPU(ch) linp_host_notify_cpu(ch)        /* an XGATE thread asks for the CPU's hand-off interrupt (SIF) */
#define LINP_CPU_TRIGGER_XGATE() linp_host_trigger_xgate()     /* the CPU sets software trigger 0 */
#define LINP_XG_SWT_CLEAR() linp_host_swt_clear()
#define LINP_XG_PIT_ACK() linp_host_pit_ack()
#define LINP_IRQ_SAVE(sv) ((sv) = linp_host_irq_save())
#define LINP_IRQ_RESTORE(sv) linp_host_irq_restore(sv)
#define LINP_TESTPOINT(n) linp_host_testpoint(n)
#define LINP_CMD_WAIT() linp_host_spin()                                /* the models let the XGATE run while the CPU waits */
#define LINP_XGATE_RUNNING() linp_host_xgate_running()
#define LINP_ADDR_SKEW linp_host_addr_skew()                           /* added to the address of a shared block before its parity is tested: the host tests move the blocks to odd addresses */
#define LINP_XGIE_SET() linp_host_xgie()                                /* the XGATE's interrupts to the CPU are enabled (XGMCTL.XGIE) */
#define LINP_ROUTE_TO_XGATE(ch, prio) linp_host_route((ch), 1U, (prio))
#define LINP_PIT0_SETUP(load) linp_host_pit_setup(load)
#define LINP_XGPRIO_READ() linp_host_xgprio()
#define LINP_XGIF_CLEAR(ch) linp_host_xgif_clear(ch)
#define LINP_FHL() linp_host_fhl()                                     /* first header after a wake-up break lost: a run-time switch on the host, so both settings are tested */
#define LINP_TEST_INSTANCE_OK(sci) linp_host_instance_ok(sci)           /* the model refuses an instance that is not attached to a bus: a node that is not there */
#define LINP_TEST_BIND(sci, st) linp_host_bind((sci), (st))              /* tells the bus model which lin_state_t belongs to the SCI */
#define LINP_TEST_BIND_CB(sci, cb) linp_host_bind_cb((sci), (cb))
#define LINP_TEST_NOTE_EVENT(sci, ev) linp_host_note_event((sci), (ev))  /* the bus model counts what the driver reported to the core */
#else
/* ---- the S12X ---- */
#define LINP_RD(p, off) (*(volatile linp_u8 *)((p)->base + (off)))
#define LINP_WR(p, off, v) (*(volatile linp_u8 *)((p)->base + (off)) = (linp_u8)(v))
#define LINP_TIME16() (*(volatile linp_u16 *)0x0044U)                    /* ECT TCNT (RM appendix E: 0x0044), 24 MHz in a typical build */
#if LINP_ENGINE_ON_XGATE
extern void _sif(void);                                                  /* XGATE intrinsic: set the interrupt flag of the thread's own channel (RM 10.8.5, SIF) */
#define LINP_XG_NOTIFY_CPU(ch) _sif()                                    /* the CPU vector of the channel (RM 6.4.3.1) runs the hand-off */
#else
extern void linp_cpu_engine_notify(unsigned char ch);                    /* rung 2a: the engine runs in a CPU interrupt, the hand-off is a function call */
#define LINP_XG_NOTIFY_CPU(ch) linp_cpu_engine_notify((unsigned char)(ch))
#endif
#define LINP_XGSWT_REG (*(volatile linp_u16 *)0x0398U)                   /* XGSWTM:XGSWT (RM 10.3.1.9, appendix E 0x0398/0x0399) */
#define LINP_CPU_TRIGGER_XGATE() (LINP_XGSWT_REG = 0x0101U)              /* mask bit 0 and set bit 0, in one write: no read-modify-write */
#define LINP_XG_SWT_CLEAR() (LINP_XGSWT_REG = 0x0100U)                   /* mask bit 0, value 0 */
#define LINP_PITTF_REG (*(volatile linp_u8 *)0x0345U)                    /* PITTF (RM 17, appendix E 0x0345): write 1 to clear */
#define LINP_XG_PIT_ACK() (LINP_PITTF_REG = 0x01U)
/* CPU interrupt mask save/restore around the one place the CPU-side producers of a ring can interleave (DESIGN.md 3.2). */
#define LINP_IRQ_SAVE(sv) { asm tpa; asm staa sv; asm sei; }
#define LINP_IRQ_RESTORE(sv) { asm ldaa sv; asm tap; }
#define LINP_TESTPOINT(n) ((void)0)
#define LINP_CMD_WAIT() ((void)0)
#define LINP_TEST_BIND(sci, st) ((void)0)
#define LINP_TEST_BIND_CB(sci, cb) ((void)0)
#define LINP_TEST_NOTE_EVENT(sci, ev) ((void)0)
/* Clear the XGATE channel interrupt flag of channel `ch` from the CPU (write 1; XGIF, RM 10.3.1.8: the 16-bit word for channels 15..0 is at 0x0396, the one for 31..16 at 0x0394, ...). */
#define LINP_XGIF_CLEAR(ch) (*(volatile linp_u16 *)(0x0396U - (2U * ((ch) >> 4))) = (linp_u16)(1U << ((ch) & 0x0FU)))
/* One-time setup registers (CPU only, before the port's channels are routed). XGMCTL (RM 10.3.1.1): XGE is bit 7. */
#define LINP_XGMCTL_REG (*(volatile linp_u16 *)0x0380U)
#define LINP_XGATE_RUNNING() ((LINP_XGMCTL_REG & 0x0080U) != 0U)
#define LINP_ADDR_SKEW 0UL
#define LINP_XGIE_SET() ((LINP_XGMCTL_REG & 0x0001U) != 0U)             /* XGMCTL.XGIE, bit 0 (RM 10.3.1.1): without it every XGATE-to-CPU interrupt, the whole hand-off and the tick, is disabled (RM 6.4.3.1) */
#define LINP_INT_XGPRIO_REG (*(volatile linp_u8 *)0x0126U)               /* RM 6.3.2.2: the level of every XGATE-to-CPU interrupt */
#define LINP_XGPRIO_READ() ((linp_u8)(LINP_INT_XGPRIO_REG & 0x07U))
#define LINP_INT_CFADDR_REG (*(volatile linp_u8 *)0x0127U)               /* RM 6.3.2.3 */
#define LINP_INT_CFDATA_REG(i) (*(volatile linp_u8 *)(0x0128U + (i)))    /* RM 6.3.2.4: RQST in bit 7, PRIOLVL in bits 2:0 */
/* Route the interrupt of XGATE channel `ch` to the XGATE at XGATE priority `prio` (RQST = 1). The CPU vector of the channel is then the XGATE's
   channel-interrupt leg (RM 6.4.3.1). The two-step access is made atomic against other users of INT_CFADDR by the caller (IRQ save). */
#define LINP_ROUTE_TO_XGATE(ch, prio)                                                          \
    {                                                                                          \
        LINP_INT_CFADDR_REG = (linp_u8)((2U * (ch)) & 0xF0U);                                  \
        LINP_INT_CFDATA_REG(((ch) & 7U)) = (linp_u8)(0x80U | (prio));                          \
    }
/* PIT channel 0 (RM chapter 17, appendix E 0x0340..0x0349): micro timer load 0, 16-bit load `load` (time-out = (PITMTLD + 1) * (PITLD + 1) / f_bus), interrupt enabled, module on. */
#define LINP_PIT0_SETUP(load)                                                                  \
    {                                                                                          \
        *(volatile linp_u8 *)0x0340U = 0U;               /* PITCFLMT: module off while configuring */  \
        *(volatile linp_u8 *)0x0346U = 0U;               /* PITMTLD0 */                        \
        *(volatile linp_u8 *)0x0343U = 0U;               /* PITMUX: channel 0 uses micro timer 0 */ \
        *(volatile linp_u8 *)0x0348U = (linp_u8)((load) >> 8);   /* PITLD0 high */           \
        *(volatile linp_u8 *)0x0349U = (linp_u8)((load) & 0xFFU); /* PITLD0 low */           \
        *(volatile linp_u8 *)0x0345U = 0x01U;            /* PITTF: clear a stale flag */       \
        *(volatile linp_u8 *)0x0344U |= 0x01U;           /* PITINTE: channel 0 interrupt */    \
        *(volatile linp_u8 *)0x0342U |= 0x01U;           /* PITCE: channel 0 enable */         \
        *(volatile linp_u8 *)0x0340U |= 0x80U;           /* PITCFLMT.PITE: module on */        \
    }
#endif

/* The XGATE channel numbers of the port (RM table 1-14); the CPU vector of a channel is vector base + 2 * channel. */
#define LINP_CH_SCI0 0x6BU
#define LINP_CH_SCI1 0x6AU
#define LINP_CH_SCI2 0x45U
#define LINP_CH_PIT0 0x3DU
#define LINP_CH_SWT0 0x39U

#endif /* LINP_HAL_H */
