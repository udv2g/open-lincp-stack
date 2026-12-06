/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal.h (ports/s12-sci/lite) - the hardware layer of the S12 SCI port's lite build, under the shared name (the engine and the lite adapter include "linp_hal.h";
 * this directory comes first on the include path, before ports/s12-sci/include). It is the S12 SCI port's own layer, linp_hal_s12sciv5.h, used as it is: the S12SCIV5
 * offsets and flags, the register sequences of ports/common/hal/linp_sci_v5.h, the critical section, and on the host the register model of tests/ports/s12-sci/sim/.
 * What this file adds is where a TARGET build gets its addresses (ports/s12-sci/LITE.md section 5):
 *
 *   - it includes the project's derivative.h, which includes the toolchain's header of the part (used in place, never copied into this tree); the project selects
 *     the part there;
 *   - every register the build reaches is named as that header names it: the base of SCIn is the address of the header's SCInBDH, the time stamp is its TCNT, the
 *     tick's registers (src/linp_hal_s12l.c) are its TIOS, TIE, TFLG1, OCPD and TCn;
 *   - an SCI or a TIM channel the selected part does not have stops the build with an #error that names it (LINP_SCI3_ENABLED to LINP_SCI7_ENABLED too: an
 *     instance the build does not serve, refused as missing on the part or as not served);
 *   - the part table of ports/s12-sci/include/linp_part_g96.h stays for the host model; a target build's link map is checked against it (LITE.md section 5).
 */
#ifndef LINP_HAL_H
#define LINP_HAL_H

#include "linp_s12l_config.h"
#include "linp_shared.h"
#include "linp_engine.h"

#define LINP_HAL_IS_S12SCI_LITE 1

#if LINP_SCI_VERSION == 5
#include "linp_hal_s12sciv5.h"
#else
#error "no HAL for this SCI block version (ports/s12-sci/DESIGN.md section 1.4)"
#endif

#if !defined(LINP_TARGET_HOST)
/* ---- the part, by the derivative header's names ---- */
#include "derivative.h"

#if LINP_SCI0_ENABLED && !defined(SCI0BDH)
#error "SCI0 is not on the part that derivative.h selects (its header has no SCI0BDH): clear LINP_SCI0_ENABLED"
#endif
#if LINP_SCI1_ENABLED && !defined(SCI1BDH)
#error "SCI1 is not on the part that derivative.h selects (its header has no SCI1BDH): clear LINP_SCI1_ENABLED"
#endif
#if LINP_SCI2_ENABLED && !defined(SCI2BDH)
#error "SCI2 is not on the part that derivative.h selects (its header has no SCI2BDH): clear LINP_SCI2_ENABLED"
#endif
#if defined(LINP_SCI3_ENABLED)
#if LINP_SCI3_ENABLED
#if !defined(SCI3BDH)
#error "SCI3 is not on the part that derivative.h selects (its header has no SCI3BDH)"
#else
#error "SCI3: the part has it, but this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif
#if defined(LINP_SCI4_ENABLED)
#if LINP_SCI4_ENABLED
#if !defined(SCI4BDH)
#error "SCI4 is not on the part that derivative.h selects (its header has no SCI4BDH)"
#else
#error "SCI4: the part has it, but this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif
#if defined(LINP_SCI5_ENABLED)
#if LINP_SCI5_ENABLED
#if !defined(SCI5BDH)
#error "SCI5 is not on the part that derivative.h selects (its header has no SCI5BDH)"
#else
#error "SCI5: the part has it, but this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif
#if defined(LINP_SCI6_ENABLED)
#if LINP_SCI6_ENABLED
#if !defined(SCI6BDH)
#error "SCI6 is not on the part that derivative.h selects (its header has no SCI6BDH)"
#else
#error "SCI6: the part has it, but this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif
#if defined(LINP_SCI7_ENABLED)
#if LINP_SCI7_ENABLED
#if !defined(SCI7BDH)
#error "SCI7 is not on the part that derivative.h selects (its header has no SCI7BDH)"
#else
#error "SCI7: the part has it, but this build serves SCI0 to SCI2 only (the engine's blocks)"
#endif
#endif
#endif
#if !defined(TCNT) || !defined(TIOS) || !defined(TIE) || !defined(TFLG1) || !defined(OCPD)
#error "the part that derivative.h selects has no TIM with TCNT, TIOS, TIE, TFLG1 and OCPD: the 500 us tick needs one (LINP_TICK_TIM_CH)"
#endif

/* the SCI register blocks: the address of the block's first register as the header places it, naming only the SCIs the build enables (a disabled SCI's
   register is not referenced, so the link map shows exactly the build's SCIs). An SCI number the build does not enable never reaches this macro: the adapter
   refuses it first (linp_lite_blk). Nested #if: the HC12 compiler's preprocessor evaluates both sides of `&&`. */
#undef LINP_SCI_BASE_OF_INSTANCE
#if LINP_SCI0_ENABLED
#if LINP_SCI1_ENABLED
#if LINP_SCI2_ENABLED
#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 0U) ? (linp_u16)&SCI0BDH : (((s) == 1U) ? (linp_u16)&SCI1BDH : (linp_u16)&SCI2BDH))
#else
#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 0U) ? (linp_u16)&SCI0BDH : (linp_u16)&SCI1BDH)
#endif
#else
#if LINP_SCI2_ENABLED
#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 0U) ? (linp_u16)&SCI0BDH : (linp_u16)&SCI2BDH)
#else
#define LINP_SCI_BASE_OF_INSTANCE(s) ((linp_u16)&SCI0BDH)
#endif
#endif
#else
#if LINP_SCI1_ENABLED
#if LINP_SCI2_ENABLED
#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 1U) ? (linp_u16)&SCI1BDH : (linp_u16)&SCI2BDH)
#else
#define LINP_SCI_BASE_OF_INSTANCE(s) ((linp_u16)&SCI1BDH)
#endif
#else
#define LINP_SCI_BASE_OF_INSTANCE(s) ((linp_u16)&SCI2BDH)
#endif
#endif

/* the free-running time stamp: the header's TCNT (at the bus clock, the application's TSCR2 prescaler at 1; LINP_TCNT_PER_TICK in linp_s12l_config.h) */
#undef LINP_TIME16
#define LINP_TIME16() ((linp_u16)TCNT)
#endif /* !LINP_TARGET_HOST */

/* the tick (src/linp_hal_s12l.c on the part; the register model's on the host): started at every accepted init unless it runs, acknowledged by the tick routine */
void linp_hal_tick_start(linp_u16 load);
void linp_hal_tick_ack(void);

#endif /* LINP_HAL_H */
