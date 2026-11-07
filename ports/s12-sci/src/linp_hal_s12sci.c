/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_hal_s12sci.c - the register code of the CPU-engine S12 port that is neither the SCI (ports/s12x-xgate/include/linp_sci_v5.h) nor a plain access: the 500 us tick timer,
 * the CPU interrupt level of the LIN vectors, and the doorbell. One function set per part, chosen by LINP_PART_*; the constants (addresses, vectors) are the part table
 * (include/linp_part_*.h). The host tests do not compile this file: tests/ports/s12-sci/sim/ provides the same functions as models.
 *
 * Written from the MC9S12XE reference manual (INT 6, PIT 18) and the MC9S12G reference manual (INT 6, TIM 23); no vendor source.
 */
#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_shared.h"

#include "linp_hal.h"

#if !defined(LINP_HAL_IS_S12SCI)
#error "include path order: ports/s12-sci/include must come before ports/s12x-xgate/include (its linp_hal.h is the XGATE port's)"
#endif

/* Register access of the part's interrupt module and timers: plain volatile accesses on the part; on the host the same words go through the register bus model of tests/ports/s12-sci/sim/,
   which refuses a register the part does not have. A bit set or cleared is one BSET or BCLR instruction on the part (atomic against interrupts), one access to the model. A flag that is
   cleared by writing 1 is written with LINP_WR8, never with a bit operation: a read-modify-write would write back, and so clear, every other flag that is set. */
#if defined(LINP_TARGET_HOST)
#define LINP_RD8(a) linp_host_bus_rd8(a)
#define LINP_WR8(a, v) linp_host_bus_wr8((a), (linp_u8)(v))
#define LINP_BSET8(a, m) linp_host_bus_wr8((a), (linp_u8)(linp_host_bus_rd8(a) | (m)))
#define LINP_BCLR8(a, m) linp_host_bus_wr8((a), (linp_u8)(linp_host_bus_rd8(a) & (0xFFU ^ (m))))
#define LINP_RD16(a) linp_host_bus_rd16(a)
#define LINP_WR16(a, v) linp_host_bus_wr16((a), (linp_u16)(v))
#else
#define LINP_RD8(a) (*(volatile linp_u8 *)(a))
#define LINP_WR8(a, v) (*(volatile linp_u8 *)(a) = (linp_u8)(v))
#define LINP_BSET8(a, m) (*(volatile linp_u8 *)(a) |= (linp_u8)(m))
#define LINP_BCLR8(a, m) (*(volatile linp_u8 *)(a) &= (linp_u8)(0xFFU ^ (m)))
#define LINP_RD16(a) (*(volatile linp_u16 *)(a))
#define LINP_WR16(a, v) (*(volatile linp_u16 *)(a) = (linp_u16)(v))
#endif

#if defined(LINP_PART_XET256)
/* ---- MC9S12XET256 ----------------------------------------------------------------------------------------------------------------------------------------------- */

/* One vector's configuration data register (RM 6.3.2.3, 6.3.2.4): INT_CFADDR holds the upper nibble of the vector address, INT_CFDATA(n) the vector's (address & 0x0F) / 2. RQST (bit 7) 0 = the
   CPU takes it, PRIOLVL[2:0] the level (the CPU takes it only above its processing level, IPL: RM 6.4.2). The caller holds the interrupt mask (the two-step access is not atomic). */
/* the part's registers by name (offsets from the part table's bases; RM 18.3 for the PIT, 23.3.2 for the TIM) */
#define LINP_PITCFLMT (LINP_PIT_BASE + 0x00U)
#define LINP_PITCE (LINP_PIT_BASE + 0x02U)
#define LINP_PITMUX (LINP_PIT_BASE + 0x03U)
#define LINP_PITINTE (LINP_PIT_BASE + 0x04U)
#define LINP_PITTF (LINP_PIT_BASE + 0x05U)                    /* write 1 clears */
#define LINP_PITMTLD0 (LINP_PIT_BASE + 0x06U)
#define LINP_PITLD0H (LINP_PIT_BASE + 0x08U)
#define LINP_PITLD0L (LINP_PIT_BASE + 0x09U)
#define LINP_PITLD1H (LINP_PIT_BASE + 0x0CU)
#define LINP_PITLD1L (LINP_PIT_BASE + 0x0DU)

#define LINP_INT_CFG_WRITE(vec, v)                                                                       \
    {                                                                                                    \
        LINP_WR8(LINP_INT_CFADDR_ADDR, (linp_u8)((vec) & 0xF0U));                                      \
        LINP_WR8(LINP_INT_CFDATA_ADDR + (((vec) & 0x0FU) >> 1), (linp_u8)(v));                         \
    }

void linp_hal_tick_start(linp_u16 load)
{
    /* PIT channel 0 (RM 18.3.0): time-out = (PITMTLD0 + 1) * (PITLD0 + 1) / f_bus with PITMTLD0 = 0; module off while configuring; flag cleared (write 1); interrupt, channel, module on */
    LINP_WR8(LINP_PITCFLMT, 0U);                              /* PITCFLMT: PITE off, flags cleared */
    LINP_WR8(LINP_PITMTLD0, 0U);                              /* PITMTLD0 */
    LINP_WR8(LINP_PITMUX, 0U);                              /* PITMUX: channels 0 and 1 use micro timer 0 */
    LINP_WR8(LINP_PITLD0H, (linp_u8)(load >> 8));            /* PITLD0 high */
    LINP_WR8(LINP_PITLD0L, (linp_u8)(load & 0xFFU));         /* PITLD0 low */
    LINP_WR8(LINP_PITTF, 0x01U);                           /* PITTF: clear a stale flag (write 1) */
    LINP_BSET8(LINP_PITINTE, 0x01U);                          /* PITINTE: channel 0 interrupt */
    LINP_BSET8(LINP_PITCE, 0x01U);                          /* PITCE: channel 0 enable */
#if LINP_RAISED
    /* the doorbell: PIT channel 1 free-runs with a period of 1 us and its interrupt stays disabled; enabling the interrupt while its flag is set requests it at once (RM 18.3.0.5) */
    LINP_WR8(LINP_PITLD1H, 0U);                              /* PITLD1 high */
    LINP_WR8(LINP_PITLD1L, (linp_u8)((LINP_BUS_HZ / 1000000UL) - 1UL));   /* PITLD1 low: (0 + 1) * (LD + 1) / f_bus = 1 us (a bus clock of 256 MHz or more would not fit: the part has 50) */
    LINP_WR8(LINP_PITTF, 0x02U);
    LINP_BSET8(LINP_PITCE, 0x02U);                          /* PITCE: channel 1 enable */
#endif
    LINP_BSET8(LINP_PITCFLMT, 0x80U);                          /* PITCFLMT.PITE: module on */
}

void linp_hal_tick_ack(void)
{
    LINP_WR8(LINP_PITTF, 0x01U);                           /* PITTF: write 1 to clear channel 0's flag (RM 18.3.0.6) */
}

void linp_hal_irq_route_setup(void)
{
    LINP_INT_CFG_WRITE(LINP_TICK_VECTOR, LINP_TICK_IRQ_LEVEL);          /* the tick's vector: handled by the CPU (RQST 0) at this level */
#if LINP_RAISED
    LINP_INT_CFG_WRITE(LINP_DOORBELL_VECTOR, LINP_RTI_IRQ_LEVEL);       /* the doorbell: at the level of the code that calls the core */
#endif
}

void linp_hal_irq_route_sci(linp_u8 ch)
{
    LINP_INT_CFG_WRITE((2U * (linp_u16)ch), LINP_SCI_IRQ_LEVEL);
}

linp_u8 linp_hal_irq_level(linp_u8 sci)
{
    linp_u8 save;
    linp_u8 v;

    LINP_IRQ_SAVE(save);
    LINP_WR8(LINP_INT_CFADDR_ADDR, (linp_u8)(LINP_SCI_VECTOR_OF(sci) & 0xF0U));
    v = (linp_u8)(LINP_RD8(LINP_INT_CFDATA_ADDR + ((LINP_SCI_VECTOR_OF(sci) & 0x0FU) >> 1)) & 0x07U);
    LINP_IRQ_RESTORE(save);
    return v;
}

void linp_hal_doorbell_ring(void)
{
    LINP_BSET8(LINP_PITINTE, 0x02U);                          /* PITINTE: channel 1 interrupt: its flag is set, so it is requested now */
}

void linp_hal_doorbell_ack(void)
{
    LINP_BCLR8(LINP_PITINTE, 0x02U);                           /* interrupt off first (clear bit 1), then the flag (write 1): the next ring is a new request */
    LINP_WR8(LINP_PITTF, 0x02U);
}

#elif defined(LINP_PART_G96)
/* ---- MC9S12G96 -------------------------------------------------------------------------------------------------------------------------------------------------- */
/* No interrupt priority registers (S12SINTV1): nothing to route, the level read-back is 0, there is no doorbell (LINP_RAISED is refused for this part). The tick is an output compare of
   the TIM (the part has no PIT) on channel LINP_TICK_TIM_CH: TCn is advanced by one period from its OWN last value at every interrupt, so the average rate is exact however late an
   interrupt runs; a compare that this leaves in the past would match only a counter wrap (2.73 ms) later, so it is moved on by whole periods, and the ticks that skips are what
   linp_engine_tick counts as merged. The timer module is the application's (TSCR1.TEN, TSCR2 prescaler: TCNT at 24 MHz); this code touches only its own channel's bits. */
#define LINP_TIM_TIOS (LINP_TIM_BASE + 0x00U)
#define LINP_TIM_TIE (LINP_TIM_BASE + 0x0CU)
#define LINP_TIM_TFLG1 (LINP_TIM_BASE + 0x0EU)                /* write 1 clears: never a bit operation */
#define LINP_TIM_OCPD (LINP_TIM_BASE + 0x2CU)
#define LINP_TICK_MASK ((linp_u8)(1U << LINP_TICK_TIM_CH))
#define LINP_TICK_TC (LINP_TIM_BASE + 0x10U + (2U * LINP_TICK_TIM_CH))

void linp_hal_tick_start(linp_u16 load)
{
    (void)load;                                                         /* the period is in TCNT counts, LINP_TCNT_PER_TICK, not bus cycles */
    LINP_BSET8(LINP_TIM_OCPD, LINP_TICK_MASK);                 /* OCPD: the compare does not drive the pin */
    LINP_BSET8(LINP_TIM_TIOS, LINP_TICK_MASK);                 /* TIOS: output compare */
    LINP_WR16(LINP_TICK_TC, (linp_u16)(LINP_RD16(LINP_TCNT_ADDR) + LINP_TCNT_PER_TICK));
    LINP_WR8(LINP_TIM_TFLG1, LINP_TICK_MASK);                  /* TFLG1: clear the flag with a plain store (write 1); a read-modify-write would clear every other pending flag */
    LINP_BSET8(LINP_TIM_TIE, LINP_TICK_MASK);                 /* TIE: the channel's interrupt */
}

void linp_hal_tick_ack(void)
{
    linp_u16 tc;
    linp_u8 n;

    tc = (linp_u16)(LINP_RD16(LINP_TICK_TC) + LINP_TCNT_PER_TICK);
    LINP_WR16(LINP_TICK_TC, tc);                                      /* the compare first, then the flag, so the old compare cannot match again in between */
    LINP_WR8(LINP_TIM_TFLG1, LINP_TICK_MASK);
    for (n = 0U; (n < 5U) && ((linp_u16)(tc - LINP_RD16(LINP_TCNT_ADDR)) >= 0x8000U); n++)   /* the new compare is already behind the counter: this interrupt ran more than a period late (at most five: a stopped counter must not trap this) */
    {
        tc = (linp_u16)(tc + LINP_TCNT_PER_TICK);
        LINP_WR16(LINP_TICK_TC, tc);
        LINP_WR8(LINP_TIM_TFLG1, LINP_TICK_MASK);
    }
}

void linp_hal_irq_route_setup(void)
{
}

void linp_hal_irq_route_sci(linp_u8 ch)
{
    (void)ch;
}

linp_u8 linp_hal_irq_level(linp_u8 sci)
{
    (void)sci;
    return 0U;
}

void linp_hal_doorbell_ring(void)
{
}

void linp_hal_doorbell_ack(void)
{
}
#endif


