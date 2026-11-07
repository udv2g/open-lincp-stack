/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_host.h (tests/ports/s12-sci/sim) - the functions the CPU-engine S12 port's hardware layer (ports/s12-sci/include/linp_hal_s12sciv5.h, LINP_TARGET_HOST) calls: the
 * register-level models of the S12SCIV5 serial interface (sim.c), the register bus the part's interrupt module and timers sit on (so that ports/s12-sci/src/linp_hal_s12sci.c
 * itself runs against models of S12XINTV2 / S12SINTV1, the PIT and the TIM), and the CPU's interrupt mask and levels, seen from the engine and from the CPU side exactly as the
 * registers would be.
 */
#ifndef LINP_HOST_H
#define LINP_HOST_H

#include "lin_driver.h"

#include "linp_shared.h"
#include "linp_engine.h"

/* the SCI's registers, by the base the block of an instance carries (the part table) */
linp_u8 linp_host_rd8(linp_u16 base, linp_u8 off);
void linp_host_wr8(linp_u16 base, linp_u8 off, linp_u8 v);
/* every other register the port touches: the part's interrupt module, the PIT or the TIM (ports/s12-sci/src/linp_hal_s12sci.c, through its LINP_RD8/WR8/BSET8/BCLR8) */
linp_u8 linp_host_bus_rd8(unsigned addr);
void linp_host_bus_wr8(unsigned addr, linp_u8 v);
linp_u16 linp_host_bus_rd16(unsigned addr);
void linp_host_bus_wr16(unsigned addr, linp_u16 v);
linp_u16 linp_host_time16(void);                  /* the free-running counter (ECT / TIM TCNT) */
linp_u8 linp_host_irq_save(void);                 /* SEI: the I bit; returns the old one */
void linp_host_irq_restore(linp_u8 saved);
void linp_host_testpoint(unsigned n);
void linp_host_engine_cmd(void);                  /* LINP_CMD_KICK: the engine's command entry, called inside the critical section of the producer */
void linp_host_engine_enter(void);                /* an interrupt (or the critical section) enters the byte engine */
void linp_host_engine_leave(void);
int linp_host_instance_ok(unsigned sci);
void linp_host_bind(unsigned sci, lin_state_t *st);
void linp_host_bind_cb(unsigned sci, lin_callback_t cb);
void linp_host_note_event(unsigned sci, unsigned ev);
unsigned linp_host_fhl(void);                     /* 1: a node woken by a break loses the header that follows (the bench's first-header model) */

/* the port's own entry points the models call: the CPU side's hand-off and tick (linp_cpu.c) ... */
void linp_cpu_handoff(void);
void linp_cpu_tick(void);
void linp_cpu_host_reset(void);

/* ... the functions of src/linp_hal_s12sci.c, compiled for the host over the bus model ... */
void linp_hal_tick_start(linp_u16 load);
void linp_hal_tick_ack(void);
void linp_hal_irq_route_setup(void);
void linp_hal_irq_route_sci(linp_u8 ch);
linp_u8 linp_hal_irq_level(linp_u8 sci);
void linp_hal_doorbell_ring(void);
void linp_hal_doorbell_ack(void);

/* ... and the vector entries of the port (src/linp_isr_s12sci.c), which the models reach through a CPU vector table of their own, the way the firmware's names them (INTEGRATION.md
   section 3). `interrupt` is defined away in that file on the host. */
#if LINP_SCI0_ENABLED
void LINP_isr_sci0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_sci1(void);
#endif
#if LINP_SCI2_ENABLED
void LINP_isr_sci2(void);
#endif
void LINP_isr_tick(void);
void LINP_isr_doorbell(void);

#endif /* LINP_HOST_H */
