/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.h - control and inspection of the register-level models (sim.c) for the port's own test programs.
 */
#ifndef SIM_H
#define SIM_H

#include "vbus.h"

typedef struct
{
    vb_time_t xg_latency_ns;       /* from a request line rising to the XGATE thread starting */
    vb_time_t cpu_latency_ns;      /* from SIF to the CPU's hand-off interrupt starting */
    unsigned long phys_bus_hz;     /* the real bus clock; LINP_BUS_HZ is what the software believes */
    int check_ownership;           /* the single-writer check at every XGATE thread boundary */
    unsigned pit_period_pct;       /* the PIT's period as a percentage of what the loaded value says (100: exact): a timer that is not what the software believes */
} sim_config_t;

#define SIM_REG_SBR 0U
#define SIM_REG_CR2 1U
#define SIM_REG_SR1 2U
#define SIM_REG_SR2 3U
#define SIM_REG_ASR1 4U
#define SIM_REG_ACR1 5U
#define SIM_REG_ACR2 6U

/* Call once at the start of main(): hooks the models into the bus (vb_reset() then resets them too). Environment: LINP_SIM_XG_LAT_NS, LINP_SIM_CPU_LAT_NS. */
void sim_install(void);
sim_config_t *sim_config(void);
void sim_set_testpoint(void (*fn)(unsigned n));
void sim_set_xgate_enabled(int on);
void sim_set_addr_skew(unsigned long skew);  /* moves the shared blocks by `skew` bytes for the port's alignment test: with 1 every block is at an odd address and LIN_DRV_Init refuses */
#define SIM_HAS_INJECT_DOMINANT 1                    /* port_bench.c compiles the dominant-level kinds of idle_window_from_transition only against a model that has it (ports/s12-sci has its own) */
void sim_inject_dominant(unsigned sci, unsigned long after_us, unsigned long length_us);   /* a dominant level only this SCI's receiver sees; reported at 10 bit times (break detect) */
void sim_set_xgie(int on);                  /* XGMCTL.XGIE: with 0 the XGATE's interrupts to the CPU are not delivered (the flags stay set) */
void sim_cpu_busy_until(vb_time_t t);       /* the CPU takes no hand-off interrupt before this time (an interrupt of the same level is running) */
void sim_run_xgate_now(void);               /* run every XGATE thread that is requested, now (for a test point) */
unsigned long sim_xgate_runs(unsigned ch);
unsigned long sim_cpu_isr_runs(unsigned ch);
unsigned long sim_unrouted_irqs(void);
unsigned long sim_ownership_checks(void);
unsigned long sim_sci_lost_bytes(unsigned sci);
unsigned long sim_cpu_register_accesses(unsigned sci);
unsigned long sim_sci_regs(unsigned sci, unsigned which);
void sim_force_sci_flags(unsigned sci, unsigned asr1_set);
void sim_unroute(unsigned ch);              /* the interrupt of this XGATE channel stays with the CPU (a missing route: the XGATE thread never runs) */
unsigned long sim_cpu_vector_hits(unsigned ch);   /* how often the channel's own CPU vector was requested because it was not routed to the XGATE */
void sim_cpu_write_xg_field_for_test(unsigned sci);   /* deliberately violates the single-writer rule, to show the checker trips */

#endif /* SIM_H */
