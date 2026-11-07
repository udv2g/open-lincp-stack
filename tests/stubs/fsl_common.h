/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * fsl_common.h - OUR stand-in, not NXP's. Written from how the BSD code in upstream/mcux-lin_stack uses it:
 * lin_driver.h includes it for the fixed-width integer types and bool, and the core uses DEV_ASSERT and
 * STATUS_SUCCESS. Nothing else of the SDK is needed on a host.
 */
#ifndef FSL_COMMON_H
#define FSL_COMMON_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* DEV_ASSERT is empty by default. With -DLIN_STUB_LIVE_ASSERT=1 it is live: a failed assertion prints and aborts (the bench runs both ways,
   RV-D1-12). Written as a statement, so it needs the declarations above it, like the real one on the S12. */
#ifdef LIN_STUB_LIVE_ASSERT
#include <stdio.h>
#include <stdlib.h>
#define DEV_ASSERT(x)                                                                \
    do                                                                                \
    {                                                                                 \
        if (!(x))                                                                     \
        {                                                                             \
            printf("DEV_ASSERT failed: %s (%s:%d)\n", #x, __FILE__, __LINE__);        \
            fflush(stdout);                                                           \
            abort();                                                                  \
        }                                                                             \
    } while (0)
#else
#define DEV_ASSERT(x) ((void)0)
#endif
#define STATUS_SUCCESS 0
#define MAKE_VERSION(major, minor, bugfix) (((major) << 16) | ((minor) << 8) | (bugfix))

/* lin_driver.h declares tables of the SDK's LPUART types; opaque here and never dereferenced. */
typedef struct lin_stub_lpuart lin_stub_lpuart_t;
typedef lin_stub_lpuart_t LPUART_Type;
typedef int IRQn_Type;
#define FSL_FEATURE_SOC_LPUART_COUNT 1

#endif /* FSL_COMMON_H */
