/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_host.h - the functions the port's hardware layer (ports/s12x-xgate/include/linp_hal.h, LINP_TARGET_HOST) calls: the register-level models of
 * the S12 SCI, the PIT and the XGATE channels (sim.c), seen from the engine and from the CPU side exactly as the registers would be.
 */
#ifndef LINP_HOST_H
#define LINP_HOST_H

#include "lin_driver.h"

#include "linp_shared.h"
#include "linp_engine.h"

linp_u8 linp_host_rd8(linp_u16 base, linp_u8 off);
void linp_host_wr8(linp_u16 base, linp_u8 off, linp_u8 v);
linp_u16 linp_host_time16(void);
void linp_host_notify_cpu(unsigned ch);            /* SIF of the running thread's own channel; `ch` is the SCI number or the channel for PIT0 (ignored: the thread knows) */
void linp_host_trigger_xgate(void);                /* the CPU sets software trigger 0 */
void linp_host_swt_clear(void);
void linp_host_pit_ack(void);
linp_u8 linp_host_irq_save(void);
void linp_host_irq_restore(linp_u8 saved);
void linp_host_testpoint(unsigned n);
void linp_host_spin(void);
int linp_host_xgate_running(void);
void linp_host_route(unsigned ch, unsigned rqst, unsigned prio);
void linp_host_pit_setup(unsigned long load);
unsigned linp_host_xgprio(void);
void linp_host_xgif_clear(unsigned ch);
int linp_host_instance_ok(unsigned sci);
void linp_host_bind(unsigned sci, lin_state_t *st);
void linp_host_bind_cb(unsigned sci, lin_callback_t cb);
void linp_host_note_event(unsigned sci, unsigned ev);
unsigned linp_host_fhl(void);                      /* 1: a node woken by a break loses the header that follows (the bench's first-header model) */
unsigned long linp_host_addr_skew(void);            /* added to the address of a shared block before its parity is tested (a block at an odd address) */
int linp_host_xgie(void);                          /* XGMCTL.XGIE: the XGATE's outgoing interrupts are enabled (RM 10.3.1.1) */

/* the port's own entry points the models call: the CPU side's hand-off and tick (linp_cpu.c) ... */
void linp_cpu_handoff(void);
void linp_cpu_tick(void);
void linp_cpu_host_reset(void);

/* ... and the vector entries of the port (src/linp_xgate_threads.c, src/linp_isr_s12x.c), which the models reach through an XGATE vector table and a CPU vector
   table of their own, the way the firmware's two tables name them (INTEGRATION.md section 3). `interrupt` is defined away in those two files on the host. */
#if LINP_SCI0_ENABLED
void LINP_xg_sci0(int dataptr);
void LINP_isr_sci0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_xg_sci1(int dataptr);
void LINP_isr_sci1(void);
#endif
#if LINP_SCI2_ENABLED
void LINP_xg_sci2(int dataptr);
void LINP_isr_sci2(void);
#endif
void LINP_xg_cmd(int dataptr);
void LINP_xg_tick(int dataptr);
void LINP_isr_swt0(void);
void LINP_isr_tick(void);

#endif /* LINP_HOST_H */
