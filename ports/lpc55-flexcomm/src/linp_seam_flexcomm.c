/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_seam_flexcomm.c - LIN_ProcessParity, LIN_MakeChecksumByte, LIN_AutoBaudCapture and the shared blocks of the byte engine: ports/common/engine/src/linp_seam.c and linp_data.c,
 * unchanged, under this port's configuration. The shared blocks need no section of their own in a CPU-engine build (the XGATE-visible section is named only when the engine runs on
 * the XGATE), so a linker script for the part needs no special placement for them.
 */
#include "linp_flexcomm_config.h"
#include "linp_config.h"
#include "linp_seam.c"
#include "linp_data.c"
