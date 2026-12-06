/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_adapt_lite_s12sci.c - the one-line wrapper a port has for the lite adapter, here for the S12 SCI port's hardware layer (the first user of the adapter,
 * ports/common/DESIGN.md section 10.4): the configuration first, then the shared source.
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#include "linp_adapt_lite.c"
