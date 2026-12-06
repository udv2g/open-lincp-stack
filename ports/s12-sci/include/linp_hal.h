/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal.h (ports/s12-sci) - the hardware layer of the CPU-engine S12 port. It has the SAME NAME as ports/s12x-xgate/include/linp_hal.h on purpose: the shared sources of the
 * byte engine and of the CPU side (ports/common/engine/src/linp_engine.c, linp_cpu.c) include "linp_hal.h", and the build puts THIS directory on the include
 * path and not the XGATE port's, so they get this layer instead. (Both guard with LINP_HAL_H; the wrappers in src/ check LINP_HAL_IS_S12SCI after the include and refuse a build that has the other.)
 * It only selects the HAL of the SCI block version: linp_hal_s12sci<version>.h, which in turn selects the part (linp_part_*.h). A new SCI version is a new such file and a new
 * register model for the host tests (tests/ports/s12-sci/sim/), nothing else: ports/s12-sci/DESIGN.md section 1.4.
 */
#ifndef LINP_HAL_H
#define LINP_HAL_H

#include "linp_s12sci_config.h"
#include "linp_shared.h"
#include "linp_engine.h"

#define LINP_HAL_IS_S12SCI 1

#if LINP_SCI_VERSION == 5
#include "linp_hal_s12sciv5.h"
#else
#error "no HAL for this SCI block version: write ports/s12-sci/include/linp_hal_s12sci<version>.h (DESIGN.md section 1.4)"
#endif

#endif /* LINP_HAL_H */
