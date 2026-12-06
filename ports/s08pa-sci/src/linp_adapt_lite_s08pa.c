/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_adapt_lite_s08pa.c - the S08PA SCI port's wrapper of the lite adapter (the seam lite_port_*, the events, the tick): the port's configuration, the engine's configuration and the
 * hardware layer first, then the shared source by its base name (docs/PORT-CONTRACT.md P3).
 */
#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S08PA)
#error "include path order: ports/s08pa-sci/include must come first (the linp_hal.h found is another port's)"
#endif

/* The HC08 compiler reports C4000 (condition always true) for the adapter's role test in lite_port_init: in a responder-only build its
   `LINP_ROLE_SET != LINP_ROLES_BOTH` is a constant by design. The message is turned off for this unit only, and only on that compiler. */
#if defined(__HIWARE__)
#pragma MESSAGE DISABLE C4000
#endif

#include "linp_adapt_lite.c"
