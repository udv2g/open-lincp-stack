/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_adapt_lite.c - the lite core's port seam (lite/include/lite_seam.h) over the shared byte engine in direct-call mode (ports/common/DESIGN.md section 7,
 * docs/PORT-CONTRACT.md). Compiled through a port's one-line wrapper, after the port's configuration, like the engine. LINP_LITE_INTERFACES is 1 when the build
 * enables one SCI and 2 when it enables more (a port may set it). With LINP_LITE_INTERFACES 1 it has
 * no RAM of its own: the interface is the build's one SCI (ifc 0), the decision state is the engine's `n`, the activity state the engine's `activity`. With
 * LINP_LITE_INTERFACES 2 it serves the lite core's two interfaces (lite_seam.h rule 1) on any SCIs the build enables: each interface's init names its SCI
 * (`hw`), which binds it (two bytes of RAM, `linp_lite_bound`); every operation, event and tick goes to the interface's own block, and an SCI bound to one
 * interface is refused to the other. The port may define LINP_LITE_TICK_START(), called at each accepted init (its tick timer, if not running).
 *
 *   lite_port_*        each operation is one linp_engine_op(); the return value says whether the engine took it (0) or not (non-zero);
 *   linp_dc_deliver()  the engine's events, at the end of each SCI-flag handler, become lite_event(0, ...): the numbers pass unchanged, the id of an event that
 *                      names no frame is LITE_ID_NONE;
 *   linp_adapt_lite_tick()  what the port's timer interrupt calls after acknowledging its timer: the activity event the core needs once per tick that saw a byte
 *                      or an edge (in every mode but sleep), then lite_timeout_tick().
 *
 * The hardware layer may define: LINP_INIT_REFUSED_HW() (non-zero: the hardware cannot be initialised, for example a clock gate), LINP_SCI_EDGE_TAKE(p) (read and clear
 * the RxD edge flag: non-zero if an edge came; for a break detector that hides bytes) and, unless LINP_ONE_INSTANCE, LINP_SCI_BASE_OF_INSTANCE(hw).
 * Restricted C as the engine: unsigned char and unsigned short arithmetic, no division at run time.
 */
#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_engine.h"
#include "lite_seam.h"

#if !LINP_DIRECT_CALL
#error "linp_adapt_lite.c needs LINP_DIRECT_CALL 1: the lite core decides inside the event, which the ring build cannot give it"
#endif
#ifndef LINP_LITE_INTERFACES
#if (LINP_SCI0_ENABLED + LINP_SCI1_ENABLED + LINP_SCI2_ENABLED) > 1
#define LINP_LITE_INTERFACES 2                  /* more than one SCI: each interface binds the SCI its init names */
#else
#define LINP_LITE_INTERFACES 1                  /* one SCI: the adapter as it was, with no RAM of its own */
#endif
#endif
#if (LINP_LITE_INTERFACES != 1) && (LINP_LITE_INTERFACES != 2)
#error "LINP_LITE_INTERFACES is 1 or 2: the lite core has two interfaces"
#endif
#if (LINP_LITE_INTERFACES == 1) && ((LINP_SCI0_ENABLED + LINP_SCI1_ENABLED + LINP_SCI2_ENABLED) != 1)
#error "linp_adapt_lite.c serves one interface: enable exactly one LINP_SCIn"
#endif
#if (LINP_LITE_INTERFACES == 2) && LINP_ONE_INSTANCE
#error "LINP_LITE_INTERFACES 2 needs LINP_ONE_INSTANCE 0: each interface has its own block"
#endif
#if (LINP_LITE_INTERFACES == 2) && ((LINP_SCI0_ENABLED + LINP_SCI1_ENABLED + LINP_SCI2_ENABLED) < 1)
#error "LINP_LITE_INTERFACES 2: enable the SCIs the interfaces use (one or two LINP_SCIn)"
#endif

/* the seam's numbers are the engine's (lite_seam.h says so; checked here, a negative array size is the error) */
typedef char linp_lite_chk_id[(LINP_NO_ID == LITE_ID_NONE) ? 1 : -1];
typedef char linp_lite_chk_ev1[(LITE_EV_WAKEUP == LINP_EV_WAKEUP) ? 1 : -1];
typedef char linp_lite_chk_ev2[(LITE_EV_BREAK_OK == LINP_EV_BREAK_OK) ? 1 : -1];
typedef char linp_lite_chk_ev3[(LITE_EV_SYNC_OK == LINP_EV_SYNC_OK) ? 1 : -1];
typedef char linp_lite_chk_ev4[(LITE_EV_SYNC_ERROR == LINP_EV_SYNC_ERROR) ? 1 : -1];
typedef char linp_lite_chk_ev5[(LITE_EV_PID_OK == LINP_EV_PID_OK) ? 1 : -1];
typedef char linp_lite_chk_ev6[(LITE_EV_PID_ERROR == LINP_EV_PID_ERROR) ? 1 : -1];
typedef char linp_lite_chk_ev7[(LITE_EV_FRAME_ERROR == LINP_EV_FRAME_ERROR) ? 1 : -1];
typedef char linp_lite_chk_ev8[(LITE_EV_READBACK_ERROR == LINP_EV_READBACK_ERROR) ? 1 : -1];
typedef char linp_lite_chk_ev9[(LITE_EV_CHECKSUM_ERROR == LINP_EV_CHECKSUM_ERROR) ? 1 : -1];
typedef char linp_lite_chk_ev10[(LITE_EV_TX_COMPLETED == LINP_EV_TX_COMPLETED) ? 1 : -1];
typedef char linp_lite_chk_ev11[(LITE_EV_RX_COMPLETED == LINP_EV_RX_COMPLETED) ? 1 : -1];
typedef char linp_lite_chk_ev12[(LITE_EV_RX_OVERRUN == LINP_EV_RX_OVERRUN) ? 1 : -1];
typedef char linp_lite_chk_ev13[(LITE_EV_SHORT_RESPONSE == LINP_EV_SHORT_RESPONSE) ? 1 : -1];
typedef char linp_lite_chk_ev0[(LITE_EV_ACTIVITY == LINP_EV_NONE) ? 1 : -1];

/* the build's one SCI (LINP_LITE_INTERFACES 1) */
#if LINP_LITE_INTERFACES == 2
#define LINP_LITE_NIFC 2U
#elif LINP_SCI0_ENABLED
#define LINP_LITE_HW 0U
#define LINP_LITE_P (&linp_sci0)
#elif LINP_SCI1_ENABLED
#define LINP_LITE_HW 1U
#define LINP_LITE_P (&linp_sci1)
#else
#define LINP_LITE_HW 2U
#define LINP_LITE_P (&linp_sci2)
#endif

/* LIN-CP is 19200 bit/s (LP-2.1): the divisor and its error are constants of the build's bus clock. A responder may be 1.5 % off, a commander 0.5 %. */
#define LINP_LITE_BAUD 19200UL
#define LINP_LITE_SBR ((LINP_BUS_HZ + (8UL * LINP_LITE_BAUD)) / (16UL * LINP_LITE_BAUD))
#define LINP_LITE_ERR_NUM ((LINP_BUS_HZ > (16UL * LINP_LITE_BAUD * LINP_LITE_SBR)) ? (LINP_BUS_HZ - (16UL * LINP_LITE_BAUD * LINP_LITE_SBR)) : \
                           ((16UL * LINP_LITE_BAUD * LINP_LITE_SBR) - LINP_BUS_HZ))
#define LINP_LITE_RESPONDER_OK ((LINP_LITE_ERR_NUM * 1000UL) <= (15UL * LINP_BUS_HZ))
#define LINP_LITE_COMMANDER_OK ((LINP_LITE_ERR_NUM * 1000UL) <= (5UL * LINP_BUS_HZ))
typedef char linp_lite_chk_baud[LINP_LITE_RESPONDER_OK ? 1 : -1];          /* LINP_BUS_HZ gives no divisor within 1.5 % of 19200 bit/s */
typedef char linp_lite_chk_sbr[(LINP_LITE_SBR >= 1UL) && (LINP_LITE_SBR <= 8191UL) ? 1 : -1];

#ifndef LINP_INIT_REFUSED_HW
#define LINP_INIT_REFUSED_HW() 0U
#endif
#ifndef LINP_SCI_EDGE_TAKE
#define LINP_SCI_EDGE_TAKE(p) 0U
#endif

#if LINP_LITE_INTERFACES == 2
#define LINP_LITE_PI(ifc) linp_lite_p_of(ifc)               /* after an accepted operation: the interface's block */
#ifndef LINP_LITE_TICK_START
#define LINP_LITE_TICK_START() ((void)0)
#endif
static linp_u8 linp_lite_bound[LINP_LITE_NIFC];       /* each interface's SCI number + 1; 0 = not bound (the start-up's zeroing) */

/* the block of an SCI the build enables, or 0 */
static linp_inst_t *linp_lite_blk(linp_u8 hw)
{
#if LINP_SCI0_ENABLED
    if (hw == 0U)
    {
        return &linp_sci0;
    }
#endif
#if LINP_SCI1_ENABLED
    if (hw == 1U)
    {
        return &linp_sci1;
    }
#endif
#if LINP_SCI2_ENABLED
    if (hw == 2U)
    {
        return &linp_sci2;
    }
#endif
    return (linp_inst_t *)0;
}

/* the block of a bound interface, or 0 (lite_seam.h rule 5: an operation on an interface without an accepted init is refused) */
static linp_inst_t *linp_lite_p_of(l_u8 ifc)
{
    if ((ifc >= LINP_LITE_NIFC) || (linp_lite_bound[ifc] == 0U))
    {
        return (linp_inst_t *)0;
    }
    return linp_lite_blk((linp_u8)(linp_lite_bound[ifc] - 1U));
}

/* the interface a block is bound to, or LINP_LITE_NIFC */
static l_u8 linp_lite_ifc_of(const linp_inst_t *p)
{
    l_u8 i;

    for (i = 0U; i < LINP_LITE_NIFC; i++)
    {
        if (linp_lite_bound[i] == (linp_u8)(p->sci + 1U))
        {
            return i;
        }
    }
    return LINP_LITE_NIFC;
}
#endif

static linp_u8 linp_lite_op(l_u8 ifc, linp_u8 op, linp_u8 a, linp_u8 n, const linp_u8 *d)
{
#if LINP_LITE_INTERFACES == 2
    linp_inst_t *p = linp_lite_p_of(ifc);

    if ((p == (linp_inst_t *)0) || (p->mode == LINP_M_OFF))
    {
        return 1U;
    }
    linp_engine_op(p, op, a, n, d);
    return 0U;
#else
    if ((ifc != 0U) || (LINP_LITE_P->mode == LINP_M_OFF))
    {
        return 1U;
    }
    linp_engine_op(LINP_LITE_P, op, a, n, d);
    return 0U;
#endif
}

l_u8 lite_port_init(l_u8 ifc, l_u8 hw, l_u16 baud, l_u8 role)
{
#if LINP_LITE_INTERFACES == 2
    linp_inst_t *p = linp_lite_blk(hw);

    if ((ifc >= LINP_LITE_NIFC) || (p == (linp_inst_t *)0) || (baud != (l_u16)LINP_LITE_BAUD) ||
        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)) || ((linp_lite_bound[ifc] != 0U) && (linp_lite_bound[ifc] != (linp_u8)(hw + 1U))))
    {
        return 1U;                                   /* an SCI the build lacks, bound to the other interface, or this interface bound to another SCI */
    }
#else
    linp_inst_t *p = LINP_LITE_P;

    if ((ifc != 0U) || (hw != LINP_LITE_HW) || (baud != (l_u16)LINP_LITE_BAUD))
    {
        return 1U;
    }
#endif
    if ((role != LITE_ROLE_RESPONDER) && ((LINP_ROLE_SET != LINP_ROLES_BOTH) || (role != LITE_ROLE_COMMANDER) || !LINP_LITE_COMMANDER_OK))
    {
        return 1U;
    }
    if (LINP_INIT_REFUSED_HW() != 0U)
    {
        return 1U;
    }
#if LINP_LITE_INTERFACES == 2
    p->base = (linp_u16)LINP_SCI_BASE_OF_INSTANCE(hw);
    p->sci = (linp_u8)hw;
    p->slot = (linp_u8)ifc;
    linp_engine_op(p, LINP_OP_INIT, (linp_u8)(LINP_LITE_SBR >> 8), (linp_u8)(LINP_LITE_SBR & 0xFFUL), 0);
    linp_lite_bound[ifc] = (linp_u8)(hw + 1U);
    LINP_LITE_TICK_START();
    return 0U;
#else
#if !LINP_ONE_INSTANCE
    p->base = (linp_u16)LINP_SCI_BASE_OF_INSTANCE(LINP_LITE_HW);
    p->sci = (linp_u8)LINP_LITE_HW;
    p->slot = 0U;
#endif
    linp_engine_op(p, LINP_OP_INIT, (linp_u8)(LINP_LITE_SBR >> 8), (linp_u8)(LINP_LITE_SBR & 0xFFUL), 0);
    return 0U;
#endif
}

l_u8 lite_port_deinit(l_u8 ifc)
{
#if LINP_LITE_INTERFACES == 2
    linp_inst_t *p = linp_lite_p_of(ifc);

    if (p == (linp_inst_t *)0)
    {
        return 1U;
    }
    linp_engine_op(p, LINP_OP_DEINIT, 0U, 0U, 0);
    linp_lite_bound[ifc] = 0U;
    return 0U;
#else
    if (ifc != 0U)
    {
        return 1U;
    }
    linp_engine_op(LINP_LITE_P, LINP_OP_DEINIT, 0U, 0U, 0);
    return 0U;
#endif
}

l_u8 lite_port_header(l_u8 ifc, l_u8 id)
{
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    if (linp_lite_op(ifc, LINP_OP_HEADER, (linp_u8)(id & 0x3FU), 0U, 0) != 0U)
    {
        return 1U;
    }
#if LINP_LITE_INTERFACES == 2
    return (l_u8)((LINP_LITE_PI(ifc)->mode == LINP_M_HB) ? 0U : 1U);
#else
    return (l_u8)((LINP_LITE_P->mode == LINP_M_HB) ? 0U : 1U);
#endif
#else
    (void)ifc;
    (void)id;
    return 1U;                                       /* a responder-only build sends no header */
#endif
}

l_u8 lite_port_send(l_u8 ifc, l_u8 n, const l_u8 *data)
{
    if ((n < 1U) || (n > 8U) || (linp_lite_op(ifc, LINP_OP_SEND, 0U, n, data) != 0U))
    {
        return 1U;
    }
#if LINP_LITE_INTERFACES == 2
    return (l_u8)((LINP_LITE_PI(ifc)->mode == LINP_M_TX) ? 0U : 1U);
#else
    return (l_u8)((LINP_LITE_P->mode == LINP_M_TX) ? 0U : 1U);      /* the engine took the decision only inside the PID event, once */
#endif
}

l_u8 lite_port_receive(l_u8 ifc, l_u8 n)
{
    if ((n < 1U) || (n > 8U) || (linp_lite_op(ifc, LINP_OP_RECV, 0U, n, 0) != 0U))
    {
        return 1U;
    }
#if LINP_LITE_INTERFACES == 2
    return (l_u8)((LINP_LITE_PI(ifc)->mode == LINP_M_RX) ? 0U : 1U);
#else
    return (l_u8)((LINP_LITE_P->mode == LINP_M_RX) ? 0U : 1U);
#endif
}

l_u8 lite_port_ignore(l_u8 ifc)
{
    if (linp_lite_op(ifc, LINP_OP_IGNORE, 0U, 0U, 0) != 0U)
    {
        return 1U;
    }
#if LINP_LITE_INTERFACES == 2
    return (l_u8)(((LINP_LITE_PI(ifc)->mode == LINP_M_IDLE) && (LINP_LITE_PI(ifc)->ign != 0U)) ? 0U : 1U);
#else
    return (l_u8)(((LINP_LITE_P->mode == LINP_M_IDLE) && (LINP_LITE_P->ign != 0U)) ? 0U : 1U);
#endif
}

l_u8 lite_port_abort(l_u8 ifc)
{
    return linp_lite_op(ifc, LINP_OP_ABORT, 0U, 0U, 0);
}

l_u8 lite_port_idle(l_u8 ifc)
{
    return linp_lite_op(ifc, LINP_OP_IDLE, 0U, 0U, 0);
}

l_u8 lite_port_sleep(l_u8 ifc)
{
    return linp_lite_op(ifc, LINP_OP_SLEEP, 0U, 0U, 0);
}

/* The wake-up op runs with interrupts masked where an interrupt inside it could break it: where the tick ends WK on TC (contract H15: no tick between WK and
   the pulse's byte), and in an S12SCIV5 build with the 14-bit break, whose byte write hides the alternate registers for SCICR1's read-modify-write
   (ports/common/hal/linp_sci_v5.h), so that a header sent from the tick's interrupt in between would leave AMAP set and the main loop's SCICR1 value would
   land on SCIACR2. Every other build's op is unchanged. (Nested #if: the HC12 compiler's preprocessor evaluates both sides of `defined(X) && X`.) */
#define LINP_LITE_WAKE_MASKED 0
#ifdef LINP_SCI_TX_DONE
#undef LINP_LITE_WAKE_MASKED
#define LINP_LITE_WAKE_MASKED 1
#endif
#ifdef LINP_SCI_BREAK_14
#if LINP_SCI_BREAK_14
#undef LINP_LITE_WAKE_MASKED
#define LINP_LITE_WAKE_MASKED 1
#endif
#endif

l_u8 lite_port_wake_pulse(l_u8 ifc)
{
#if LINP_LITE_WAKE_MASKED
    l_u8 r;
    linp_u8 saved;

    LINP_IRQ_SAVE(saved);                            /* see above: no interrupt between WK and the pulse's byte, nor inside the byte's write */
    r = linp_lite_op(ifc, LINP_OP_WAKEUP, 0U, 0U, 0);
    LINP_IRQ_RESTORE(saved);
    return r;
#else
    return linp_lite_op(ifc, LINP_OP_WAKEUP, 0U, 0U, 0);
#endif
}

l_u8 lite_port_rx_count(l_u8 ifc)
{
#if LINP_LITE_INTERFACES == 2
    return (LINP_LITE_PI(ifc) != (linp_inst_t *)0) ? LINP_LITE_PI(ifc)->rx_cnt : 0U;
#else
    return (ifc == 0U) ? LINP_LITE_P->rx_cnt : 0U;
#endif
}

l_u8 lite_cs_enter(void)
{
    linp_u8 saved;

    LINP_IRQ_SAVE(saved);
    return saved;
}

void lite_cs_leave(l_u8 saved)
{
    LINP_IRQ_RESTORE(saved);
}

/* ---- the engine to the core ---------------------------------------------------------------------------------------------------------- */
void linp_dc_deliver(linp_inst_t *p, linp_u8 ev, linp_u8 id, linp_u8 n, const linp_u8 *data)
{
#if LINP_LITE_INTERFACES == 2
    l_u8 ifc = linp_lite_ifc_of(p);

    if (ifc >= LINP_LITE_NIFC)
    {
        return;                                      /* a block no interface is bound to: nothing to tell */
    }
#else
    (void)p;
#endif
    if ((ev == LINP_EV_BREAK_OK) || (ev == LINP_EV_SYNC_OK) || (ev == LINP_EV_PID_ERROR) || (ev == LINP_EV_WAKEUP))
    {
        id = LITE_ID_NONE;                           /* these name no frame (the engine's id is a PID's bits or 0) */
    }
#if LINP_LITE_INTERFACES == 2
    lite_event(ifc, ev, id, n, data);
#else
    lite_event(0U, ev, id, n, data);
#endif
}

#if LINP_LITE_INTERFACES == 2
/* one interface's share of the tick: its activity event, and the end of its wake-up pulse */
static void linp_lite_tick_ifc(l_u8 ifc, linp_inst_t *p)
{
    linp_u8 seen;

    seen = (linp_u8)(p->activity != 0U);
    p->activity = 0U;
    if (LINP_SCI_EDGE_TAKE(p) != 0U)
    {
        seen = 1U;
    }
#ifdef LINP_SCI_TX_DONE
    if ((p->mode == LINP_M_WK) && (LINP_SCI_TX_DONE(p) != 0U))
    {
        linp_engine_op(p, LINP_OP_IDLE, 0U, 0U, (const linp_u8 *)0);
    }
#endif
    if ((seen != 0U) && (p->mode != LINP_M_SLEEP) && (p->mode != LINP_M_OFF))
    {
        lite_event(ifc, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, (const l_u8 *)0);
    }
}

void linp_adapt_lite_tick(void)
{
    l_u8 i;
    linp_inst_t *p;

    for (i = 0U; i < LINP_LITE_NIFC; i++)
    {
        p = linp_lite_p_of(i);
        if (p != (linp_inst_t *)0)
        {
            linp_lite_tick_ifc(i, p);
        }
    }
    lite_timeout_tick();
}
#else
void linp_adapt_lite_tick(void)
{
    linp_inst_t *p = LINP_LITE_P;
    linp_u8 seen;

    seen = (linp_u8)(p->activity != 0U);
    p->activity = 0U;                                /* the engine and this tick run at one level: no lock */
    if (LINP_SCI_EDGE_TAKE(p) != 0U)
    {
        seen = 1U;
    }
#ifdef LINP_SCI_TX_DONE
    if ((p->mode == LINP_M_WK) && (LINP_SCI_TX_DONE(p) != 0U))
    {
        linp_engine_op(p, LINP_OP_IDLE, 0U, 0U, (const linp_u8 *)0);     /* the wake-up pulse is out: with the detector on in WK no echo comes (contract H15) */
    }
#endif
    if ((seen != 0U) && (p->mode != LINP_M_SLEEP) && (p->mode != LINP_M_OFF))
    {
        lite_event(0U, LITE_EV_ACTIVITY, LITE_ID_NONE, 0U, (const l_u8 *)0);
    }
    lite_timeout_tick();
}
#endif
