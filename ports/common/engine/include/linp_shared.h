/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_shared.h - the data the CPU side and the byte engine share (section SHARED_NEAR_DATA, XGATE view = CPU address + 0xC000), and
 * the vocabulary of the two rings between them. Written for DESIGN.md section 3.
 *
 * THE RULE: every field has ONE writer. The tag at the end of each field says which: W:CPU (the CPU side), W:XG (the byte engine, on the
 * XGATE or, in a CPU-engine build, in its interrupt), W:INIT (initialised data, never written at run time). The other side only reads it.
 * tools/check_single_writer.py (tests/ports/s12x-xgate/) reads these tags and fails when a field is written from a file of the other side.
 * The only two-writer objects are hardware flags with a defined protocol (XGSWT: CPU sets, XGATE clears first thing in its thread; see
 * DESIGN.md section 3.3) and the one-time clearing of the whole block by the CPU before any XGATE channel of the port is routed (section 3.5).
 *
 * The engine part of this file is restricted C (XGATE subset, DESIGN.md section 2): only unsigned char and unsigned short, no bit-fields.
 */
#ifndef LINP_SHARED_H
#define LINP_SHARED_H

#include "linp_config.h"

typedef unsigned char linp_u8;
typedef unsigned short linp_u16;

/* ---- events: XGATE to CPU. The numbers are those of the core's lin_event_id_t (include/lin_driver.h); linp_cpu.c checks it at compile time ---- */
#define LINP_EV_NONE 0U
#define LINP_EV_WAKEUP 1U
#define LINP_EV_BREAK_OK 3U
#define LINP_EV_SYNC_OK 4U
#define LINP_EV_SYNC_ERROR 5U
#define LINP_EV_PID_OK 6U
#define LINP_EV_PID_ERROR 7U
#define LINP_EV_FRAME_ERROR 8U
#define LINP_EV_READBACK_ERROR 9U
#define LINP_EV_CHECKSUM_ERROR 10U
#define LINP_EV_TX_COMPLETED 11U
#define LINP_EV_RX_COMPLETED 12U
#define LINP_EV_RX_OVERRUN 13U
#define LINP_EV_SHORT_RESPONSE 14U
#define LINP_EV_NOTIFY 15U      /* no event: the CPU was asked to look (EnableIRQ); never queued */

/* ---- commands: CPU to XGATE ---- */
#define LINP_OP_NOP 0U
#define LINP_OP_INIT 1U         /* a = divisor high, n = divisor low: configure the SCI, mode idle */
#define LINP_OP_DEINIT 2U       /* SCI off */
#define LINP_OP_HEADER 3U       /* a = id: send break, sync, PID with read-back (also from sleep) */
#define LINP_OP_SEND 4U         /* a = frame sequence of the PID event, n = data bytes (1..8), d = data; the engine adds the checksum */
#define LINP_OP_RECV 5U         /* a = frame sequence, n = data bytes expected */
#define LINP_OP_IGNORE 6U       /* a = frame sequence: not this node's response */
#define LINP_OP_ABORT 7U        /* drop whatever is in progress, go idle (unless asleep) */
#define LINP_OP_SLEEP 8U
#define LINP_OP_IDLE 9U         /* leave everything in progress, go idle unless asleep (LIN_DRV_GotoIdleState) */
#define LINP_OP_WAKEUP 10U      /* wake-up pulse out: one byte 0x80, 8 bit times dominant */
#define LINP_OP_NUDGE 11U       /* nothing: raise the hand-off interrupt (EnableIRQ) */

/* ---- engine modes (W:XG), published for diagnostics; the core's node state is kept by the CPU side from the events ---- */
#define LINP_M_OFF 0U
#define LINP_M_IDLE 1U
#define LINP_M_SLEEP 2U
#define LINP_M_HB 3U            /* commander: break sent, waiting for its echo */
#define LINP_M_HS 4U            /* commander: sync written, waiting for its echo */
#define LINP_M_HP 5U            /* commander: PID written, waiting for its echo */
#define LINP_M_RS 6U            /* a break was seen: the sync byte comes next */
#define LINP_M_RP 7U            /* the PID comes next */
#define LINP_M_AW 8U            /* PID ok, event posted: bytes that follow are held until the CPU decides */
#define LINP_M_RX 9U            /* receiving the response */
#define LINP_M_TX 10U           /* sending the response, one byte at a time, each read back */
#define LINP_M_WK 11U           /* wake-up pulse out, its echo is absorbed */

/* ---- trace kinds (the second byte of an entry holds the SCI number in its high nibble) ---- */
#define LINP_T_BREAK 1U
#define LINP_T_SYNC 2U
#define LINP_T_PID 3U           /* a = id */
#define LINP_T_RXDONE 4U        /* a = id */
#define LINP_T_TXDONE 5U        /* a = id */
#define LINP_T_ERR 6U           /* a = event number */
#define LINP_T_MODE 7U          /* a = new mode */
#define LINP_T_CMD 8U           /* a = op */
#define LINP_T_WAKE 9U
#define LINP_T_HANDOFF 10U      /* CPU side: a = event number */
#define LINP_T_STALE 11U        /* CPU side: an event of an old epoch was dropped, a = event number */
#define LINP_T_DECIDE 12U       /* CPU side: the decision for a PID event, a = op */
#define LINP_T_BERR 13U         /* a = bit error value */
#define LINP_T_TICKLAG 14U      /* CPU side: a = ticks replayed */

typedef struct
{
    linp_u16 t;                 /* ECT TCNT (24 MHz on every build) at the time */
    linp_u8 tick;               /* low byte of the 500 us tick count */
    linp_u8 kind;               /* LINP_T_*, SCI number << 4 */
    linp_u8 a;
    linp_u8 b;
} linp_trace_t;

typedef struct
{
    linp_u8 op;                 /* LINP_OP_* */
    linp_u8 a;
    linp_u8 n;
    linp_u8 ep;                 /* epoch of the CPU side's node state at the time of the command */
    linp_u8 d[8];
} linp_cmd_t;

typedef struct
{
    linp_u8 ev;                 /* LINP_EV_* */
    linp_u8 id;                 /* the 6-bit id the event is about, or 0xFF */
    linp_u8 n;                  /* PID_OK: frame sequence; RX_COMPLETED: data bytes */
    linp_u8 ep;                 /* the epoch the engine was in when it posted this */
    linp_u8 tk;                 /* low byte of the 500 us tick count when it was posted: the CPU side serves an event before the tick that followed it (DESIGN.md 3.6) */
    linp_u8 d[8];               /* RX_COMPLETED: the data, by value */
    linp_u8 rsv;                /* keeps the size even: the XGATE compiler pads a structure to a multiple of two, the HC12 compiler does not (see the layout checks below) */
} linp_evt_t;

/* A 32-bit counter as two 16-bit halves, high word first (the byte order of both compilers): the XGATE has no 32-bit arithmetic, the engine counts with a 16-bit add and a
   carry (inc32 in linp_engine.c) and the CPU side reads it back whole (LINP_DiagGet). The counters of frame totals are of this type so that an hour of traffic (360,000
   frames at 100 a second) neither saturates nor wraps them (RV-F-01); a read that lands between the two stores of a carry can be off by 65536 once in 65536 counts. */
typedef struct
{
    linp_u16 hi;
    linp_u16 lo;
} linp_u32;

/* Counters of the engine (W:XG): the totals brk, rx_ok, tx_ok and dec_n are 32 bits wide, every other counter is a saturating 16-bit one (it stops at 65535: all that
   matters of an error counter is that it is not zero). They are the port's instrumentation (INTEGRATION.md section 6). */
typedef struct
{
    linp_u32 brk;              /* breaks recognised (own included) */
    linp_u16 fe;                /* framing errors (SCISR1.FE) */
    linp_u16 ovr;               /* receive overruns (SCISR1.OR) */
    linp_u16 nf;                /* noise flags (SCISR1.NF) */
    linp_u16 csum;              /* checksum errors */
    linp_u16 rdbk;              /* read-back errors: bit errors (BERRIF) and echo mismatches */
    linp_u16 berr;              /* BERRIF seen (a subset of rdbk plus the ones with nothing in flight) */
    linp_u16 hdr;               /* sync and PID errors */
    linp_u16 shrt;              /* responses cut short by the next break */
    linp_u16 wake;              /* wake-ups seen (pulse, break; the node's own pulse is absorbed) */
    linp_u32 rx_ok;            /* frames received without error */
    linp_u32 tx_ok;            /* frames transmitted without error */
    linp_u16 evdrop;            /* events that found the ring full */
    linp_u16 stale;             /* decisions that no longer matched (old frame sequence, wrong mode) */
    linp_u32 dec_n;            /* decisions measured */
    linp_u16 dec_last;          /* PID event posted to the decision arriving, TCNT ticks (41.67 ns), last */
    linp_u16 dec_max;           /* the same, largest: what the 'spin' figure of the old engine measured, here nothing waits */
    linp_u16 thr_max;           /* longest XGATE thread run, TCNT ticks */
    linp_u16 orphan;            /* bytes that arrived with no frame at all in progress: no break in front of them since the last frame ended (the response bytes of a frame this node ignores are not counted) */
} linp_xgcnt_t;

/* One block per SCI. Section SHARED_NEAR_DATA.
   ORDER MATTERS for the XGATE's code size: its load and store instructions reach a field at an offset of 0 to 31 bytes from the pointer in one instruction (LDB/STB), any other
   field costs an extra add first. The fields the engine reads and writes on every byte are therefore the first 28 bytes (offsets 0 to 27), the byte buffers and counters follow, and
   the two rings, which the engine reaches through a pointer to the entry, come last. (Measured: this order took 300 bytes out of the engine, DESIGN.md 5.)
   Direct-call mode has a block of its own, linp_inst_dc.h, included below. */
#if !LINP_DIRECT_CALL
typedef struct linp_inst
{
    /* -- initialised data -- offsets 0..3 */
    linp_u16 base;                         /* W:INIT   SCI register base (the register window is the same address on the CPU and the XGATE); set by linp_setup_once before any channel is routed */
    linp_u8 sci;                           /* W:INIT   SCI number */
    linp_u8 slot;                          /* W:INIT   index of this block, for the trace */

    /* -- CPU side: command ring indices -- offsets 4..7 */
    volatile linp_u8 cmd_head;             /* W:CPU    next free entry of cmd[] (modulo LINP_CMD_DEPTH) */
    volatile linp_u8 evt_tail;             /* W:CPU    next entry of evt[] the CPU side will read */
    volatile linp_u8 epoch;                /* W:CPU    bumped by every command that forces the engine's mode (INIT, DEINIT, ABORT, SLEEP, IDLE) */
    volatile linp_u8 pad_c;                /* W:CPU */

    /* -- engine: state -- offsets 8..27 */
    volatile linp_u8 cmd_tail;             /* W:XG     next entry of cmd[] the engine will take */
    volatile linp_u8 evt_head;             /* W:XG     next free entry of evt[] */
    volatile linp_u8 mode;                 /* W:XG     LINP_M_* */
    volatile linp_u8 activity;             /* W:XG     counts bytes, breaks and edges the SCI reported: the CPU side turns a change into an event that restarts the idle count */
    volatile linp_u8 rx_cnt;               /* W:XG     data bytes of the current response received so far, never more than the expected number */
    volatile linp_u8 ep;                   /* W:XG     the epoch of the last mode-forcing command taken; stamped on every event */
    volatile linp_u8 fseq;                 /* W:XG     frame sequence, counts PID events */
    volatile linp_u8 id;                   /* W:XG     6-bit id of the frame in progress */
    volatile linp_u8 pid;                  /* W:XG     its protected identifier */
    volatile linp_u8 n;                    /* W:XG     data bytes the CPU asked for (RECV) or is sending (SEND), 0xFF before the decision */
    volatile linp_u8 k;                    /* W:XG     bytes received (AW, RX) or confirmed sent (TX) of the response, checksum included */
    volatile linp_u8 hid;                  /* W:XG     the id of the header this node is sending, for a read-back error */
    volatile linp_u8 fresh;                /* W:XG     events posted since the last hand-off request (engine private) */
    volatile linp_u8 hsleep;               /* W:XG     the header being sent started from sleep: the commander's own break is its wake-up */
    volatile linp_u16 t_pid;               /* W:XG     TCNT when the PID event was posted */
    volatile linp_u16 cmd_seen;            /* W:XG     commands taken, for diagnostics */
    volatile linp_u8 ign;                  /* W:XG     the core answered IGNORE for the frame in progress: its response bytes are another node's, not orphans (until the next break) */
    volatile linp_u8 pad_x;                /* W:XG */

    /* -- engine: buffers and counters -- offsets 28..91 */
    linp_u8 pend[9];                       /* W:XG     response bytes (data and checksum) received so far */
    linp_u8 txb[9];                        /* W:XG     response bytes to send (data and checksum) */
    linp_xgcnt_t cnt;                      /* W:XG */

    /* -- the rings -- offsets 92.. */
    linp_cmd_t cmd[LINP_CMD_DEPTH];        /* W:CPU    an entry is written completely before cmd_head moves past it */
    linp_evt_t evt[LINP_EVT_DEPTH];        /* W:XG     an entry is written completely before evt_head moves past it */
} linp_inst_t;
#endif

/* Block shared by all instances. */
typedef struct
{
    volatile linp_u16 tick;                /* W:XG     500 us ticks since the PIT was started (wraps): the time the engine counted, merged PIT time-outs included (linp_engine_tick) */
    volatile linp_u8 xg_trace_head;        /* W:XG */
    volatile linp_u8 tick_seen;            /* W:XG     the first tick thread has run: tick_t is a time stamp */
    volatile linp_u16 tick_t;              /* W:XG     TCNT at the last run of the tick thread */
    volatile linp_u16 tick_merged;         /* W:XG     PIT time-outs that arrived as one flag (the thread started more than a period late); counted, and added to `tick` */
#if LINP_TRACE_DEPTH > 0U
    linp_trace_t xg_trace[LINP_TRACE_DEPTH];   /* W:XG */
#endif
} linp_glob_t;

/* ---- layout: ONE layout for two compilers. The HC12 compiler packs structures; the XGATE compiler pads a structure to an even size and aligns a 16-bit member to an even
   offset. Every 16-bit member above sits at an even offset and every structure has an even size, so both compilers lay the structures out the same; these checks turn any
   difference into a compile error on EACH compiler (the first S12X link of the port found it as a linker warning, L1827: 290 bytes against 282, before this was written).
   The host compilers align naturally, so the host build checks that no padding was needed anywhere. ---- */
#define LINP_CHECK_SIZE(name, type, size) typedef char linp_chk_##name[(sizeof(type) == (size)) ? 1 : -1]
LINP_CHECK_SIZE(u32, linp_u32, 4U);
LINP_CHECK_SIZE(cmd, linp_cmd_t, 12U);
LINP_CHECK_SIZE(evt, linp_evt_t, 14U);
LINP_CHECK_SIZE(trace, linp_trace_t, 6U);
LINP_CHECK_SIZE(xgcnt, linp_xgcnt_t, 46U);
#if LINP_DIRECT_CALL
#include "linp_inst_dc.h"
#else
LINP_CHECK_SIZE(inst, linp_inst_t, 92U + 12U * LINP_CMD_DEPTH + 14U * LINP_EVT_DEPTH);    /* 8 + cmd ring + 14 bytes + 2 + 2 + 9 + 9 + 46 + 2 + event ring */
#endif
LINP_CHECK_SIZE(glob, linp_glob_t, 8U + 6U * LINP_TRACE_DEPTH);

/* The rings are indexed with `(index + 1) & (DEPTH - 1)`: a depth that is not a power of two reuses some slots and drops events, and nothing else would notice (RV-F-10). A
   trace depth of 0 is the way to turn the trace off. */
#define LINP_CHECK_POW2(name, depth) typedef char linp_chk_pow2_##name[((depth) >= 2U) && ((((depth) & ((depth) - 1U)) == 0U)) ? 1 : -1]
LINP_CHECK_POW2(cmd_depth, LINP_CMD_DEPTH);
LINP_CHECK_POW2(evt_depth, LINP_EVT_DEPTH);
#if LINP_TRACE_DEPTH > 0U
LINP_CHECK_POW2(trace_depth, LINP_TRACE_DEPTH);
#endif

/* The objects. Defined once (linp_data.c) in SHARED_NEAR_DATA. The declaration names the section on the S12X when the engine runs on the XGATE: the XGATE compiler needs it to reach the object at its
   XGATE address (CPU address + 0xC000), as the firmware's own XGATE sources do for their shared variables. A CPU-engine build (ports/s12-sci) needs no section and names none (a part's
   linker file need not have one: the MC9S12G96's has not). */
#if defined(LINP_TARGET_S12X) && LINP_ENGINE_ON_XGATE
#pragma push
#pragma DATA_SEG SHARED_NEAR_DATA
#endif
#if !LINP_DIRECT_CALL || ((LINP_XG_TRACE != 0) && (LINP_TRACE_DEPTH > 0U))
extern linp_glob_t linp_glob;                  /* direct-call mode keeps it only for the engine's trace */
#endif
#if LINP_SCI0_ENABLED
extern linp_inst_t linp_sci0;
#endif
#if LINP_SCI1_ENABLED
extern linp_inst_t linp_sci1;
#endif
#if LINP_SCI2_ENABLED
extern linp_inst_t linp_sci2;
#endif
#if defined(LINP_TARGET_S12X) && LINP_ENGINE_ON_XGATE
#pragma pop
#endif

#endif /* LINP_SHARED_H */
