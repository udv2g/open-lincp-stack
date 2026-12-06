#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-40: MAJOR, the open core on the bench's built-in driver model (which of the two is not decided), found by
# the differential run of the lite core's review. Exits 1 while the open core's commander sends no header for the rest of the run after another node's header
# collides with its own and that header's sync is lost (U = 1 ms), 0 once it recovers. The lite core recovers at its next slot.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_diff  # noqa: E402

tr = ["0 F 1", "0 I 0", "0 I 1", "0 S 0 2 0", "2323298 H 0 55", "2323598 X 0 1 0 2 8"]
logs = repro_diff.run_both(tr, 6000000, U=1000, phase=250)
n = {s: len([f for f in logs[s]["wire"] if f["t"] > 2330000]) for s in logs}
print("frames after 2.33 s (run to 6 s): open core %d, lite core %d" % (n["open8"], n["lite"]))
print("The commander runs Fast (10 ms slots). At 2323.298 ms another node's header starts while the commander's own CmdA header is on the bus, and the sync byte of the "
      "next frame is lost at every node. With U = 1 ms the open core's commander never sends another header (its schedule stops for good: no slot, no bus activity bit); "
      "with U = 0.5 ms it loses one slot (RV-LC-37). Whether the open core or the built-in driver model of tests/bench/vbus.c holds it is not decided here.")
bad = n["open8"] < n["lite"] // 2
print("DEFECT PRESENT" if bad else "fixed")
sys.exit(1 if bad else 0)
