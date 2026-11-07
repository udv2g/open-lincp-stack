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
void linp_engine_cmd(void);                /* the CPU's software trigger: clear it, take the commands of every SCI */
void linp_engine_tick(void);               /* the PIT0 interrupt: acknowledge it, count the tick, ask for the CPU's tick */

#endif /* LINP_ENGINE_H */
