/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine_s12sci.c - the byte engine of ports/common/engine/src/linp_engine.c, compiled for the CPU (LINP_ENGINE_ON_XGATE 0: ordinary code, called from the SCI and tick interrupts
 * and from the command producer's critical section) with this port's HAL. The engine itself is not copied or changed: this wrapper only puts the configuration first.
 * Include path: ports/s12-sci/include before ports/common/engine/include, and ports/common/engine/src for the file below.
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#if !defined(LINP_HAL_IS_S12SCI)
#error "include path order: ports/s12-sci/include must come first (the linp_hal.h found is another port's, the XGATE port's)"
#endif
#include "linp_engine.c"
