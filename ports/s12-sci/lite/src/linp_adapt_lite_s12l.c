/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_adapt_lite_s12l.c - the S12 SCI lite build's wrapper of the shared lite adapter (ports/common/engine/src/linp_adapt_lite.c) with LINP_LITE_INTERFACES 2: the lite
 * core's two interfaces on the SCIs their inits name (ports/s12-sci/LITE.md section 3). The configuration, the engine's configuration and the hardware layer first,
 * then the shared source by its base name (docs/PORT-CONTRACT.md P3). Every accepted init starts the 500 us tick unless it runs; a bench whose own timer drives
 * linp_adapt_lite_tick() defines LINP_LITE_TICK_START() empty.
 */
#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S12SCI_LITE)
#error "include path order: ports/s12-sci/lite/include must come first, then ports/s12-sci/include (the linp_hal.h found is not the lite build's)"
#endif

#ifndef LINP_LITE_TICK_START
#define LINP_LITE_TICK_START() linp_hal_tick_start(0U)
#endif

/* The HC12 compiler reports C4001 (condition always false) for three of the adapter's checks that are constants in this build: the role test of
   lite_port_init (both roles, the commander allowed at this bus clock), the hardware refusal and the RxD edge poll of the tick (this build defines
   neither, so the adapter's defaults are 0). The message is turned off for this unit only, and only on that compiler. */
#if defined(__HIWARE__)
#pragma MESSAGE DISABLE C4001
#endif

#include "linp_adapt_lite.c"
