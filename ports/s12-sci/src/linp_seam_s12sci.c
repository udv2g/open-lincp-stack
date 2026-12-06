/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_seam_s12sci.c - LIN_ProcessParity, LIN_MakeChecksumByte, LIN_AutoBaudCapture and the shared blocks of the byte engine: ports/common/engine/src/linp_seam.c and linp_data.c,
 * unchanged, under this port's configuration. The shared blocks (linp_data.c) need no XGATE-visible section in a CPU-engine build, but they keep the section name so that
 * one linker parameter file serves both ports; in a project without SHARED_NEAR_DATA the pragma is harmless (CodeWarrior places an unnamed segment in the default RAM).
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_seam.c"
#include "linp_data.c"
