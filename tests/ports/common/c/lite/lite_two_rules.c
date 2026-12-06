/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * lite_two_rules.c - the binding rules of the shared lite adapter with LINP_LITE_INTERFACES 2, on the adapter alone: the engine's entry points and the lite core
 * are recorders here, the blocks are the shared data's (SCI1 and SCI2 of the S12 SCI port's configuration). Built by tests/ports/common/lite_two.py; exit status
 * 0 = every rule holds.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "linp_s12sci_config.h"
#include "linp_config.h"
#include "linp_data.c"
#include "linp_adapt_lite.c"

static int fails;
#define CHECK(c) ((c) ? (void)0 : (void)(fails++, printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c)))

static linp_inst_t *last_p;
static linp_u8 last_op;
static l_u8 ev_ifc[16];
static l_u8 ev_ev[16];
static l_u8 ev_id[16];
static unsigned nev;
static unsigned ticks;

void linp_engine_op(linp_inst_t *p, linp_u8 op, linp_u8 a, linp_u8 n, const linp_u8 *d)
{
    (void)a;
    (void)n;
    (void)d;
    last_p = p;
    last_op = op;
    if (op == LINP_OP_INIT)
    {
        p->mode = LINP_M_IDLE;
    }
    else if (op == LINP_OP_DEINIT)
    {
        p->mode = LINP_M_OFF;
    }
    else if (op == LINP_OP_SEND)
    {
        p->mode = LINP_M_TX;                                              /* the engine takes a send inside the PID event */
    }
    else if (op == LINP_OP_IGNORE)
    {
        p->mode = LINP_M_IDLE;                                            /* (mutants R24) the engine takes an ignore as linp_engine.c does: idle, */
        p->ign = 1U;                                                      /* the response that follows marked as another node's */
    }
}

void linp_engine_sci(linp_inst_t *p)
{
    (void)p;
}

linp_u8 linp_host_irq_save(void)
{
    return 0U;
}

void linp_host_irq_restore(linp_u8 saved)
{
    (void)saved;
}

void lite_event(l_u8 ifc, l_u8 ev, l_u8 id, l_u8 n, const l_u8 *data)
{
    (void)n;
    (void)data;
    if (nev < 16U)
    {
        ev_ifc[nev] = ifc;
        ev_ev[nev] = ev;
        ev_id[nev] = id;                                                  /* (mutants R26, R27) the id the core is given */
    }
    nev++;
}

void lite_timeout_tick(void)
{
    ticks++;
}

int main(void)
{
    /* nothing bound: every operation is refused */
    CHECK(lite_port_idle(0U) != 0U);
    CHECK(lite_port_deinit(1U) != 0U);
    CHECK(lite_port_rx_count(0U) == 0U);
    /* (mutants R12, H07) each refusal of init on its own, before anything is bound */
    CHECK(lite_port_init(2U, 2U, 19200U, LITE_ROLE_RESPONDER) != 0U);     /* an interface the build does not have, on an SCI it has */
    CHECK(lite_port_init(1U, 0U, 19200U, LITE_ROLE_RESPONDER) != 0U);     /* an SCI the build does not have (SCI0 is off here) */
    CHECK(lite_port_init(1U, 1U, 9600U, LITE_ROLE_RESPONDER) != 0U);      /* a rate other than 19200 bit/s (contract S6) */
    CHECK(lite_port_init(1U, 1U, 19201U, LITE_ROLE_RESPONDER) != 0U);
    /* an SCI the build lacks, an interface above 1 */
    CHECK(lite_port_init(0U, 0U, 19200U, LITE_ROLE_RESPONDER) != 0U);
    CHECK(lite_port_init(2U, 1U, 19200U, LITE_ROLE_RESPONDER) != 0U);
    /* interface 1 on SCI1, interface 0 on SCI2: each operation goes to its own block */
    CHECK(lite_port_init(1U, 1U, 19200U, LITE_ROLE_RESPONDER) == 0U);
    CHECK(last_p == &linp_sci1 && last_op == LINP_OP_INIT && linp_sci1.sci == 1U && linp_sci1.slot == 1U);
    CHECK(lite_port_init(0U, 1U, 19200U, LITE_ROLE_COMMANDER) != 0U);      /* SCI1 is interface 1's */
    CHECK(lite_port_init(0U, 2U, 19200U, LITE_ROLE_COMMANDER) == 0U);
    CHECK(last_p == &linp_sci2 && linp_sci2.sci == 2U && linp_sci2.slot == 0U);
    CHECK(lite_port_init(0U, 1U, 19200U, LITE_ROLE_COMMANDER) != 0U);      /* interface 0 is bound to SCI2 */
    CHECK(lite_port_idle(1U) == 0U && last_p == &linp_sci1 && last_op == LINP_OP_IDLE);
    CHECK(lite_port_idle(0U) == 0U && last_p == &linp_sci2);
    /* (mutants R24) an ignore the engine takes is a success, and the seam's operations return 0 on success (lite/include/lite_seam.h) */
    CHECK(lite_port_ignore(1U) == 0U && last_p == &linp_sci1 && last_op == LINP_OP_IGNORE);
    linp_sci1.mode = LINP_M_IDLE;
    linp_sci1.ign = 0U;
    /* an interface above 1 at every other operation: refused, and no read past the two-entry binding table (the sanitizers see one) */
    CHECK(lite_port_idle(2U) != 0U);
    CHECK(lite_port_header(2U, 0x10U) != 0U);
    CHECK(lite_port_send(2U, 2U, (const l_u8 *)"ab") != 0U);
    CHECK(lite_port_receive(2U, 2U) != 0U);
    CHECK(lite_port_ignore(2U) != 0U);
    CHECK(lite_port_abort(2U) != 0U);
    CHECK(lite_port_sleep(2U) != 0U);
    CHECK(lite_port_deinit(2U) != 0U);
    /* a response of 1 to 8 bytes is sent, 0 and 9 are refused */
    CHECK(lite_port_send(1U, 1U, (const l_u8 *)"a") == 0U && last_p == &linp_sci1 && last_op == LINP_OP_SEND);
    linp_sci1.mode = LINP_M_IDLE;
    CHECK(lite_port_send(1U, 8U, (const l_u8 *)"abcdefgh") == 0U);
    linp_sci1.mode = LINP_M_IDLE;
    last_op = LINP_OP_IDLE;
    CHECK(lite_port_send(1U, 0U, (const l_u8 *)"a") != 0U && last_op == LINP_OP_IDLE);
    CHECK(lite_port_send(1U, 9U, (const l_u8 *)"abcdefghi") != 0U && last_op == LINP_OP_IDLE);
    /* events and the tick by interface */
    nev = 0U;
    linp_dc_deliver(&linp_sci1, LINP_EV_BREAK_OK, 0U, 0U, 0);
    linp_dc_deliver(&linp_sci2, LINP_EV_SYNC_OK, 0U, 0U, 0);
    CHECK(nev == 2U && ev_ifc[0] == 1U && ev_ev[0] == LITE_EV_BREAK_OK && ev_ifc[1] == 0U);
    /* (mutants R26, R27) an event that names no frame carries LITE_ID_NONE (lite_seam.h), whatever id the engine gives it */
    nev = 0U;
    linp_dc_deliver(&linp_sci1, LINP_EV_BREAK_OK, 0x21U, 0U, 0);
    linp_dc_deliver(&linp_sci1, LINP_EV_SYNC_OK, 0x21U, 0U, 0);
    linp_dc_deliver(&linp_sci1, LINP_EV_PID_ERROR, 0x21U, 0U, 0);
    linp_dc_deliver(&linp_sci1, LINP_EV_WAKEUP, 0x21U, 0U, 0);
    CHECK(nev == 4U && ev_id[0] == LITE_ID_NONE && ev_id[1] == LITE_ID_NONE && ev_id[2] == LITE_ID_NONE && ev_id[3] == LITE_ID_NONE);
    linp_sci1.activity = 1U;
    linp_sci2.activity = 0U;
    nev = 0U;
    ticks = 0U;
    linp_adapt_lite_tick();
    CHECK(nev == 1U && ev_ifc[0] == 1U && ev_ev[0] == LITE_EV_ACTIVITY && ticks == 1U && linp_sci1.activity == 0U);
    /* deinit unbinds: the SCI may then be taken by the other interface */
    CHECK(lite_port_deinit(1U) == 0U && last_op == LINP_OP_DEINIT);
    CHECK(lite_port_idle(1U) != 0U);
    nev = 0U;
    linp_dc_deliver(&linp_sci1, LINP_EV_BREAK_OK, 0U, 0U, 0);
    CHECK(nev == 0U);                                                       /* an unbound block's events are dropped */
    CHECK(lite_port_init(0U, 1U, 19200U, LITE_ROLE_RESPONDER) != 0U);      /* SCI1 is free, but interface 0 is bound to SCI2 */
    CHECK(lite_port_deinit(0U) == 0U);
    CHECK(lite_port_init(0U, 1U, 19200U, LITE_ROLE_RESPONDER) == 0U);
    printf("%d failure(s)\n", fails);
    return fails ? 1 : 0;
}
