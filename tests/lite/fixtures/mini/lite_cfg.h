/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_cfg.h - HAND-WRITTEN fixture for the core's unit test (tests/lite/core_unit.c): the shape of what the generator emits for core.kind = "lite"
 * (lite/DESIGN.md section 2), for one commander (LI0) and one responder (LI1) with a handful of frames. Ours; not generated.
 */
#ifndef LITE_CFG_H
#define LITE_CFG_H

#include "lite_core.h"

#define LITE_NIFC 2U
#define LITE_NCMD 1U
#define LITE_NRSP 1U
#define LITE_TMO_HDR 6U              /* the count k: floor(T_Header_Maximum / 500 us) + 2, expires at the k-th tick */

extern const lite_ifc_t lite_ifc[LITE_NIFC];
extern const l_u8 lite_tmo_resp[9];
extern const l_u8 lite_tmo_nostart[9];

#endif /* LITE_CFG_H */
