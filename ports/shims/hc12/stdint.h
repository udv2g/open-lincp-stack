/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Minimal <stdint.h> for a 16-bit-int target (HC12: char 8, short/int 16, long 32). */
#ifndef LINTOOLS_SHIM_STDINT_H
#define LINTOOLS_SHIM_STDINT_H
typedef signed char    int8_t;
typedef unsigned char  uint8_t;
typedef short          int16_t;
typedef unsigned short uint16_t;
typedef long           int32_t;
typedef unsigned long  uint32_t;
#endif
