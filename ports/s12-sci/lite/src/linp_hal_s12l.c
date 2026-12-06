/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_s12l.c - the S12 SCI lite build's register code that is not the SCI's: the 500 us tick, an output compare of the MC9S12G96's TIM on channel LINP_TICK_TIM_CH
 * (the part has no PIT). The same sequence as the open-core build's (ports/s12-sci/src/linp_hal_s12sci.c, ports/s12-sci/DESIGN.md section 6), with every register
 * named as the project's derivative header names it (TIOS, TIE, TFLG1, OCPD, TCNT, TCn). On the host the same code runs over the register model's bus
 * (tests/ports/s12-sci/sim/), at the part table's addresses.
 *
 * TCn is advanced by one period from its OWN last value at every interrupt, so the average rate is exact however late an interrupt runs; a compare that this leaves
 * in the past would match only a counter wrap (2.73 ms) later, so it is moved on by whole periods (at most five). TFLG1 clears by writing 1: the flag is cleared with a
 * plain store of its own bit, never a read-modify-write. The timer module (TSCR1.TEN, the TSCR2 prescaler: TCNT at 24 MHz) is the application's; this code touches
 * only its own channel's bits.
 */
#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S12SCI_LITE)
#error "include path order: ports/s12-sci/lite/include must come first, then ports/s12-sci/include (the linp_hal.h found is not the lite build's)"
#endif

/* Register access by name. On the part, the name is the derivative header's (an lvalue it places); on the host, the same register of the S12 SCI register model's bus
   (tests/ports/s12-sci/sim/), at the part table's address (ports/s12-sci/include/linp_part_g96.h), which the model refuses if the part has no such register. */
#if !defined(LINP_TARGET_HOST)
#define LINP_S12L_RD8(r) ((linp_u8)(r))
#define LINP_S12L_WR8(r, v) ((r) = (linp_u8)(v))
#define LINP_S12L_SET8(r, m) ((r) |= (linp_u8)(m))
#define LINP_S12L_RD16(r) ((linp_u16)(r))
#define LINP_S12L_WR16(r, v) ((r) = (linp_u16)(v))
/* the tick channel's compare register, by the header's name */
#if LINP_TICK_TIM_CH == 0U
#define LINP_S12L_TC TC0
#elif LINP_TICK_TIM_CH == 1U
#define LINP_S12L_TC TC1
#elif LINP_TICK_TIM_CH == 2U
#define LINP_S12L_TC TC2
#elif LINP_TICK_TIM_CH == 3U
#define LINP_S12L_TC TC3
#elif LINP_TICK_TIM_CH == 4U
#define LINP_S12L_TC TC4
#elif LINP_TICK_TIM_CH == 5U
#define LINP_S12L_TC TC5
#elif LINP_TICK_TIM_CH == 6U
#define LINP_S12L_TC TC6
#elif LINP_TICK_TIM_CH == 7U
#define LINP_S12L_TC TC7
#else
#error "LINP_TICK_TIM_CH is a TIM channel, 0 to 7"
#endif
#if (LINP_TICK_TIM_CH == 0U && !defined(TC0)) || (LINP_TICK_TIM_CH == 1U && !defined(TC1)) || (LINP_TICK_TIM_CH == 2U && !defined(TC2)) || \
    (LINP_TICK_TIM_CH == 3U && !defined(TC3)) || (LINP_TICK_TIM_CH == 4U && !defined(TC4)) || (LINP_TICK_TIM_CH == 5U && !defined(TC5)) || \
    (LINP_TICK_TIM_CH == 6U && !defined(TC6)) || (LINP_TICK_TIM_CH == 7U && !defined(TC7))
#error "the TIM channel LINP_TICK_TIM_CH is not on the part that derivative.h selects (its header has no TCn of that channel)"
#endif
/* The part table of the host model (include/linp_part_g96.h) is checked against the header's placement in the link map, not here: the HC12 compiler does not
   take a placed register's address as a constant expression (C1096 on a compile-time comparison), as the HC08 compiler does not either. */
#else
#define LINP_S12L_A_TIOS (LINP_TIM_BASE + 0x00U)
#define LINP_S12L_A_TCNT LINP_TCNT_ADDR
#define LINP_S12L_A_TIE (LINP_TIM_BASE + 0x0CU)
#define LINP_S12L_A_TFLG1 (LINP_TIM_BASE + 0x0EU)
#define LINP_S12L_A_OCPD (LINP_TIM_BASE + 0x2CU)
#define LINP_S12L_A_LINP_S12L_TC (LINP_TIM_BASE + 0x10U + (2U * LINP_TICK_TIM_CH))
#define LINP_S12L_RD8(r) linp_host_bus_rd8(LINP_S12L_A_##r)
#define LINP_S12L_WR8(r, v) linp_host_bus_wr8(LINP_S12L_A_##r, (linp_u8)(v))
#define LINP_S12L_SET8(r, m) linp_host_bus_wr8(LINP_S12L_A_##r, (linp_u8)(linp_host_bus_rd8(LINP_S12L_A_##r) | (m)))
#define LINP_S12L_RD16(r) linp_host_bus_rd16(LINP_S12L_A_##r)
#define LINP_S12L_WR16(r, v) linp_host_bus_wr16(LINP_S12L_A_##r, (linp_u16)(v))
#endif

#define LINP_S12L_TICK_MASK ((linp_u8)(1U << LINP_TICK_TIM_CH))

/* Start the tick unless it runs (its interrupt is enabled): every accepted init calls this, so a tick that a reset of the timer stopped is started again, and a running
   one keeps its phase. */
void linp_hal_tick_start(linp_u16 load)
{
    (void)load;                                                  /* the period is in TCNT counts, LINP_TCNT_PER_TICK */
    if ((LINP_S12L_RD8(TIE) & LINP_S12L_TICK_MASK) != 0U)
    {
        return;
    }
    LINP_S12L_SET8(OCPD, LINP_S12L_TICK_MASK);                   /* the compare does not drive the pin */
    LINP_S12L_SET8(TIOS, LINP_S12L_TICK_MASK);                   /* output compare */
    LINP_S12L_WR16(LINP_S12L_TC, (linp_u16)(LINP_S12L_RD16(TCNT) + LINP_TCNT_PER_TICK));
    LINP_S12L_WR8(TFLG1, LINP_S12L_TICK_MASK);                   /* a plain store of the channel's bit: write 1 clears it, the other flags stay */
    LINP_S12L_SET8(TIE, LINP_S12L_TICK_MASK);                    /* the channel's interrupt */
}

void linp_hal_tick_ack(void)
{
    linp_u16 tc;
    linp_u8 n;

    tc = (linp_u16)(LINP_S12L_RD16(LINP_S12L_TC) + LINP_TCNT_PER_TICK);
    LINP_S12L_WR16(LINP_S12L_TC, tc);                            /* the compare first, then the flag, so the old compare cannot match again in between */
    LINP_S12L_WR8(TFLG1, LINP_S12L_TICK_MASK);
    for (n = 0U; (n < 5U) && ((linp_u16)(tc - LINP_S12L_RD16(TCNT)) >= 0x8000U); n++)   /* the new compare is behind the counter: the interrupt ran more than a period late */
    {
        tc = (linp_u16)(tc + LINP_TCNT_PER_TICK);
        LINP_S12L_WR16(LINP_S12L_TC, tc);
        LINP_S12L_WR8(TFLG1, LINP_S12L_TICK_MASK);
    }
}
