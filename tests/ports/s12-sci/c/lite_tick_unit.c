/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_tick_unit.c - the S12 SCI port's lite build's tick timer (ports/s12-sci/lite/src/linp_hal_s12l.c, linp_hal_tick_start and linp_hal_tick_ack) against a
 * register model of the MC9S12G96's TIM written here: TIOS, TCNT (set by the test), TIE, TFLG1 (write 1 to clear), TC0 to TC7 and OCPD at the part table's
 * addresses (ports/s12-sci/include/linp_part_g96.h, TIM base 0x40). The application owns the module and channels 1 and 6; the port owns channel 0.
 * Checks, against ports/s12-sci/LITE.md section 4:
 *   - the start sets the channel's TIOS, OCPD and TIE bits and nothing else, and the first compare is one period (12000 counts) ahead of TCNT;
 *   - a start while the tick runs (the second interface's init) leaves the compare and its phase alone;
 *   - an acknowledge moves the compare on by one period from its own last value and clears only the channel's flag (another channel's pending flag stays);
 *   - an acknowledge more than a period late moves the compare on by whole periods until it is ahead of TCNT again.
 * Built by tests/ports/s12-sci/sci_lite_tests.py LiteTickTimerUnit; exit status 0 = every check holds.
 */
#include <stdio.h>

#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"

void linp_hal_tick_start(linp_u16 load);
void linp_hal_tick_ack(void);

static int fails;
#define CHECK(c) ((c) ? (void)0 : (void)(fails++, printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c)))

static unsigned tios, tie, tflg1, ocpd, tcnt;
static unsigned tc[8];
static unsigned flag_writes;

linp_u8 linp_host_bus_rd8(unsigned addr)
{
    switch (addr)
    {
        case 0x40U: return (linp_u8)tios;
        case 0x44U: return (linp_u8)(tcnt >> 8);
        case 0x45U: return (linp_u8)(tcnt & 0xFFU);
        case 0x4CU: return (linp_u8)tie;
        case 0x4EU: return (linp_u8)tflg1;
        case 0x6CU: return (linp_u8)ocpd;
        default: break;
    }
    if ((addr >= 0x50U) && (addr <= 0x5FU))
    {
        unsigned v = tc[(addr - 0x50U) / 2U];
        return (linp_u8)(((addr & 1U) == 0U) ? (v >> 8) : (v & 0xFFU));
    }
    printf("FAIL: read of 0x%02X, not a TIM register\n", addr);
    fails++;
    return 0U;
}

void linp_host_bus_wr8(unsigned addr, linp_u8 v)
{
    switch (addr)
    {
        case 0x40U: tios = v; return;
        case 0x4CU: tie = v; return;
        case 0x4EU: tflg1 &= ~(unsigned)v; flag_writes++; return;          /* write 1 to clear */
        case 0x6CU: ocpd = v; return;
        default: break;
    }
    printf("FAIL: write of 0x%02X to 0x%02X, not a TIM register the port may write\n", (unsigned)v, addr);
    fails++;
}

linp_u16 linp_host_bus_rd16(unsigned addr)
{
    return (linp_u16)(((unsigned)linp_host_bus_rd8(addr) << 8) | linp_host_bus_rd8(addr + 1U));
}

void linp_host_bus_wr16(unsigned addr, linp_u16 v)
{
    if ((addr >= 0x50U) && (addr <= 0x5EU) && ((addr & 1U) == 0U))
    {
        tc[(addr - 0x50U) / 2U] = v;
        return;
    }
    printf("FAIL: 16-bit write of 0x%04X to 0x%02X, not a compare register\n", (unsigned)v, addr);
    fails++;
}

static unsigned ahead(void)                       /* counts from TCNT to the compare, modulo the 16-bit counter */
{
    return (tc[LINP_TICK_TIM_CH] - tcnt) & 0xFFFFU;
}

int main(void)
{
    unsigned m = 1U << LINP_TICK_TIM_CH, first;

    /* the application's channels 1 and 6: output compares, interrupts on, pins disconnected; channel 6's flag waits for its interrupt */
    tios = 0x42U;
    tie = 0x42U;
    ocpd = 0x42U;
    tflg1 = 0x40U;
    tc[1] = 0x1111U;
    tc[6] = 0x6666U;
    tcnt = 0xF000U;                               /* near the wrap: the compare's sum wraps too */

    /* the first accepted init starts the tick */
    linp_hal_tick_start(0U);
    CHECK(tios == (0x42U | m));
    CHECK(ocpd == (0x42U | m));                   /* the compare does not drive its pin */
    CHECK(tie == (0x42U | m));
    CHECK(ahead() == (unsigned)LINP_TCNT_PER_TICK);   /* one period ahead: 500 us at 24 MHz */
    CHECK((tflg1 & 0x40U) != 0U);
    CHECK(tc[1] == 0x1111U && tc[6] == 0x6666U);
    first = tc[LINP_TICK_TIM_CH];

    /* the second interface's init, 3000 counts later: the tick runs, its compare and phase stay */
    tcnt = (tcnt + 3000U) & 0xFFFFU;
    linp_hal_tick_start(0U);
    CHECK(tc[LINP_TICK_TIM_CH] == first);
    CHECK(tios == (0x42U | m) && tie == (0x42U | m) && ocpd == (0x42U | m));

    /* the compare matches; the interrupt runs 40 counts later and acknowledges */
    tcnt = (first + 40U) & 0xFFFFU;
    tflg1 |= m;
    linp_hal_tick_ack();
    CHECK(tc[LINP_TICK_TIM_CH] == ((first + LINP_TCNT_PER_TICK) & 0xFFFFU));   /* from its own last value, not from TCNT */
    CHECK((tflg1 & m) == 0U);
    CHECK((tflg1 & 0x40U) != 0U);                 /* channel 6's pending flag is still pending */

    /* an interrupt held off for three and a half periods: the compare is moved on by whole periods until it is ahead of TCNT */
    first = tc[LINP_TICK_TIM_CH];
    tcnt = (first + 3U * LINP_TCNT_PER_TICK + LINP_TCNT_PER_TICK / 2U) & 0xFFFFU;
    tflg1 |= m;
    linp_hal_tick_ack();
    CHECK(ahead() > 0U && ahead() <= (unsigned)LINP_TCNT_PER_TICK);
    CHECK(((tc[LINP_TICK_TIM_CH] - first) & 0xFFFFU) == (4U * LINP_TCNT_PER_TICK) % 0x10000U);
    CHECK((tflg1 & m) == 0U);
    CHECK((tflg1 & 0x40U) != 0U);

    printf("%d failure(s)\n", fails);
    return fails ? 1 : 0;
}
