/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Minimal <stdbool.h> for compilers that ship none (CodeWarrior for S12(X) 5.2 has neither stdbool.h nor stdint.h). */
#ifndef LINTOOLS_SHIM_STDBOOL_H
#define LINTOOLS_SHIM_STDBOOL_H
typedef unsigned char bool;
#define true  1
#define false 0
#define __bool_true_false_are_defined 1
#endif
