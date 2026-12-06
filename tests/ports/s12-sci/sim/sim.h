/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.h (tests/ports/s12-sci/sim) - control and inspection of the register-level models (sim.c) for the CPU-engine port's own test programs. The names are those of
 * tests/ports/s12x-xgate/sim/sim.h where a model has the same meaning, so that the scenarios of tests/ports/s12x-xgate/c/port_bench.c that do not depend on the XGATE run unchanged.
 */
#ifndef SIM_H
#define SIM_H

#include "vbus.h"

typedef struct
{
    vb_time_t xg_latency_ns;       /* extra latency from an SCI request line rising to its interrupt starting (the engine's own interrupt; the XGATE port's "thread start") */
    vb_time_t cpu_latency_ns;      /* latency from any request line rising to its interrupt starting (the CPU's entry, and a hold-off by an interrupt of the same level that is not modelled) */
    vb_time_t doorbell_latency_ns; /* extra latency of the doorbell interrupt only (a build that raises the LIN level: the core's side is the late one) */
    unsigned long phys_bus_hz;     /* the real bus clock; LINP_BUS_HZ is what the software believes */
    int check_ownership;           /* the single-writer check at every entry and exit of the engine */
    unsigned pit_period_pct;       /* the tick timer's period as a percentage of what the registers say (100: exact): a timer that is not what the software believes */
} sim_config_t;

#define SIM_REG_SBR 0U
#define SIM_REG_CR2 1U
#define SIM_REG_SR1 2U
#define SIM_REG_SR2 3U
#define SIM_REG_ASR1 4U
#define SIM_REG_ACR1 5U
#define SIM_REG_ACR2 6U
#define SIM_REG_CR1 7U
#define SIM_REG_BRK13 8U          /* counts: break characters the SCI sent of 13 bit times, of 14, of another length; bytes sent as 9-bit frames (SCICR1.M) */
#define SIM_REG_BRK14 9U
#define SIM_REG_BRK_OTHER 10U
#define SIM_REG_TX9 11U

/* Call once at the start of main(): hooks the models into the bus (vb_reset() then resets them too). Environment: LINP_SIM_XG_LAT_NS, LINP_SIM_CPU_LAT_NS. */
void sim_install(void);
sim_config_t *sim_config(void);
void sim_set_testpoint(void (*fn)(unsigned n));

/* the CPU: a hold-off by code that runs at `level` until `t` (the application's RTI pass: level 1 on the S12XET256, RTI_ISR_ALLOW_NESTING 1: a request above the level is taken, one at or
   below it waits; on a part without levels the I bit is set and everything waits) */
void sim_cpu_busy_until(vb_time_t t);
void sim_cpu_busy_at_level(vb_time_t t, unsigned level);
void sim_irq_now(void);                      /* take the interrupts that are requested, now, if the CPU would (I bit clear, not inside an interrupt): for a test point */
unsigned long sim_events_in_isr(int ch);     /* core callbacks (events handed to the core) given from the interrupt of channel `ch`; -1: outside any interrupt (the main loop or the bench's RTI) */
unsigned long sim_cpu_isr_runs(unsigned ch);     /* how often the interrupt of a channel (vector / 2) ran */
int sim_isr_channel(void);                   /* the channel of the interrupt that is running now, or -1 */
unsigned sim_isr_level(void);                /* the processing level of what is running: 0 for the main loop */
unsigned long sim_cpu_vector_hits(unsigned ch);   /* requests for a channel whose vector is not in the model's CPU table (counted, never served) */
unsigned long sim_unrouted_irqs(void);
void sim_unroute(unsigned ch);               /* the vector of this channel is not in the CPU's vector table (the firmware did not name the port's routine) */
void sim_route_to_xgate(unsigned ch);        /* a stale route: the interrupt module has RQST set for this vector (an application's XGATE set-up routed it) until the port clears it */
unsigned long sim_xgate_requests(unsigned ch);   /* requests that went to the XGATE (which has nothing for them) */

unsigned long sim_ownership_checks(void);
unsigned long sim_sci_lost_bytes(unsigned sci);
unsigned long sim_cpu_register_accesses(unsigned sci);     /* SCI register accesses made outside the engine (must be zero) */
unsigned long sim_sci_regs(unsigned sci, unsigned which);
void sim_force_sci_flags(unsigned sci, unsigned asr1_set);
void sim_sci_cr1_set_for_test(unsigned sci, unsigned bits); /* SCICR1 |= bits, as an application's write after init (the model does not run loop mode) */
unsigned long sim_engine_entries_unmasked(void);          /* times the engine was entered with the I bit clear (must be zero: nothing else may enter it) */
unsigned long sim_tick_hw_merges(void);                  /* tick timer time-outs that merged into a flag already set (the hardware lost one) */
unsigned long sim_tick_timer_hz(void);                   /* the counter's real rate */
unsigned long sim_bus_reads(unsigned addr);              /* accesses to a register of the part's interrupt module or timers, by address, for the tests that look at what the HAL touched */
unsigned long sim_bus_writes(unsigned addr);
void sim_bus_poke8(unsigned addr, unsigned v);           /* a register of the part's interrupt module or timers, as the application left it (not counted as the port's access) */
unsigned sim_bus_peek8(unsigned addr);
void sim_tim_flag_set(unsigned mask);                    /* G96: a TFLG1 flag of the application's own channel is pending */
unsigned sim_tim_flags(void);
unsigned sim_int_cfdata(unsigned ch);                    /* the interrupt module's configuration byte of a channel (RQST and level); 0 on a part without one */
void sim_cpu_write_xg_field_for_test(unsigned sci);      /* deliberately violates the single-writer rule, to show the checker trips */

#endif /* SIM_H */
