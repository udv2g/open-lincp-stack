/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * fsl_common.h - OUR stand-in for a target build on the SDK's device header (target_build.py puts this directory before tests/stubs/ only then).
 * It is tests/stubs/fsl_common.h with the SDK's IRQn_Type in place of the stub's: the core's lin_driver.h needs the stub's LPUART names (this part has
 * no LPUART, so the SDK's own fsl_common.h does not give them), and a unit that also includes the port's HAL sees the SDK's IRQn_Type.
 */
#ifndef FSL_COMMON_H
#include "fsl_device_registers.h"
#define IRQn_Type linp_stub_irqn_unused_t /* the stub's typedef gets this name; the SDK's IRQn_Type stays */
#include "../../../stubs/fsl_common.h"
#undef IRQn_Type
#endif
