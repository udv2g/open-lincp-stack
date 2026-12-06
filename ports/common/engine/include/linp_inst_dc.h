/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_inst_dc.h - the engine's block in direct-call mode (LINP_DIRECT_CALL 1; ports/common/DESIGN.md section 4.5), included by linp_shared.h in place of the ring
 * build's linp_inst_t. The same type name and field names, so the engine's code compiles against either; no rings, no epochs, no frame sequence, no hand-off state.
 * One context runs the engine, its adapter and the core, so every field has one writer, the engine (W:ENG); check_single_writer.py checks ring builds only.
 *
 * Fields by switch: the frame state (8 bytes) and the event latch (5) always; pend[9] always, and txb[9] only with the commander role (a responder sends from
 * pend: LINP_TXB in linp_engine.c); hid and hsleep with the commander role, with a pad that keeps the counters at an even offset; base, sci and slot unless
 * LINP_ONE_INSTANCE; the counters by LINP_COUNTERS. Restricted C as linp_shared.h: unsigned char and unsigned short only.
 */
#ifndef LINP_INST_DC_H
#define LINP_INST_DC_H

/* The common counter set of the engine (LINP_COUNTERS 1): the frame totals and the eight error counters, 28 bytes. The names are those of linp_xgcnt_t. */
typedef struct
{
    linp_u32 brk;               /* W:ENG    breaks recognised */
    linp_u32 rx_ok;             /* W:ENG    frames received without error */
    linp_u32 tx_ok;             /* W:ENG    frames transmitted without error */
    linp_u16 fe;                /* W:ENG    framing errors */
    linp_u16 ovr;               /* W:ENG    receive overruns */
    linp_u16 nf;                /* W:ENG    noise flags */
    linp_u16 csum;              /* W:ENG    checksum errors */
    linp_u16 rdbk;              /* W:ENG    read-back errors */
    linp_u16 hdr;               /* W:ENG    sync and PID errors */
    linp_u16 shrt;              /* W:ENG    responses cut short */
    linp_u16 wake;              /* W:ENG    wake-ups seen */
} linp_cnt1_t;

typedef struct linp_inst
{
#if !LINP_ONE_INSTANCE
    linp_u16 base;                         /* W:INIT   SCI register base */
    linp_u8 sci;                           /* W:INIT   SCI number */
    linp_u8 slot;                          /* W:INIT   index of this block, for the trace */
#endif
    volatile linp_u8 mode;                 /* W:ENG    LINP_M_* */
    volatile linp_u8 activity;             /* W:ENG    bytes, breaks and edges seen; the adapter's tick turns a change into the core's activity event and clears it */
    volatile linp_u8 rx_cnt;               /* W:ENG    data bytes of the current response received so far */
    volatile linp_u8 id;                   /* W:ENG    6-bit id of the frame in progress */
    volatile linp_u8 pid;                  /* W:ENG    its protected identifier */
    volatile linp_u8 n;                    /* W:ENG    data bytes the core asked for or is sending, 0xFF before the decision */
    volatile linp_u8 k;                    /* W:ENG    bytes received or confirmed sent of the response, checksum included */
    volatile linp_u8 ign;                  /* W:ENG    the core ignored the frame in progress: its response bytes are another node's */
    linp_u8 dc_n;                          /* W:ENG    events latched by the handler that runs now (at most 2) */
    linp_u8 dc_ev[2];                      /* W:ENG    their event numbers */
    linp_u8 dc_id[2];                      /* W:ENG    their ids */
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    volatile linp_u8 hid;                  /* W:ENG    the id of the header this node is sending */
    volatile linp_u8 hsleep;               /* W:ENG    the header being sent started from sleep */
    linp_u8 pad_dc;                        /* W:ENG    keeps the counters at an even offset */
#endif
    linp_u8 pend[9];                       /* W:ENG    response bytes received (and, responder only, the response being sent) */
#if LINP_ROLE_SET == LINP_ROLES_BOTH
    linp_u8 txb[9];                        /* W:ENG    response bytes to send */
#endif
#if LINP_COUNTERS == 2
    linp_xgcnt_t cnt;                      /* W:ENG */
#elif LINP_COUNTERS == 1
    linp_cnt1_t cnt;                       /* W:ENG */
#endif
} linp_inst_t;

#define LINP_DC_SIZE_ID (LINP_ONE_INSTANCE ? 0U : 4U)
#define LINP_DC_SIZE_ROLE ((LINP_ROLE_SET == LINP_ROLES_BOTH) ? 12U : 0U)
#define LINP_DC_SIZE_CNT ((LINP_COUNTERS == 2) ? 46U : ((LINP_COUNTERS == 1) ? 28U : 0U))
LINP_CHECK_SIZE(cnt1, linp_cnt1_t, 28U);
LINP_CHECK_SIZE(inst, linp_inst_t, LINP_DC_SIZE_ID + 8U + 5U + 9U + LINP_DC_SIZE_ROLE + LINP_DC_SIZE_CNT);     /* 22 bytes for a responder on one interface without counters */

#endif /* LINP_INST_DC_H */
