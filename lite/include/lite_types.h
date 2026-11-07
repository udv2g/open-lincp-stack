/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_types.h - the integer types of the lin-cp-lite core and of its application interface (LIN 2.2A 7.2 names).
 * Ours. C90, 16-bit int safe: no <stdint.h>, no <stdbool.h> (spec/lincp-profile.md LP-12.2).
 */
#ifndef LITE_TYPES_H
#define LITE_TYPES_H

typedef unsigned char l_u8;
typedef unsigned short l_u16;
typedef unsigned char l_bool;
typedef unsigned char l_ifc_handle;
typedef unsigned char l_schedule_handle;

#endif /* LITE_TYPES_H */
