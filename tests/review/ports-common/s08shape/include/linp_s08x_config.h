/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware */
/* Review probe: the configuration an S08PA-shaped port would write from docs/PORT-CONTRACT.md at version 0 alone (section 3 and the README's lite-core line). */
#ifndef LINP_S08X_CONFIG_H
#define LINP_S08X_CONFIG_H
#define LINP_ENGINE_ON_XGATE 0          /* not named by the contract */
#define LINP_DIRECT_CALL 1
#define LINP_ROLE_SET LINP_ROLES_RESPONDER
#define LINP_ONE_INSTANCE 1
#define LINP_COUNTERS 0
#define LINP_SCI0_ENABLED 1
#define LINP_SCI1_ENABLED 0
#define LINP_SCI2_ENABLED 0
#define LINP_BUS_HZ 8000000UL
#define LINP_TRACE_DEPTH 0U
#define LINP_XG_TRACE 0
#endif
