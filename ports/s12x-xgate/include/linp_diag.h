/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_diag.h - the port's instrumentation, readable from the firmware without the LIN stack (INTEGRATION.md section 6):
 * counters per SCI (framing, overrun, noise, checksum, read-back, break, wake-up, frames), the decision latency that replaces the old engine's
 * 'spin' figure, the XGATE thread run time, a trace ring of engine events and one of the CPU side's hand-offs, with a time source documented below.
 *
 * Time source of the traces: ECT TCNT (16 bit, 24 MHz in a typical build = 41.67 ns, wraps every 2.73 ms) and the low byte of the 500 us tick
 * count; (tick, TCNT) together give an unambiguous time over 128 ms. The console prints entries oldest first; a script converts.
 */
#ifndef LINP_DIAG_H
#define LINP_DIAG_H

#include "linp_shared.h"

/* The engine's counters as the firmware reads them: plain numbers (the shared block keeps the frame totals as two 16-bit halves, linp_u32). brk, rx_ok, tx_ok and dec_n are
   32 bits; every other counter saturates at 65535. */
typedef struct
{
    unsigned long brk;          /* breaks recognised (own included) */
    linp_u16 fe;                /* framing errors */
    linp_u16 ovr;               /* receive overruns */
    linp_u16 nf;                /* noise flags */
    linp_u16 csum;              /* checksum errors */
    linp_u16 rdbk;              /* read-back errors: bit errors and echo mismatches */
    linp_u16 berr;              /* bit-error interrupts (a subset of rdbk plus the ones with nothing in flight) */
    linp_u16 hdr;               /* sync and PID errors */
    linp_u16 shrt;              /* responses cut short by the next break */
    linp_u16 wake;              /* wake-ups seen (pulse, break; the node's own pulse is absorbed) */
    unsigned long rx_ok;        /* frames received without error */
    unsigned long tx_ok;        /* frames transmitted without error */
    linp_u16 evdrop;            /* events that found the ring full */
    linp_u16 stale;             /* decisions that no longer matched */
    unsigned long dec_n;        /* decisions measured */
    linp_u16 dec_last;          /* PID event posted to the decision arriving, TCNT ticks (41.67 ns), last */
    linp_u16 dec_max;           /* the same, largest */
    linp_u16 thr_max;           /* longest XGATE thread run, TCNT ticks */
    linp_u16 orphan;            /* bytes that arrived with no frame at all in progress (not the response bytes of a frame this node ignores) */
} linp_diag_cnt_t;

typedef struct
{
    linp_u8 sci;                /* SCI number the snapshot is of */
    linp_u8 enabled;            /* 0: this SCI is not part of the build (the rest is zero) */
    linp_u8 mode;               /* engine mode, LINP_M_* */
    linp_u8 node_state;         /* the core's lin_node_state_t as the CPU side keeps it */
    linp_u8 epoch;
    linp_u8 xgprio;             /* INT_XGPRIO now: must equal the RTI's level (DESIGN.md 3.7) */
    linp_u8 xgie;               /* XGMCTL.XGIE now: 0 means no XGATE-to-CPU interrupt is delivered (LIN_DRV_Init refuses) */
    linp_u8 shared_even;        /* the shared blocks are at even addresses (0: LIN_DRV_Init refuses: the XGATE would fault) */
    linp_u16 tick;              /* 500 us ticks */
    linp_diag_cnt_t xg;         /* the engine's counters */
    linp_u16 cmd_drop;          /* commands refused: ring full */
    linp_u16 evt_stale;         /* events dropped as stale (older epoch) */
    linp_u16 handoffs;          /* hand-off interrupts served */
    linp_u16 hand_max;          /* most events served in one hand-off */
    linp_u16 tick_replayed;     /* ticks the CPU side ran late and replayed */
    linp_u16 tick_lost;         /* ticks the core's timeouts run slow by: the CPU side's ticks beyond the replay limit plus tick_merged */
    linp_u16 tick_merged;       /* PIT time-outs that merged into one flag because the engine's tick thread started more than a period late (part of tick_lost) */
    linp_u16 lag_max;           /* largest tick backlog seen */
} linp_diag_t;

/* Fill `out` for SCI `sci` (0..2). Returns 0, or 1 when the SCI is not part of the build. Safe from any context. */
unsigned char LINP_DiagGet(unsigned char sci, linp_diag_t *out);
/* Read trace entry `idx` (0 = the oldest kept) of ring `which` (0 = engine, 1 = CPU side); returns the number of valid entries. */
unsigned char LINP_DiagTrace(unsigned char which, unsigned char idx, linp_trace_t *out);
/* Zero the counters kept by the CPU side (the engine's are zeroed by re-initialising the SCI). */
void LINP_DiagClear(unsigned char sci);

#endif /* LINP_DIAG_H */
