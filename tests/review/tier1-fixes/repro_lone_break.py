# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: RV-LC-37's titled case. RV-LC-37 is "after another node's break with no sync and no PID"; its reproducer drops only the sync
(X ... byte 0), so its PID arrives. This runs repro_RV-LC-37.py's trace with the sync only (as the row's reproducer) and with the sync AND the PID dropped
(a break and nothing else), on the open core and the lite core, and prints the frames of the window and the count. Usage: run from the tree; exit 0 when the
open core loses no slot in either case."""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lite"))
import repro_diff  # noqa: E402

base = ["0 F 0", "0 I 0", "0 I 1", "0 S 0 3 0"]
bad = 0
for label, faults in (("sync lost (the row's reproducer)", ["904766 X 0 5 0 2 1"]),
                      ("sync and PID lost (a lone break)", ["904766 X 0 5 0 2 1", "904766 X 0 5 1 2 1"])):
    logs = repro_diff.run_both(base + faults + ["949849 H 0 20"], 1000000, U=1000, phase=250)
    ids = {s: [(f["t"], f["id"]) for f in logs[s]["wire"] if 940000 < f["t"] < 990000] for s in logs}
    lost = len(ids["open8"]) < len(ids["lite"])
    print("%-34s open %d frames, lite %d: %s" % (label, len(ids["open8"]), len(ids["lite"]), "SLOT LOST" if lost else "no slot lost"))
    bad += lost
sys.exit(1 if bad else 0)
