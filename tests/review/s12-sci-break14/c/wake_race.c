/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * wake_race.c - the S12 SCI lite build with LINP_BREAK_BITS 14: is the wake-up pulse's byte write (LINP_SCI_SEQ_PUT, four register writes with the alternate
 * registers hidden for the read-modify-write of SCICR1) safe against an interrupt at the node's one level?
 *
 * l_ifc_wake_up() is a main-loop call (lite/include/lite_seam.h rule 3: "Everything the application can call from the main loop is safe ... through
 * lite_cs_enter()/lite_cs_leave()"); lite_core.c calls lite_port_wake_pulse() outside its critical section. The rest of this paragraph describes the code
 * before the fix of this finding: the shared adapter masked interrupts around the WAKEUP operation only when the hardware layer defined LINP_SCI_TX_DONE,
 * which this build does not, and ports/common/hal/linp_sci_v5.h said that nothing else used the SCI's alternate registers while AMAP was 0, because "the
 * engine's own interrupt cannot run inside an engine operation". Since the fix the adapter masks the WAKEUP operation in a 14-bit build too
 * (LINP_LITE_WAKE_MASKED in ports/common/engine/src/linp_adapt_lite.c), and linp_sci_v5.h says so.
 *
 * This program is the port's engine, data and adapter (their one-line wrappers) over a register model of one S12SCIV5 of its own (AMAP selects SCIBDH/BDL/CR1
 * or SCIASR1/ACR1/ACR2 at offsets 0 to 2). It inits SCI0 as a commander, puts it to sleep, then calls lite_port_wake_pulse() as the main loop would. When the
 * pulse's sequence reads SCICR1 (AMAP 0) with interrupts not masked, the model runs what an interrupt at the one level may run on the same SCI: the
 * application's scheduler tick asking for a header (lite_port_header(), which l_sch_tick() calls; the header op's 14-bit break sequence sets AMAP again).
 * Then it checks that the break and bit-error detectors (SCIACR2 BKDFE and BERRM, set by INIT) are still on.
 *
 * Exit 0: the detectors are on (or the pulse's sequence ran with interrupts masked, so no interrupt could come). Exit 1: they were switched off.
 */
#include <stdio.h>
#include <stdlib.h>

#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"
#include "lite_seam.h"

typedef struct
{
    linp_u16 base;
    linp_u8 bdh, bdl, cr1, asr1, acr1, acr2, cr2, sr2, drl;
} reg_t;

static reg_t regs[4];
static unsigned nregs;
static int masked;
static int armed;
static int injected;
static int seen_masked_cr1;

static reg_t *of(linp_u16 base)
{
    unsigned i;

    for (i = 0U; i < nregs; i++)
    {
        if (regs[i].base == base)
        {
            return &regs[i];
        }
    }
    regs[nregs].base = base;
    return &regs[nregs++];
}

static void interrupt(void)
{
    injected = 1;
    printf("interrupt inside the pulse's SCICR1 read-modify-write: the scheduler tick asks for a header (lite_port_header: %u)\n",
           (unsigned)lite_port_header(0U, 0x3CU));
}

linp_u8 linp_host_rd8(linp_u16 base, linp_u8 off)
{
    reg_t *r = of(base);
    int amap = (r->sr2 & 0x80U) != 0U;

    switch (off)
    {
        case 0U: return amap ? r->asr1 : r->bdh;
        case 1U: return amap ? r->acr1 : r->bdl;
        case 2U:
            if (!amap && armed)
            {
                if (masked)
                {
                    seen_masked_cr1 = 1;
                }
                else
                {
                    linp_u8 v = r->cr1;

                    armed = 0;
                    interrupt();                    /* between the read and the write of SCICR1 */
                    return v;
                }
            }
            return amap ? r->acr2 : r->cr1;
        case 3U: return r->cr2;
        case 4U: return 0xC0U;                      /* SCISR1: TDRE and TC, nothing received */
        case 5U: return r->sr2;
        case 7U: return r->drl;
        default: return 0U;
    }
}

void linp_host_wr8(linp_u16 base, linp_u8 off, linp_u8 v)
{
    reg_t *r = of(base);
    int amap = (r->sr2 & 0x80U) != 0U;

    switch (off)
    {
        case 0U: if (amap) { r->asr1 = (linp_u8)(r->asr1 & (linp_u8)~v); } else { r->bdh = v; } break;
        case 1U: if (amap) { r->acr1 = v; } else { r->bdl = v; } break;
        case 2U: if (amap) { r->acr2 = v; } else { r->cr1 = v; } break;
        case 3U: r->cr2 = v; break;
        case 5U: r->sr2 = v; break;
        case 7U: r->drl = v; break;
        default: break;
    }
}

linp_u8 linp_host_irq_save(void)
{
    linp_u8 s = (linp_u8)masked;

    masked = 1;
    return s;
}

void linp_host_irq_restore(linp_u8 saved)
{
    masked = saved;
}

/* the rest of the host layer the build reaches: nothing to model */
linp_u16 linp_host_time16(void) { return 0U; }
void linp_host_testpoint(unsigned n) { (void)n; }
unsigned linp_host_fhl(void) { return 0U; }
void linp_host_engine_enter(void) { }
void linp_host_engine_leave(void) { }
void linp_host_engine_cmd(void) { }
int linp_host_instance_ok(unsigned sci) { (void)sci; return 1; }
void linp_host_note_event(unsigned sci, unsigned ev) { (void)sci; (void)ev; }
void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data) { (void)ifc; (void)ev; (void)id; (void)n; (void)data; }
void lite_timeout_tick(void) { }

int main(void)
{
    reg_t *r;

    if (lite_port_init(0U, 0U, 19200U, LITE_ROLE_COMMANDER) != 0U)
    {
        printf("init refused\n");
        return 2;
    }
    r = &regs[0];
    printf("after init: SCIACR2 %02X (BKDFE bit 0, BERRM bits 2:1)\n", (unsigned)r->acr2);
    if ((r->acr2 & 0x01U) == 0U)
    {
        printf("the model does not see INIT's detectors\n");
        return 2;
    }
    (void)lite_port_sleep(0U);
    armed = 1;
    (void)lite_port_wake_pulse(0U);                 /* the main loop's l_ifc_wake_up() */
    printf("after the pulse: SCIACR2 %02X, SCISR2 %02X, SCICR1 %02X, interrupt %s\n", (unsigned)r->acr2, (unsigned)r->sr2, (unsigned)r->cr1,
           injected ? "came inside the sequence" : (seen_masked_cr1 ? "could not come (masked)" : "did not come"));
    if (!injected && !seen_masked_cr1)
    {
        printf("the pulse's sequence did not read SCICR1 with AMAP 0 (not a 14-bit build?)\n");
        return 2;
    }
    if ((r->acr2 & 0x07U) != 0x01U + (LINP_BERRM << 1))
    {
        printf("FAIL: the break and bit-error detectors were switched off by the main loop's write of SCICR1 landing on SCIACR2\n");
        return 1;
    }
    printf("ok\n");
    return 0;
}
