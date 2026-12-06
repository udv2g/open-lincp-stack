#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-37: NIT open core, found by the differential run of the lite core's review. Exits 1 while a commander of the open core loses a slot after another
# node's break that has no sync and no PID (it waits in its header state for a whole frame's budget), 0 once it does not. The lite core leaves at k_header.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_diff  # noqa: E402

tr = ["0 F 0", "0 I 0", "0 I 1", "0 S 0 3 0", "904766 X 0 5 0 2 1", "949849 H 0 20"]
logs = repro_diff.run_both(tr, 1000000, U=1000, phase=250)
ids = {s: [(f["t"], f["id"]) for f in logs[s]["wire"] if 940000 < f["t"] < 990000] for s in logs}
print("frames between 940 and 990 ms: open %s; lite %s" % (ids["open8"], ids["lite"]))
print("A foreign header whose sync and PID are lost at every node (a break and nothing else) at 949.85 ms, U = 1 ms: the open core's commander stays in its header state "
      "for the budget of a whole frame (the response timeout armed at the break) and its header of the SpareA slot at 962.25 ms is refused; the lite core leaves the "
      "header state at k_header (lite-core.md section 5) and sends it. LP-3: a slot is lost with no fault in it.")
bad = len(ids["open8"]) < len(ids["lite"])
print("DEFECT PRESENT" if bad else "fixed")
sys.exit(1 if bad else 0)
