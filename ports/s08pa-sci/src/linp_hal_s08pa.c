/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_s08pa.c - the S08PA SCI port's register code outside the engine (DESIGN.md sections 3.6, 4 and 5): MTIM0 as the 500 us tick, the RxD edge poll of the
 * tick, the clock-gate check of lite_port_init, and on the part the critical section of the lite core (the only assembler of the port: TPA, SEI, CLI).
 */
#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S08PA)
#error "include path order: ports/s08pa-sci/include must come first (the linp_hal.h found is another port's)"
#endif

/* MTIM0 counts the bus clock through a prescaler of 2^PS (PS 0 to 8) up to MOD and wraps; one tick is LINP_TICK_US. PS is the smallest that brings the tick's
   cycles to 256 or fewer, MOD the nearest count less one (RM 13.6; DESIGN.md section 4: 8 MHz gives PS 4 and MOD 249, 16 MHz 5 and 249, 20 MHz 6 and 155). */
#define LINP_S08_TICK_CYC ((LINP_BUS_HZ / 1000UL) * LINP_TICK_US / 1000UL)
#if LINP_S08_TICK_CYC <= 256UL
#define LINP_S08_PS 0U
#elif LINP_S08_TICK_CYC <= 512UL
#define LINP_S08_PS 1U
#elif LINP_S08_TICK_CYC <= 1024UL
#define LINP_S08_PS 2U
#elif LINP_S08_TICK_CYC <= 2048UL
#define LINP_S08_PS 3U
#elif LINP_S08_TICK_CYC <= 4096UL
#define LINP_S08_PS 4U
#elif LINP_S08_TICK_CYC <= 8192UL
#define LINP_S08_PS 5U
#elif LINP_S08_TICK_CYC <= 16384UL
#define LINP_S08_PS 6U
#elif LINP_S08_TICK_CYC <= 32768UL
#define LINP_S08_PS 7U
#elif LINP_S08_TICK_CYC <= 65536UL
#define LINP_S08_PS 8U
#else
#error "LINP_TICK_US at LINP_BUS_HZ is longer than MTIM0 can count"
#endif
#define LINP_S08_MOD_PLUS1 ((LINP_S08_TICK_CYC + (1UL << LINP_S08_PS) / 2UL) >> LINP_S08_PS)
#define LINP_S08_MOD (LINP_S08_MOD_PLUS1 - 1UL)
#define LINP_S08_TICK_ERR ((LINP_S08_TICK_CYC > (LINP_S08_MOD_PLUS1 << LINP_S08_PS)) ? (LINP_S08_TICK_CYC - (LINP_S08_MOD_PLUS1 << LINP_S08_PS)) \
                                                                                : ((LINP_S08_MOD_PLUS1 << LINP_S08_PS) - LINP_S08_TICK_CYC))
/* the tick within 0.5 % (the core's timeouts are counted in it) and a modulo MTIM0 has */
typedef char linp_s08_chk_tick[((LINP_S08_TICK_ERR * 200UL) <= LINP_S08_TICK_CYC) && (LINP_S08_MOD_PLUS1 >= 2UL) && (LINP_S08_MOD_PLUS1 <= 256UL) ? 1 : -1];

/* Our own table (DESIGN.md section 2, the host model's) is not checked against the part's header here: the toolchain's MC9S08PA16 header places each
   register as an object (`@` an address), and the HC08 compiler does not take such an object's address as a constant (C1096). A build's link map lists
   those objects at their addresses, and that is where the two are compared (INTEGRATION.md section 6). */

void linp_hal_tick_start(void)
{
    LINP_S08_WR(LINP_S08_R_MTIM_SC, LINP_S08_MTIM_SC_TSTP);              /* stopped, TOIE off */
    LINP_S08_WR(LINP_S08_R_MTIM_CLK, LINP_S08_PS);                       /* CLKS 00: the bus clock */
    LINP_S08_WR(LINP_S08_R_MTIM_MOD, LINP_S08_MOD);                      /* clears the count and TOF (RM 13.6.4) */
    LINP_S08_WR(LINP_S08_R_MTIM_SC, LINP_S08_MTIM_SC_TOIE);              /* counting; TOF is 0 here, as the RM asks before TOIE is set */
}

void linp_hal_tick_ack(void)
{
    (void)LINP_S08_RD(LINP_S08_R_MTIM_SC);                               /* with TOF set: the first step of the clear */
    LINP_S08_WR(LINP_S08_R_MTIM_SC, LINP_S08_MTIM_SC_TOIE);              /* TOF written 0: the second; TOIE stays on, TSTP 0 */
}

unsigned char linp_hal_edge_take(unsigned char mode)
{
    unsigned s2;

    s2 = (unsigned)LINP_S08_RD(LINP_S08_R_S2);
    if ((s2 & LINP_S08_S2_RXEDGIF) == 0U)
    {
        return 0U;
    }
    LINP_S08_WR(LINP_S08_R_S2, LINP_S08_S2_RXEDGIF | LINP_S08_S2_BRK13 | (((mode == LINP_M_IDLE) || (mode == LINP_M_WK)) ? LINP_S08_S2_LBKDE : 0U) |
                                                  (s2 & LINP_S08_S2_RXINV));
    return 1U;
}

unsigned char linp_hal_init_refused(void)
{
    if (((unsigned)LINP_S08_RD(LINP_S08_R_SCG_C1) & LINP_S08_SCG_C1_MTIM0) == 0U)
    {
        return 1U;                                                       /* MTIM0's clock is gated off: the application's choice, never undone here */
    }
    if (((unsigned)LINP_S08_RD(LINP_S08_R_SCG_C3) & LINP_S08_SCG_C3_SCI) == 0U)
    {
        return 1U;
    }
    return 0U;
}

#if !defined(LINP_TARGET_HOST)
unsigned char linp_hal_irq_save(void)
{
    unsigned char ccr;

    __asm TPA;
    __asm STA ccr;
    __asm SEI;
    return ccr;
}

void linp_hal_irq_restore(unsigned char ccr)
{
    if ((ccr & 0x08U) == 0U)                                             /* the I bit (CCR bit 3) was clear when the section was entered */
    {
        __asm CLI;
    }
}
#endif
