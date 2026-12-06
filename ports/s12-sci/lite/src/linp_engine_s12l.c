/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine_s12l.c - the S12 SCI lite build's wrapper of the shared byte engine (ports/common/engine/src/linp_engine.c) in direct-call form, both roles, one block per enabled SCI. The configuration, the engine's configuration and the hardware layer first, then the
 * shared source by its base name (docs/PORT-CONTRACT.md P3). Include path: ports/s12-sci/lite/include, ports/s12-sci/include, ports/common/engine/include,
 * ports/common/hal, ports/common/engine/src.
 */
#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S12SCI_LITE)
#error "include path order: ports/s12-sci/lite/include must come first, then ports/s12-sci/include (the linp_hal.h found is not the lite build's)"
#endif

#include "linp_engine.c"
