/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * linp_cpu.c - the CPU side of the S12X port: the LIN_DRV_* functions the open core calls (docs/BENCH.md, "The LIN_DRV_* contract", items 1 to 8),
 * the hand-off that turns the engine's events into the core's callback, the tick that runs the core's timeout service, and the instrumentation
 * readers. Written from DESIGN.md and the core's own header (include/lin_driver.h) and lowlevel/lin.c.
 *
 * Contexts (DESIGN.md section 3.1): the core calls the LIN_DRV_* functions from l_sch_tick (the RTI interrupt, level 1), from its own callback (the
 * hand-off interrupt) and from the main loop; the hand-off and the tick are the XGATE-to-CPU interrupt legs, whose level INT_XGPRIO equals the RTI's
 * level, so those three never preempt each other. Only the commands' producer side needs a critical section (the main loop can be preempted).
 *
 * The CPU side owns the core's node state (lin_state_t.currentNodeState): it changes it where it commands the engine and where an event reports
 * what happened, always BEFORE the callback runs, so a call made from inside the callback (sleep, send, receive) is never undone afterwards.
 */
#include "lin.h"
#include "lin_driver.h"

#include "linp_config.h"
#include "linp_shared.h"
#include "linp_hal.h"
#include "linp_diag.h"

#if LINP_DIRECT_CALL
#error "linp_cpu.c (the open core's LIN_DRV_* adapter) needs the ring build: direct-call mode with the open core has no design yet (ports/common/DESIGN.md section 4.7)"
#endif

/* The engine's event numbers are the core's lin_event_id_t: checked at compile time (a negative array size is the error). */
typedef char linp_chk_ev1[(LIN_WAKEUP_SIGNAL == LINP_EV_WAKEUP) ? 1 : -1];
typedef char linp_chk_ev2[(LIN_RECV_BREAK_FIELD_OK == LINP_EV_BREAK_OK) ? 1 : -1];
typedef char linp_chk_ev3[(LIN_SYNC_OK == LINP_EV_SYNC_OK) ? 1 : -1];
typedef char linp_chk_ev4[(LIN_SYNC_ERROR == LINP_EV_SYNC_ERROR) ? 1 : -1];
typedef char linp_chk_ev5[(LIN_PID_OK == LINP_EV_PID_OK) ? 1 : -1];
typedef char linp_chk_ev6[(LIN_PID_ERROR == LINP_EV_PID_ERROR) ? 1 : -1];
typedef char linp_chk_ev7[(LIN_FRAME_ERROR == LINP_EV_FRAME_ERROR) ? 1 : -1];
typedef char linp_chk_ev8[(LIN_READBACK_ERROR == LINP_EV_READBACK_ERROR) ? 1 : -1];
typedef char linp_chk_ev9[(LIN_CHECKSUM_ERROR == LINP_EV_CHECKSUM_ERROR) ? 1 : -1];
typedef char linp_chk_ev10[(LIN_TX_COMPLETED == LINP_EV_TX_COMPLETED) ? 1 : -1];
typedef char linp_chk_ev11[(LIN_RX_COMPLETED == LINP_EV_RX_COMPLETED) ? 1 : -1];
typedef char linp_chk_ev12[(LIN_RX_OVERRUN == LINP_EV_RX_OVERRUN) ? 1 : -1];
typedef char linp_chk_ev13[(LIN_LAST_RESPONSE_SHORT_ERROR == LINP_EV_SHORT_RESPONSE) ? 1 : -1];
typedef char linp_chk_tick[((LINP_TICK_US) == (LIN_TIME_OUT_UNIT_US)) ? 1 : -1];
typedef char linp_chk_tcnt[((LINP_TCNT_PER_TICK) == ((LINP_TICK_US) * 24UL)) ? 1 : -1];     /* TCNT runs at 24 MHz: the engine's merged-tick count (linp_engine_tick) divides by this */

/* ---- the hooks of the HAL that differ between a port that runs the byte engine on the XGATE (this directory's) and one that runs it on the CPU (ports/s12-sci, which
   defines these in its HAL header and sets LINP_ENGINE_ON_XGATE 0). The defaults below are the XGATE port's own, unchanged. ---- */
#if LINP_ENGINE_ON_XGATE
#define LINP_CMD_KICK() ((void)0)                       /* the XGATE takes the commands when the software trigger is set (LINP_CPU_TRIGGER_XGATE, after the critical section) */
#ifndef LINP_SCI_BASE_OF                         /* a target build of the XGATE port takes the bases from the part header (its linp_hal.h; PORT-CONTRACT.md 2.3) */
#define LINP_SCI_BASE_OF(s) ((s == 0U) ? 0x00C8U : ((s == 1U) ? 0x00D0U : 0x00B8U))     /* `s` is a plain variable at the one use */     /* SCI0, SCI1, SCI2 register blocks of the MC9S12XE (RM appendix E) */
#endif
#define LINP_IRQ_ROUTE_SETUP()                                                                                         \
    {                                                                                                                  \
        LINP_ROUTE_TO_XGATE(LINP_CH_PIT0, 1U);          /* routed BEFORE the PIT runs: no tick may reach the CPU's own vector */ \
        LINP_ROUTE_TO_XGATE(LINP_CH_SWT0, 1U);                                                                         \
    }
#define LINP_IRQ_ROUTE_SCI(ch) LINP_ROUTE_TO_XGATE((ch), 1U)
#define LINP_NEED_EVEN_BLOCKS 1                         /* the XGATE's word accesses fault on an odd address (RM 10.8.1, 3.4.3.1) */
#define LINP_IRQ_LEVEL_OF(sci) LINP_XGPRIO_READ()        /* the level the diagnostics report: INT_XGPRIO, the one level of every XGATE-to-CPU interrupt */
/* what LIN_DRV_Init refuses for: an instance that is not part of the build, or the XGATE off (XGMCTL.XGE clear, RM 10.3.1.1); blocks at an odd address, or the XGATE's interrupts to the CPU off
   (XGMCTL.XGIE clear: the engine would run and the CPU never hear it, RM 6.4.3.1). A CPU-engine port has no second half of either condition: a constant condition is a compiler message. */
#define LINP_INIT_REFUSED_ENGINE(c) (((c)->sh == (linp_inst_t *)0) || !LINP_XGATE_RUNNING())
#define LINP_INIT_REFUSED_BLOCKS() ((shared_even == 0U) || !LINP_XGIE_SET())
#endif

/* A host build's hook (its HAL header defines it; nothing on a part): the activity report below, noted to the bench as an event for a byte (LP-11.9), apart from the timer service's
   timeouts, so that a scenario that asks for the node's last event sees it. */
#ifndef LINP_TEST_NOTE_ACTIVITY
#define LINP_TEST_NOTE_ACTIVITY(sci) ((void)0)
#endif

#if LINP_ENGINE_ON_XGATE
#define LINP_NSCI 3U
#else
/* cpu[] is indexed by the SCI number, 28 bytes an entry: a CPU-engine build keeps entries only up to the highest SCI it has (RAM-STRATEGY.md, lever c); an instance above that is refused as
   an unknown instance, as the XGATE build refuses an SCI it has not routed */
#define LINP_NSCI (LINP_SCI2_ENABLED ? 3U : (LINP_SCI1_ENABLED ? 2U : 1U))
#endif
#define LINP_STATUS_OK ((lin_status_t)STATUS_SUCCESS)

/* PIT0 load for the tick: time-out = (PITMTLD + 1) * (PITLD + 1) / f_bus with PITMTLD = 0 (RM 17.4.1): 24000 counts at 48 MHz for 500 us. */
#define LINP_PIT_LOAD (((LINP_BUS_HZ / 1000000UL) * LINP_TICK_US) - 1UL)
typedef char linp_chk_pit[(LINP_PIT_LOAD <= 65535UL) ? 1 : -1];

typedef struct
{
    linp_inst_t *sh;            /* the shared block, NULL when this SCI is not part of the build */
    lin_state_t *st;            /* the core's driver state for this instance (NULL before LIN_DRV_Init) */
    lin_callback_t cb;
    uint8_t epoch;              /* mirror of sh->epoch (W:CPU) */
    uint8_t act_seen;           /* engine activity counter at the last tick */
    uint8_t masked;             /* LIN_DRV_DisableIRQ: no hand-off and no tick for this instance */
    uint8_t armed;              /* a timeout counter has been set for the transfer in progress */
    uint16_t arm_tick;          /* the engine's tick count when it was armed: ticks the engine counted before that do not count against it */
    uint8_t decided;            /* a decision call was made inside the PID callback */
    uint8_t in_pid;             /* the PID callback is running */
    uint8_t fseq_cb;            /* frame sequence of the PID event being handled */
    uint8_t cur_id;             /* id of the frame in progress, for the timeout event */
    uint8_t *rxbuf;             /* where ReceiveFrameData wants the response */
    uint8_t rxsize;
    uint16_t cmd_drop;
    uint16_t evt_stale;
    uint16_t handoffs;
    uint16_t hand_max;
} linp_cpu_t;

static linp_cpu_t cpu[LINP_NSCI];
static uint8_t setup_done;
static uint8_t shared_even;       /* the shared blocks sit at even addresses: the XGATE's word accesses fault on an odd one (set by setup_once) */
static uint16_t tick_seen;
static uint16_t replay_tick;    /* the number of the tick whose timeout service is running */
static uint8_t replay_active;
static uint16_t tick_replayed;
static uint16_t tick_lost;
static uint16_t lag_max;

#if LINP_TRACE_DEPTH > 0U
static linp_trace_t cpu_trace[LINP_TRACE_DEPTH];
static uint8_t cpu_trace_head;
static uint8_t cpu_trace_n;
#endif

/* ---- small helpers --------------------------------------------------------------------------------------------------------------------- */
static linp_inst_t *sh_of(uint32_t instance)
{
#if LINP_SCI0_ENABLED
    if (instance == 0U)
    {
        return &linp_sci0;
    }
#endif
#if LINP_SCI1_ENABLED
    if (instance == 1U)
    {
        return &linp_sci1;
    }
#endif
#if LINP_SCI2_ENABLED
    if (instance == 2U)
    {
        return &linp_sci2;
    }
#endif
    (void)instance;
    return (linp_inst_t *)0;
}

static uint8_t channel_of(uint32_t instance)
{
    if (instance == 0U)
    {
        return LINP_CH_SCI0;
    }
    if (instance == 1U)
    {
        return LINP_CH_SCI1;
    }
    return LINP_CH_SCI2;
}

static void trace_cpu(uint32_t instance, uint8_t kind, uint8_t a, uint8_t b)
{
#if LINP_TRACE_DEPTH > 0U
    uint8_t save;
    uint8_t h;

    LINP_IRQ_SAVE(save);
    h = cpu_trace_head;
    cpu_trace[h].t = LINP_TIME16();
    cpu_trace[h].tick = (uint8_t)(linp_glob.tick & 0xFFU);
    cpu_trace[h].kind = (uint8_t)(kind | (uint8_t)(instance << 4));
    cpu_trace[h].a = a;
    cpu_trace[h].b = b;
    cpu_trace_head = (uint8_t)((h + 1U) & (LINP_TRACE_DEPTH - 1U));
    if (cpu_trace_n < LINP_TRACE_DEPTH)
    {
        cpu_trace_n++;
    }
    LINP_IRQ_RESTORE(save);
#else
    (void)instance;
    (void)kind;
    (void)a;
    (void)b;
#endif
}

/* The XGATE's word loads and stores (LDW, STW: every 16-bit counter, the tick, the time stamps) need an even address; a misaligned one is an access error that the MMC
   signals to the XGATE (RM 10.8.1, 3.4.3.1) and the XGATE stops. The HC12 compiler packs objects, so the address of a block is whatever the linker gives it: it is
   even when the linker parameter file aligns every object larger than a byte in the RAM regions (`ALIGN 2[1:1]` in the CodeWarrior SmartLinker, which
   INTEGRATION.md section 2 item 6 makes a requirement), and tests/ports/s12x-xgate/port_map_lint.py checks the map. This is the last line: a block at an odd address
   stops the port at the first init, with the interface refused (LP-11.10), before a channel is routed or the PIT started. LINP_ADDR_SKEW is 0 on the part; the host tests
   move it to show the refusal. */
static uint8_t blocks_even(void)
{
    uint8_t ok;

    ok = 1U;
#if LINP_NEED_EVEN_BLOCKS
    if (((((unsigned long)(const void *)&linp_glob) + LINP_ADDR_SKEW) & 1U) != 0U)
    {
        ok = 0U;
    }
#if LINP_SCI0_ENABLED
    if (((((unsigned long)(const void *)&linp_sci0) + LINP_ADDR_SKEW) & 1U) != 0U)
    {
        ok = 0U;
    }
#endif
#if LINP_SCI1_ENABLED
    if (((((unsigned long)(const void *)&linp_sci1) + LINP_ADDR_SKEW) & 1U) != 0U)
    {
        ok = 0U;
    }
#endif
#if LINP_SCI2_ENABLED
    if (((((unsigned long)(const void *)&linp_sci2) + LINP_ADDR_SKEW) & 1U) != 0U)
    {
        ok = 0U;
    }
#endif
#endif
    return ok;
}

/* One-time setup, before any XGATE channel of the port is routed: clear the shared blocks (the only moment the CPU writes the engine's fields,
   DESIGN.md 3.5), set their init fields, route the tick and the software trigger, start the PIT. */
static void setup_once(void)
{
    volatile uint8_t *q;
    uint16_t i;
    uint8_t s;
    uint8_t save;

    if (setup_done != 0U)
    {
        return;
    }
    shared_even = blocks_even();
    if (shared_even == 0U)
    {
        setup_done = 1U;                   /* nothing is cleared, routed or started: LIN_DRV_Init refuses every interface */
        return;
    }
    q = (volatile uint8_t *)&linp_glob;
    for (i = 0U; i < (uint16_t)sizeof(linp_glob); i++)
    {
        q[i] = 0U;
    }
    for (s = 0U; s < LINP_NSCI; s++)
    {
        linp_inst_t *sh;

        sh = sh_of(s);
        cpu[s].sh = sh;
        cpu[s].st = (lin_state_t *)0;
        if (sh != (linp_inst_t *)0)
        {
            q = (volatile uint8_t *)sh;
            for (i = 0U; i < (uint16_t)sizeof(linp_inst_t); i++)
            {
                q[i] = 0U;
            }
            sh->base = LINP_SCI_BASE_OF(s);                                      /* the register block of this SCI (the part's: XE RM appendix E) */
            sh->sci = s;
            sh->slot = s;
        }
    }
    LINP_IRQ_SAVE(save);
    LINP_IRQ_ROUTE_SETUP();
    LINP_IRQ_RESTORE(save);
    LINP_PIT0_SETUP(LINP_PIT_LOAD);
    tick_seen = 0U;
    setup_done = 1U;
}

/* Queue a command for the engine and set the software trigger. `force` makes it a mode-forcing command: it starts a new epoch, and the events the
   engine posted before it takes the command are then ignored (DESIGN.md 3.4). Returns 0, or 1 when the ring is full (nothing changed). */
static uint8_t cmd_post(linp_cpu_t *c, uint8_t op, uint8_t a, uint8_t n, const uint8_t *d, uint8_t force)
{
    linp_inst_t *sh;
    uint8_t save;
    uint8_t h;
    uint8_t nx;
    uint8_t i;
    uint8_t ep;
    uint16_t spin;

    sh = c->sh;
    LINP_IRQ_SAVE(save);
    h = sh->cmd_head;
    nx = (uint8_t)((h + 1U) & (LINP_CMD_DEPTH - 1U));
    for (spin = 0U; (nx == sh->cmd_tail) && (spin < LINP_CMD_SPIN); spin++)
    {
        LINP_CMD_WAIT();                   /* the ring is full: the engine takes a command within tens of microseconds, wait for it (bounded) */
    }
    if (nx == sh->cmd_tail)
    {
        c->cmd_drop = (uint16_t)(c->cmd_drop + 1U);
        LINP_IRQ_RESTORE(save);
        return 1U;
    }
    ep = c->epoch;
    if (force != 0U)
    {
        ep = (uint8_t)(ep + 1U);
    }
    sh->cmd[h].op = op;
    sh->cmd[h].a = a;
    sh->cmd[h].n = n;
    sh->cmd[h].ep = ep;
    for (i = 0U; (i < n) && (d != (const uint8_t *)0) && (i < 8U); i++)
    {
        sh->cmd[h].d[i] = d[i];
    }
    LINP_TESTPOINT(1U);                              /* the entry is complete, not yet visible */
    if (force != 0U)
    {
        c->epoch = ep;
        sh->epoch = ep;
    }
    sh->cmd_head = nx;                               /* published last */
    LINP_TESTPOINT(2U);
    LINP_CMD_KICK();                                 /* a CPU-engine port runs the commands now, still inside the critical section (nothing else may enter the engine) */
    LINP_IRQ_RESTORE(save);
    LINP_CPU_TRIGGER_XGATE();
    return 0U;
}

/* note = 0 for the synthetic 'something happened on the bus' event of LIN_DRV_TimeoutService, which is no driver event the bench model counts */
static void emit(uint32_t instance, linp_cpu_t *c, uint8_t ev, uint8_t id, uint8_t note)
{
    c->st->currentEventId = (lin_event_id_t)ev;
    c->st->currentId = id;
    if (note != 0U)
    {
        LINP_TEST_NOTE_EVENT(instance, ev);
    }
    if (c->cb != (lin_callback_t)0)
    {
        c->cb(instance, c->st);
    }
}

/* ---- the hand-off: one event of the engine becomes the core's callback ----------------------------------------------------------------- */
static void process_evt(uint32_t instance, linp_cpu_t *c, const linp_evt_t *e)
{
    lin_state_t *st;
    uint8_t ev;
    uint8_t i;
    uint8_t n;

    st = c->st;
    ev = e->ev;
    if (st == (lin_state_t *)0)
    {
        return;
    }
    if (e->ep != c->epoch)
    {
        c->evt_stale = (uint16_t)(c->evt_stale + 1U);
        trace_cpu(instance, LINP_T_STALE, ev, e->id);
        return;
    }
    trace_cpu(instance, LINP_T_HANDOFF, ev, e->id);
    LINP_TESTPOINT(3U);
    if (ev == LINP_EV_PID_OK)
    {
        st->currentNodeState = LIN_NODE_STATE_RECV_PID;
        c->cur_id = e->id;
        c->fseq_cb = e->n;
        c->decided = 0U;
        c->in_pid = 1U;
        emit(instance, c, ev, e->id, 1U);
        c->in_pid = 0U;
        if (c->decided == 0U)
        {
            /* the core made no call: no response is expected (docs/BENCH.md item 4) */
            (void)cmd_post(c, LINP_OP_IGNORE, c->fseq_cb, 0U, (const uint8_t *)0, 0U);
            if (st->currentNodeState == LIN_NODE_STATE_RECV_PID)
            {
                st->currentNodeState = LIN_NODE_STATE_IDLE;
            }
        }
    }
    else if (ev == LINP_EV_BREAK_OK)
    {
        st->currentNodeState = LIN_NODE_STATE_RECV_SYNC;
        emit(instance, c, ev, 0U, 1U);
    }
    else if (ev == LINP_EV_SYNC_OK)
    {
        st->currentNodeState = LIN_NODE_STATE_RECV_PID;
        emit(instance, c, ev, 0U, 1U);
    }
    else if (ev == LINP_EV_RX_COMPLETED)
    {
        if (c->rxbuf != (uint8_t *)0)
        {
            n = (e->n < c->rxsize) ? e->n : c->rxsize;
            for (i = 0U; i < n; i++)
            {
                c->rxbuf[i] = e->d[i];
            }
        }
        st->currentNodeState = LIN_NODE_STATE_IDLE;
        emit(instance, c, ev, e->id, 1U);
    }
    else if (ev == LINP_EV_RX_OVERRUN)
    {
        emit(instance, c, ev, e->id, 1U);              /* the byte is lost, the frame goes on without it: no state change */
    }
    else if (ev == LINP_EV_WAKEUP)
    {
        st->currentNodeState = LIN_NODE_STATE_IDLE;
        emit(instance, c, ev, 0U, 1U);
    }
    else if (ev == LINP_EV_FRAME_ERROR)
    {
        if (st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
        {
            st->currentNodeState = LIN_NODE_STATE_IDLE;
        }
        emit(instance, c, ev, e->id, 1U);
    }
    else
    {
        /* TX_COMPLETED, CHECKSUM_ERROR, READBACK_ERROR, PID_ERROR, SYNC_ERROR, SHORT_RESPONSE: the transfer is over; idle BEFORE the callback */
        st->currentNodeState = LIN_NODE_STATE_IDLE;
        emit(instance, c, ev, e->id, 1U);
    }
    LINP_TESTPOINT(4U);
}

/* Serve the events the engine posted. `before` selects which: 0 = every event in the ring; otherwise only those posted before engine tick number
   `before` (low byte), i.e. the ones that happened before the tick the caller is about to run (DESIGN.md 3.6). */
static void drain(uint32_t instance, linp_cpu_t *c, uint8_t use_limit, uint8_t before)
{
    linp_inst_t *sh;
    uint8_t t;
    uint8_t n;
    uint8_t age;

    sh = c->sh;
    n = 0U;
    while ((sh->evt_tail != sh->evt_head) && (n < (uint8_t)(2U * LINP_EVT_DEPTH)))
    {
        t = sh->evt_tail;
        if (use_limit != 0U)
        {
            age = (uint8_t)(before - sh->evt[t].tk);          /* ticks between the event and the tick about to run, modulo 256 */
            if ((age == 0U) || (age >= 128U))
            {
                break;                                        /* posted during or after that tick: not yet */
            }
        }
        process_evt(instance, c, &sh->evt[t]);
        sh->evt_tail = (uint8_t)((t + 1U) & (LINP_EVT_DEPTH - 1U));      /* the entry stays the CPU's until now: the engine cannot overwrite it */
        n++;
    }
    if (n != 0U)
    {
        c->handoffs = (uint16_t)(c->handoffs + 1U);
        if (n > c->hand_max)
        {
            c->hand_max = n;
        }
    }
}

/* The XGATE-to-CPU leg of every channel of the port (SCI0, SCI1, SCI2, SWT0) calls this: it serves every instance, whichever channel fired. */
void linp_cpu_handoff(void)
{
    uint8_t s;

    for (s = 0U; s < LINP_NSCI; s++)
    {
        if ((cpu[s].sh != (linp_inst_t *)0) && (cpu[s].masked == 0U))
        {
            drain((uint32_t)s, &cpu[s], 0U, 0U);
        }
    }
}

/* The PIT0 leg: run the core's timeout service once per 500 us tick the engine counted, however late this interrupt is. */
void linp_cpu_tick(void)
{
    uint16_t now;
    uint16_t d;
    uint16_t first;
    uint16_t k;
    uint8_t s;
    l_ifc_handle ifc;

    now = linp_glob.tick;
    d = (uint16_t)(now - tick_seen);
    if (d == 0U)
    {
        return;
    }
    tick_seen = now;
    if (d > lag_max)
    {
        lag_max = d;
    }
    if (d > LINP_TICK_REPLAY_MAX)
    {
        tick_lost = (uint16_t)(tick_lost + (d - LINP_TICK_REPLAY_MAX));
        d = LINP_TICK_REPLAY_MAX;
    }
    if (d > 1U)
    {
        tick_replayed = (uint16_t)(tick_replayed + (d - 1U));
        trace_cpu(0U, LINP_T_TICKLAG, (uint8_t)d, 0U);
    }
    first = (uint16_t)(now - d + 1U);                    /* the number of the first tick to run */
    for (k = 0U; k < d; k++)
    {
        for (s = 0U; s < LINP_NSCI; s++)
        {
            if ((cpu[s].sh != (linp_inst_t *)0) && (cpu[s].st != (lin_state_t *)0) && (cpu[s].masked == 0U) && (s < HARDWARE_INSTANCE_COUNT))
            {
                /* what the engine saw before this tick comes first: a response that was complete on the wire before the core's deadline is not a timeout, however late this interrupt is */
                drain((uint32_t)s, &cpu[s], 1U, (uint8_t)((first + k) & 0xFFU));
                ifc = g_lin_hardware_ifc[s];
                if (ifc != (l_ifc_handle)255)
                {
                    replay_tick = (uint16_t)(first + k);
                    replay_active = 1U;
                    lin_lld_timeout_service(ifc);
                    replay_active = 0U;
                }
            }
        }
    }
}

#if defined(LINP_TARGET_HOST)
/* The host models start every run from a cold start: forget the port's one-time setup and its CPU-side state. */
void linp_cpu_host_reset(void)
{
    uint8_t i;
    uint8_t *q;

    q = (uint8_t *)cpu;
    for (i = 0U; i < (uint8_t)sizeof(cpu); i++)
    {
        q[i] = 0U;
    }
    setup_done = 0U;
    shared_even = 0U;
    replay_active = 0U;
    tick_seen = 0U;
    tick_replayed = 0U;
    tick_lost = 0U;
    lag_max = 0U;
#if LINP_TRACE_DEPTH > 0U
    cpu_trace_head = 0U;
    cpu_trace_n = 0U;
#endif
}
#endif

/* ---- LIN_DRV_* ---------------------------------------------------------------------------------------------------------------------- */
lin_status_t LIN_DRV_Init(uint32_t instance, lin_user_config_t *linUserConfig, lin_state_t *linCurrentState)
{
    linp_cpu_t *c;
    uint32_t baud;
    uint32_t sbr;
    uint32_t actual;
    uint32_t diff;
    uint32_t permille;
    uint8_t save;

    if ((instance >= LINP_NSCI) || (linUserConfig == (lin_user_config_t *)0) || (linCurrentState == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    /* LP-11.10 (revision 7): an Init that fails leaves no trace. Every refusal below is decided before the one-time setup, which clears the blocks, routes the tick and the
       trigger channels and starts the PIT: a failed Init of an instance touches nothing of the hardware, the rings or the counters, its own or another's. */
    c = &cpu[instance];
    c->sh = sh_of(instance);                  /* the handle to the block (setup_once sets the same for every SCI); the refusals read it */
    if (setup_done == 0U)
    {
        shared_even = blocks_even();
    }
    if (LINP_INIT_REFUSED_ENGINE(c))
    {
        return LIN_ERROR;                  /* not part of this build, or the XGATE is off: the interface stays unusable but safe (LP-11.10) */
    }
    if (LINP_INIT_REFUSED_BLOCKS())
    {
        return LIN_ERROR;                  /* the shared blocks are at an odd address (the XGATE would fault), or XGMCTL.XGIE is clear: the engine would run and the CPU never hear it (RM 6.4.3.1, 10.3.1.1) */
    }
#if defined(LINP_TARGET_HOST)
    if (!LINP_TEST_INSTANCE_OK(instance))
    {
        return LIN_ERROR;                  /* the host model refuses an instance that is not attached to a bus: a node that is not there */
    }
#endif
    baud = linUserConfig->baudRate;
    if (baud == 0UL)
    {
        return LIN_ERROR;
    }
    sbr = (uint32_t)((LINP_BUS_HZ + (8UL * baud)) / (16UL * baud));
    if ((sbr == 0UL) || (sbr > 0x1FFFUL))
    {
        return LIN_ERROR;
    }
    actual = (uint32_t)(LINP_BUS_HZ / (16UL * sbr));
    diff = (actual > baud) ? (actual - baud) : (baud - actual);
    permille = linUserConfig->nodeFunction ? 5UL : 15UL;      /* LP-2.1: a commander within 0.5 %, a responder within 1.5 % */
    if ((diff * 1000UL) > (baud * permille))
    {
        return LIN_ERROR;
    }
    setup_once();                              /* the first Init that is going to succeed starts the port */
    c->st = linCurrentState;
    c->masked = 0U;
    c->armed = 0U;
    c->decided = 0U;
    c->in_pid = 0U;
    c->rxbuf = (uint8_t *)0;
    c->rxsize = 0U;
    c->epoch = c->sh->epoch;               /* the CPU's own field; the epoch counts on across re-initialisations */
    c->act_seen = c->sh->activity;
    linCurrentState->timeoutCounter = 0U;
    linCurrentState->timeoutCounterFlag = false;
    linCurrentState->rxSize = 0U;
    linCurrentState->currentNodeState = LIN_NODE_STATE_IDLE;
    LINP_TEST_BIND(instance, linCurrentState);
    LINP_IRQ_SAVE(save);
    {
        uint8_t ch;

        ch = channel_of(instance);
        LINP_IRQ_ROUTE_SCI(ch);
    }
    LINP_IRQ_RESTORE(save);
    if (cmd_post(c, LINP_OP_INIT, (uint8_t)(sbr >> 8), (uint8_t)(sbr & 0xFFUL), (const uint8_t *)0, 1U) != 0U)
    {
        c->st = (lin_state_t *)0;
        return LIN_ERROR;
    }
    trace_cpu(instance, LINP_T_CMD, LINP_OP_INIT, 0U);
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_Deinit(uint32_t instance)
{
    linp_cpu_t *c;

    if (instance >= LINP_NSCI)
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    if ((c->sh == (linp_inst_t *)0) || (c->st == (lin_state_t *)0))
    {
        return LIN_ERROR;                  /* never initialised, failed to initialise, or already shut down: an error and nothing else (LP-11.10) */
    }
    (void)cmd_post(c, LINP_OP_DEINIT, 0U, 0U, (const uint8_t *)0, 1U);
    c->st->currentNodeState = LIN_NODE_STATE_UNINIT;
    c->st = (lin_state_t *)0;
    return LINP_STATUS_OK;
}

lin_callback_t LIN_DRV_InstallCallback(uint32_t instance, lin_callback_t function)
{
    lin_callback_t old;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return (lin_callback_t)0;          /* an instance that is not initialised keeps no callback (LP-11.10); the core installs it after a successful Init */
    }
    old = cpu[instance].cb;
    cpu[instance].cb = function;
    LINP_TEST_BIND_CB(instance, function);
    return old;
}

lin_status_t LIN_DRV_EnableIRQ(uint32_t instance)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;                  /* not initialised: an error and no effect (LP-11.10) */
    }
    c = &cpu[instance];
    c->masked = 0U;
    (void)cmd_post(c, LINP_OP_NUDGE, 0U, 0U, (const uint8_t *)0, 0U);           /* whatever queued up meanwhile is served by an interrupt, not by this caller */
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_DisableIRQ(uint32_t instance)
{
    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;                  /* not initialised: an error and no effect (LP-11.10) */
    }
    cpu[instance].masked = 1U;
    return LINP_STATUS_OK;
}

void LIN_SetTimeoutCounter(uint32_t instance, uint32_t timeoutValue)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return;
    }
    c = &cpu[instance];
    c->st->timeoutCounter = timeoutValue;
    c->st->timeoutCounterFlag = false;
    c->armed = 1U;
    c->arm_tick = linp_glob.tick;
}

/* Called every TIME_OUT_UNIT_US by lin_lld_timeout_service (which the tick above calls). Two jobs: restart the core's idle count when the engine saw
   any byte, break or edge since the last tick (LP-11.9: an event for every one), and the response timeout (same convention as the core's own
   counters: expiry on tick n + 1). */
void LIN_DRV_TimeoutService(uint32_t instance)
{
    linp_cpu_t *c;
    lin_state_t *st;
    uint8_t act;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return;
    }
    c = &cpu[instance];
    st = c->st;
    act = c->sh->activity;
    if (act != c->act_seen)
    {
        c->act_seen = act;
        st->timeoutCounterFlag = false;
        LINP_TEST_NOTE_ACTIVITY(instance);
        emit(instance, c, LIN_NO_EVENT, c->cur_id, 0U);                /* no event, no flag: the core restarts its idle count and does nothing else */
    }
    if ((c->armed != 0U) && ((st->currentNodeState == LIN_NODE_STATE_RECV_DATA) || (st->currentNodeState == LIN_NODE_STATE_SEND_DATA)) &&
        ((replay_active == 0U) || ((int16_t)(uint16_t)(replay_tick - c->arm_tick) > 0)))
    {
        if (st->timeoutCounter > 0U)
        {
            st->timeoutCounter--;
        }
        else
        {
            c->armed = 0U;
            st->timeoutCounterFlag = true;
            trace_cpu(instance, LINP_T_HANDOFF, LIN_NO_EVENT, c->cur_id);          /* the response timeout: a = 0 */
            emit(instance, c, LIN_NO_EVENT, c->cur_id, 1U);
            st->timeoutCounterFlag = false;
            (void)cmd_post(c, LINP_OP_ABORT, 0U, 0U, (const uint8_t *)0, 1U);
            if (st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
            {
                st->currentNodeState = LIN_NODE_STATE_IDLE;
            }
        }
    }
}

lin_status_t LIN_DRV_MasterSendHeader(uint32_t instance, uint8_t id)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    /* LP-11.6: also from sleep. The engine's own break is the wake-up; the state becomes SEND_BREAK_FIELD now and the events bring it on from there. */
    c->cur_id = (uint8_t)(id & 0x3FU);
    c->st->currentId = c->cur_id;
    c->st->currentNodeState = LIN_NODE_STATE_SEND_BREAK_FIELD;
    if (cmd_post(c, LINP_OP_HEADER, c->cur_id, 0U, (const uint8_t *)0, 0U) != 0U)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        return LIN_TX_BUSY;
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_SendFrameData(uint32_t instance, const uint8_t *txBuff, uint8_t txSize)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0) || (txBuff == (const uint8_t *)0) || (txSize == 0U) || (txSize > 8U))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    c->decided = 1U;
    c->st->currentNodeState = LIN_NODE_STATE_SEND_DATA;
    trace_cpu(instance, LINP_T_DECIDE, LINP_OP_SEND, txSize);
    if (cmd_post(c, LINP_OP_SEND, c->fseq_cb, txSize, txBuff, 0U) != 0U)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        return LIN_TX_BUSY;
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_ReceiveFrameData(uint32_t instance, uint8_t *rxBuff, uint8_t rxSize)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0) || (rxBuff == (uint8_t *)0) || (rxSize == 0U) || (rxSize > 8U))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    c->decided = 1U;
    c->rxbuf = rxBuff;
    c->rxsize = rxSize;
    c->st->rxSize = rxSize;                 /* the requested size: the core compares it with what is still missing (item 7) */
    c->st->timeoutCounterFlag = false;
    c->st->currentNodeState = LIN_NODE_STATE_RECV_DATA;
    trace_cpu(instance, LINP_T_DECIDE, LINP_OP_RECV, rxSize);
    if (cmd_post(c, LINP_OP_RECV, c->fseq_cb, rxSize, (const uint8_t *)0, 0U) != 0U)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        return LIN_RX_BUSY;
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_AbortTransferData(uint32_t instance)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    if (c->in_pid != 0U)
    {
        /* the core's answer to a PID that is not its own: ignore this frame's response, nothing else changes */
        c->decided = 1U;
        trace_cpu(instance, LINP_T_DECIDE, LINP_OP_IGNORE, 0U);
        (void)cmd_post(c, LINP_OP_IGNORE, c->fseq_cb, 0U, (const uint8_t *)0, 0U);
        if (c->st->currentNodeState == LIN_NODE_STATE_RECV_PID)
        {
            c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        }
        return LINP_STATUS_OK;
    }
    if (c->st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        (void)cmd_post(c, LINP_OP_ABORT, 0U, 0U, (const uint8_t *)0, 1U);
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_GetReceiveStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    linp_cpu_t *c;
    uint8_t got;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0) || (bytesRemaining == (uint8_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    got = c->sh->rx_cnt;
    if (got > c->st->rxSize)
    {
        got = c->st->rxSize;
    }
    *bytesRemaining = (uint8_t)(c->st->rxSize - got);
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_GetTransmitStatus(uint32_t instance, uint8_t *bytesRemaining)
{
    linp_cpu_t *c;
    uint8_t got;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0) || (bytesRemaining == (uint8_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    if ((c->st->currentNodeState == LIN_NODE_STATE_SEND_DATA) && (c->sh->n <= 8U))      /* n is 0xFF until the decision, then 1..8 */
    {
        got = c->sh->k;                     /* bytes of the response (checksum included) whose echo came back */
        if (got > (uint8_t)(c->sh->n + 1U))
        {
            got = (uint8_t)(c->sh->n + 1U);
        }
        *bytesRemaining = (uint8_t)(c->sh->n + 1U - got);
    }
    else
    {
        *bytesRemaining = 0U;
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_GoToSleepMode(uint32_t instance)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    c->st->currentNodeState = LIN_NODE_STATE_SLEEP_MODE;                 /* now: the caller may ask LIN_DRV_GetCurrentNodeState at once */
    if (cmd_post(c, LINP_OP_SLEEP, 0U, 0U, (const uint8_t *)0, 1U) != 0U)
    {
        return LIN_TX_BUSY;
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_GotoIdleState(uint32_t instance)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    if (c->st->currentNodeState != LIN_NODE_STATE_SLEEP_MODE)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
        (void)cmd_post(c, LINP_OP_IDLE, 0U, 0U, (const uint8_t *)0, 1U);
    }
    return LINP_STATUS_OK;
}

lin_status_t LIN_DRV_SendWakeupSignal(uint32_t instance)
{
    linp_cpu_t *c;

    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_ERROR;
    }
    c = &cpu[instance];
    if (c->st->currentNodeState == LIN_NODE_STATE_SLEEP_MODE)
    {
        c->st->currentNodeState = LIN_NODE_STATE_IDLE;
    }
    if (cmd_post(c, LINP_OP_WAKEUP, 0U, 0U, (const uint8_t *)0, 1U) != 0U)
    {
        return LIN_TX_BUSY;
    }
    return LINP_STATUS_OK;
}

lin_node_state_t LIN_DRV_GetCurrentNodeState(uint32_t instance)
{
    if ((instance >= LINP_NSCI) || (cpu[instance].st == (lin_state_t *)0))
    {
        return LIN_NODE_STATE_UNINIT;
    }
    return cpu[instance].st->currentNodeState;
}

/* ---- instrumentation ----------------------------------------------------------------------------------------------------------------- */
/* A frame total of the engine, whole: the high word, the low word and the high word again until the two readings of the high word agree (a carry in between). */
static unsigned long ctr32_get(const linp_u32 *c)
{
    linp_u16 hi;
    linp_u16 lo;
    uint8_t tries;

    hi = c->hi;
    lo = c->lo;
    for (tries = 0U; (tries < 4U) && (c->hi != hi); tries++)
    {
        hi = c->hi;
        lo = c->lo;
    }
    return (((unsigned long)hi) << 16) | (unsigned long)lo;
}

static void counters_get(const linp_xgcnt_t *s, linp_diag_cnt_t *d)
{
    d->brk = ctr32_get(&s->brk);
    d->fe = s->fe;
    d->ovr = s->ovr;
    d->nf = s->nf;
    d->csum = s->csum;
    d->rdbk = s->rdbk;
    d->berr = s->berr;
    d->hdr = s->hdr;
    d->shrt = s->shrt;
    d->wake = s->wake;
    d->rx_ok = ctr32_get(&s->rx_ok);
    d->tx_ok = ctr32_get(&s->tx_ok);
    d->evdrop = s->evdrop;
    d->stale = s->stale;
    d->dec_n = ctr32_get(&s->dec_n);
    d->dec_last = s->dec_last;
    d->dec_max = s->dec_max;
    d->thr_max = s->thr_max;
    d->orphan = s->orphan;
}

unsigned char LINP_DiagGet(unsigned char sci, linp_diag_t *out)
{
    const linp_cpu_t *c;
    const linp_inst_t *sh;
    uint8_t i;
    uint8_t *q;

    q = (uint8_t *)out;
    for (i = 0U; i < (uint8_t)sizeof(linp_diag_t); i++)
    {
        q[i] = 0U;
    }
    out->sci = sci;
    if (sci >= LINP_NSCI)
    {
        return 1U;
    }
    c = &cpu[sci];
    sh = sh_of(sci);
    if (sh == (const linp_inst_t *)0)
    {
        return 1U;
    }
    out->enabled = 1U;
    out->mode = sh->mode;
    out->node_state = (c->st != (lin_state_t *)0) ? (uint8_t)c->st->currentNodeState : 0U;
    out->epoch = c->epoch;
    out->xgprio = (uint8_t)LINP_IRQ_LEVEL_OF(sci);
    out->xgie = (uint8_t)(LINP_XGIE_SET() ? 1U : 0U);
    out->shared_even = shared_even;
    out->tick = linp_glob.tick;
    counters_get(&sh->cnt, &out->xg);
    out->cmd_drop = c->cmd_drop;
    out->evt_stale = c->evt_stale;
    out->handoffs = c->handoffs;
    out->hand_max = c->hand_max;
    out->tick_replayed = tick_replayed;
    out->tick_merged = linp_glob.tick_merged;
    out->tick_lost = (uint16_t)(tick_lost + linp_glob.tick_merged);
    out->lag_max = lag_max;
    return 0U;
}

unsigned char LINP_DiagTrace(unsigned char which, unsigned char idx, linp_trace_t *out)
{
#if LINP_TRACE_DEPTH > 0U
    uint8_t n;
    uint8_t head;
    uint8_t first;

    if (which == 0U)
    {
        n = (uint8_t)LINP_TRACE_DEPTH;
        head = linp_glob.xg_trace_head;
    }
    else
    {
        n = cpu_trace_n;
        head = cpu_trace_head;
    }
    if (idx >= n)
    {
        return n;
    }
    first = (uint8_t)((head + LINP_TRACE_DEPTH - n) & (LINP_TRACE_DEPTH - 1U));
    first = (uint8_t)((first + idx) & (LINP_TRACE_DEPTH - 1U));
    *out = (which == 0U) ? linp_glob.xg_trace[first] : cpu_trace[first];
    return n;
#else
    (void)which;
    (void)idx;
    (void)out;
    return 0U;
#endif
}

void LINP_DiagClear(unsigned char sci)
{
    if (sci < LINP_NSCI)
    {
        cpu[sci].cmd_drop = 0U;
        cpu[sci].evt_stale = 0U;
        cpu[sci].handoffs = 0U;
        cpu[sci].hand_max = 0U;
    }
    tick_replayed = 0U;
    tick_lost = 0U;
    lag_max = 0U;
}
