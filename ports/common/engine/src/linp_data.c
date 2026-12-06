/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_data.c - the shared objects of the port (linp_shared.h), in the section the XGATE can reach (RAM at CPU address + 0xC000). No
 * initialisers: linp_setup_once() (linp_cpu.c) clears the blocks and sets their W:INIT fields before any XGATE channel of the port is routed,
 * so nothing depends on the start-up code zeroing this section.
 */
#include "linp_config.h"
#include "linp_shared.h"

#if defined(LINP_TARGET_S12X) && LINP_ENGINE_ON_XGATE
#pragma push
#pragma DATA_SEG SHARED_NEAR_DATA
#endif

#if !LINP_DIRECT_CALL || ((LINP_XG_TRACE != 0) && (LINP_TRACE_DEPTH > 0U))
linp_glob_t linp_glob;
#endif
#if LINP_SCI0_ENABLED
linp_inst_t linp_sci0;
#endif
#if LINP_SCI1_ENABLED
linp_inst_t linp_sci1;
#endif
#if LINP_SCI2_ENABLED
linp_inst_t linp_sci2;
#endif

#if defined(LINP_TARGET_S12X) && LINP_ENGINE_ON_XGATE
#pragma pop
#endif
