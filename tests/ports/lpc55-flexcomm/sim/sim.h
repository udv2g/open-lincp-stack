/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * sim.h (tests/ports/lpc55-flexcomm/sim) - control and inspection of the register-level models (sim.c) for the FLEXCOMM port's test programs. The names are those of
 * tests/ports/s12-sci/sim/sim.h where a model has the same meaning, so that the scenarios of tests/ports/s12x-xgate/c/port_bench.c that do not depend on an S12 SCI run unchanged.
 * An interrupt "channel" here is the number the models count by: 0 to 2 for the interrupt of LIN slot 0 to 2, SIM_CH_TICK for the tick CTIMER's.
 */
#ifndef SIM_H
#define SIM_H

#include <stdint.h>

#include "vbus.h"

#define SIM_CH_TICK 3U

typedef struct
{
    vb_time_t xg_latency_ns;       /* extra latency from a Flexcomm's request line rising to its interrupt starting (the engine's own interrupt) */
    vb_time_t cpu_latency_ns;      /* latency from any request line rising to its interrupt starting */
    vb_time_t doorbell_latency_ns; /* unused: the port has no doorbell (the field keeps the S12 scenarios' source compiling) */
    unsigned long phys_bus_hz;     /* 0: the real function clock follows from the registers and the real clock sources; else the real function clock in Hz, whatever the registers say */
    int check_ownership;           /* the single-writer check at every entry and exit of the engine */
    unsigned pit_period_pct;       /* the tick CTIMER's count rate as a percentage of what the registers say (100: exact): a timer that is not what the software believes */
    /* the readings of the manual that a part settles (DESIGN.md section 11): each is a switch, and the port passes with the one its build is made for */
    unsigned txbrk_reading;        /* O-2: 0 = a break of 13 bit times after TXBRKEN and a dummy character (RM 41.3.2.5), 1 = continuous until TXBRKEN is cleared (RM 41.3.5.1.3) */
    unsigned txbrk_selfclear;      /* reading 0: TXBRKEN clears itself when the break character starts (1), or stays set until the software clears it (0) */
    unsigned break_delim_bits;     /* recessive bit times the transmitter leaves after a break it sent (the delimiter); the default is 1 */
    unsigned break_threshold_bits; /* O-1: dominant bit times that the receiver flags as a break in LIN mode: 11 (RM 41.3.2.5) or 16 (RM 41.3.5.1.4) */
    unsigned break_char;           /* O-1: 1 (the default; observed on a part, no published record) = LIN mode also pushes a 0x00 entry with a framing error for a break, 10.5 bit times into it (the part: by 10.25) and BEFORE the break flag; 0 = no character */
    unsigned break_flag_delay_x10; /* a foreign break's flag follows its character by this many tenths of a bit time (the flag is at 11 bit times and the character at 10.5: 5) */
    unsigned break_flag_mode;      /* the break detector as the software sees it: 0 = RXBRK rises at the flag and falls a bit later (two DELTARXBRK), 1 = the whole break between two reads (DELTARXBRK set, RXBRK 0) */
    unsigned rxlvl_edge;           /* O-3: 1 = the receive-level interrupt comes only when the level increases to the trigger, not while the FIFO stays above it */
    unsigned own_break_early;      /* 1 (default): the receiver reports the node's own break 11 bit times in, as the part would; 0: at its end, where the bench delivers it (for a break the bus loses) */
    unsigned clkunlock_enforced;   /* O-5: 0 = CLKUNLOCK has no effect; 1 = the manual's reading (1 updates, a write to a clock select or divider is lost while it is 0); 2 (the default; observed on a part, no published record) = a write is lost while it is 1 */
    unsigned clkdiv_unstable_reads;/* a divider's UNSTABLE bit reads 1 this many times after a write (0: stable at once); 0xFFFF: never stable */
    unsigned stat_race;            /* 1: when software clears DELTARXBRK in the same pass that read RXBRK as 1, the break ends between the read and the clear (the clear wipes that edge's flag) */
    unsigned rxbrk_at_enable;      /* a line already held dominant when the receiver is enabled: 0 = not seen until it is released; 1 (the default; observed on a part, no published record) = flagged the break
                                      threshold later (the detector counts from the enable: DELTARXBRK, RXBRK = 1), with no start (STAT.START stays clear); 2 = RXBRK reads 1 at once, with no
                                      DELTARXBRK (the detector shows the line's state). In every reading STAT.START is set by a start the receiver sees while it is on (a character, a break the
                                      line enters), never by a line that was already dominant at the enable */
    unsigned ct_match_level;       /* the CTIMER's match as the manual's words allow it to be read: 0 (default) = a match sets its flag once, when the counter reaches the compare; 1 = the flag of a
                                      match whose interrupt is enabled is set again by a clear while the counter still equals the compare (the match condition holds for that whole count) */
    unsigned ct_mr_late_counts;    /* a write to a CTIMER compare register takes effect this many counts later (a synchroniser between the bus and the counter's clock): a compare written within
                                      that many counts ahead of the counter is passed before it takes effect and matches only a counter wrap later (358 s at 12 MHz, not modelled: never); 0 (default) */
    unsigned long fro12_hz;        /* the real 12 MHz FRO (default 12000000) */
    unsigned long main_hz;         /* the real main clock (default 12000000: the reset state) */
} sim_config_t;

#define SIM_REG_SBR 0U             /* the divisor the software programmed: BRGVAL + 1 */
#define SIM_REG_CFG 1U
#define SIM_REG_CTL 2U
#define SIM_REG_STAT 3U
#define SIM_REG_BRG 4U
#define SIM_REG_OSR 5U
#define SIM_REG_FIFOCFG 6U
#define SIM_REG_FIFOSTAT 7U
#define SIM_REG_INTENSET 8U
#define SIM_REG_FIFOINTENSET 9U
#define SIM_REG_FIFOTRIG 10U

/* Call once at the start of main(): hooks the models into the bus (vb_reset() then resets them too). Environment: LINP_SIM_XG_LAT_NS, LINP_SIM_CPU_LAT_NS and one LINP_SIM_<switch> per
   field of the readings above (LINP_SIM_TXBRK_READING, _TXBRK_SELFCLEAR, _BREAK_DELIM_BITS, _BREAK_THRESHOLD_BITS, _BREAK_CHAR, _BREAK_FLAG_MODE, _RXLVL_EDGE, _OWN_BREAK_EARLY, _CLKUNLOCK, _STAT_RACE,
   _RXBRK_AT_ENABLE, _CT_MATCH_LEVEL, _CT_MR_LATE),
   and LINP_SIM_MAIN_HZ and LINP_SIM_PHYS_BUS_HZ. */
void sim_install(void);
sim_config_t *sim_config(void);
void sim_set_testpoint(void (*fn)(unsigned n));

/* the CPU: code that runs until `t` and holds interrupts off. sim_cpu_busy_until: code at the core's own NVIC priority (the application's tick pass: a LIN interrupt at the same priority
   waits). sim_cpu_busy_at_prio: code at another NVIC priority (a request of a numerically lower priority, which is less urgent, waits; a more urgent one is taken). sim_cpu_busy_masked_until: PRIMASK set. */
void sim_cpu_busy_until(vb_time_t t);
void sim_cpu_busy_at_prio(vb_time_t t, unsigned prio);
void sim_cpu_busy_masked_until(vb_time_t t);
void sim_irq_now(void);                      /* take the interrupts that are requested, now, if the CPU would (PRIMASK clear, not inside an interrupt): for a test point */
unsigned long sim_events_in_isr(int ch);     /* core callbacks (events handed to the core) given from the interrupt of channel `ch`; -1: outside any interrupt */
unsigned long sim_cpu_isr_runs(unsigned ch); /* how often the interrupt of a channel ran */
int sim_isr_channel(void);                   /* the channel of the interrupt that is running now, or -1 */
unsigned long sim_cpu_vector_hits(unsigned ch);   /* requests for a channel whose vector is not in the model's CPU table (counted, never served) */
unsigned long sim_unrouted_irqs(void);
void sim_unroute(unsigned ch);               /* the vector of this channel is not in the CPU's vector table (the application did not name the port's routine) */

unsigned long sim_ownership_checks(void);
unsigned long sim_sci_lost_bytes(unsigned hw);          /* entries lost to a full receive FIFO */
unsigned long sim_cpu_register_accesses(unsigned hw);   /* uses of the engine's virtual registers or sequences made outside the engine (must be zero) */
unsigned long sim_sci_regs(unsigned hw, unsigned which);
unsigned long sim_engine_entries_unmasked(void);        /* times the engine was entered from a context another entrant could preempt (must be zero) */
unsigned long sim_tick_hw_merges(void);                 /* tick matches that could not be raised because the flag was still set (the hardware lost one) */
unsigned long sim_tick_timer_hz(void);                  /* the tick CTIMER's real count rate */
void sim_cpu_write_xg_field_for_test(unsigned hw);      /* deliberately violates the single-writer rule, to show the checker trips */

/* what the HAL touched and how it left the part, for the scenarios that look at registers */
unsigned sim_nvic_prio(unsigned irq);                   /* the implemented three bits */
int sim_nvic_enabled(unsigned irq);
uint32_t sim_syscon_peek(uint32_t off);
uint32_t sim_ctimer_peek(uint32_t off);                 /* a register of the tick CTIMER (TC is the counter at this instant) */
uint32_t sim_fc_peek(unsigned hw, uint32_t off);        /* a register of the Flexcomm module of LIN slot `hw`, without the access counting or its side effects (FIFORD does not pop) */
unsigned long sim_fc_rxfifo_max(unsigned hw);           /* the deepest the receive FIFO of the module has been */
unsigned long sim_fc_tx_chars(unsigned hw);             /* characters the transmitter sent (break characters excluded) */
unsigned long sim_fc_tx_breaks(unsigned hw);            /* breaks the transmitter sent that were long enough to be breaks on the bus (the bus's break length) */
unsigned long sim_fc_short_breaks(unsigned hw);         /* dominant stretches the node held that were shorter than a break: not a break on any bus */
unsigned long sim_fc_stray_chars(unsigned hw);          /* characters sent while a break was being held (they would go out after it: a stray byte in the header) */
vb_time_t sim_fc_last_break_len_ns(unsigned hw);        /* how long the last dominant stretch lasted */
unsigned long sim_board_pin_calls(unsigned slot);       /* calls of the test board's pin hook */
unsigned long sim_board_phy_calls(unsigned slot, int on);
void sim_stall_transmitter(unsigned hw, int on);        /* the transmitter of the module of slot `hw` takes no character from its FIFO while stalled (a fault: nothing in the register file says so) */
void sim_hold_dominant(vb_time_t from, vb_time_t to);   /* the bus line is held dominant from `from` to `to`: the receivers see a break state and no characters, whatever is sent meanwhile */
unsigned long sim_stat_race_hits(void);                 /* times the STAT-race injection (sim_config()->stat_race) took a break away between the software's read and its clear */
void sim_fc_noise_next(unsigned hw, unsigned n);        /* the next `n` bytes the module of slot `hw` receives from the bus carry FIFORD.RXNOISE (and set STAT.RXNOISEINT): a noisy line */
void sim_fc_feed(unsigned hw, unsigned n);              /* one entry (0x55) into the receive FIFO now, and while an interrupt serves the module each entry it reads is replaced by a new one, `n` times in
                                                           all: a receiver that keeps up with its reader, the most the interrupt's drain loop can meet */
void sim_fc_fill(unsigned hw, unsigned n);              /* `n` entries (0x55) into the receive FIFO at once: what a held-off interrupt finds */
vb_time_t sim_fc_last_delimiter_ns(unsigned hw);        /* the recessive time between the end of the last break the module sent and the start bit of the character after it (0: none yet) */
vb_time_t sim_ctimer_time_of_count(uint32_t count);     /* the first instant at which the tick CTIMER's counter reaches `count` (ahead of it, at the present rate) */
unsigned long sim_ctimer_missed(void);                  /* compares written too close ahead of the counter (sim_config_t.ct_mr_late_counts) and so missed */
unsigned long sim_ctimer_flag_reasserts(void);          /* flags set again by a clear while the counter still equalled the compare (sim_config_t.ct_match_level) */
unsigned long sim_bus_faults(void);                     /* accesses the models refused (each one also stopped the run: a count for the report) */

#endif /* SIM_H */
