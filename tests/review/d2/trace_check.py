#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Does the repository's status-trace comparison for patch 0006 (tests/test_bench.py BenchCommanderStatusTrace) kill a mutant of the patch?

    python3 -I tests/review/d2/trace_check.py [--ids A70,A78] [--work DIR]

For each mutant of tests/review/d2/mutants.py whose description starts with '0006' (or the ids given): build tests/bench/bench_pair.c on the mutated
patched core, run the scenario commander_status_trace under both first-header settings and apply the test's own assertions: the word after every tick equals
the trace of a core with patches 0001 to 0005 once bit 4 is masked out; bit 4 is set at some tick but at fewer than half of them; and not at all in the first 15
ticks (NULL schedule, nothing sent). Prints one line per mutant: TRACE-KILLED (which assertion), SCENARIO-FAILS (the scenario's own CHECK), BUILD-FAILS or
SURVIVES. The unmutated patched core is the control and must pass. Exit status 0 if the control passes, 2 if it does not.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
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
MODES = tuple(getattr(tb, "FIRST_HEADER_MODES", ("lost",)))
TOML = os.path.join(support.FIXTURES, "bench_pair.toml")
BIT4 = 0x0010
STOCK5 = ["0001", "0002", "0003", "0004", "0005"]


def trace(d, patches, spec):
    """(trace per mode | None, message): the words after every tick, or why there is none"""
    applied = []
    try:
        with mutate.Redirect(spec, None, applied):
            exe = tb.build(CC, d, TOML, "bench_pair.c", patches=patches)
    except AssertionError as exc:
        return None, "BUILD-FAILS " + str(exc)[:120].replace("\n", " ")
    out = {}
    for mode in MODES:
        r = subprocess.run([exe, "commander_status_trace"], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, VB_FIRST_HEADER=mode, ASAN_OPTIONS="detect_leaks=0"))
        if r.returncode != 0:
            first = [l for l in (r.stdout + r.stderr).splitlines() if "FAIL" in l]
            return None, "SCENARIO-FAILS (%s) %s" % (mode, first[0].strip()[:100] if first else "rc=%d" % r.returncode)
        out[mode] = [(m.group(1), int(m.group(2), 16)) for m in (re.match(r"W (\d+) (0x[0-9A-F]{4})$", l) for l in r.stdout.splitlines()) if m]
    return out, ""


def judge(base, got):
    for mode in MODES:
        if len(got[mode]) <= 300:
            return "TRACE-KILLED (too few lines: %d)" % len(got[mode])
        if [(n, w & ~BIT4) for n, w in base[mode]] != [(n, w & ~BIT4) for n, w in got[mode]]:
            bad = next(i for i, (a, b) in enumerate(zip(base[mode], got[mode])) if (a[0], a[1] & ~BIT4) != (b[0], b[1] & ~BIT4))
            return "TRACE-KILLED (%s: another bit differs from the 0001-0005 trace at line %d)" % (mode, bad)
        active = sum(1 for _, w in got[mode] if w & BIT4)
        if not active:
            return "TRACE-KILLED (%s: bit 4 never set)" % mode
        if active >= len(got[mode]) // 2:
            return "TRACE-KILLED (%s: bit 4 set at %d of %d ticks)" % (mode, active, len(got[mode]))
        if any(w & BIT4 for _, w in got[mode][:15]):
            return "TRACE-KILLED (%s: activity in the silent first 40 ms)" % mode
    return "SURVIVES"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--work", default=None)
    a = ap.parse_args()
    ids = [x for x in a.ids.split(",") if x]
    ms = [m for m in mutants.all_hand() if (m.id in ids if ids else m.desc.startswith("0006"))]
    work = a.work or tempfile.mkdtemp(prefix="trace-check-")
    base, msg = trace(os.path.join(work, "base"), STOCK5, None)
    if base is None:
        print("harness error: the 0001-0005 core gives no trace: " + msg)
        return 2
    ctl, msg = trace(os.path.join(work, "ctl"), True, None)
    if ctl is None:
        print("harness error: the unmutated patched core gives no trace: " + msg)
        return 2
    verdict = judge(base, ctl)
    print("control (unmutated 0001-0006 core): %s" % ("passes the repository's trace assertions" if verdict == "SURVIVES" else "FAILS: " + verdict))
    if verdict != "SURVIVES":
        return 2
    for m in ms:
        got, msg = trace(os.path.join(work, m.id), True, m.spec())
        print("%-4s %-9s %s" % (m.id, (msg or judge(base, got)).split(" ")[0] if not msg else msg.split(" ")[0], (msg or judge(base, got)) if True else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
