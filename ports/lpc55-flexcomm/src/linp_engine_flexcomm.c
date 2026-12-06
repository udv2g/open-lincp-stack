/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_engine_flexcomm.c - the byte engine of ports/common/engine/src/linp_engine.c, compiled for the CPU (LINP_ENGINE_ON_XGATE 0: ordinary code, called from the LIN and tick interrupts
 * and from the command producer's critical section) with this port's HAL, which gives it the virtual SCI view of the FLEXCOMM USART (DESIGN.md section 2). The engine itself is not
 * copied or changed: this wrapper only puts the configuration first.
 * Include path: ports/lpc55-flexcomm/include before ports/common/engine/include, and ports/common/engine/src for the file below.
 */
#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#if !defined(LINP_HAL_IS_FLEXCOMM)
#error "include path order: ports/lpc55-flexcomm/include must come first (the linp_hal.h found is another port's, the XGATE port's)"
#endif
#include "linp_engine.c"
