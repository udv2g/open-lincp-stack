/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_cpu_flexcomm.c - the CPU side of the FLEXCOMM port: the shared CPU side of ports/common/engine/src/linp_cpu.c (the LIN_DRV_* functions, the hand-off, the tick replay, the
 * diagnostics), compiled with this port's configuration and HAL. A wrapper so that the configuration is in force before the shared header's defaults, and nothing is copied.
 * Include path: ports/lpc55-flexcomm/include before ports/common/engine/include, and ports/common/engine/src for the file below.
 */
#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#if !defined(LINP_HAL_IS_FLEXCOMM)
#error "include path order: ports/lpc55-flexcomm/include must come first (the linp_hal.h found is another port's, the XGATE port's)"
#endif
#include "linp_cpu.c"
