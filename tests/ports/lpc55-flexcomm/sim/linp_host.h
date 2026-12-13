/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_host.h (tests/ports/lpc55-flexcomm/sim) - the functions the FLEXCOMM port's hardware layer (ports/lpc55-flexcomm/include/linp_hal_flexcomm.h, LINP_TARGET_HOST) calls: the register
 * bus the register-level models sit on (the FLEXCOMM USART with its FIFOs, the CTIMER, the NVIC, SYSCON, IOCON, so that ports/lpc55-flexcomm/src/linp_hal_flexcomm.c itself runs against
 * models written from the manual), and the CPU's interrupt mask and the engine's entry, seen exactly as the registers would be.
 *
 * Written in stage 2 as the contract of the port's host build; the models behind it (sim.c) are stage 3.
 */
#ifndef LINP_HOST_H
#define LINP_HOST_H

#include <stdint.h>

#include "lin_driver.h"

#include "linp_shared.h"
#include "linp_engine.h"

/* every register the port touches, as a 32-bit word access at its address: a byte or a halfword access does not exist on this bus, and an address the part does not decode stops the run */
uint32_t linp_host_bus_rd32(uint32_t addr);
void linp_host_bus_wr32(uint32_t addr, uint32_t v);
linp_u8 linp_host_irq_save(void);                 /* PRIMASK: set it, return the old value (0 = interrupts were enabled) */
void linp_host_irq_restore(linp_u8 saved);
void linp_host_testpoint(unsigned n);
void linp_host_engine_cmd(void);                  /* LINP_CMD_KICK: the engine's command entry, called inside the critical section of the producer */
void linp_host_engine_enter(void);                /* an interrupt (or the critical section) enters the byte engine */
void linp_host_engine_leave(void);
void linp_host_vreg_access(unsigned slot);       /* the engine's virtual registers or sequences were used: the model counts it when the engine is not running */
int linp_host_instance_ok(unsigned sci);
void linp_host_bind(unsigned sci, lin_state_t *st);
void linp_host_bind_cb(unsigned sci, lin_callback_t cb);
void linp_host_note_event(unsigned sci, unsigned ev);
void linp_host_note_activity(unsigned sci);        /* the CPU side's activity report (LIN_NO_EVENT, no timeout flag): vb_events_t.idle_bytes */
unsigned linp_host_spin_ns(unsigned ns);                /* the HAL polls a register in a bounded wait: this much time passes (the models let a pending flag arrive; the counter reads later) */
unsigned linp_host_fhl(void);                     /* 1: a node woken by a break loses the header that follows (the bench's first-header model) */

/* the port's own entry points the models call: the CPU side's hand-off and tick (the shared linp_cpu.c) ... */
void linp_cpu_handoff(void);
void linp_cpu_tick(void);
void linp_cpu_host_reset(void);

/* ... and the vector entries of the port (src/linp_isr_flexcomm.c, declared in linp_hal_flexcomm.h), which the models reach through a CPU vector table of their own, the way an
   application's vector table names them (INTEGRATION.md section 3). */

#endif /* LINP_HOST_H */
