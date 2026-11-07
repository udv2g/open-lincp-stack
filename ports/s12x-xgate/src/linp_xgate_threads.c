/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_xgate_threads.c - the XGATE thread entries of the port: what the firmware's XGATE vector table names for the five channels of
 * docs/platforms/s12-s12x.md section 5 (SCI2 0x45, SCI0 0x6B, SCI1 0x6A, PIT0 0x3D, software trigger 0 0x39). Compile it with the XGATE compiler
 * (in the firmware project: the file name ends in .cxgate; see INTEGRATION.md for the two-line wrapper). Each entry is one run-to-completion thread at
 * XGATE priority 1; the data pointer the hardware loads into R1 is not used (the blocks are named objects).
 *
 * The host tests compile this file too, with `interrupt` defined away, and the register-level models call the entries through an XGATE vector table of their
 * own (tests/ports/s12x-xgate/sim/sim.c), as the hardware does: a thread that runs the engine on the wrong block is a test failure, not a link-time surprise.
 */
#include "linp_config.h"
#if defined(LINP_TARGET_S12X)
#pragma CODE_SEG XGATE_CODE            /* placed in RAM_FC by the firmware's linker parameter file; before the prototypes of linp_engine.h, so that they agree */
#endif
#include "linp_shared.h"
#include "linp_engine.h"
#if defined(LINP_TARGET_HOST)
#include "linp_host.h"
#define interrupt                      /* the models call the entries as plain functions */
#endif

#if LINP_SCI0_ENABLED
interrupt void LINP_xg_sci0(int dataptr)
{
    (void)dataptr;
    linp_engine_sci(&linp_sci0);
}
#endif
#if LINP_SCI1_ENABLED
interrupt void LINP_xg_sci1(int dataptr)
{
    (void)dataptr;
    linp_engine_sci(&linp_sci1);
}
#endif
#if LINP_SCI2_ENABLED
interrupt void LINP_xg_sci2(int dataptr)
{
    (void)dataptr;
    linp_engine_sci(&linp_sci2);
}
#endif

interrupt void LINP_xg_cmd(int dataptr)
{
    (void)dataptr;
    linp_engine_cmd();
}

interrupt void LINP_xg_tick(int dataptr)
{
    (void)dataptr;
    linp_engine_tick();
}
