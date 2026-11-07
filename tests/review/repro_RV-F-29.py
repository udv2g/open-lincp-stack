#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-29 (MINOR, bench driver model; spec LP-11.9): after a frame of ANOTHER node (an id the responder neither publishes nor subscribes) the bench's driver model reports no event for the response bytes,
so the core's idle count restarts at the PID and the responder sleeps up to the length of that response (about 1 ms for one data byte, up to about 5 ms for eight) BEFORE 4 s after the last transition of
the bus (LIN 2.2A 2.6.3: inactivity is measured from the last transition). Found when the idle-window scenarios were moved to the model's last transition. **The S12X port does NOT have the defect** (an earlier note said it does; its engine counts every byte as activity, and the activity is delivered to the core within a
tick: this script runs the same scenario on the port's real engine and it sleeps 4000.5 ms after the last transition): LP-11.9 already requires a port to report every byte, the port meets it, and the reference
model (the bench's vbus.c, `listener_byte` after the node ignored the frame) does not. So the fix needs no new rule, only the model fixed.
It matters only near the lower end of V-19 (4000 ms at any tick unit, where n*U - 4 s is at most one tick; the margin warning of 1 ms says nothing about it).
Expected: strictly more than 4 s after the end of the foreign frame, as after a frame the node takes part in (the control). Actual on the bench model: 3998.98 ms.
Builds tests/review/d2/idle_foreign.c (configuration bench_pair_idle4000.toml: 4000 ms at 500 us) with the bench's driver model and with the S12X port, runs idle_after_foreign_frame and the control
idle_after_own_frame; exits 1 while the foreign-frame scenario fails on either, 2 if the control fails or the harness cannot run, 0 when both pass."""
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src"), os.path.join(ROOT, "tests", "ports", "s12x-xgate")):
    sys.path.insert(0, p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402
import portbuild  # noqa: E402

SRC = os.path.join(HERE, "d2", "idle_foreign.c")
TOML = os.path.join(support.FIXTURES, "bench_pair_idle4000.toml")
cc = support.compilers()[0]


def run(exe, name, env=None):
    r = subprocess.run([exe, name], capture_output=True, text=True, timeout=300, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", **(env or {})))
    out = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode, [l.strip() for l in out if "sleeps" in l or "FAIL" in l][:3]


results = {}
with tempfile.TemporaryDirectory(prefix="rvf29_") as d:
    try:
        exes = {"bench model": tb.build(cc, os.path.join(d, "m"), TOML, SRC), "S12X port": portbuild.build(cc, os.path.join(d, "p"), TOML, SRC)}
    except AssertionError as exc:
        print("harness error: cannot build: %s" % str(exc)[:300])
        sys.exit(2)
    for who, exe in exes.items():
        for name in ("idle_after_own_frame", "idle_after_foreign_frame"):
            rc, lines = run(exe, name, {"VB_FIRST_HEADER": "lost"})
            results[(who, name)] = rc
            print("%-12s %-26s exit %d  %s" % (who, name, rc, " | ".join(lines)))
if any(results[(w, "idle_after_own_frame")] != 0 for w in ("bench model", "S12X port")):
    print("harness error: the control (a frame the node takes part in) fails")
    sys.exit(2)
bad = [w for w in ("bench model", "S12X port") if results[(w, "idle_after_foreign_frame")] != 0]
if bad:
    print("DEFECT PRESENT: after a frame of another node the responder sleeps before 4 s from the last transition (%s); the others pass" % ", ".join(bad))
    sys.exit(1)
print("fixed")
sys.exit(0)
