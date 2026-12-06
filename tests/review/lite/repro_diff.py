# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Helper of the reproducers that need both cores (tests/review/repro_RV-LC-35.py to 38): build this review's differential executor against the open core (all
patches, through tests/support.py) and against the lite core, run one short trace on both, and return the parsed logs. Work in build/review-lc/diff (ignored by
git). The open core's build prints no compiler output (diffrun.py compile_all)."""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import diffrun  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
WORK = os.path.join(ROOT, "build", "review-lc", "diff")


def run_both(trace_lines, end_us, topo="pair", U=500, ldf="bus", phase=0):
    os.makedirs(WORK, exist_ok=True)
    out = {}
    for side in ("open8", "lite"):
        exe = diffrun.build_side(WORK, topo, U, ldf, side)
        log, err = diffrun.execute(exe, trace_lines, end_us, phase, WORK, "repro_" + side)
        if log is None:
            raise SystemExit("the %s executor failed: %s" % (side, err))
        out[side] = log
    return out


def status_at(log, n, ifc):
    for r in log["ticks"]:
        if r["n"] == n and r["ifc"] == ifc:
            return r["status"]
    return None
