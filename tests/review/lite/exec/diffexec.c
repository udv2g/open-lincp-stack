/*
 * SPDX-License-Identifier: BSD-3-Clause
 * Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
 *
 * diffexec.c - the differential executor of the lite core's review: replays one stimulus trace on the virtual bus
 * (tests/bench/vbus.c) against ONE core and writes the log that tests/review/lite/diffrun.py turns into diffcmp.py's format. The same source is
 * built twice: against the open core (the bench's own driver model, patches applied) and with -DLITE_SIDE against the lite core (through the
 * reviewer's adapter seam_vbus.c). It uses only the application interface of lin_app_names.h, through diffapp.h (mkapp.py), so both builds run
 * the same application. Independent of tests/lite. Review harness only.
 *
 *     diffexec TRACE.txt END_US SCH_PHASE_US         log on stdout
 *
 * Trace lines (integers; diffrun.py writes them): t kind args...
 *   F mode                  first header after a wake-up break: 0 lost, 1 processed (applied at t = 0, before anything else)
 *   I ifc                   l_ifc_init
 *   S ifc k entry           l_sch_set with schedule k (0 NULL, 1 go-to-sleep, 2 + i the LDF's i-th), by its generated name (diffapp.h app_sched); a responder-only
 *                           build has no l_sch_set: diffrun.py sends M instead
 *   W ifc k value           write writable signal k of the interface
 *   C ifc k / T ifc k       clear / take the flag of frame k
 *   U ifc                   l_ifc_wake_up
 *   X bus nth byte op mask  a fault on the nth frame from now: op 0 flip (xor mask), 1 clear (and ~mask), 2 drop
 *   H bus id / R bus id n d0..   a foreign header / frame (header and response) from a node not under test
 *   P bus us                a dominant pulse
 *   M bus sched             the scripted commander of a responder-only bus: -1 stop, else run schedule `sched` (Y lines) from its first slot
 *   Y sched id len delay_us cmdpub d0..d7      a slot of the scripted commander's schedule (cmdpub: it sends the response too)
 *   Z hw on                 mute an instance
 * Log lines:
 *   K n ifc ret status asleep flags sig0 sig1 ...   after the n-th schedule tick instant (l_sch_tick on commanders; responders sampled at the same instant)
 *   B n ifc flags                                    flags just before that instant's tick
 *   L t_us ifc last_us / A t_us ifc                  the interface entered sleep (with the bus's last transition) / left it (observed every U)
 *   E bus t_us id nbytes b0..                        the frame log of the bus model
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lin_app_names.h"
#include "vbus.h"
#include "diffapp.h"

#ifdef LITE_SIDE
#define APP_ASLEEP(i) (lin_lld_get_state((l_ifc_handle)(i)) == LIN_NODE_STATE_SLEEP_MODE)
#else
#include "open_state.h"     /* APP_ASLEEP for the open core: written by diffrun.py */
#endif

#define MAXS 20000
typedef struct
{
    unsigned long t;
    char k;
    long a[12];
    int na;
} stim_t;

static stim_t st[MAXS];
static int nst;

typedef struct
{
    long id, len, delay, cmdpub;
    l_u8 d[8];
} mslot_t;
static mslot_t mslot[4][16];
static int nmslot[4];
static struct
{
    int on;
    int sched;
    int slot;
    unsigned long next;
} master[2];

static void load(const char *path)
{
    FILE *f = fopen(path, "r");
    char line[512];

    if (f == NULL)
    {
        printf("cannot open %s\n", path);
        exit(2);
    }
    while (fgets(line, sizeof(line), f) != NULL)
    {
        stim_t *s;
        char *p = line;
        char *e;

        if ((line[0] == '\n') || (line[0] == '#'))
        {
            continue;
        }
        if (nst >= MAXS)
        {
            printf("trace too long\n");
            exit(2);
        }
        s = &st[nst];
        s->t = strtoul(p, &e, 10);
        p = e;
        while (*p == ' ')
        {
            p++;
        }
        s->k = *p++;
        s->na = 0;
        for (;;)
        {
            long v = strtol(p, &e, 10);
            if (e == p)
            {
                break;
            }
            if (s->na < 12)
            {
                s->a[s->na++] = v;
            }
            p = e;
        }
        if (s->k == 'Y')
        {
            int q = (int)s->a[0];
            if ((q >= 0) && (q < 4) && (nmslot[q] < 16))
            {
                mslot_t *m = &mslot[q][nmslot[q]++];
                int j;
                m->id = s->a[1];
                m->len = s->a[2];
                m->delay = s->a[3];
                m->cmdpub = s->a[4];
                for (j = 0; j < 8; j++)
                {
                    m->d[j] = (l_u8)((5 + j < s->na) ? s->a[5 + j] : 0xFF);
                }
            }
            continue;
        }
        nst++;
    }
    fclose(f);
}

static unsigned long now_us(void)
{
    return (unsigned long)(vb_now_ns() / 1000ULL);
}

static void master_run(unsigned bus, unsigned long t)
{
    mslot_t *m;

    if (!master[bus].on || (nmslot[master[bus].sched] == 0) || (t < master[bus].next))
    {
        return;
    }
    m = &mslot[master[bus].sched][master[bus].slot];
    master[bus].slot = (master[bus].slot + 1) % nmslot[master[bus].sched];
    master[bus].next = t + (unsigned long)m->delay;
    vb_script_frame(bus, 0UL, (l_u8)m->id, m->cmdpub ? m->d : NULL, (l_u8)(m->cmdpub ? m->len : 0));
}

static unsigned long master_next(void)
{
    unsigned long n = ~0UL;
    unsigned b;

    for (b = 0U; b < 2U; b++)
    {
        if (master[b].on && (master[b].next < n))
        {
            n = master[b].next;
        }
    }
    return n;
}

static void apply(const stim_t *s)
{
    vb_fault_t f;

    switch (s->k)
    {
        case 'F':
            vb_set_first_header_after_wake(s->a[0] ? VB_FIRST_HEADER_PROCESSED : VB_FIRST_HEADER_LOST);
            break;
        case 'I':
            (void)l_ifc_init((l_ifc_handle)s->a[0]);
            break;
        case 'S':
#if defined(APP_TOPO_PAIR) || defined(APP_TOPO_DUALCMD)
            l_sch_set((l_ifc_handle)s->a[0], app_sched((unsigned)s->a[0], (unsigned)s->a[1]), (l_u8)s->a[2]);
#endif
            break;
        case 'W':
            if (app_nwr[s->a[0]] > 0U)
            {
                app_wr((unsigned)s->a[0], (unsigned)(s->a[1] % (long)app_nwr[s->a[0]]), (unsigned)s->a[2]);
            }
            break;
        case 'C':
        case 'T':
            if (app_nfl[s->a[0]] > 0U)
            {
                unsigned k = (unsigned)(s->a[1] % (long)app_nfl[s->a[0]]);
                if (s->k == 'C')
                {
                    app_clr((unsigned)s->a[0], k);
                }
                else
                {
                    app_take((unsigned)s->a[0], k);
                }
            }
            break;
        case 'U':
            l_ifc_wake_up((l_ifc_handle)s->a[0]);
            break;
        case 'X':
            memset(&f, 0, sizeof(f));
            f.bus = (int)s->a[0];
            f.frame_no = (long)vb_frame_count((unsigned)s->a[0]) + s->a[1] - 1L;
            f.id = -1;
            f.byte_index = (int)s->a[2];
            f.and_mask = 0xFFU;
            if (s->a[3] == 0)
            {
                f.xor_mask = (l_u8)s->a[4];
            }
            else if (s->a[3] == 1)
            {
                f.and_mask = (l_u8)~(l_u8)s->a[4];
            }
            else
            {
                f.drop = VB_FAULT_DROP;
            }
            f.listeners = 0xFFFFFFFFU;
            f.remaining = 1;
            (void)vb_add_fault(&f);
            break;
        case 'H':
            vb_script_frame((unsigned)s->a[0], 0UL, (l_u8)s->a[1], NULL, 0U);
            break;
        case 'R':
        {
            l_u8 d[8];
            int j;
            int n = (int)s->a[2];
            for (j = 0; (j < n) && (j < 8); j++)
            {
                d[j] = (l_u8)s->a[3 + j];
            }
            vb_script_frame((unsigned)s->a[0], 0UL, (l_u8)s->a[1], d, (l_u8)n);
            break;
        }
        case 'P':
            vb_inject_pulse((unsigned)s->a[0], 0UL, (unsigned long)s->a[1]);
            break;
        case 'M':
            if (s->a[1] < 0)
            {
                master[s->a[0]].on = 0;
            }
            else
            {
                master[s->a[0]].on = 1;
                master[s->a[0]].sched = (int)s->a[1];
                master[s->a[0]].slot = 0;
                master[s->a[0]].next = now_us();
            }
            break;
        case 'Z':
            vb_set_mute((unsigned)s->a[0], (int)s->a[1]);
            break;
        default:
            break;
    }
}

static unsigned flags_of(unsigned ifc)
{
    unsigned v = 0U;
    unsigned k;

    for (k = 0U; k < app_nfl[ifc]; k++)
    {
        if (app_tst(ifc, k))
        {
            v |= 1U << k;
        }
    }
    return v;
}

int main(int argc, char **argv)
{
    unsigned long end_us;
    unsigned long phase;
    unsigned long tact = 0UL;
    unsigned long next_tick;
    unsigned long next_obs;
    unsigned long n = 0UL;
    int asleep[2] = { 0, 0 };
    int i;
    int si = 0;
    unsigned b;

    if (argc < 4)
    {
        printf("usage: diffexec TRACE END_US PHASE_US\n");
        return 2;
    }
    load(argv[1]);
    end_us = strtoul(argv[2], NULL, 10);
    phase = strtoul(argv[3], NULL, 10);
    for (i = 0; i < 2; i++)
    {
        if (app_tact_us[i] != 0UL)
        {
            tact = app_tact_us[i];
        }
    }
    if (tact == 0UL)
    {
        tact = 2000UL;       /* a responder-only build: the same sampling instants as the commanders' builds */
    }
    vb_reset();
    for (i = 0; i < 2; i++)
    {
        vb_attach(app_hw[i], app_bus[i]);
    }
    app_scripts();
    while ((si < nst) && (st[si].t == 0UL) && (st[si].k == 'F'))
    {
        apply(&st[si++]);
    }
    (void)l_sys_init();
    next_tick = tact + phase;
    next_obs = TIME_OUT_UNIT_US;
    for (;;)
    {
        unsigned long t = end_us;
        unsigned long m = master_next();

        if ((si < nst) && (st[si].t < t))
        {
            t = st[si].t;
        }
        if (next_tick < t)
        {
            t = next_tick;
        }
        if (next_obs < t)
        {
            t = next_obs;
        }
        if (m < t)
        {
            t = m;
        }
        if (t > now_us())
        {
            vb_run_for_us(t - now_us());
        }
        if ((t >= end_us) && (si >= nst))
        {
            break;
        }
        while ((si < nst) && (st[si].t == t))
        {
            apply(&st[si++]);
        }
        for (b = 0U; b < 2U; b++)
        {
            master_run(b, t);
        }
        if (t == next_tick)
        {
            n++;
            next_tick += tact;
            for (i = 0; i < 2; i++)
            {
                printf("B %lu %d %u\n", n, i, flags_of((unsigned)i));
            }
            for (i = 0; i < 2; i++)
            {
                int ret = -1;
                unsigned k;
                unsigned status;

#if defined(APP_TOPO_PAIR) || defined(APP_TOPO_DUALCMD)
                if (app_is_cmd[i])
                {
                    ret = (int)l_sch_tick((l_ifc_handle)i);
                }
#endif
                status = (unsigned)l_ifc_read_status((l_ifc_handle)i);
                printf("K %lu %d %d %u %d %u", n, i, ret, status, APP_ASLEEP(i) ? 1 : 0, flags_of((unsigned)i));
                for (k = 0U; k < app_nrd[i]; k++)
                {
                    printf(" %u", app_rd((unsigned)i, k));
                }
                printf("\n");
            }
        }
        if (t == next_obs)
        {
            next_obs += TIME_OUT_UNIT_US;
            for (i = 0; i < 2; i++)
            {
                int z = APP_ASLEEP(i) ? 1 : 0;
                if (z && !asleep[i])
                {
                    printf("L %lu %d %lu\n", t, i, (unsigned long)(vb_last_transition_ns(app_bus[i]) / 1000ULL));
                }
                else if (!z && asleep[i])
                {
                    printf("A %lu %d\n", t, i);
                }
                asleep[i] = z;
            }
        }
        if (t >= end_us)
        {
            break;
        }
    }
    for (b = 0U; b < 2U; b++)
    {
        unsigned long k;

        for (k = 0UL; k < vb_frame_count(b); k++)
        {
            const vb_frame_t *fr = vb_frame(b, k);
            unsigned j;

            if (fr == NULL)
            {
                continue;
            }
            printf("E %u %lu %u %u", b, (unsigned long)(fr->break_start_ns / 1000ULL), fr->id, fr->nbytes);
            for (j = 0U; j < fr->nbytes; j++)
            {
                printf(" %u", fr->bytes[j]);
            }
            printf("\n");
        }
    }
    return 0;
}
