/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * soak.c - stress and invariants for the open core under the unmodified driver model tests/bench/vbus.c.
 *
 * Built against the generated configuration of tests/fixtures/bench_pair.toml (SOAK_CFG=1), bench_dualcmd.toml (2) or
 * bench_dualresp.toml (3) by tests/review/d2/soak.py. Runs "episodes" (one forked process each, so the core's global state
 * starts clean) made of phases: ACTIVE (random faults, schedule switches, wake-ups, sleep requests, signal writes, flag clears),
 * PARK (NULL schedule, long quiet times: sleep rules, G-9), CLEAN (no faults: liveness and convergence). Every timer tick
 * (TIME_OUT_UNIT_US) the invariants listed below are checked. The invariants are derived from spec/lincp-profile.md, not
 * from the core's code; where the driver model has to be replicated to predict what a node saw (faults act per listener),
 * the prediction is made from the frame log of vbus and the harness's own record of the faults it injected.
 *
 *   INV_STATE     node state is one of the defined states, never UNINIT after init                     (LP-11.2)
 *   INV_STUCK     no node stays in a header or response state longer than T_Frame_Maximum + margin      (LP-2.7, LP-11.4)
 *   INV_CNT_*     idle/frame/schedule counters stay inside their configured range, no wrap              (LP-8.3, LP-3.x)
 *   INV_SCHED     active schedule and entry inside the tables; l_sch_set semantics (LP-3.3)
 *   INV_GRID      headers of a commander start on its time-base grid, never closer than the shortest slot, never from NULL
 *   INV_STALL     a commander with a normal schedule active sends a header within one slot + margin    (LP-3.3, LP-11.6)
 *   INV_SLEEP_*   sleep only through a go-to-sleep command / idle 4..10 s (responders only) / application request;
 *                 a commander never sleeps by inactivity; legal wake causes; a sleeping node is deaf     (LP-8.1..8.5)
 *   INV_GTS_*     an intact go-to-sleep frame puts a responder (and the sending commander) to sleep      (LP-8.1, LP-8.2)
 *   INV_WAKE_LIVE a wake-up pulse wakes every sleeping node of the bus
 *   INV_FRAME_EFFECT  after every frame each subscribed frame buffer holds the frame's data if and only if the node
 *                 received it without error, and is unchanged otherwise (LP-5.3, LP-2.4); other frames unchanged
 *   INV_PUB       a published frame's wire data equals the node's buffer (atomic, LP-5.2); wire checksum rule (LP-2.4)
 *   INV_FLAG      frame flag set iff the frame completed without error, never set by a frame with an error (LP-6.1)
 *   INV_INDEP     (dual configurations, --indep) a different fault/action plan on one bus leaves the other bus's frame
 *                 log, events, buffers, flags and counters bit-identical (LP-9.1, LP-9.2)
 *   INV_CLEAN     in a fault-free window every interface is awake, completes frames, raises no error, sets every flag
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#include "lin_common_api.h"
#include "lin_app_names.h"
#include "vbus.h"
#include "bench_layout.h"

#ifndef SOAK_CFG
#error "define SOAK_CFG=1 (pair), 2 (dualcmd) or 3 (dualresp)"
#endif

typedef unsigned long long u64;

#define TICK_US ((unsigned long)TIME_OUT_UNIT_US)
#define TICK_NS ((u64)TIME_OUT_UNIT_US * 1000ULL)
#define BUFSZ LIN_FRAME_BUF_SIZE
#define NFRM LIN_NUM_OF_FRMS
#define BIT_NS VB_BIT_NS
#define EVAL_AFTER_NS 9500000ULL            /* a frame is evaluated this long after its break started */
#define STUCK_LIMIT_NS 12000000ULL          /* T_Frame_Maximum(8) = 9.04 ms plus the 1.4-tick timeout rounding and margin */
#define RING 64U
#define MAXFREC 96U
#define MAXPEND 4U
#define MAXV_PRINT 12

/* ---- configuration of this build ----------------------------------------------------------------------------------- */
typedef struct
{
    l_u8 id;
    l_u8 len;
    int pub;
    unsigned handle;
    unsigned off;
    const char *name;
} fdef_t;

typedef struct
{
    unsigned hw;
    unsigned bus;
    int cmdr;
    int nfr;
    fdef_t fr[6];
    u64 period_ns;      /* commander time base */
} idef_t;

#define FD(IFN, NAME, ID, LEN, PUB) { ID, LEN, PUB, BL_##IFN##_##NAME##_HANDLE, BL_##IFN##_##NAME##_OFFSET, #NAME }

static idef_t IF[2];
static unsigned NBUS;
static const char *CFG_NAME;

static void init_config(void)
{
#if SOAK_CFG == 1
    static const idef_t a = { LIN_LI0_HARDWARE_INSTANCE, 0U, 1, 6, { FD(LI0, CmdA, 1, 8, 1), FD(LI0, CmdB, 2, 3, 1), FD(LI0, RespA, 16, 8, 0), FD(LI0, RespB, 17, 2, 0), FD(LI0, SpareA, 40, 1, 0), FD(LI0, CmdC, 59, 4, 1) }, 0ULL };
    static const idef_t b = { LIN_LI1_HARDWARE_INSTANCE, 0U, 0, 5, { FD(LI1, CmdA, 1, 8, 0), FD(LI1, CmdB, 2, 3, 0), FD(LI1, RespA, 16, 8, 1), FD(LI1, RespB, 17, 2, 1), FD(LI1, CmdC, 59, 4, 0) }, 0ULL };
    CFG_NAME = "pair";
    NBUS = 1U;
#elif SOAK_CFG == 2
    static const idef_t a = { LIN_LI0_HARDWARE_INSTANCE, 0U, 1, 6, { FD(LI0, CmdA, 1, 8, 1), FD(LI0, CmdB, 2, 3, 1), FD(LI0, RespA, 16, 8, 0), FD(LI0, RespB, 17, 2, 0), FD(LI0, SpareA, 40, 1, 0), FD(LI0, CmdC, 59, 4, 1) }, 0ULL };
    static const idef_t b = { LIN_LI1_HARDWARE_INSTANCE, 1U, 1, 6, { FD(LI1, CmdA, 1, 8, 1), FD(LI1, CmdB, 2, 3, 1), FD(LI1, RespA, 16, 8, 0), FD(LI1, RespB, 17, 2, 0), FD(LI1, SpareA, 40, 1, 0), FD(LI1, CmdC, 59, 4, 1) }, 0ULL };
    CFG_NAME = "dualcmd";
    NBUS = 2U;
#else
    static const idef_t a = { LIN_LI0_HARDWARE_INSTANCE, 0U, 0, 5, { FD(LI0, CmdA, 1, 8, 0), FD(LI0, CmdB, 2, 3, 0), FD(LI0, RespA, 16, 8, 1), FD(LI0, RespB, 17, 2, 1), FD(LI0, CmdC, 59, 4, 0) }, 0ULL };
    static const idef_t b = { LIN_LI1_HARDWARE_INSTANCE, 1U, 0, 5, { FD(LI1, CmdA, 1, 8, 0), FD(LI1, CmdB, 2, 3, 0), FD(LI1, RespA, 16, 8, 1), FD(LI1, RespB, 17, 2, 1), FD(LI1, CmdC, 59, 4, 0) }, 0ULL };
    CFG_NAME = "dualresp";
    NBUS = 2U;
#endif
    IF[0] = a;
    IF[1] = b;
#if LIN_LI0_IS_COMMANDER
    IF[0].period_ns = (u64)LIN_LI0_TIME_BASE_US * 1000ULL;
#endif
#if LIN_LI1_IS_COMMANDER
    IF[1].period_ns = (u64)LIN_LI1_TIME_BASE_US * 1000ULL;
#endif
}

/* ---- random numbers ------------------------------------------------------------------------------------------------ */
typedef struct
{
    u64 s;
} rng_t;

static u64 rnext(rng_t *r)
{
    u64 x = r->s;

    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    r->s = x;
    return x * 0x2545F4914F6CDD1DULL;
}

static void rseed(rng_t *r, u64 seed)
{
    r->s = seed * 0x9E3779B97F4A7C15ULL + 0x1234567ULL;
    if (r->s == 0ULL)
    {
        r->s = 88172645463325252ULL;
    }
    (void)rnext(r);
    (void)rnext(r);
}

static unsigned rnd(rng_t *r, unsigned n)
{
    return (unsigned)((rnext(r) >> 20) % (u64)n);
}

static int chance(rng_t *r, unsigned one_in)
{
    return rnd(r, one_in) == 0U;
}

/* ---- results ------------------------------------------------------------------------------------------------------- */
enum
{
    INV_CONFIG, INV_STATE, INV_STUCK, INV_CNT_IDLE, INV_CNT_FRAME, INV_CNT_TICK, INV_SCHED, INV_SCH_SET, INV_GRID, INV_STALL,
    INV_SLEEP_CAUSE, INV_SLEEP_CMDR, INV_SLEEP_EARLY, INV_SLEEP_LIVE, INV_WAKE_CAUSE, INV_DEAF, INV_GTS_RESP, INV_GTS_CMDR,
    INV_WAKE_LIVE, INV_FRAME_EFFECT, INV_PUB, INV_CKSUM, INV_FLAG, INV_CLEAN, INV_INDEP, INV_N
};
static const char *const INV_NAME[INV_N] = {
    "CONFIG", "STATE", "STUCK", "CNT_IDLE", "CNT_FRAME", "CNT_TICK", "SCHED", "SCH_SET", "GRID", "STALL",
    "SLEEP_CAUSE", "SLEEP_CMDR", "SLEEP_EARLY", "SLEEP_LIVE", "WAKE_CAUSE", "DEAF", "GTS_RESP", "GTS_CMDR",
    "WAKE_LIVE", "FRAME_EFFECT", "PUB", "CKSUM", "FLAG", "CLEAN", "INDEP"
};

enum
{
    K_BIT_ONE, K_BIT_ALL, K_HDR_SYNC, K_HDR_PID, K_BREAK, K_DROP, K_SHORT, K_MUTE, K_FRAMING, K_N
};
static const char *const K_NAME[K_N] = { "bit error (one node)", "bit error (all nodes)", "sync byte error", "PID bit error", "break lost",
                                         "byte dropped", "short response", "no response (mute)", "framing error (event)" };

enum
{
    A_WRITE, A_CLR, A_SCHED, A_SCHED_BAD, A_GTS, A_WAKE_API, A_PULSE_100, A_PULSE_150, A_PULSE_250, A_PULSE_5000, A_PULSE_6000,
    A_APP_SLEEP, A_STATUS, A_SCRIPT, A_N
};
static const char *const A_NAME[A_N] = { "signal write", "flag clear", "l_sch_set", "l_sch_set out of range", "go-to-sleep schedule",
                                         "l_ifc_wake_up", "wake pulse 100us", "wake pulse 150us", "wake pulse 250us",
                                         "wake pulse 5ms", "wake pulse 6ms", "application sleep request", "l_ifc_read_status",
                                         "scripted bus-master frame" };

typedef struct
{
    unsigned long ticks;
    unsigned long frames[2];
    unsigned long evaluated;
    unsigned long episodes;
    unsigned long inv_checked[INV_N];
    unsigned long inv_violated[INV_N];
    unsigned long fault[K_N];
    unsigned long act[A_N];
    unsigned long sleep_gts, sleep_idle, sleep_app, wake_break, wake_pulse;
    unsigned long clean_windows, park_ticks, forced_clear;
    unsigned long long dig[2];
} res_t;

static res_t R;
static unsigned long g_ep;
static unsigned long long g_seed;

/* ---- episode state ------------------------------------------------------------------------------------------------- */
#define M_FAULT 0x001U
#define M_WAKE 0x002U
#define M_SLEEP 0x004U
#define M_SCHED 0x008U
#define M_WRITE 0x010U
#define M_CLR 0x020U
#define M_MUTE 0x040U
#define M_FERR 0x080U
#define M_STATUS 0x100U
#define M_PULSE 0x200U
#define M_PARK 0x400U   /* application sleep requests and wake-ups during quiet (PARK) phases: exposes RV-D2-14; not in the default mask */
#define M_ALL 0x3FFU

typedef struct
{
    unsigned bus;
    unsigned long fno;
    int idx;
    l_u8 xormask;
    int drop;
    unsigned listeners;
} frec_t;

typedef struct
{
    unsigned bus;
    unsigned long fno;
    unsigned hw;
} ferec_t;

typedef struct
{
    unsigned long fno;
    u64 start_ns;
    unsigned begin_tick;
    l_u8 snap[BUFSZ];
    l_bool flag0[NFRM];
    unsigned char clr[NFRM];
    int asleep0[2];
    u64 wake_mark[2];
} pend_t;

typedef struct
{
    lin_node_state_t st;
    lin_node_state_t prev;
    u64 busy_since;
    u64 sleep_entry_ns;
    u64 last_wake_ns;
    unsigned long ev_prev[16];
    unsigned long processed_prev;
    int expect_sleep;
    u64 sleep_cause_ns;
    unsigned long app_sleep_tick;
    u64 app_sleep_ns;
    u64 self_event_ns;      /* the harness woke the node itself or injected an event: the driver model reports none, the core's callback re-arms on it */
    unsigned long api_wake_tick;
    unsigned long mute_until;
    int gts_guard;
    u64 last_hdr_ns;
    u64 set_null_ns;
    l_u8 start_ent_prev;
} nobs_t;

static rng_t RS[2];
static rng_t RG;
static unsigned MASK = M_ALL;
static int INDEP_MODE;
static unsigned long TICK;
static u64 NOW;
static unsigned cur_phase;
static frec_t frecs[MAXFREC];
static unsigned nfrecs;
static ferec_t ferecs[32];
static unsigned nferecs;
static unsigned faults_in_table;
static unsigned faults_bus[2];
static pend_t pend[2][MAXPEND];
static unsigned npend[2];
static unsigned long started[2];
static unsigned long next_eval[2];
static l_u8 ring[RING][BUFSZ];
static nobs_t N[2];
#define IS_MUTED(i) ((N[i].mute_until != 0UL) && (N[i].mute_until >= TICK))   /* until the unmute at the end of the tick in which mute_until falls */
static unsigned char stype[2][RING];     /* schedule type active at the start of each step, per commander */
static u64 last_act[2];
static u64 pulse_end_ns[2];
static int pulse_wakes[2];
static int pulse_pending[2];
static unsigned long new_breaks_tick[2];
static unsigned long next_script[2];
static unsigned script_phase[2];
static unsigned min_delay_ticks;
static unsigned max_delay_ticks;
static unsigned hdr_budget;
static lin_state_t *g_st[4];
static lin_callback_t g_cb[4];
static int stock_core;
static unsigned g_space;
static u64 g_phase;
static int g_fh;
static unsigned long TRACE_FROM = 1UL, TRACE_TO;
static u64 dig_acc[2];
static int clean_active;
static unsigned long clean_t0;
static unsigned long clean_ev0[2][16];
static unsigned viol_printed;
static char actlog[24][96];
static unsigned actlog_n;

#define NODE_IS_CMDR(i) (IF[i].cmdr)

static void actnote(const char *fmt, ...)
{
    va_list ap;

    va_start(ap, fmt);
    vsnprintf(actlog[actlog_n % 24U], sizeof(actlog[0]), fmt, ap);
    va_end(ap);
    actlog_n++;
}

static void violation(int inv, const char *fmt, ...)
{
    va_list ap;
    char msg[240];

    R.inv_violated[inv]++;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    if (viol_printed < MAXV_PRINT)
    {
        unsigned i;
        unsigned n = (actlog_n < 8U) ? actlog_n : 8U;

        viol_printed++;
        printf("VIOLATION %s cfg=%s seed=%llu ep=%lu tick=%lu t=%.3fms: %s\n", INV_NAME[inv], CFG_NAME, g_seed, g_ep, TICK, (double)NOW / 1e6, msg);
        for (i = 0U; i < n; i++)
        {
            printf("    recent action: %s\n", actlog[(actlog_n - 1U - i) % 24U]);
        }
        fflush(stdout);
    }
}

#define CHECKED(inv) (R.inv_checked[inv]++)
#define EXPECT(inv, cond, ...)           \
    do                                   \
    {                                    \
        CHECKED(inv);                    \
        if (!(cond))                     \
        {                                \
            violation(inv, __VA_ARGS__); \
        }                                \
    } while (0)

/* ---- reference arithmetic written from the profile (LP-2.3, LP-2.4) --------------------------------------------------- */
static l_u8 ref_pid(l_u8 id)
{
    l_u8 p0 = (l_u8)(((id >> 0) ^ (id >> 1) ^ (id >> 2) ^ (id >> 4)) & 1U);
    l_u8 p1 = (l_u8)((~((id >> 1) ^ (id >> 3) ^ (id >> 4) ^ (id >> 5))) & 1U);

    return (l_u8)((id & 0x3FU) | (p0 << 6) | (p1 << 7));
}

static l_u8 ref_cksum(l_u8 pid, const l_u8 *d, unsigned n)
{
    unsigned sum = ((pid & 0x3FU) < 60U) ? pid : 0U; /* enhanced for ids 0..59, classic for 60..63 */
    unsigned i;

    for (i = 0U; i < n; i++)
    {
        sum += d[i];
        if (sum >= 256U)
        {
            sum -= 255U;
        }
    }
    return (l_u8)(~sum & 0xFFU);
}

/* ---- fault bookkeeping ------------------------------------------------------------------------------------------------ */
static void add_fault(unsigned bus, unsigned long fno, int idx, l_u8 x, int drop, unsigned lst, int kind)
{
    vb_fault_t f;

    if ((faults_bus[bus] >= 28U / NBUS) || (nfrecs >= MAXFREC))
    {
        return;                       /* per-bus budget: the driver's table has 32 slots and a plan on one bus must not use up the other's */
    }
    f.bus = (int)bus;
    f.frame_no = (long)fno;
    f.id = -1;
    f.byte_index = idx;
    f.xor_mask = x;
    f.and_mask = 0xFFU;
    f.drop = drop;
    f.listeners = lst;
    f.remaining = 1;
    vb_add_fault(&f);
#ifdef SOAK_DEBUG
    printf("  [soak] tick %lu add_fault bus %u frame %lu idx %d xor 0x%02X drop %d lst 0x%X (table %u, records %u, frames so far %lu)\n", TICK, bus, fno, idx, (unsigned)x, drop, lst, faults_in_table, nfrecs,
           vb_frame_count(bus));
#endif
    faults_in_table++;
    faults_bus[bus]++;
    frecs[nfrecs].bus = bus;
    frecs[nfrecs].fno = fno;
    frecs[nfrecs].idx = idx;
    frecs[nfrecs].xormask = x;
    frecs[nfrecs].drop = drop;
    frecs[nfrecs].listeners = lst;
    nfrecs++;
    if (kind >= 0)
    {
        R.fault[kind]++;
    }
}

static int hits(unsigned lst, int hw)
{
    return (lst == 0xFFFFFFFFU) || ((hw >= 0) && (((lst >> hw) & 1U) != 0U));
}

static int effective(const frec_t *r)
{
    return (r->xormask != 0U) || r->drop;
}

/* apply to a byte the faults of frame fno that this listener hw would see at wire byte index idx */
static void apply_faults(unsigned bus, unsigned long fno, int idx, int hw, l_u8 *v, int *dropped)
{
    unsigned i;

    for (i = 0U; i < nfrecs; i++)
    {
        const frec_t *r = &frecs[i];

        if ((r->bus == bus) && (r->fno == fno) && (r->idx == idx) && hits(r->listeners, hw))
        {
            *v = (l_u8)(*v ^ r->xormask);
            if (r->drop)
            {
                *dropped = 1;
            }
        }
    }
}

static int break_suppressed(unsigned bus, unsigned long fno)
{
    unsigned i;

    for (i = 0U; i < nfrecs; i++)
    {
        if ((frecs[i].bus == bus) && (frecs[i].fno == fno) && (frecs[i].idx == -1))
        {
            return 1;
        }
    }
    return 0;
}

static int fe_hit(unsigned bus, unsigned long fno, unsigned hw)
{
    unsigned i;

    for (i = 0U; i < nferecs; i++)
    {
        if ((ferecs[i].bus == bus) && (ferecs[i].fno == fno) && (ferecs[i].hw == hw))
        {
            return 1;
        }
    }
    return 0;
}

typedef struct
{
    int hdr_ok;        /* the node saw break, sync and a valid PID that equals the logged id */
    int dontcare;
    int nresp;         /* response bytes that reached the node */
    int complete;      /* at least explen + 1 bytes reached it */
    int cks_ok;
    l_u8 data[8];
} view_t;

/* L is the interface (node) index; the fault records name listeners by the model's hardware instance number (bit hw of the mask), which the bench
   fixtures do not make equal to L (LI0 is on instance 2), so every use below converts with IF[L].hw */
static void listener_view(unsigned bus, unsigned long f, const vb_frame_t *fr, unsigned L, unsigned explen, view_t *v)
{
    l_u8 seen;
    int dropped;
    l_u8 buf[10];
    unsigned n = 0U;
    unsigned k;

    memset(v, 0, sizeof(*v));
    if (fr->id == 0xFFU)
    {
        return;
    }
    if (break_suppressed(bus, f))
    {
        return;
    }
    seen = 0x55U;
    dropped = 0;
    apply_faults(bus, f, 0, (int)IF[L].hw, &seen, &dropped);
    if (dropped || (seen != 0x55U))
    {
        return;
    }
    seen = fr->pid;
    dropped = 0;
    apply_faults(bus, f, 1, (int)IF[L].hw, &seen, &dropped);
    if (dropped)
    {
        return;
    }
    if (ref_pid((l_u8)(seen & 0x3FU)) != seen)
    {
        return;
    }
    if ((seen & 0x3FU) != fr->id)
    {
        v->dontcare = 1;
        return;
    }
    v->hdr_ok = 1;
    for (k = 0U; k < fr->nbytes; k++)
    {
        seen = fr->bytes[k];
        dropped = 0;
        apply_faults(bus, f, (int)(2U + k), (int)IF[L].hw, &seen, &dropped);
        if (!dropped && (n < 10U))
        {
            buf[n++] = seen;
        }
    }
    v->nresp = (int)n;
    if (n >= explen + 1U)
    {
        memcpy(v->data, buf, explen);
        v->complete = 1;
        v->cks_ok = (ref_cksum(fr->pid, v->data, explen) == buf[explen]);
    }
}

/* did the faults of frame f change what node T read back of its own byte, or drop it (it aborts: read-back error)? idx range [lo, hi];
   several faults on one byte combine (two equal masks cancel, as in the driver model) */
static int tx_hit(unsigned bus, unsigned long f, unsigned T, int lo, int hi)
{
    int idx;

    for (idx = lo; idx <= hi; idx++)
    {
        l_u8 x = 0U;
        int dropped = 0;
        unsigned i;

        for (i = 0U; i < nfrecs; i++)
        {
            const frec_t *r = &frecs[i];

            if ((r->bus == bus) && (r->fno == f) && (r->idx == idx) && hits(r->listeners, (int)T))
            {
                x = (l_u8)(x ^ r->xormask);
                dropped = dropped || r->drop;
            }
        }
        if ((x != 0U) || dropped)
        {
            return 1;
        }
    }
    return 0;
}

/* ---- core state access ------------------------------------------------------------------------------------------------ */
static const lin_protocol_user_config_t *ucfg(unsigned i)
{
    return &g_lin_protocol_user_cfg_array[i];
}

static lin_master_data_t *mdata(unsigned i)
{
#if (SUPPORT_MASTER_MODE == 1U)
    return &g_lin_master_data_array[ucfg(i)->master_ifc_handle];
#else
    (void)i;
    return NULL;           /* a build without commander interfaces: never reached, no interface is a commander */
#endif
}

static l_u16 read_status(unsigned i)
{
    l_u16 st = l_ifc_read_status((l_ifc_handle)i);

    N[i].processed_prev = 0U;       /* the core clears num_of_processed_frame on a status read */
    return st;
}

static void sch_set(unsigned i, unsigned s, unsigned e)
{
#if (SUPPORT_MASTER_MODE == 1U)
    l_sch_set((l_ifc_handle)i, (l_schedule_handle)s, (l_u8)e);
#else
    (void)i;
    (void)s;
    (void)e;
#endif
}

static lin_node_state_t node_state(unsigned i)
{
    return (lin_node_state_t)lin_lld_get_state((l_ifc_handle)i);
}

static void dump_node(unsigned i)
{
    const vb_events_t *ev = vb_events(IF[i].hw);
    const lin_protocol_state_t *ps = &g_lin_protocol_state_array[i];

    if (viol_printed > MAXV_PRINT)
    {
        return;
    }
    printf("    node LI%u: state %d idle_cnt %u/%u frame_cnt %u mute_until %lu; events: wake %lu brk %lu pid %lu rx %lu tx %lu cks %lu rb %lu noev %lu; last event ns: brk %.3f ms pid %.3f ms wake %.3f ms\n", i,
           (int)node_state(i), (unsigned)ps->idle_timeout_cnt, (unsigned)ucfg(i)->max_idle_timeout_cnt, (unsigned)ps->frame_timeout_cnt, N[i].mute_until, ev->count[LIN_WAKEUP_SIGNAL],
           ev->count[LIN_RECV_BREAK_FIELD_OK], ev->count[LIN_PID_OK], ev->count[LIN_RX_COMPLETED], ev->count[LIN_TX_COMPLETED], ev->count[LIN_CHECKSUM_ERROR], ev->count[LIN_READBACK_ERROR],
           ev->count[LIN_NO_EVENT], (double)ev->last_ns[LIN_RECV_BREAK_FIELD_OK] / 1e6, (double)ev->last_ns[LIN_PID_OK] / 1e6, (double)ev->last_ns[LIN_WAKEUP_SIGNAL] / 1e6);
}

static void dump_frame(unsigned bus, unsigned long f)
{
    const vb_frame_t *fr = vb_frame(bus, f);
    unsigned i;
    unsigned j;

    if (viol_printed > MAXV_PRINT)
    {
        return;
    }
    if (fr != NULL)
    {
        printf("    frame #%lu bus %u: start %.3f ms id %u pid 0x%02X nbytes %u:", f, bus, (double)fr->break_start_ns / 1e6, (unsigned)fr->id, (unsigned)fr->pid, (unsigned)fr->nbytes);
        for (j = 0U; j < fr->nbytes; j++)
        {
            printf(" %02X", (unsigned)fr->bytes[j]);
        }
        printf("\n");
    }
    for (i = 0U; i < nfrecs; i++)
    {
        if ((frecs[i].bus == bus) && (frecs[i].fno == f))
        {
            printf("    fault record: byte index %d xor 0x%02X drop %d listeners 0x%X\n", frecs[i].idx, (unsigned)frecs[i].xormask, frecs[i].drop, frecs[i].listeners);
        }
    }
}

static int is_busy_state(lin_node_state_t s)
{
    return (s != LIN_NODE_STATE_IDLE) && (s != LIN_NODE_STATE_SLEEP_MODE);
}

static const fdef_t *find_fdef(unsigned i, l_u8 id)
{
    int k;

    for (k = 0; k < IF[i].nfr; k++)
    {
        if (IF[i].fr[k].id == id)
        {
            return &IF[i].fr[k];
        }
    }
    return NULL;
}

static void mix(u64 *h, u64 v)
{
    *h ^= v + 0x9E3779B97F4A7C15ULL + (*h << 6) + (*h >> 2);
}

/* ---- wake and sleep bookkeeping --------------------------------------------------------------------------------------- */
static void note_pulse(unsigned bus, u64 end_ns, int wakes)
{
    unsigned i;

    pulse_end_ns[bus] = end_ns;
    pulse_wakes[bus] = wakes;
    pulse_pending[bus] = wakes;
    for (i = 0U; i < 2U; i++)
    {
        if (wakes && (IF[i].bus == bus) && (end_ns > N[i].last_wake_ns))
        {
            N[i].last_wake_ns = end_ns;      /* a sleeper wakes at the rising edge: a go-to-sleep in the same step may be undone */
        }
    }
}

static int pulse_free(unsigned bus)
{
    return (pulse_end_ns[bus] + 4ULL * TICK_NS < NOW) || (pulse_end_ns[bus] == 0ULL);
}

static void do_pulse(unsigned bus, unsigned us, rng_t *r)
{
    /* vb_inject_pulse (driver model): a dominant pulse of us microseconds that ends after_us + us from now; sleeping nodes
       wake at its rising edge when it is longer than 150 us (LP-8.5: a pulse of 250 us to 5 ms MUST wake, one below 150 us SHOULD NOT) */
    unsigned cls = (us == 100U) ? A_PULSE_100 : (us == 150U) ? A_PULSE_150 : (us == 250U) ? A_PULSE_250 : (us == 5000U) ? A_PULSE_5000 : A_PULSE_6000;
    unsigned after = rnd(r, 1500U);

    if (!pulse_free(bus))
    {
        return;
    }
    R.act[cls]++;
    actnote("tick %lu pulse %u us on bus %u (ends in %u us)", TICK, us, bus, after + us);
    vb_inject_pulse(bus, after, us);
    note_pulse(bus, NOW + (u64)(after + us) * 1000ULL, us > 150U);
}

/* ---- the frame oracle --------------------------------------------------------------------------------------------------- */
static int gts_resp_cause(unsigned L, unsigned long f, const vb_frame_t *fr, unsigned bus)
{
    view_t v;

    if ((fr->id != 60U) || (NODE_IS_CMDR(L)))
    {
        return 0;
    }
    listener_view(bus, f, fr, L, 8U, &v);
    return v.hdr_ok && v.complete && v.cks_ok && (v.data[0] == 0U) && !fe_hit(bus, f, IF[L].hw);
}

static int gts_cmdr_cause(unsigned L, unsigned long f, const vb_frame_t *fr, unsigned bus)
{
    view_t v;

    if ((fr->id != 60U) || (!NODE_IS_CMDR(L)))
    {
        return 0;
    }
    listener_view(bus, f, fr, L, 8U, &v);
    return v.hdr_ok && (fr->nbytes == 9U) && !tx_hit(bus, f, IF[L].hw, 2, 10);
}

static void eval_frame(unsigned bus, pend_t *p)
{
    const vb_frame_t *fr = vb_frame(bus, p->fno);
    unsigned L;
    unsigned h;
    unsigned j;
    unsigned c;

    unsigned long v_before = 0UL;

    for (c = 0U; c < INV_N; c++)
    {
        v_before += R.inv_violated[c];
    }
    R.evaluated++;
    if (fr == NULL)
    {
        return;
    }
    mix(&dig_acc[bus & 1U], fr->break_start_ns);
    mix(&dig_acc[bus & 1U], ((u64)fr->id << 16) | ((u64)fr->pid << 8) | fr->nbytes);
    for (j = 0U; j < fr->nbytes; j++)
    {
        mix(&dig_acc[bus & 1U], fr->bytes[j]);
    }
    /* the wire checksum rule (LP-2.4) on every complete frame */
    if ((fr->id != 0xFFU) && (fr->nbytes >= 2U) && (fr->id != 0xFFU))
    {
        const fdef_t *any = NULL;
        unsigned explen = 0U;

        for (L = 0U; (L < 2U) && (any == NULL); L++)
        {
            any = (IF[L].bus == bus) ? find_fdef(L, fr->id) : NULL;
        }
        explen = (fr->id == 60U) ? 8U : (any ? any->len : 0U);
        if ((explen != 0U) && (fr->nbytes == explen + 1U))
        {
            EXPECT(INV_CKSUM, fr->bytes[explen] == ref_cksum(fr->pid, fr->bytes, explen), "frame %lu id %u wire checksum 0x%02X, reference 0x%02X", p->fno,
                   (unsigned)fr->id, (unsigned)fr->bytes[explen], (unsigned)ref_cksum(fr->pid, fr->bytes, explen));
        }
    }
    for (L = 0U; L < 2U; L++)
    {
        const fdef_t *fd;
        view_t v;

        if (IF[L].bus != bus)
        {
            continue;
        }
        if ((N[L].app_sleep_ns != 0ULL) && (N[L].app_sleep_ns >= p->start_ns))
        {
            continue; /* the application put the node to sleep during this frame: it was aborted on purpose */
        }
        if (p->asleep0[L])
        {
            continue; /* a node that was asleep when the break came may or may not have processed this header (LP-8.5) */
        }
        fd = find_fdef(L, fr->id);
        if (fr->id == 60U)
        {
            int want_sleep = 0;

            if (NODE_IS_CMDR(L))
            {
                want_sleep = gts_cmdr_cause(L, p->fno, fr, bus);
            }
            else
            {
                want_sleep = gts_resp_cause(L, p->fno, fr, bus);
            }
            if (want_sleep && (N[L].last_wake_ns <= fr->break_start_ns) && !N[L].gts_guard)
            {
                if (NODE_IS_CMDR(L))
                {
                    EXPECT(INV_GTS_CMDR, node_state(L) == LIN_NODE_STATE_SLEEP_MODE, "commander LI%u sent an intact go-to-sleep frame %lu (start %.3f ms, %u bytes) but is in state %d; entered sleep at %.3f ms, last wake %.3f ms",
                           L, p->fno, (double)fr->break_start_ns / 1e6, (unsigned)fr->nbytes, (int)node_state(L), (double)N[L].sleep_entry_ns / 1e6, (double)N[L].last_wake_ns / 1e6);
                }
                else
                {
                    EXPECT(INV_GTS_RESP, node_state(L) == LIN_NODE_STATE_SLEEP_MODE, "responder LI%u received an intact go-to-sleep frame %lu (start %.3f ms) but is in state %d; entered sleep at %.3f ms, last wake %.3f ms",
                           L, p->fno, (double)fr->break_start_ns / 1e6, (int)node_state(L), (double)N[L].sleep_entry_ns / 1e6, (double)N[L].last_wake_ns / 1e6);
                }
            }
            continue;
        }
        if (fd != NULL)
        {
            listener_view(bus, p->fno, fr, L, fd->len, &v);
            if (v.dontcare)
            {
                continue;
            }
            if (!fd->pub)
            {
                int upd = v.hdr_ok && v.complete && v.cks_ok && !fe_hit(bus, p->fno, IF[L].hw);
                int bad = 0;

                for (j = 0U; j < fd->len; j++)
                {
                    l_u8 want = upd ? v.data[j] : p->snap[fd->off + j];
                    l_u8 got = g_lin_frame_data_buffer[fd->off + j];

                    if (got != want)
                    {
                        bad++;
                    }
                }
                CHECKED(INV_FRAME_EFFECT);
                if (bad)
                {
                    violation(INV_FRAME_EFFECT, "LI%u frame %s (id %u, #%lu): %s but buffer differs in %d byte(s); hdr_ok=%d nresp=%d complete=%d cks_ok=%d", L, fd->name,
                              (unsigned)fd->id, p->fno, upd ? "received intact" : "NOT received intact (data must not reach the signals)", bad, v.hdr_ok, v.nresp, v.complete,
                              v.cks_ok);
                }
                if (!p->clr[fd->handle])
                {
                    CHECKED(INV_FLAG);
                    if (upd && !g_lin_frame_flag_handle_tbl[fd->handle])
                    {
                        violation(INV_FLAG, "LI%u frame %s #%lu received intact but its flag is not set", L, fd->name, p->fno);
                    }
                    if (!upd && g_lin_frame_flag_handle_tbl[fd->handle] && !p->flag0[fd->handle])
                    {
                        violation(INV_FLAG, "LI%u frame %s #%lu had an error (hdr_ok=%d nresp=%d cks_ok=%d) but its flag was set", L, fd->name, p->fno, v.hdr_ok, v.nresp, v.cks_ok);
                    }
                }
            }
            else
            {
                int tx_ok = v.hdr_ok && (fr->nbytes == (unsigned)fd->len + 1U) && !tx_hit(bus, p->fno, IF[L].hw, 2, (int)(2U + fr->nbytes) - 1);
                int found = (fr->nbytes == 0U);
                unsigned span;

                /* the wire data must equal the node's buffer at some tick of the header phase (atomic read, LP-5.2) */
                for (c = 0U; (c < 11U) && !found; c++)
                {
                    const l_u8 *cand = ring[(p->begin_tick + RING - 4U + c) % RING];
                    int same = 1;

                    span = (fr->nbytes > fd->len) ? fd->len : fr->nbytes;
                    for (j = 0U; j < span; j++)
                    {
                        if (cand[fd->off + j] != fr->bytes[j])
                        {
                            same = 0;
                        }
                    }
                    found = same;
                }
                CHECKED(INV_PUB);
                if (!found)
                {
                    violation(INV_PUB, "LI%u published %s (#%lu) with wire data that is no buffer state of the header phase (first byte 0x%02X)", L, fd->name, p->fno,
                              (unsigned)fr->bytes[0]);
                }
                if (!p->clr[fd->handle])
                {
                    CHECKED(INV_FLAG);
                    if (tx_ok && !g_lin_frame_flag_handle_tbl[fd->handle])
                    {
                        violation(INV_FLAG, "LI%u frame %s #%lu transmitted without error but its flag is not set", L, fd->name, p->fno);
                    }
                    if (!tx_ok && g_lin_frame_flag_handle_tbl[fd->handle] && !p->flag0[fd->handle])
                    {
                        violation(INV_FLAG, "LI%u frame %s #%lu was not transmitted completely (nbytes %u) but its flag was set", L, fd->name, p->fno, (unsigned)fr->nbytes);
                    }
                }
            }
        }
        /* every other frame buffer and flag of this node is unchanged (LP-9.1) */
        for (h = 0U; h < (unsigned)IF[L].nfr; h++)
        {
            const fdef_t *o = &IF[L].fr[h];

            if (o == fd)
            {
                continue;
            }
            if (!o->pub)
            {
                int bad = 0;

                for (j = 0U; j < o->len; j++)
                {
                    if (g_lin_frame_data_buffer[o->off + j] != p->snap[o->off + j])
                    {
                        bad++;
                    }
                }
                CHECKED(INV_FRAME_EFFECT);
                if (bad)
                {
                    violation(INV_FRAME_EFFECT, "LI%u frame %s changed during frame #%lu (id %u) which is not its own", L, o->name, p->fno, (unsigned)fr->id);
                }
            }
            if (!p->clr[o->handle])
            {
                CHECKED(INV_FLAG);
                if (g_lin_frame_flag_handle_tbl[o->handle] != p->flag0[o->handle])
                {
                    violation(INV_FLAG, "LI%u flag of %s changed during frame #%lu (id %u) which is not its own", L, o->name, p->fno, (unsigned)fr->id);
                }
            }
        }
    }
    {
        unsigned long v_after = 0UL;

        for (c = 0U; c < INV_N; c++)
        {
            v_after += R.inv_violated[c];
        }
        if (v_after != v_before)
        {
            dump_frame(bus, p->fno);
            printf("    flags at start/now of frame handles:");
            for (L = 0U; L < 2U; L++)
            {
                for (h = 0U; h < (unsigned)IF[L].nfr; h++)
                {
                    printf(" LI%u.%s %d/%d%s", L, IF[L].fr[h].name, (int)p->flag0[IF[L].fr[h].handle], (int)g_lin_frame_flag_handle_tbl[IF[L].fr[h].handle], p->clr[IF[L].fr[h].handle] ? "c" : "");
                }
            }
            printf("\n    asleep at start: %d %d; node states now %d %d; episode: response space %u bits, timer phase %llu ns, first header %s\n", p->asleep0[0], p->asleep0[1], (int)node_state(0U),
                   (int)node_state(1U), g_space, g_phase, g_fh ? "processed" : "lost");
            for (L = 0U; L < 2U; L++)
            {
                const vb_events_t *ev = vb_events(IF[L].hw);

                printf("    LI%u last events (ms): pid %.3f rx %.3f tx %.3f noev %.3f cks %.3f rb %.3f\n", L, (double)ev->last_ns[LIN_PID_OK] / 1e6, (double)ev->last_ns[LIN_RX_COMPLETED] / 1e6,
                       (double)ev->last_ns[LIN_TX_COMPLETED] / 1e6, (double)ev->last_ns[LIN_NO_EVENT] / 1e6, (double)ev->last_ns[LIN_CHECKSUM_ERROR] / 1e6, (double)ev->last_ns[LIN_READBACK_ERROR] / 1e6);
            }
        }
    }
}

static void take_snapshot(unsigned bus, pend_t *p, unsigned long fno, const vb_frame_t *fr)
{
    unsigned L;
    unsigned h;

    memset(p, 0, sizeof(*p));
    p->fno = fno;
    p->start_ns = fr->break_start_ns;
    p->begin_tick = (unsigned)(TICK - 1UL);
    memcpy(p->snap, (const void *)g_lin_frame_data_buffer, BUFSZ);
    for (h = 0U; h < NFRM; h++)
    {
        p->flag0[h] = g_lin_frame_flag_handle_tbl[h];
    }
    for (L = 0U; L < 2U; L++)
    {
        p->asleep0[L] = (N[L].prev == LIN_NODE_STATE_SLEEP_MODE);
        (void)bus;
    }
}

static void frames_observe(void)
{
    unsigned b;

    for (b = 0U; b < NBUS; b++)
    {
        unsigned long n = vb_frame_count(b);

        /* evaluate frames that have settled */
        while ((npend[b] > 0U) && (NOW >= pend[b][0].start_ns + EVAL_AFTER_NS))
        {
            unsigned k;

            eval_frame(b, &pend[b][0]);
            next_eval[b]++;
            for (k = 1U; k < npend[b]; k++)
            {
                pend[b][k - 1U] = pend[b][k];
            }
            npend[b]--;
        }
        /* new frames since the last tick */
        while (started[b] < n)
        {
            const vb_frame_t *fr = vb_frame(b, started[b]);

            if (fr == NULL)
            {
                started[b]++;
                continue;
            }
            new_breaks_tick[b] = TICK - 1UL;
            if (npend[b] < MAXPEND)
            {
                take_snapshot(b, &pend[b][npend[b]], started[b], fr);
                npend[b]++;
            }
            {
                u64 end = fr->break_start_ns + (u64)(34U + 8U + 10U * (unsigned)fr->nbytes) * BIT_NS + 3000000ULL;

                if (end > last_act[b])
                {
                    last_act[b] = end;
                }
            }
            started[b]++;
        }
        R.frames[b] = n;
    }
}

/* ---- per-tick invariants ----------------------------------------------------------------------------------------------- */
/* when did this node last get a driver event of any kind? Every one of them re-arms the core's idle counter (CallbackHandler). The driver model hands
   an awake node no event for a wake-up pulse, so bus-level activity (frames and pulses) is the wrong clock for the idle bounds on a node. Since RV-B-15 a
   byte that reaches an idle node is delivered as a LIN_NO_EVENT callback that the model counts apart (idle_bytes, idle_byte_last_ns): the per-kind
   arrays alone miss it. */
static u64 node_last_event(unsigned i, int with_self)
{
    const vb_events_t *ev = vb_events(IF[i].hw);
    u64 t = 0ULL;
    unsigned k;

    for (k = 0U; k < 16U; k++)
    {
        if (ev->last_ns[k] > t)
        {
            t = ev->last_ns[k];
        }
    }
    if (ev->idle_bytes && (ev->idle_byte_last_ns > t))
    {
        t = ev->idle_byte_last_ns;
    }
    if (with_self && (N[i].self_event_ns > t))
    {
        t = N[i].self_event_ns;
    }
    return t;
}

static void node_observe(unsigned i)
{
    nobs_t *o = &N[i];
    const vb_events_t *ev = vb_events(IF[i].hw);
    const lin_protocol_user_config_t *u = ucfg(i);
    const lin_protocol_state_t *ps = &g_lin_protocol_state_array[i];
    unsigned bus = IF[i].bus;
    unsigned k;
    int entered_sleep;
    int left_sleep;
    unsigned long step = TICK - 1UL;

    o->prev = o->st;
    o->st = node_state(i);
    entered_sleep = (o->prev != LIN_NODE_STATE_SLEEP_MODE) && (o->st == LIN_NODE_STATE_SLEEP_MODE);
    left_sleep = (o->prev == LIN_NODE_STATE_SLEEP_MODE) && (o->st != LIN_NODE_STATE_SLEEP_MODE);

    EXPECT(INV_STATE, ((int)o->st >= (int)LIN_NODE_STATE_SLEEP_MODE) && ((int)o->st <= (int)LIN_NODE_STATE_SEND_DATA_COMPLETED), "LI%u state value %d", i, (int)o->st);

    /* busy-state residency, measured from the last break the node saw or from its entering a busy state */
    if (is_busy_state(o->st))
    {
        u64 epoch = (ev->last_ns[LIN_RECV_BREAK_FIELD_OK] > o->busy_since) ? ev->last_ns[LIN_RECV_BREAK_FIELD_OK] : o->busy_since;

        if (!is_busy_state(o->prev))
        {
            o->busy_since = NOW;
            epoch = NOW;
        }
        EXPECT(INV_STUCK, NOW - epoch <= STUCK_LIMIT_NS, "LI%u in state %d for %.2f ms since the last break/entry", i, (int)o->st, (double)(NOW - epoch) / 1e6);
    }

    /* counters */
    EXPECT(INV_CNT_IDLE, ps->idle_timeout_cnt <= u->max_idle_timeout_cnt, "LI%u idle_timeout_cnt %u above its maximum %u (wrapped?)", i, (unsigned)ps->idle_timeout_cnt,
           (unsigned)u->max_idle_timeout_cnt);
    if (NODE_IS_CMDR(i) && !stock_core)
    {
        EXPECT(INV_CNT_IDLE, ps->idle_timeout_cnt == u->max_idle_timeout_cnt, "commander LI%u idle counter moved (%u of %u): a commander must not supervise bus inactivity", i,
               (unsigned)ps->idle_timeout_cnt, (unsigned)u->max_idle_timeout_cnt);
    }
    EXPECT(INV_CNT_FRAME, ps->frame_timeout_cnt <= hdr_budget, "LI%u frame_timeout_cnt %u above %u (wrapped?)", i, (unsigned)ps->frame_timeout_cnt, hdr_budget);
    if (NODE_IS_CMDR(i))
    {
        const lin_master_data_t *m = mdata(i);
        unsigned a = m->active_schedule_id;

        EXPECT(INV_CNT_TICK, ps->next_transmit_tick <= max_delay_ticks, "LI%u next_transmit_tick %u above the longest slot %u", i, (unsigned)ps->next_transmit_tick, max_delay_ticks);
        EXPECT(INV_SCHED, (a >= u->schedule_start) && (a < (unsigned)u->schedule_start + u->num_of_schedules), "LI%u active schedule %u outside %u..%u", i, a, (unsigned)u->schedule_start,
               (unsigned)(u->schedule_start + u->num_of_schedules - 1U));
        if ((a >= u->schedule_start) && (a < (unsigned)u->schedule_start + u->num_of_schedules) && (u->schedule_tbl[a].sch_tbl_type != LIN_SCH_TBL_NULL))
        {
            EXPECT(INV_SCHED, m->schedule_start_entry_ptr[a] < u->schedule_tbl[a].num_slots, "LI%u entry %u of schedule %u beyond its %u slots", i, (unsigned)m->schedule_start_entry_ptr[a], a,
                   (unsigned)u->schedule_tbl[a].num_slots);
        }
    }
    EXPECT(INV_CNT_FRAME, (ps->num_of_processed_frame >= o->processed_prev) || (ps->num_of_processed_frame == 0U), "LI%u num_of_processed_frame went down %u -> %u without a status read", i,
           (unsigned)o->processed_prev, (unsigned)ps->num_of_processed_frame);
    o->processed_prev = ps->num_of_processed_frame;

    /* sleep entry: cause */
    if (entered_sleep)
    {
        unsigned long nf = vb_frame_count(bus);
        const vb_frame_t *fr = (nf > 0UL) ? vb_frame(bus, nf - 1UL) : NULL;
        int gts = 0;
        int idle_ok = 0;
        u64 idle_idle;
        u64 idle_hi;
        int app = (o->app_sleep_tick == step);

        if ((fr != NULL) && (NOW - fr->break_start_ns <= 14000000ULL))
        {
            gts = NODE_IS_CMDR(i) ? gts_cmdr_cause(i, nf - 1UL, fr, bus) : gts_resp_cause(i, nf - 1UL, fr, bus);
        }
        idle_idle = NOW - node_last_event(i, 1);   /* the node's own wake-up pulse counts as bus activity: a node that sleeps again within 4 s of it is wrong (RV-D2-14) */
        idle_hi = NOW - node_last_event(i, 1);
        idle_ok = idle_idle >= 3990000000ULL;
        o->sleep_entry_ns = NOW;
        if (gts)
        {
            R.sleep_gts++;
        }
        else if (app)
        {
            R.sleep_app++;
        }
        else if (!NODE_IS_CMDR(i) && idle_ok)
        {
            R.sleep_idle++;
            EXPECT(INV_SLEEP_EARLY, idle_hi <= 10100000000ULL, "responder LI%u slept %.2f s after its last driver event (maximum 10 s)", i, (double)idle_hi / 1e9);
        }
        else if (NODE_IS_CMDR(i))
        {
            EXPECT(INV_SLEEP_CMDR, 0, "commander LI%u entered bus sleep without a go-to-sleep command or an application request (no driver event for %.2f s)", i, (double)idle_idle / 1e9);
        }
        else
        {
            dump_node(i);
            EXPECT(INV_SLEEP_CAUSE, 0, "responder LI%u entered bus sleep without cause: no intact go-to-sleep frame, no application request, only %.3f s since its last driver event (minimum 4 s)", i,
                   (double)idle_idle / 1e9);
        }
    }
    /* wake cause */
    if (left_sleep)
    {
        int cause = (NODE_IS_CMDR(i) && (o->st == LIN_NODE_STATE_SEND_BREAK_FIELD)) || (vb_frame_count(bus) != started[bus]) || (new_breaks_tick[bus] == step) || (pulse_wakes[bus] && (pulse_end_ns[bus] <= NOW) && (NOW - pulse_end_ns[bus] <= 2ULL * TICK_NS)) || (o->api_wake_tick + 1UL >= step);

        EXPECT(INV_WAKE_CAUSE, cause, "LI%u left sleep (state %d) with no break, wake-up pulse or l_ifc_wake_up in the last tick", i, (int)o->st);
        if (cause)
        {
            R.wake_break += (vb_frame_count(bus) != started[bus]);
            R.wake_pulse += (vb_frame_count(bus) == started[bus]);
        }
        o->last_wake_ns = NOW;
    }
    /* a sleeping node is deaf */
    if ((o->prev == LIN_NODE_STATE_SLEEP_MODE) && (o->st == LIN_NODE_STATE_SLEEP_MODE))
    {
        EXPECT(INV_DEAF, (ev->count[LIN_PID_OK] == o->ev_prev[LIN_PID_OK]) && (ev->count[LIN_RX_COMPLETED] == o->ev_prev[LIN_RX_COMPLETED]) &&
                             (ev->count[LIN_TX_COMPLETED] == o->ev_prev[LIN_TX_COMPLETED]),
               "sleeping LI%u processed a header or a response", i);
    }
    /* responder liveness: no driver event for more than 10 s but the node is still awake in IDLE */
    if (!NODE_IS_CMDR(i) && (o->st == LIN_NODE_STATE_IDLE) && (o->prev != LIN_NODE_STATE_SLEEP_MODE) && (vb_frame_count(bus) == started[bus]))
    {
        u64 quiet = NOW - node_last_event(i, 1);

        CHECKED(INV_SLEEP_LIVE);
        if (quiet > 10000000000ULL + 3ULL * TICK_NS)
        {
            violation(INV_SLEEP_LIVE, "responder LI%u still awake after %.2f s without a driver event (limit 10 s)", i, (double)quiet / 1e9);
            dump_node(i);
        }
    }
    /* a wake-up pulse longer than 150 us reaches every node that was asleep when it ended (checked one tick after its rising edge) */
    if (pulse_pending[bus] && (NOW >= pulse_end_ns[bus] + TICK_NS) && (o->st == LIN_NODE_STATE_SLEEP_MODE))
    {
        EXPECT(INV_WAKE_LIVE, o->sleep_entry_ns > pulse_end_ns[bus], "LI%u still asleep one tick after a wake-up pulse ended on bus %u (pulse end %.4f ms, node asleep since %.4f ms, muted until tick %lu)", i, bus,
               (double)pulse_end_ns[bus] / 1e6, (double)o->sleep_entry_ns / 1e6, o->mute_until);
    }
    for (k = 0U; k < 16U; k++)
    {
        o->ev_prev[k] = ev->count[k];
    }
    /* commander header discipline (sole bus master configurations) */
    if (NODE_IS_CMDR(i))
    {
        const lin_master_data_t *m = mdata(i);
        unsigned a = m->active_schedule_id;
        int norm = (a >= u->schedule_start) && (a < (unsigned)u->schedule_start + u->num_of_schedules) && (u->schedule_tbl[a].sch_tbl_type == LIN_SCH_TBL_NORM);

        o->gts_guard = ((a >= u->schedule_start) && (a < (unsigned)u->schedule_start + u->num_of_schedules) && (u->schedule_tbl[a].sch_tbl_type == LIN_SCH_TBL_GO_TO_SLEEP)) ||
                       (o->gts_guard && (NOW < o->sleep_cause_ns));
        if (norm && (o->st != LIN_NODE_STATE_SLEEP_MODE))
        {
            u64 since = (o->last_hdr_ns > o->set_null_ns) ? o->last_hdr_ns : o->set_null_ns;

            if (pulse_end_ns[bus] > since)
            {
                since = (pulse_end_ns[bus] > NOW) ? NOW : pulse_end_ns[bus]; /* a pulse keeps the bus busy: the model refuses the header (LIN_BUS_BUSY) */
            }

            CHECKED(INV_STALL);
            if (NOW - since > (2ULL * (u64)max_delay_ticks + 3U) * IF[i].period_ns + 4000000ULL)
            {
                violation(INV_STALL, "commander LI%u has a normal schedule active (id %u) but sent no header for %.1f ms (last header %.3f ms, last l_sch_set %.3f ms, ntt %u, entry %u)", i, a,
                          (double)(NOW - since) / 1e6, (double)o->last_hdr_ns / 1e6, (double)o->set_null_ns / 1e6, (unsigned)ps->next_transmit_tick, (unsigned)m->schedule_start_entry_ptr[a]);
                dump_node(i);
            }
        }
        if (norm && (o->st == LIN_NODE_STATE_SLEEP_MODE))
        {
            /* it must still start the schedule: the next header wakes it (LP-11.6); checked by INV_STALL once it is awake, but
               a commander that stays asleep with a normal schedule active for longer than a slot is a stall too */
            u64 since = (o->last_hdr_ns > o->set_null_ns) ? o->last_hdr_ns : o->set_null_ns;

            if (pulse_end_ns[bus] > since)
            {
                since = (pulse_end_ns[bus] > NOW) ? NOW : pulse_end_ns[bus]; /* a pulse keeps the bus busy: the model refuses the header (LIN_BUS_BUSY) */
            }

            CHECKED(INV_STALL);
            if (NOW - since > (2ULL * (u64)max_delay_ticks + 3U) * IF[i].period_ns + 4000000ULL)
            {
                violation(INV_STALL, "commander LI%u asleep with a normal schedule active (id %u), no header for %.1f ms (LP-11.6) (ntt %u, entry %u)", i, a, (double)(NOW - since) / 1e6,
                          (unsigned)ps->next_transmit_tick, (unsigned)m->schedule_start_entry_ptr[a]);
                dump_node(i);
            }
        }
    }
}

static void grid_observe(void)
{
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        unsigned b = IF[i].bus;
        unsigned long n;

        if (!NODE_IS_CMDR(i))
        {
            continue;
        }
        /* sole-master buses only: every frame on the bus is this commander's header */
        if ((SOAK_CFG == 1) || (SOAK_CFG == 2))
        {
            static unsigned long seen_hdr[2];

            n = vb_frame_count(b);
            while (seen_hdr[i] < n)
            {
                const vb_frame_t *fr = vb_frame(b, seen_hdr[i]);

                if (fr != NULL)
                {
                    u64 prev_ns = N[i].last_hdr_ns;
                    const lin_master_data_t *m = mdata(i);
                    const lin_protocol_user_config_t *u = ucfg(i);
                    unsigned a = m->active_schedule_id;

                    EXPECT(INV_GRID, (fr->break_start_ns % IF[i].period_ns) == 0ULL, "LI%u header #%lu starts at %llu ns, not on its %llu ns time-base grid", i, seen_hdr[i], fr->break_start_ns,
                           IF[i].period_ns);
                    if (prev_ns != 0ULL)
                    {
                        EXPECT(INV_GRID, fr->break_start_ns - prev_ns >= (u64)min_delay_ticks * IF[i].period_ns, "LI%u headers %.2f ms apart, shorter than the shortest slot (%u ticks)", i,
                               (double)(fr->break_start_ns - prev_ns) / 1e6, min_delay_ticks);
                    }
                    {
                        unsigned long hs = (fr->break_start_ns == 0ULL) ? 0UL : (unsigned long)((fr->break_start_ns - 1ULL) / TICK_NS);

                        if ((TICK - 1UL - hs) < RING)
                        {
                            EXPECT(INV_GRID, stype[i][hs % RING] != (unsigned char)LIN_SCH_TBL_NULL, "LI%u sent a header (id %u) in a step that began with its NULL schedule active", i,
                                   (unsigned)fr->id);
                        }
                    }
                    (void)m;
                    (void)u;
                    (void)a;
                    N[i].last_hdr_ns = fr->break_start_ns;
                }
                seen_hdr[i]++;
            }
        }
    }
}

static void digest_observe(void)
{
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        const vb_events_t *ev = vb_events(IF[i].hw);
        const lin_protocol_state_t *ps = &g_lin_protocol_state_array[i];
        u64 *h = &dig_acc[i];
        unsigned k;
        int f;

        mix(h, (u64)N[i].st);
        mix(h, ps->idle_timeout_cnt);
        mix(h, ps->frame_timeout_cnt);
        mix(h, ps->num_of_processed_frame);
        mix(h, ps->word_status.error_in_res);
        if (NODE_IS_CMDR(i))
        {
            mix(h, ps->next_transmit_tick);
            mix(h, mdata(i)->active_schedule_id);
        }
        for (k = 0U; k < 16U; k++)
        {
            mix(h, ev->count[k]);
        }
        for (f = 0; f < IF[i].nfr; f++)
        {
            unsigned j;

            mix(h, g_lin_frame_flag_handle_tbl[IF[i].fr[f].handle]);
            for (j = 0U; j < IF[i].fr[f].len; j++)
            {
                mix(h, g_lin_frame_data_buffer[IF[i].fr[f].off + j]);
            }
        }
    }
}

static void prune_records(void)
{
    unsigned i;
    unsigned k = 0U;

    for (i = 0U; i < nfrecs; i++)
    {
        if (frecs[i].fno >= next_eval[frecs[i].bus])
        {
            frecs[k++] = frecs[i];             /* the frame is not evaluated yet: its faults are still needed */
        }
    }
    nfrecs = k;
    k = 0U;
    for (i = 0U; i < nferecs; i++)
    {
        if (ferecs[i].fno >= next_eval[ferecs[i].bus])
        {
            ferecs[k++] = ferecs[i];
        }
    }
    nferecs = k;
}

static void observe(void)
{
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        node_observe(i);
    }
    for (i = 0U; i < NBUS; i++)
    {
        if (pulse_pending[i] && (NOW >= pulse_end_ns[i] + TICK_NS))
        {
            pulse_pending[i] = 0;
        }
    }
    frames_observe();
    prune_records();
    grid_observe();
    digest_observe();
}

/* ---- the API actions ---------------------------------------------------------------------------------------------------- */
static unsigned sched_of(unsigned i, unsigned k)
{
    return (unsigned)ucfg(i)->schedule_start + k;
}

static void act_write(unsigned i, rng_t *r)
{
    unsigned pubs[6];
    unsigned np = 0U;
    int f;
    unsigned pick;
    const fdef_t *fd;
    unsigned width;
    unsigned shift;
    unsigned b;
    unsigned value;

    for (f = 0; f < IF[i].nfr; f++)
    {
        if (IF[i].fr[f].pub)
        {
            pubs[np++] = (unsigned)f;
        }
    }
    if (np == 0U)
    {
        return;
    }
    pick = pubs[rnd(r, np)];
    fd = &IF[i].fr[pick];
    b = rnd(r, fd->len);
    if ((fd->len - b >= 2U) && chance(r, 3U))
    {
        width = 8U + rnd(r, 9U);
        shift = 0U;
        if (width > 16U)
        {
            width = 16U;
        }
    }
    else
    {
        width = 1U + rnd(r, 8U);
        shift = rnd(r, 9U - width);
    }
    value = (unsigned)(rnext(r) & 0xFFFFU);
    lin_cfg_sig_wr((l_u16)(fd->off + b), (l_u8)fd->handle, (l_u8)b, (l_u8)shift, (l_u8)width, (l_u16)value);
    R.act[A_WRITE]++;
}

static void act_clear_flag(unsigned i, rng_t *r)
{
    const fdef_t *fd = &IF[i].fr[rnd(r, (unsigned)IF[i].nfr)];
    unsigned b = IF[i].bus;
    unsigned k;

    g_lin_frame_flag_handle_tbl[fd->handle] = 0;
    for (k = 0U; k < npend[b]; k++)
    {
        pend[b][k].clr[fd->handle] = 1U;
    }
    R.act[A_CLR]++;
}

static void act_sched(unsigned i, rng_t *r)
{
    const lin_protocol_user_config_t *u = ucfg(i);
    lin_master_data_t *m = mdata(i);
    unsigned kinds = u->num_of_schedules;
    unsigned k;
    unsigned s;
    unsigned entry;
    unsigned nslots;
    int bad;
    l_u8 a0 = m->active_schedule_id;
    l_u8 e0;

    if (N[i].gts_guard)
    {
        return; /* a schedule switch while the go-to-sleep frame is on the bus changes what the commander does after it */
    }
    do
    {
        k = rnd(r, kinds);
    } while ((k == 1U) && !chance(r, 14U));
    s = sched_of(i, k);
    nslots = u->schedule_tbl[s].num_slots;
    bad = chance(r, 10U);
    entry = bad ? (nslots + 1U + rnd(r, 3U)) : rnd(r, nslots + 1U);
    e0 = m->schedule_start_entry_ptr[s];
    sch_set(i, s, entry);
    if (bad)
    {
        R.act[A_SCHED_BAD]++;
        EXPECT(INV_SCH_SET, (m->active_schedule_id == a0) && (m->schedule_start_entry_ptr[s] == e0), "l_sch_set(LI%u, %u, entry %u > %u slots) must be ignored but active schedule %u -> %u", i, s, entry,
               nslots, (unsigned)a0, (unsigned)m->active_schedule_id);
    }
    else
    {
        l_u8 want_entry = (l_u8)((entry == 0U) ? 0U : (entry - 1U));

        R.act[A_SCHED]++;
        EXPECT(INV_SCH_SET, (m->active_schedule_id == s) && (m->schedule_start_entry_ptr[s] == want_entry), "l_sch_set(LI%u, %u, entry %u): active %u, start entry %u (expected %u)", i, s, entry,
               (unsigned)m->active_schedule_id, (unsigned)m->schedule_start_entry_ptr[s], (unsigned)want_entry);
        if (k == 1U)
        {
            R.act[A_GTS]++;
            N[i].gts_guard = 1;
            N[i].sleep_cause_ns = NOW + 32000000ULL;   /* stale slot counter (up to 12 ms) + frame (7 ms) + margin */
        }
        if (u->schedule_tbl[s].sch_tbl_type == LIN_SCH_TBL_NULL)
        {
            N[i].set_null_ns = NOW;
        }
        else
        {
            N[i].set_null_ns = NOW;      /* the stall clock restarts at every switch */
        }
    }
    actnote("tick %lu l_sch_set(LI%u, sched %u (%u slots), entry %u)%s", TICK, i, s, nslots, entry, bad ? " [out of range]" : "");
}

static void inject_fault(unsigned side, rng_t *r, unsigned bus, unsigned long fno, unsigned maxidx)
{
    unsigned lmask[4];
    unsigned nl = 0U;
    unsigned lst;
    unsigned kind = rnd(r, 100U);
    unsigned i;

    for (i = 0U; i < 2U; i++)
    {
        if (IF[i].bus == bus)
        {
            lmask[nl++] = 1U << IF[i].hw;
        }
    }
    lmask[nl++] = 0xFFFFFFFFU;
    if (nl == 3U)
    {
        lmask[nl++] = lmask[0] | lmask[1];
    }
    lst = lmask[rnd(r, nl)];
    (void)side;
    if (kind < 30U)
    {
        l_u8 x = (l_u8)(1U << rnd(r, 8U));

        if (chance(r, 3U))
        {
            x = (l_u8)(x | (1U << rnd(r, 8U)));
            if (x == 0xFFU)
            {
                x = 0x81U;
            }
        }
        add_fault(bus, fno, (int)(2U + rnd(r, maxidx)), x, 0, lst, (lst == 0xFFFFFFFFU) ? K_BIT_ALL : K_BIT_ONE);
    }
    else if (kind < 40U)
    {
        add_fault(bus, fno, 0, (l_u8)(1U << rnd(r, 8U)), 0, lst, K_HDR_SYNC);
    }
    else if (kind < 52U)
    {
        add_fault(bus, fno, 1, (l_u8)(1U << rnd(r, 8U)), 0, lst, K_HDR_PID);
    }
    else if (kind < 60U)
    {
        add_fault(bus, fno, -1, 0U, 0, lst, K_BREAK);
    }
    else if (kind < 75U)
    {
        add_fault(bus, fno, (int)(2U + rnd(r, 4U)), 0U, 1, lst, K_DROP);
    }
    else if (kind < 95U)
    {
        unsigned from = 2U + rnd(r, 4U);
        unsigned idx;

        if (faults_bus[bus] + 9U <= 28U / NBUS)
        {
            for (idx = from; idx < 11U; idx++)
            {
                add_fault(bus, fno, (int)idx, 0U, 1, lst, -1);
            }
            R.fault[K_SHORT]++;
        }
    }
    else
    {
        add_fault(bus, fno, (int)(2U + rnd(r, 3U)), 0x01U, 0, lst, K_BIT_ONE);
    }
    actnote("tick %lu fault kind %u frame %lu bus %u listeners 0x%X", TICK, kind, fno, bus, lst);
}

static void act_fault(unsigned side, rng_t *r)
{
    unsigned bus = IF[side].bus;
    unsigned long n = vb_frame_count(bus);
    unsigned long fno = n + rnd(r, 3U);

    inject_fault(side, r, bus, fno, 4U);
}

static void act_mute(unsigned side, rng_t *r)
{
    if (SOAK_CFG == 2)
    {
        return;                                  /* both nodes are commanders: a muted commander would just stop the schedule */
    }
    if (SOAK_CFG == 1)
    {
        side = 1U;                               /* the responder (a dead or silent node) */
    }
    if (IS_MUTED(side))
    {
        return;
    }
    vb_set_mute(IF[side].hw, 1);                 /* the model's instance number, which is not the node's index (the bench fixtures use instance 2 for LI0) */
    N[side].mute_until = TICK + 40UL + rnd(r, 400U);
    R.fault[K_MUTE]++;
    actnote("tick %lu mute node %u (hw %u) for %lu ticks", TICK, side, IF[side].hw, N[side].mute_until - TICK);
}

static void act_frame_error(unsigned side)
{
    unsigned i = side;
    unsigned bus = IF[i].bus;
    unsigned long n = vb_frame_count(bus);

    if ((n == 0UL) || (node_state(i) != LIN_NODE_STATE_RECV_DATA) || (g_st[IF[i].hw] == NULL) || (nferecs >= 32U))
    {
        return;
    }
    g_st[IF[i].hw]->currentEventId = LIN_FRAME_ERROR;
    g_st[IF[i].hw]->currentId = vb_frame(bus, n - 1UL)->id;
    g_cb[IF[i].hw](IF[i].hw, g_st[IF[i].hw]);
    N[i].self_event_ns = NOW;                    /* the core's callback ran (and re-armed its idle counter) without a driver event being counted */
    (void)LIN_DRV_GotoIdleState(IF[i].hw);
    ferecs[nferecs].bus = bus;
    ferecs[nferecs].fno = n - 1UL;
    ferecs[nferecs].hw = IF[i].hw;
    nferecs++;
    R.fault[K_FRAMING]++;
    actnote("tick %lu framing error injected at LI%u in frame %lu", TICK, i, n - 1UL);
}

static void script_frame(unsigned bus, rng_t *r, int clean)
{
    static const l_u8 ids_all[] = { 1U, 2U, 59U, 16U, 17U, 60U, 3U, 61U, 62U, 63U, 40U, 5U };
    static const l_u8 ids_clean[] = { 1U, 16U, 2U, 17U, 59U };
    l_u8 id;
    l_u8 data[8];
    unsigned len = 0U;
    unsigned k;
    unsigned long fno = vb_frame_count(bus);

    if (clean)
    {
        id = ids_clean[script_phase[bus & 1U]++ % 5U];
    }
    else
    {
        unsigned x = rnd(r, 100U);

        id = (x < 18U) ? 1U : (x < 30U) ? 2U : (x < 44U) ? 59U : (x < 60U) ? 16U : (x < 72U) ? 17U : (x < 82U) ? 60U : ids_all[6U + rnd(r, 6U)];
    }
    {
        const fdef_t *fd = find_fdef(bus, id);

        len = (fd != NULL) ? fd->len : 0U;
        if (id == 60U)
        {
            len = 8U;
        }
        if ((fd != NULL) && fd->pub)
        {
            len = 0U;                                        /* header only: the core answers */
        }
        else if ((fd == NULL) && (id != 60U) && chance(r, 2U))
        {
            len = 1U + rnd(r, 8U);                           /* somebody else's frame, ignored */
        }
    }
    for (k = 0U; k < 8U; k++)
    {
        data[k] = (l_u8)rnext(r);
    }
    if (id == 60U)
    {
        memset(data, 0xFF, sizeof(data));
        data[0] = (!clean && chance(r, 3U)) ? (l_u8)(1U + rnd(r, 255U)) : 0U;
    }
    vb_script_frame(bus, 0UL, id, data, (l_u8)len);
    R.act[A_SCRIPT]++;
    actnote("tick %lu scripted frame bus %u id %u len %u (#%lu)", TICK, bus, (unsigned)id, len, fno);
    if (!clean && (cur_phase == 0U) && (MASK & M_FAULT) && chance(r, 5U))
    {
        unsigned maxidx = (len > 0U) ? len + 1U : 4U;

        inject_fault(bus, r, bus, fno, maxidx);
    }
}

static void act_wake_api(unsigned i)
{
    if (!pulse_free(IF[i].bus))
    {
        return;                                   /* one wake-up pulse in flight per bus keeps the bookkeeping unambiguous */
    }
    {
        int was_asleep = (node_state(i) == LIN_NODE_STATE_SLEEP_MODE) && !IS_MUTED(i);

        l_ifc_wake_up((l_ifc_handle)i);
        if (was_asleep)
        {
            N[i].self_event_ns = NOW;   /* the driver model sends the node that wakes itself no event (RV-D2-14); the harness remembers the wake-up */
        }
    }
    N[i].api_wake_tick = TICK;
    R.act[A_WAKE_API]++;
    if (pulse_free(IF[i].bus) && !IS_MUTED(i))
    {
        note_pulse(IF[i].bus, NOW + VB_WAKE_SEND_NS, 1);       /* a muted node (a dead one) sends nothing */
    }
    actnote("tick %lu l_ifc_wake_up(LI%u)", TICK, i);
}

static void act_app_sleep(unsigned i)
{
    (void)lin_lld_set_low_power_mode((l_ifc_handle)i);
    N[i].app_sleep_tick = TICK;
    N[i].app_sleep_ns = NOW;
    R.act[A_APP_SLEEP]++;
    actnote("tick %lu application sleep request LI%u", TICK, i);
}

static void actions_active(unsigned side)
{
    rng_t *r = &RS[side];

    if ((MASK & M_WRITE) && chance(r, 30U))
    {
        act_write(side, r);
    }
    if ((MASK & M_CLR) && chance(r, 70U))
    {
        act_clear_flag(side, r);
    }
    if ((MASK & M_STATUS) && chance(r, 220U))
    {
        (void)read_status(side);
        R.act[A_STATUS]++;
    }
    if (NODE_IS_CMDR(side) && (MASK & M_SCHED) && chance(r, 160U))
    {
        act_sched(side, r);
    }
    if ((MASK & M_FAULT) && (SOAK_CFG != 3) && chance(r, 70U))
    {
        act_fault(side, r);
    }
    if ((MASK & M_MUTE) && chance(r, 1200U))
    {
        act_mute(side, r);
    }
    if ((MASK & M_FERR) && chance(r, 900U))
    {
        act_frame_error(side);
    }
    if ((MASK & M_WAKE) && chance(r, 500U))
    {
        act_wake_api(side);
    }
    if ((MASK & M_SLEEP) && chance(r, NODE_IS_CMDR(side) ? 9000U : 2500U))
    {
        act_app_sleep(side);
    }
    if ((MASK & M_PULSE) && chance(r, 450U))
    {
        static const unsigned us[5] = { 100U, 150U, 250U, 5000U, 6000U };

        do_pulse(IF[side].bus, us[rnd(r, 5U)], r);
    }
    if ((SOAK_CFG == 3) && (TICK >= next_script[side]))
    {
        script_frame(side, r, 0);
        next_script[side] = TICK + 24UL + rnd(r, 70U);
    }
}

static void actions_park(unsigned side)
{
    rng_t *r = &RS[side];

    if ((MASK & M_PARK) && !NODE_IS_CMDR(side) && chance(r, 2500U))
    {
        act_app_sleep(side);
    }
    if ((MASK & M_PARK) && chance(r, 1800U))
    {
        act_wake_api(side);
    }
}

static void actions_clean(unsigned side)
{
    rng_t *r = &RS[side];

    if ((MASK & M_WRITE) && chance(r, 25U))
    {
        act_write(side, r);
    }
    if ((SOAK_CFG == 3) && (TICK >= next_script[side]))
    {
        script_frame(side, r, 1);
        next_script[side] = TICK + 26UL + rnd(r, 12U);
    }
}

/* ---- phases ----------------------------------------------------------------------------------------------------------------- */
enum { PH_ACTIVE, PH_PARK, PH_CLEAN, PH_DRAIN };

static void tick_once(unsigned kind)
{
    unsigned i;

    cur_phase = kind;
    if (kind == PH_ACTIVE)
    {
        for (i = 0U; i < 2U; i++)
        {
            actions_active(i);
        }
    }
    else if (kind == PH_CLEAN)
    {
        for (i = 0U; i < 2U; i++)
        {
            actions_clean(i);
        }
    }
    else if (kind == PH_PARK)
    {
        for (i = 0U; i < 2U; i++)
        {
            actions_park(i);
        }
    }
    for (i = 0U; i < 2U; i++)
    {
        if ((N[i].mute_until != 0UL) && (N[i].mute_until <= TICK))
        {
            vb_set_mute(IF[i].hw, 0);
            N[i].mute_until = 0UL;
        }
    }
    memcpy(ring[TICK % RING], (const void *)g_lin_frame_data_buffer, BUFSZ);
    for (i = 0U; i < 2U; i++)
    {
        stype[i][TICK % RING] = 0xFFU;
        if (NODE_IS_CMDR(i))
        {
            unsigned a = mdata(i)->active_schedule_id;

            stype[i][TICK % RING] = (unsigned char)ucfg(i)->schedule_tbl[a].sch_tbl_type;
        }
    }
    vb_run_for_us(TICK_US);
    TICK++;
    NOW = vb_now_ns();
    R.ticks++;
    observe();
    if ((TICK >= TRACE_FROM) && (TICK <= TRACE_TO))
    {
        for (i = 0U; i < 2U; i++)
        {
            const vb_events_t *ev = vb_events(IF[i].hw);

            printf("  trace tick %lu t=%.3f LI%u st=%d idle=%u ev[brk %lu pid %lu rx %lu tx %lu cks %lu rb %lu noev %lu wake %lu] flags:", TICK, (double)NOW / 1e6, i, (int)node_state(i),
                   (unsigned)g_lin_protocol_state_array[i].idle_timeout_cnt, ev->count[LIN_RECV_BREAK_FIELD_OK], ev->count[LIN_PID_OK], ev->count[LIN_RX_COMPLETED], ev->count[LIN_TX_COMPLETED],
                   ev->count[LIN_CHECKSUM_ERROR], ev->count[LIN_READBACK_ERROR], ev->count[LIN_NO_EVENT], ev->count[LIN_WAKEUP_SIGNAL]);
            {
                int f;

                for (f = 0; f < IF[i].nfr; f++)
                {
                    printf(" %d", (int)g_lin_frame_flag_handle_tbl[IF[i].fr[f].handle]);
                }
            }
            printf("\n");
        }
    }
}

/* Clearing the driver's fault table is safe when no fault that is still to be applied belongs to a frame in flight (a fault on a byte that has not
   been sent yet would be lost while the oracle still counts it). Faults of frames that have not started are dropped together with their records. */
static int buses_quiet(void)
{
    unsigned b;
    unsigned i;

    for (b = 0U; b < NBUS; b++)
    {
        unsigned long n = vb_frame_count(b);
        const vb_frame_t *fr;

        if (n == 0UL)
        {
            continue;
        }
        fr = vb_frame(b, n - 1UL);
        if ((fr == NULL) || (NOW >= fr->break_start_ns + 8000000ULL))
        {
            continue;
        }
        for (i = 0U; i < nfrecs; i++)
        {
            const frec_t *r = &frecs[i];

            if ((r->bus == b) && (r->fno == n - 1UL))
            {
                int consumed = (r->idx == -1) || ((r->idx <= 1) && (fr->pid != 0U)) || ((r->idx >= 2) && ((unsigned)(r->idx - 2) < fr->nbytes));

                if (!consumed)
                {
                    return 0;
                }
            }
        }
    }
    return 1;
}

static void drain(void)
{
    unsigned t;
    unsigned i;
    unsigned k = 0U;

    /* a fixed length (100 ms): the phase plan must not depend on what happened on the buses (the independence check compares runs) */
    for (t = 0U; t < 200U; t++)
    {
        tick_once(PH_DRAIN);
    }
    if (!buses_quiet())
    {
        R.forced_clear++;
    }
    vb_clear_faults();
#ifdef SOAK_DEBUG
    printf("  [soak] tick %lu drain: faults cleared (%u records)\n", TICK, nfrecs);
#endif
    faults_in_table = 0U;
    faults_bus[0] = faults_bus[1] = 0U;
    for (i = 0U; i < nfrecs; i++)
    {
        if (frecs[i].fno < vb_frame_count(frecs[i].bus))
        {
            frecs[k++] = frecs[i];             /* a frame that already started was subject to it; the oracle still needs the record */
        }
    }
    nfrecs = k;
    for (i = 0U; i < 2U; i++)
    {
        vb_set_mute(IF[i].hw, 0);
        N[i].mute_until = 0UL;
    }
}

static void clean_begin(void)
{
    unsigned i;
    unsigned h;
    unsigned t;

    for (i = 0U; i < 2U; i++)
    {
        if (NODE_IS_CMDR(i))
        {
            const lin_protocol_user_config_t *u = ucfg(i);

            sch_set(i, (unsigned)(u->schedule_start + (u->num_of_schedules - 1U)), 0U);
            N[i].set_null_ns = NOW;
            N[i].gts_guard = 0;
        }
    }
    for (t = 0U; t < 80U; t++)
    {
        tick_once(PH_CLEAN);                               /* warm-up: the first frames after an ACTIVE phase are not judged */
    }
    for (h = 0U; h < NFRM; h++)
    {
        g_lin_frame_flag_handle_tbl[h] = 0;
    }
    for (i = 0U; i < 2U; i++)
    {
        unsigned k;

        for (k = 0U; k < 2U; k++)
        {
            unsigned q;

            for (q = 0U; q < npend[k]; q++)
            {
                for (h = 0U; h < NFRM; h++)
                {
                    pend[k][q].clr[h] = 1U;
                }
            }
        }
        (void)read_status(i);
        {
            const vb_events_t *ev = vb_events(IF[i].hw);
            unsigned k2;

            for (k2 = 0U; k2 < 16U; k2++)
            {
                clean_ev0[i][k2] = ev->count[k2];
            }
        }
    }
    clean_t0 = TICK;
    clean_active = 1;
}

static void clean_end(void)
{
    unsigned i;
    unsigned h;
    unsigned long dur = TICK - clean_t0;

    for (i = 0U; i < 2U; i++)
    {
        const vb_events_t *ev = vb_events(IF[i].hw);
        unsigned long rxtx = (ev->count[LIN_RX_COMPLETED] - clean_ev0[i][LIN_RX_COMPLETED]) + (ev->count[LIN_TX_COMPLETED] - clean_ev0[i][LIN_TX_COMPLETED]);
        unsigned long err = 0UL;
        unsigned k;
        l_u16 st;
        int f;

        for (k = 0U; k < 16U; k++)
        {
            if ((k == LIN_CHECKSUM_ERROR) || (k == LIN_READBACK_ERROR) || (k == LIN_PID_ERROR) || (k == LIN_SYNC_ERROR) || (k == LIN_FRAME_ERROR))
            {
                err += ev->count[k] - clean_ev0[i][k];
            }
        }
        EXPECT(INV_CLEAN, node_state(i) != LIN_NODE_STATE_SLEEP_MODE, "LI%u asleep at the end of a %lu-tick fault-free window", i, dur);
        EXPECT(INV_CLEAN, rxtx >= dur / 140UL, "LI%u completed only %lu frames in a %lu-tick fault-free window", i, rxtx, dur);
        EXPECT(INV_CLEAN, err == 0UL, "LI%u reported %lu driver errors in a fault-free window", i, err);
        st = read_status(i);
        EXPECT(INV_CLEAN, (st & ERROR_IN_RESPONSE) == 0U, "LI%u status word 0x%04X has the error bit set after a fault-free window", i, (unsigned)st);
        for (f = 0; f < IF[i].nfr; f++)
        {
            h = IF[i].fr[f].handle;
            EXPECT(INV_CLEAN, g_lin_frame_flag_handle_tbl[h] != 0, "LI%u flag of %s (id %u) not set after a fault-free window of %lu ticks", i, IF[i].fr[f].name, (unsigned)IF[i].fr[f].id, dur);
        }
    }
    clean_active = 0;
    R.clean_windows++;
}

static void run_phase(unsigned kind, unsigned long dur)
{
    unsigned long t;
    unsigned i;

    if (kind == PH_PARK)
    {
        for (i = 0U; i < 2U; i++)
        {
            if (NODE_IS_CMDR(i))
            {
                sch_set(i, (unsigned)ucfg(i)->schedule_start, 0U);
                N[i].set_null_ns = NOW;
                N[i].gts_guard = 0;
            }
        }
        R.park_ticks += dur;
    }
    if (kind == PH_CLEAN)
    {
        clean_begin();
    }
    for (t = 0UL; t < dur; t++)
    {
        tick_once(kind);
        if ((kind == PH_ACTIVE) && (vb_log_count() > 3500UL))
        {
            break;
        }
    }
    if (kind == PH_CLEAN)
    {
        clean_end();
    }
    drain();
}

/* ---- episode ------------------------------------------------------------------------------------------------------------------ */
static void cb_wrap(uint32_t instance, void *linState)
{
    g_st[instance] = (lin_state_t *)linState;
    if ((TICK + 1UL >= TRACE_FROM) && (TICK + 1UL <= TRACE_TO))
    {
        printf("  trace event hw%u t=%.3f ms event %d id %u timeoutFlag %d state %d\n", (unsigned)instance, (double)vb_now_ns() / 1e6, (int)((lin_state_t *)linState)->currentEventId,
               (unsigned)((lin_state_t *)linState)->currentId, (int)((lin_state_t *)linState)->timeoutCounterFlag, (int)((lin_state_t *)linState)->currentNodeState);
    }
    g_cb[instance](instance, linState);
}

/* table sanity of the generated configuration (LP-9.1: every interface owns disjoint ranges; no out-of-range offset or handle) */
static void table_check(void)
{
    unsigned i;
    unsigned j;
    unsigned h;
    unsigned g;

    for (i = 0U; i < 2U; i++)
    {
        const lin_protocol_user_config_t *u = ucfg(i);

        EXPECT(INV_CONFIG, (unsigned)u->frame_start + u->number_of_configurable_frames <= NFRM, "LI%u frame handles %u..%u beyond the %u frames", i, (unsigned)u->frame_start,
               (unsigned)(u->frame_start + u->number_of_configurable_frames - 1U), (unsigned)NFRM);
        EXPECT(INV_CONFIG, (unsigned)u->schedule_start + u->num_of_schedules <= LIN_NUM_OF_SCHD_TBL, "LI%u schedules beyond the schedule table", i);
        for (h = u->frame_start; (h < (unsigned)u->frame_start + u->number_of_configurable_frames) && (h < NFRM); h++)
        {
            const lin_frame_t *f = &u->frame_tbl_ptr[h];

            EXPECT(INV_CONFIG, (f->frm_len >= 1U) && (f->frm_len <= 8U), "LI%u handle %u length %u", i, h, (unsigned)f->frm_len);
            if (f->frm_type != LIN_FRM_DIAG)
            {
                EXPECT(INV_CONFIG, (unsigned)f->frm_offset + f->frm_len <= BUFSZ, "LI%u handle %u: bytes %u..%u beyond the %u-byte frame buffer", i, h, (unsigned)f->frm_offset,
                       (unsigned)(f->frm_offset + f->frm_len - 1U), (unsigned)BUFSZ);
            }
            EXPECT(INV_CONFIG, (unsigned)f->flag_offset + f->flag_size <= LIN_FLAG_BUF_SIZE, "LI%u handle %u: flag bytes %u..%u beyond the %u-byte flag table", i, h, (unsigned)f->flag_offset,
                   (unsigned)(f->flag_offset + f->flag_size), (unsigned)LIN_FLAG_BUF_SIZE);
            for (j = 0U; j < 2U; j++)
            {
                const lin_protocol_user_config_t *v = ucfg(j);

                for (g = v->frame_start; (g < (unsigned)v->frame_start + v->number_of_configurable_frames) && (g < NFRM); g++)
                {
                    const lin_frame_t *o = &v->frame_tbl_ptr[g];

                    if (((i == j) && (g == h)) || (f->frm_type == LIN_FRM_DIAG) || (o->frm_type == LIN_FRM_DIAG))
                    {
                        continue;
                    }
                    EXPECT(INV_CONFIG, ((unsigned)f->frm_offset + f->frm_len <= o->frm_offset) || ((unsigned)o->frm_offset + o->frm_len <= f->frm_offset),
                           "frame buffers of LI%u handle %u (%u+%u) and LI%u handle %u (%u+%u) overlap", i, h, (unsigned)f->frm_offset, (unsigned)f->frm_len, j, g, (unsigned)o->frm_offset,
                           (unsigned)o->frm_len);
                }
            }
        }
        if (u->function == (bool)LIN_MASTER)
        {
            unsigned s;
            unsigned e;

            for (s = u->schedule_start; s < (unsigned)u->schedule_start + u->num_of_schedules; s++)
            {
                for (e = 0U; (u->schedule_tbl[s].sch_tbl_type != LIN_SCH_TBL_NULL) && (e < u->schedule_tbl[s].num_slots); e++)
                {
                    const lin_schedule_data_t *sd = &u->schedule_tbl[s].ptr_sch_data_ptr[e];

                    EXPECT(INV_CONFIG, (sd->delay_integer >= 1U) && ((unsigned)sd->frm_id >= u->frame_start) && ((unsigned)sd->frm_id < (unsigned)u->frame_start + u->number_of_configurable_frames),
                           "LI%u schedule %u slot %u: delay %u, frame handle %u outside %u..%u", i, s, e, (unsigned)sd->delay_integer, (unsigned)sd->frm_id, (unsigned)u->frame_start,
                           (unsigned)(u->frame_start + u->number_of_configurable_frames - 1U));
                }
            }
        }
    }
}

static void config_check(void)
{
    table_check();
    unsigned i;
    int f;

    for (i = 0U; i < 2U; i++)
    {
        const lin_protocol_user_config_t *u = ucfg(i);

        EXPECT(INV_CONFIG, (u->function == (bool)LIN_MASTER) == (IF[i].cmdr != 0), "LI%u role in the generated table differs from the bench configuration", i);
        EXPECT(INV_CONFIG, g_lin_virtual_ifc[i] == IF[i].hw, "LI%u hardware instance %lu, expected %u", i, (unsigned long)g_lin_virtual_ifc[i], IF[i].hw);
        for (f = 0; f < IF[i].nfr; f++)
        {
            const fdef_t *fd = &IF[i].fr[f];
            const lin_frame_t *ft = &u->frame_tbl_ptr[fd->handle];
            unsigned x;
            int found = 0;

            EXPECT(INV_CONFIG, (ft->frm_len == fd->len) && (ft->frm_offset == fd->off) && ((ft->frm_response == LIN_RES_PUB) == (fd->pub != 0)),
                   "LI%u frame %s: table has len %u offset %u pub %d, expected %u/%u/%d", i, fd->name, (unsigned)ft->frm_len, (unsigned)ft->frm_offset, (int)(ft->frm_response == LIN_RES_PUB),
                   (unsigned)fd->len, fd->off, fd->pub);
            for (x = 1U; x <= u->number_of_configurable_frames; x++)
            {
                if (u->list_identifiers_RAM_ptr[x] == fd->id)
                {
                    found = 1;
                    EXPECT(INV_CONFIG, (unsigned)(x + u->frame_start - 1U) == fd->handle, "LI%u id %u maps to handle %u, expected %u", i, (unsigned)fd->id,
                           (unsigned)(x + u->frame_start - 1U), fd->handle);
                }
            }
            EXPECT(INV_CONFIG, found, "LI%u id %u missing from the identifier list", i, (unsigned)fd->id);
        }
    }
}

static void episode(u64 seed0, u64 seed1, u64 seedg, unsigned long ticks_target, unsigned long park_cap)
{
    unsigned i;
    unsigned b;
    static const l_u8 spare[1] = { 0xF7U };
    unsigned long park_used = 0UL;

    rseed(&RS[0], seed0);
    rseed(&RS[1], seed1);
    rseed(&RG, seedg);
    vb_reset();
    for (i = 0U; i < 2U; i++)
    {
        vb_attach(IF[i].hw, IF[i].bus);
    }
    for (b = 0U; b < NBUS; b++)
    {
        vb_attach(2U + b, b);                  /* a silent attached node used as the source of wake-up pulses */
    }
    (void)l_sys_init();
    for (i = 0U; i < 2U; i++)
    {
        EXPECT(INV_CONFIG, l_ifc_init((l_ifc_handle)i) == 0, "l_ifc_init(LI%u)", i);
        g_cb[IF[i].hw] = LIN_DRV_InstallCallback(IF[i].hw, cb_wrap);
    }
    for (i = 0U; i < 2U; i++)
    {
        if (NODE_IS_CMDR(i))
        {
            vb_set_sch_tick((l_ifc_handle)i, (unsigned long)(IF[i].period_ns / 1000ULL));
        }
    }
#if SOAK_CFG == 1
    vb_script_responder(0U, 40U, spare, 1U);
#elif SOAK_CFG == 2
    {
        static const l_u8 ra[2][8] = { { 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88 }, { 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xF0, 0x01 } };
        static const l_u8 rb[2][2] = { { 0x12, 0x34 }, { 0x56, 0x78 } };

        for (b = 0U; b < 2U; b++)
        {
            vb_script_responder(b, 16U, ra[b], 8U);
            vb_script_responder(b, 17U, rb[b], 2U);
            vb_script_responder(b, 40U, spare, 1U);
        }
    }
#else
    (void)spare;
#endif
    g_fh = (int)rnd(&RG, 2U);
    g_space = rnd(&RG, 9U);
    g_phase = (u64)(1U + rnd(&RG, TICK_US * 1000U - 1U));
    vb_set_first_header_after_wake(g_fh);
    vb_set_response_space_bits(g_space);
    vb_set_timer_phase_ns(g_phase);
    config_check();
    /* state bookkeeping */
    memset(N, 0, sizeof(N));
    for (i = 0U; i < 2U; i++)
    {
        N[i].st = node_state(i);
        N[i].prev = N[i].st;
    }
    TICK = 0UL;
    NOW = 0ULL;
    nfrecs = 0U;
    nferecs = 0U;
    faults_in_table = 0U;
    faults_bus[0] = faults_bus[1] = 0U;
    memset(started, 0, sizeof(started));
    memset(next_eval, 0, sizeof(next_eval));
    memset(npend, 0, sizeof(npend));
    memset(last_act, 0, sizeof(last_act));
    memset(dig_acc, 0, sizeof(dig_acc));
    memset(new_breaks_tick, 0xFF, sizeof(new_breaks_tick));
    memset(pulse_end_ns, 0, sizeof(pulse_end_ns));
    memset(pulse_wakes, 0, sizeof(pulse_wakes));
    memset(pulse_pending, 0, sizeof(pulse_pending));
    next_script[0] = next_script[1] = 10UL;
    {
        /* initial signal values: random publisher content */
        for (i = 0U; i < 2U; i++)
        {
            unsigned k;

            for (k = 0U; k < 6U; k++)
            {
                act_write(i, &RS[i]);
            }
        }
    }
    {
        /* derived constants */
        unsigned s;
        unsigned e;

        min_delay_ticks = 255U;
        max_delay_ticks = 0U;
        hdr_budget = (unsigned)lin_calc_max_res_timeout_cnt(19200U, 8U) + (unsigned)lin_calc_max_header_timeout_cnt(19200U);
        for (i = 0U; i < 2U; i++)
        {
            if (NODE_IS_CMDR(i))
            {
                const lin_protocol_user_config_t *u = ucfg(i);

                for (s = u->schedule_start; s < (unsigned)u->schedule_start + u->num_of_schedules; s++)
                {
                    for (e = 0U; (u->schedule_tbl[s].sch_tbl_type != LIN_SCH_TBL_NULL) && (e < u->schedule_tbl[s].num_slots); e++)
                    {
                        unsigned d = u->schedule_tbl[s].ptr_sch_data_ptr[e].delay_integer;

                        min_delay_ticks = (d < min_delay_ticks) ? d : min_delay_ticks;
                        max_delay_ticks = (d > max_delay_ticks) ? d : max_delay_ticks;
                    }
                }
            }
        }
        if (max_delay_ticks == 0U)
        {
            max_delay_ticks = 1U;
            min_delay_ticks = 1U;
        }
    }
    /* first thing: a clean window, so the unfaulted behaviour is judged before any fault */
    run_phase(PH_CLEAN, 700UL + rnd(&RG, 600U));
    while ((TICK < ticks_target) && (vb_log_count() < 3300UL))
    {
        unsigned x = rnd(&RG, 100U);
        unsigned long d;

        if ((x < 15U) && (park_used < park_cap))
        {
            static const unsigned long parks[] = { 400UL, 2000UL, 7000UL, 7800UL, 8200UL, 12000UL, 22000UL, 70000UL };

            d = parks[rnd(&RG, 8U)];
            if (park_used + d > park_cap)
            {
                d = 2000UL;
            }
            park_used += d;
            run_phase(PH_PARK, d);
            if (chance(&RG, 3U))
            {
                run_phase(PH_ACTIVE, 200UL);
            }
        }
        else if (x < 40U)
        {
            run_phase(PH_CLEAN, 700UL + rnd(&RG, 800U));
        }
        else
        {
            run_phase(PH_ACTIVE, 400UL + rnd(&RG, 4000U));
        }
    }
    R.dig[0] = dig_acc[0];
    R.dig[1] = dig_acc[1];
}

/* ---- driver ------------------------------------------------------------------------------------------------------------------ */
static void add_res(res_t *a, const res_t *b)
{
    unsigned i;

    a->ticks += b->ticks;
    a->frames[0] += b->frames[0];
    a->frames[1] += b->frames[1];
    a->evaluated += b->evaluated;
    a->episodes += b->episodes;
    for (i = 0U; i < INV_N; i++)
    {
        a->inv_checked[i] += b->inv_checked[i];
        a->inv_violated[i] += b->inv_violated[i];
    }
    for (i = 0U; i < K_N; i++)
    {
        a->fault[i] += b->fault[i];
    }
    for (i = 0U; i < A_N; i++)
    {
        a->act[i] += b->act[i];
    }
    a->sleep_gts += b->sleep_gts;
    a->sleep_idle += b->sleep_idle;
    a->sleep_app += b->sleep_app;
    a->wake_break += b->wake_break;
    a->wake_pulse += b->wake_pulse;
    a->clean_windows += b->clean_windows;
    a->park_ticks += b->park_ticks;
    a->forced_clear += b->forced_clear;
}

typedef struct
{
    res_t r;
    int ok;
} msg_t;

/* run one episode in a child process; returns its results */
static int run_child(u64 s0, u64 s1, u64 sg, unsigned long ticks, unsigned long park_cap, res_t *out)
{
    int fd[2];
    pid_t pid;
    msg_t m;
    ssize_t got;
    size_t have = 0U;
    int status = 0;

    if (pipe(fd) != 0)
    {
        return -1;
    }
    fflush(stdout);
    pid = fork();
    if (pid == 0)
    {
        close(fd[0]);
        memset(&R, 0, sizeof(R));
        viol_printed = 0U;
        episode(s0, s1, sg, ticks, park_cap);
        R.episodes = 1UL;
        m.r = R;
        m.ok = 1;
        fflush(stdout);
        (void)write(fd[1], &m, sizeof(m));
        close(fd[1]);
        _exit(0);
    }
    close(fd[1]);
    while ((got = read(fd[0], (char *)&m + have, sizeof(m) - have)) > 0)
    {
        have += (size_t)got;
    }
    close(fd[0]);
    (void)waitpid(pid, &status, 0);
    if ((have != sizeof(m)) || !m.ok)
    {
        printf("CRASH cfg=%s seed=%llu/%llu/%llu status=%d (child died: sanitizer report on stderr or abnormal exit)\n", CFG_NAME, s0, s1, sg, status);
        fflush(stdout);
        return -1;
    }
    *out = m.r;
    return 0;
}

static void print_report(const res_t *t, int crashes)
{
    unsigned i;
    unsigned long viol = 0UL;

    printf("REPORT cfg=%s seed=%llu episodes=%lu crashes=%d ticks=%lu frames_bus0=%lu frames_bus1=%lu frames_evaluated=%lu clean_windows=%lu park_ticks=%lu forced_clear=%lu\n", CFG_NAME, g_seed,
           t->episodes, crashes, t->ticks, t->frames[0], t->frames[1], t->evaluated, t->clean_windows, t->park_ticks, t->forced_clear);
    printf("REPORT-FAULTS");
    for (i = 0U; i < K_N; i++)
    {
        printf(" \"%s\"=%lu", K_NAME[i], t->fault[i]);
    }
    printf("\nREPORT-ACTIONS");
    for (i = 0U; i < A_N; i++)
    {
        printf(" \"%s\"=%lu", A_NAME[i], t->act[i]);
    }
    printf("\nREPORT-SLEEP gts=%lu idle=%lu app=%lu wake_by_break=%lu wake_by_pulse=%lu\n", t->sleep_gts, t->sleep_idle, t->sleep_app, t->wake_break, t->wake_pulse);
    printf("REPORT-INV");
    for (i = 0U; i < INV_N; i++)
    {
        printf(" %s=%lu/%lu", INV_NAME[i], t->inv_checked[i], t->inv_violated[i]);
        viol += t->inv_violated[i];
    }
    printf("\nREPORT-VIOLATIONS %lu\n", viol);
    fflush(stdout);
}

int main(int argc, char **argv)
{
    unsigned long long seed = 1ULL;
    unsigned long ticks = 1000000UL;
    unsigned long ep_ticks = 150000UL;
    int a;
    res_t total;
    int crashes = 0;
    unsigned long ep;
    unsigned long viol = 0UL;
    unsigned i;
    int selftest = 0;

    for (a = 1; a < argc; a++)
    {
        if ((strcmp(argv[a], "--seed") == 0) && (a + 1 < argc))
        {
            seed = strtoull(argv[++a], NULL, 10);
        }
        else if ((strcmp(argv[a], "--ticks") == 0) && (a + 1 < argc))
        {
            ticks = strtoul(argv[++a], NULL, 10);
        }
        else if ((strcmp(argv[a], "--episode-ticks") == 0) && (a + 1 < argc))
        {
            ep_ticks = strtoul(argv[++a], NULL, 10);
        }
        else if ((strcmp(argv[a], "--mask") == 0) && (a + 1 < argc))
        {
            MASK = (unsigned)strtoul(argv[++a], NULL, 0);
        }
        else if ((strcmp(argv[a], "--trace") == 0) && (a + 2 < argc))
        {
            TRACE_FROM = strtoul(argv[++a], NULL, 10);
            TRACE_TO = strtoul(argv[++a], NULL, 10);
        }
        else if (strcmp(argv[a], "--indep") == 0)
        {
            INDEP_MODE = 1;
        }
        else if (strcmp(argv[a], "--stock") == 0)
        {
            stock_core = 1;
        }
        else if (strcmp(argv[a], "--selftest") == 0)
        {
            selftest = 1;
        }
        else
        {
            printf("usage: %s [--seed N] [--ticks N] [--episode-ticks N] [--mask HEX] [--indep] [--stock]\n", argv[0]);
            return 2;
        }
    }
    (void)selftest;
    init_config();
    g_seed = seed;
    memset(&total, 0, sizeof(total));
    for (ep = 0UL; total.ticks < ticks; ep++)
    {
        res_t one;
        u64 s0 = seed * 1000003ULL + ep * 2ULL + 1ULL;
        u64 s1 = seed * 7919ULL + ep * 2ULL + 2ULL + 0x55555ULL;
        u64 sg = seed * 104729ULL + ep * 13ULL + 0x777ULL;
        unsigned long budget = ticks - total.ticks;
        unsigned long this_ticks = (budget < ep_ticks) ? budget : ep_ticks;

        if (INDEP_MODE && (this_ticks > 30000UL))
        {
            this_ticks = 30000UL;     /* at most 1 frame per 10 ticks on two buses: the log cannot saturate, so the cut-offs below never fire */
        }

        g_ep = ep;
        if (run_child(s0, s1, sg, this_ticks, this_ticks / 4UL, &one) != 0)
        {
            crashes++;
            total.ticks += this_ticks / 10UL + 1UL; /* make progress even if every episode crashes */
            continue;
        }
        add_res(&total, &one);
        if (INDEP_MODE && (SOAK_CFG != 1))
        {
            res_t other;
            unsigned long long a_d0 = one.dig[0];
            unsigned long long a_d1 = one.dig[1];

            /* a different plan on bus 0 (side 0 seed) must not change bus 1; a different plan on bus 1 must not change bus 0 */
            if (run_child(s0 ^ 0xABCDEFULL, s1, sg, this_ticks, this_ticks / 4UL, &other) == 0)
            {
                total.inv_checked[INV_INDEP]++;
                if (other.dig[1] != a_d1)
                {
                    printf("VIOLATION INDEP cfg=%s seed=%llu ep=%lu: bus 1 digest changed (%016llx -> %016llx) when only the fault/action plan of interface 0 was changed\n", CFG_NAME, g_seed, ep, a_d1,
                           other.dig[1]);
                    total.inv_violated[INV_INDEP]++;
                }
            }
            if (run_child(s0, s1 ^ 0x123457ULL, sg, this_ticks, this_ticks / 4UL, &other) == 0)
            {
                total.inv_checked[INV_INDEP]++;
                if (other.dig[0] != a_d0)
                {
                    printf("VIOLATION INDEP cfg=%s seed=%llu ep=%lu: bus 0 digest changed (%016llx -> %016llx) when only the fault/action plan of interface 1 was changed\n", CFG_NAME, g_seed, ep, a_d0,
                           other.dig[0]);
                    total.inv_violated[INV_INDEP]++;
                }
            }
        }
    }
    print_report(&total, crashes);
    for (i = 0U; i < INV_N; i++)
    {
        viol += total.inv_violated[i];
    }
    return ((viol != 0UL) || (crashes != 0)) ? 1 : 0;
}
