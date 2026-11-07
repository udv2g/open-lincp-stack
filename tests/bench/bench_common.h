/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * Common pieces of the bench programs: a scenario table (each scenario runs in its own process, so the core's global
 * state starts clean), CHECK, and helpers to read the virtual bus log.
 */
#ifndef BENCH_COMMON_H
#define BENCH_COMMON_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lin_common_api.h"
#include "lin_app_names.h"
#include "vbus.h"
#include "bench_expect.h"
#include "bench_layout.h"

static int failures;

#define CHECK(cond)                                                          \
    do                                                                       \
    {                                                                        \
        if (!(cond))                                                         \
        {                                                                    \
            printf("FAIL line %d: %s\n", __LINE__, #cond);                   \
            failures++;                                                      \
        }                                                                    \
    } while (0)

#define CHECK_EQ(got, want)                                                                  \
    do                                                                                       \
    {                                                                                        \
        unsigned long g_ = (unsigned long)(got);                                             \
        unsigned long w_ = (unsigned long)(want);                                            \
        if (g_ != w_)                                                                        \
        {                                                                                    \
            printf("FAIL line %d: %s = %lu (0x%lX), expected %lu (0x%lX)\n", __LINE__, #got, g_, g_, w_, w_); \
            failures++;                                                                      \
        }                                                                                    \
    } while (0)

/* flags: SC_XFAIL = expected to fail on track A (a spec requirement the open core does not meet, strict xfail);
          SC_ARGS  = needs command-line parameters, run by the test driver with several values (not in the plain run) */
#define SC_XFAIL 1U
#define SC_ARGS 2U

/* The commander idle-sleep gap (G-9) is closed by patches/0001-commander-no-idle-sleep.patch; the harness defines
   LIN_CORE_PATCH_COMMANDER_NO_IDLE_SLEEP when it applied it. On a stock core the scenario is a strict expected failure. */
#ifdef LIN_CORE_PATCH_COMMANDER_NO_IDLE_SLEEP
#define SC_XFAIL_STOCK 0U
#else
#define SC_XFAIL_STOCK SC_XFAIL
#endif

typedef int (*scenario_fn)(void);
typedef struct
{
    const char *name;
    scenario_fn fn;
    unsigned flags;
} scenario_t;

static int bench_argc;
static char **bench_argv;

/* integer parameter n (argv[2 + n]) or a default */
static long bench_arg(int n, long dflt)
{
    return (bench_argc > 2 + n) ? atol(bench_argv[2 + n]) : dflt;
}

#define MS(x) ((x) * 1000UL)

/* the wire bytes after the PID of frame n on a bus equal 'want' (data + checksum) */
static int frame_is(unsigned bus, unsigned long n, l_u8 id, const l_u8 *want, unsigned nwant)
{
    const vb_frame_t *f = vb_frame(bus, n);
    unsigned i;

    if (f == NULL)
    {
        printf("  bus %u frame %lu does not exist\n", bus, n);
        return 0;
    }
    if (f->id != id)
    {
        printf("  bus %u frame %lu has id %u, expected %u\n", bus, n, (unsigned)f->id, (unsigned)id);
        return 0;
    }
    if (f->nbytes != nwant)
    {
        printf("  bus %u frame %lu (id %u) has %u response bytes, expected %u\n", bus, n, (unsigned)id,
               (unsigned)f->nbytes, nwant);
        return 0;
    }
    for (i = 0U; i < nwant; i++)
    {
        if (f->bytes[i] != want[i])
        {
            printf("  bus %u frame %lu (id %u) byte %u = 0x%02X, expected 0x%02X\n", bus, n, (unsigned)id, i,
                   (unsigned)f->bytes[i], (unsigned)want[i]);
            return 0;
        }
    }
    return 1;
}

static int run_main(int argc, char **argv, const scenario_t *table, unsigned n)
{
    unsigned i;

    (void)bench_arg; /* used only by parameterised scenarios */
    if ((argc == 2) && (strcmp(argv[1], "list") == 0))
    {
        for (i = 0U; i < n; i++)
        {
            printf("%s%s%s\n", table[i].name, (table[i].flags & SC_XFAIL) ? " xfail" : "", (table[i].flags & SC_ARGS) ? " args" : "");
        }
        return 0;
    }
    bench_argc = argc;
    bench_argv = argv;
    if (argc < 2)
    {
        printf("usage: %s list | <scenario> [integer parameters]\n", argv[0]);
        return 2;
    }
    for (i = 0U; i < n; i++)
    {
        if (strcmp(argv[1], table[i].name) == 0)
        {
            (void)table[i].fn();
            if (failures)
            {
                printf("%s: %d check(s) failed\n", table[i].name, failures);
                return 1;
            }
            printf("%s: ok\n", table[i].name);
            return 0;
        }
    }
    printf("unknown scenario %s\n", argv[1]);
    return 2;
}

#endif /* BENCH_COMMON_H */
