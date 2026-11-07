# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build and run the audit scenarios (tests/review/d1/*.c) and print a table.

    python3 -I tests/review/d1/run_d1.py [--fast] [--only SUBSTRING] [--keep] [--cc CC]

A scenario flagged xfail in its C file is a strict expected failure (a gap the review found in the open core or the bench; each
has a reproducer tests/review/repro_RV-D1-NN.py): it must exit non-zero. Every other scenario must exit zero. The exit status of
this script is 0 when every scenario behaved as flagged, 1 otherwise. --fast shortens the ten-minute park to one minute.
Also runs the patch checks: the same scenarios on a build without patches/0001 (the control), the identical-trace comparison
for a responder that is not idle, and the repository's own three benches on both builds (only commander_no_idle_sleep may differ).
Takes about two minutes (about one with --fast). Everything is built in a scratch directory (LINTOOLS_PAIR_SCRATCH, default the system temp).
"""
import argparse
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1lib  # noqa: E402
from d1lib import (BENCH, BUS_LDF, DUALCMD_TOML, DUALRESP_TOML, PAIR_TOML, REVERSED_TOML, build, list_scenarios,  # noqa: E402
                   pair_toml_with, read, run_scenario)

FW_LDF = os.path.join(HERE, "fixtures", "bus_1083.ldf")

# parameter sets of the scenarios flagged "args"
ARGS = {
    "timeout_phase": [(p, sp) for p in (0, 125, 250, 499) for sp in (0, 4, 8)],
    "wake_pulse_thresholds": [(l,) for l in (100, 149, 151, 249, 250, 400, 5000, 6000)],
    "gts_case": [(c,) for c in range(11)],
    "responder_idle_instant": [(5000, 0), (5000, 250), (5000, 499)],
    "responder_idle_reset_by_activity": [(0,), (1,), (2,)],
}


def args_for(name, fast):
    if name == "commander_parked_long" or name == "rev_commander_parked_long":
        return [(60 if fast else 600,)]
    return ARGS.get(name, [()])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--cc", default=None)
    opt = ap.parse_args()
    base = d1lib.scratch()
    rows = []          # (program, scenario+args, expected, rc, verdict, output)
    t_all = time.time()

    def build_prog(label, toml, cfile, patches=True, ldf=BUS_LDF, opt_level="-O2", only_patches=None):
        return build(os.path.join(base, label), toml, [os.path.join(HERE, cfile)], patches=patches, ldf=ldf, opt=opt_level, cc=opt.cc,
                     only_patches=only_patches)[0]

    progs = [
        ("pair", build_prog("pair", read(PAIR_TOML), "d1_pair.c")),
        ("rev", build_prog("rev", REVERSED_TOML, "d1_rev.c")),
        ("fw", build_prog("fw", read(PAIR_TOML), "d1_fw.c", ldf=FW_LDF)),
    ]
    idle_exes = {ms: build_prog("idle%d" % ms, pair_toml_with(extra_li1="idle_timeout_ms = %d\n" % ms), "d1_pair.c") for ms in (4000, 9999)}      # 10000 is refused by V-19 since spec revision 4

    jobs = []
    for label, exe in progs:
        for name, flags in list_scenarios(exe):
            if opt.only and opt.only not in name:
                continue
            for a in args_for(name, opt.fast):
                jobs.append((label, exe, name, flags, a))
    for ms, exe in idle_exes.items():
        for ph in (0, 250, 499):
            if not opt.only or opt.only in "responder_idle_instant":
                jobs.append(("pair/idle%d" % ms, exe, "responder_idle_instant", [], (ms, ph)))

    def do(job):
        label, exe, name, flags, a = job
        t = time.time()
        rc, out = run_scenario(exe, name, a)
        return label, name, a, flags, rc, out, time.time() - t

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(do, jobs))
    unexpected = 0
    print("%-12s %-36s %-12s %-8s %-8s %s" % ("program", "scenario", "args", "flagged", "exit", "verdict"))
    for label, name, a, flags, rc, out, dt in results:
        expect_fail = "xfail" in flags
        ok = (rc != 0) if expect_fail else (rc == 0)
        if not ok:
            unexpected += 1
        print("%-12s %-36s %-12s %-8s %-8s %s" % (label, name, ",".join(str(x) for x in a), "xfail" if expect_fail else "-", rc,
                                                  ("as expected" if ok else "UNEXPECTED") + ("" if ok else "\n" + out)))
    # the information the scenarios print (reasons of the expected failures) goes to the log of the run
    print("\n--- reasons printed by the expected failures ---")
    for label, name, a, flags, rc, out, dt in results:
        if "xfail" in flags and rc != 0:
            lines = [l for l in out.splitlines() if "REASON" in l or "returns" in l or l.startswith("  l_ifc") or "table[255]" in l]
            print("%s/%s: %s" % (label, name, " | ".join(l.strip() for l in lines[:2]) or out.strip().splitlines()[0]))

    # ---- patch checks -------------------------------------------------------------------------------------------
    print("\n--- patches/0001 checks ---")
    stock_pair = build_prog("stock_pair", read(PAIR_TOML), "d1_pair.c", patches=False)
    stock_rev = build_prog("stock_rev", REVERSED_TOML, "d1_rev.c", patches=False)
    park = (60 if opt.fast else 600,)
    for label, exe, name in (("stock pair", stock_pair, "commander_parked_long"), ("stock rev", stock_rev, "rev_commander_parked_long")):
        rc, out = run_scenario(exe, name, (40,))
        flagged = dict(list_scenarios(exe))[name]
        verdict = "as expected (the stock core's commander sleeps)" if (rc != 0 and "xfail" in flagged) else "UNEXPECTED"
        if verdict == "UNEXPECTED":
            unexpected += 1
        print("%-12s %-30s exit %-3s %s | %s" % (label, name, rc, verdict, " ".join(l.strip() for l in out.splitlines()[:1])))
    # patch 0001 on its own against the stock core: patches 0002 to 0005 change behaviour on purpose, so "does the patch change anything
    # outside the idle case" is asked of 0001 alone
    p1_pair = build_prog("p1_pair", read(PAIR_TOML), "d1_pair.c", only_patches=("0001",))
    ra = run_scenario(p1_pair, "trace_for_patch_diff")
    rb = run_scenario(stock_pair, "trace_for_patch_diff")
    same = (ra[0] == 0 and rb[0] == 0 and ra[1] == rb[1])
    print("trace_for_patch_diff: patch-0001-only and stock builds print %d and %d lines: %s" % (len(ra[1].splitlines()), len(rb[1].splitlines()),
                                                                                       "IDENTICAL" if same else "DIFFERENT"))
    if not same:
        unexpected += 1
    # the repository's own benches on both builds
    diffs = []
    for label, toml, cfile in (("bench_pair", PAIR_TOML, "bench_pair.c"), ("bench_dualcmd", DUALCMD_TOML, "bench_dualcmd.c"),
                               ("bench_dualresp", DUALRESP_TOML, "bench_dualresp.c")):
        pa = build(os.path.join(base, "r_" + label), read(toml), [os.path.join(BENCH, cfile)], opt="-O2", cc=opt.cc, only_patches=("0001",))[0]
        sa = build(os.path.join(base, "s_" + label), read(toml), [os.path.join(BENCH, cfile)], patches=False, opt="-O2", cc=opt.cc)[0]
        n = 0
        for name, flags in list_scenarios(pa):
            if "args" in flags:
                continue
            if name == "commander_no_idle_sleep":
                continue
            r1 = run_scenario(pa, name)
            r2 = run_scenario(sa, name)
            n += 1
            if r1 != r2:
                diffs.append((label, name, r1[0], r2[0]))
        print("%-15s %d scenarios run on both builds" % (label, n))
    print("scenarios whose exit status or output differs between the patched and the stock build: %s" % (diffs or "none"))
    if diffs:
        unexpected += 1
    print("\n%d scenario runs, %d unexpected, %.0f s" % (len(results), unexpected, time.time() - t_all))
    if not opt.keep:
        shutil.rmtree(base, ignore_errors=True)
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
