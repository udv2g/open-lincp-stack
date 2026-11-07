#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Show that the scenarios of kill_d2.c close the gaps found by mutation testing: each passes on the unmutated build and fails on its mutant.

    python3 -I tests/review/d2/kill.py [--work DIR] [--ids A12,A33]

Builds kill_d2.c with the suite's own tests/test_bench.py build() (-DSOAK_CFG=1: bench_pair.toml, 3: bench_dualresp.toml), once unmutated and
once per mutant of tests/review/d2/mutants.py, and runs the scenario named for that mutant. Exit status 0 only if every scenario passes
unmutated and fails mutated.
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (HERE, os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402
import mutate  # noqa: E402
import mutants  # noqa: E402

CC = support.compilers()[0]
SRC = os.path.join(HERE, "kill_d2.c")
CFGS = {1: "bench_pair.toml", 3: "bench_dualresp.toml"}
# mutant -> (SOAK_CFG, scenario)
MAP = {
    "A12": (1, "busy_bus_no_idle_sleep"),
    "A33": (3, "id60_nonzero_first_byte_ignored"),
    "A41": (1, "flag_survives_a_later_error"),
    "A60": (1, "commander_signal_write_in_progress"),
    "A07": (1, "lost_sync_byte_returns_to_idle"),
    "A20": (3, "idle_sleep_while_the_other_interface_sleeps"),
    "A53": (1, "sch_tick_return_value"),
    "C22": (1, "two_publishers_arbitration"),
    "C04": (1, "fault_for_one_listener_only"),
    "A77": (1, "init_clears_commander_activity_flag"),
    "A81": (1, "responder_activity_is_not_commander_activity"),
    "A83": (1, "responder_activity_is_not_commander_activity"),
}


def build(cfg, d, spec):
    os.makedirs(d, exist_ok=True)
    benchdir = None
    applied = []
    if spec is not None and spec["target"].startswith("bench:"):
        benchdir, applied = mutate.stage_bench(spec, d)
    extra = ["-DSOAK_CFG=%d" % cfg]
    with mutate.Redirect(spec, benchdir, applied):
        return tb.build(CC, os.path.join(d, "build"), os.path.join(support.FIXTURES, CFGS[cfg]), SRC, extra)


def run(exe, scenario):
    r = subprocess.run([exe, scenario], capture_output=True, text=True, timeout=300, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    return r.returncode, (r.stdout + r.stderr)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=None)
    ap.add_argument("--ids", default=None)
    args = ap.parse_args(argv)
    work = args.work or tempfile.mkdtemp(prefix="lin-d2-kill-")
    own = args.work is None
    specs = {m.id: m.spec() for m in mutants.all_hand()}
    ids = args.ids.split(",") if args.ids else sorted(MAP)
    bad = 0
    try:
        print("%-5s %-45s %-10s %-10s" % ("id", "scenario", "unmutated", "mutant"))
        base = {}
        for mid in ids:
            cfg, scen = MAP[mid]
            if cfg not in base:
                base[cfg] = build(cfg, os.path.join(work, "base%d" % cfg), None)
            rc0, out0 = run(base[cfg], scen)
            exe = build(cfg, os.path.join(work, "m_" + mid), specs[mid])
            rc1, out1 = run(exe, scen)
            ok = (rc0 == 0) and (rc1 != 0)
            if not ok:
                bad += 1
            print("%-5s %-45s %-10s %-10s %s" % (mid, scen, "pass" if rc0 == 0 else "FAIL", "killed" if rc1 != 0 else "SURVIVES", "" if ok else "<-- expectation not met\n" + out0[-400:]))
            if rc1 != 0:
                first = [l for l in out1.splitlines() if l.strip()][:2]
                for l in first:
                    print("        " + l[:150])
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)
    print("%d expectation(s) not met" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
