#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-35: MINOR spec (lite-core.md section 4, LP-7 row, and section 8 status rule), found by the differential run of the lite core's review.
# Exits 1 while the open core and the lite core differ in a responder's bit 4 on the plainest trace (section 8 makes bit 4 mandatory in the compare), 0 once they agree.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_diff  # noqa: E402

logs = repro_diff.run_both(["0 F 0", "0 I 0", "0 I 1", "0 S 0 3 0", "30000 H 0 50"], 40000)
rows = []
for n in range(1, 20):
    o, l = repro_diff.status_at(logs["open8"], n, 1), repro_diff.status_at(logs["lite"], n, 1)
    if (o & 0x10) != (l & 0x10):
        rows.append("tick %d: open 0x%02X, lite 0x%02X" % (n, o & 0x1B, l & 0x1B))
print("spec/lite-core.md section 4 says a responder's bit 4 follows the open core's rule, 'set by the events of a header only'. On the open core a responder's bit 4 "
      "comes with the result of a frame it takes part in (bit 0 or bit 1) and never with a header alone (another node's header at 30 ms sets nothing); the lite core "
      "sets it at the header events. Section 8 makes bits 3 and 4 mandatory in the compare: 1420 of 2100 traces of the differential run differ there. "
      "Expected: the spec states the open core's actual rule (and which the lite core follows), or leaves a responder's bit 4 out of the mandatory mask.")
for r in rows[:8]:
    print("  " + r)
print("DEFECT PRESENT" if rows else "fixed")
sys.exit(1 if rows else 0)
