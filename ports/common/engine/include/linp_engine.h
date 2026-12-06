/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine.h - the three entry points of the byte engine (src/linp_engine.c): XGATE thread bodies, or, in a CPU-engine build (rung 2a), the bodies of
 * the SCI and PIT interrupts. The thread entries that the XGATE vector table names are in src/linp_xgate_threads.c.
 */
#ifndef LINP_ENGINE_H
#define LINP_ENGINE_H

#include "linp_shared.h"

void linp_engine_sci(linp_inst_t *p);      /* one SCI interrupt: serve the flags, advance the frame state machine, ask for the CPU's hand-off when events were posted */
#if LINP_DIRECT_CALL
/* Direct-call mode: a command is this call (`op` LINP_OP_*, `a`, `n` and `d` as in linp_cmd_t; `d` is copied, may be 0), and every event goes to the adapter's
   LINP_DC_DELIVER(p, ev, id, n, data) at the end of the SCI-flag handler that posted it (`n` and `data` are the response for LINP_EV_RX_COMPLETED, 0 otherwise). */
void linp_engine_op(linp_inst_t *p, linp_u8 op, linp_u8 a, linp_u8 n, const linp_u8 *d);
void linp_dc_deliver(linp_inst_t *p, linp_u8 ev, linp_u8 id, linp_u8 n, const linp_u8 *data);      /* the adapter's (linp_adapt_lite.c) */
void linp_adapt_lite_tick(void);           /* the lite adapter's tick: the port's timer interrupt calls it after acknowledging its timer */
#ifndef LINP_DC_DELIVER
#define LINP_DC_DELIVER(p, ev, id, n, data) linp_dc_deliver((p), (ev), (id), (n), (data))
#endif
#else
void linp_engine_cmd(void);                /* the CPU's software trigger: clear it, take the commands of every SCI */
void linp_engine_tick(void);               /* the PIT0 interrupt: acknowledge it, count the tick, ask for the CPU's tick */
#endif

#endif /* LINP_ENGINE_H */
