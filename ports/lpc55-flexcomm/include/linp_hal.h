/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal.h (ports/lpc55-flexcomm) - the hardware layer of the FLEXCOMM port. It has the SAME NAME as ports/s12x-xgate/include/linp_hal.h on purpose, as ports/s12-sci/include/linp_hal.h
 * has: the shared sources of the byte engine and of the CPU side (ports/common/engine/src/linp_engine.c, linp_cpu.c) include "linp_hal.h", and the build puts THIS directory on the
 * include path and not the XGATE port's, so they get this layer instead. (Both guard with LINP_HAL_H; the wrappers in src/ check LINP_HAL_IS_FLEXCOMM after the include and refuse a
 * build that has the other.) It only gathers the configuration, the shared declarations and the FLEXCOMM view: linp_hal_flexcomm.h.
 */
#ifndef LINP_HAL_H
#define LINP_HAL_H

#include "linp_flexcomm_config.h"
#include "linp_shared.h"
#include "linp_engine.h"

#define LINP_HAL_IS_FLEXCOMM 1

#include "linp_hal_flexcomm.h"

#endif /* LINP_HAL_H */
