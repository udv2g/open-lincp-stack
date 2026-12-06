/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine_s08pa.c - the S08PA SCI port's wrapper of the shared byte engine: the port's configuration, the engine's configuration and the
 * hardware layer first, then the shared source by its base name (docs/PORT-CONTRACT.md P3).
 */
#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S08PA)
#error "include path order: ports/s08pa-sci/include must come first (the linp_hal.h found is another port's)"
#endif

#include "linp_engine.c"
