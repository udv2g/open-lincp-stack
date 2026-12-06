/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * s08_host.c (tests/ports/s08pa-sci/sim) - the CPU around the S08PA port on the host (s08_host.h), and the functions its hardware layer calls under
 * LINP_TARGET_HOST (linp_host_s08pa.h). Compiled with the port's configuration, so it knows which SCI the build uses and the names of the port's routines.
 */
#include <string.h>

#include "s08pa_model.h"
#include "s08_host.h"
#include "linp_host_s08pa.h"

#include "linp_s08pa_config.h"
#include "linp_config.h"
#include "linp_shared.h"

#if LINP_SCI0_ENABLED
void LINP_isr_sci0(void);
#endif
#if LINP_SCI1_ENABLED
void LINP_isr_sci1(void);
#endif
void LINP_isr_mtim0(void);

static struct
{
    int ibit;
    int in_isr;
    unsigned long runs[S08H_NSRC];
    unsigned long other;
    unsigned long outside;
    unsigned long entry;                 /* s08h_run: bus clocks a request line must be up before its routine is taken */
    unsigned long up[S08H_NSRC];         /* s08h_run: bus clocks each line has been up */
    s08h_hooks_t hooks;
} h;

void s08h_reset(unsigned long bus_hz)
{
    s08h_hooks_t keep = h.hooks;
    unsigned long entry = h.entry;

    memset(&h, 0, sizeof(h));
    h.hooks = keep;
    h.entry = entry;
    s08m_reset(bus_hz, S08M_SDID_PA16);
#if LINP_SCI0_ENABLED
    memset(&linp_sci0, 0, sizeof(linp_sci0));
    linp_sci0.mode = LINP_M_OFF;
#endif
#if LINP_SCI1_ENABLED
    memset(&linp_sci1, 0, sizeof(linp_sci1));
    linp_sci1.mode = LINP_M_OFF;
#endif
}

void s08h_set_hooks(const s08h_hooks_t *hk)
{
    if (hk != 0)
    {
        h.hooks = *hk;
    }
    else
    {
        memset(&h.hooks, 0, sizeof(h.hooks));
    }
}

unsigned s08h_pending(void)
{
    unsigned p = 0U;
    unsigned i;

    if (s08m_mtim_irq())
    {
        p |= 1U << S08H_SRC_MTIM0;
    }
    if (s08m_sci_rx_irq(0U))
    {
        p |= 1U << S08H_SRC_SCI0_RX;
    }
    if (s08m_sci_rx_irq(1U))
    {
        p |= 1U << S08H_SRC_SCI1_RX;
    }
    for (i = 0U; i < S08M_NSCI; i++)
    {
        if (s08m_sci_err_irq(i) || s08m_sci_tx_irq(i))
        {
            h.other++;
        }
    }
    return p;
}

unsigned long s08h_other_requests(void)
{
    return h.other;
}

int s08h_can_take(void)
{
    return !h.ibit && !h.in_isr;
}

void s08h_take(unsigned src)
{
    h.in_isr = 1;
    h.ibit = 1;
    h.runs[src % S08H_NSRC]++;
    switch (src)
    {
        case S08H_SRC_MTIM0:
            LINP_isr_mtim0();
            break;
#if LINP_SCI0_ENABLED
        case S08H_SRC_SCI0_RX:
            LINP_isr_sci0();
            break;
#endif
#if LINP_SCI1_ENABLED
        case S08H_SRC_SCI1_RX:
            LINP_isr_sci1();
            break;
#endif
        default:
            break;                                         /* a vector the application's table does not give the port: nothing runs (a request that stays) */
    }
    h.in_isr = 0;
    h.ibit = 0;                                            /* RTI restores the CCR of the interrupted code: I clear */
}

unsigned s08h_dispatch(void)
{
    unsigned n = 0U;
    unsigned p;
    unsigned src;

    while (s08h_can_take() && ((p = s08h_pending()) != 0U) && (n < 64U))
    {
        for (src = 0U; src < S08H_NSRC; src++)
        {
            if ((p & (1U << src)) != 0U)
            {
                break;
            }
        }
        if (((src == S08H_SRC_SCI0_RX) && !LINP_SCI0_ENABLED) || ((src == S08H_SRC_SCI1_RX) && !LINP_SCI1_ENABLED))
        {
            break;                                         /* the other SCI's line: not the port's */
        }
        s08h_take(src);
        n++;
    }
    return n;
}

void s08h_set_entry_cycles(unsigned long cycles)
{
    h.entry = cycles;
}

void s08h_run(unsigned long cycles)
{
    unsigned src;
    unsigned p;

    while (cycles-- > 0UL)
    {
        s08m_run(1UL);
        p = s08h_pending();
        for (src = 0U; src < S08H_NSRC; src++)
        {
            h.up[src] = ((p & (1U << src)) != 0U) ? (h.up[src] + 1UL) : 0UL;
        }
        if (!s08h_can_take())
        {
            continue;
        }
        for (src = 0U; src < S08H_NSRC; src++)
        {
            if (((p & (1U << src)) != 0U) && (h.up[src] > h.entry) &&
                !(((src == S08H_SRC_SCI0_RX) && !LINP_SCI0_ENABLED) || ((src == S08H_SRC_SCI1_RX) && !LINP_SCI1_ENABLED)))
            {
                h.up[src] = 0UL;
                s08h_take(src);
                break;
            }
        }
    }
}

unsigned long s08h_runs(unsigned src)
{
    return h.runs[src % S08H_NSRC];
}

int s08h_in_isr(void)
{
    return h.in_isr;
}

int s08h_ibit(void)
{
    return h.ibit;
}

unsigned long s08h_accesses_outside_isr(void)
{
    return h.outside;
}

static int sci_reg(unsigned addr, unsigned *sci, unsigned *off)
{
    if ((addr >= S08M_SCI0_BASE) && (addr < S08M_SCI0_BASE + 8U))
    {
        *sci = 0U;
        *off = addr - S08M_SCI0_BASE;
        return 1;
    }
    if ((addr >= S08M_SCI1_BASE) && (addr < S08M_SCI1_BASE + 8U))
    {
        *sci = 1U;
        *off = addr - S08M_SCI1_BASE;
        return 1;
    }
    return 0;
}

/* ---- the hardware layer's functions ---- */
unsigned char linp_host_s08_rd8(unsigned addr)
{
    unsigned sci;
    unsigned off;

    if (h.hooks.sync != 0)
    {
        h.hooks.sync();
    }
    if (sci_reg(addr, &sci, &off) && !h.in_isr)
    {
        h.outside++;
    }
    return (unsigned char)s08m_rd8(addr);
}

void linp_host_s08_wr8(unsigned addr, unsigned v)
{
    unsigned sci;
    unsigned off;
    int is_sci;
    unsigned long ign = 0UL;

    if (h.hooks.sync != 0)
    {
        h.hooks.sync();
    }
    is_sci = sci_reg(addr, &sci, &off);
    if (is_sci && !h.in_isr)
    {
        h.outside++;
    }
    if (is_sci && (off == S08M_SCI_D))
    {
        ign = s08m_tx_writes_ignored(sci);
    }
    s08m_wr8(addr, v);
    if (is_sci && (off == S08M_SCI_D) && (s08m_tx_writes_ignored(sci) == ign) && (h.hooks.on_data_write != 0))
    {
        h.hooks.on_data_write(sci, v & 0xFFU);
    }
    if (h.hooks.kick != 0)
    {
        h.hooks.kick();
    }
}

unsigned char linp_host_s08_irq_save(void)
{
    unsigned char ccr = (unsigned char)(h.ibit ? 0x08U : 0x00U);

    h.ibit = 1;
    return ccr;
}

void linp_host_s08_irq_restore(unsigned char ccr)
{
    if ((ccr & 0x08U) == 0U)
    {
        h.ibit = 0;
        if (h.hooks.kick != 0)
        {
            h.hooks.kick();
        }
    }
}

unsigned linp_host_s08_fhl(void)
{
    return (h.hooks.fhl != 0) ? h.hooks.fhl() : 0U;
}
