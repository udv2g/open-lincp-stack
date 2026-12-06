#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-38: NIT bench (the built-in driver model of tests/bench/vbus.c), found by the differential run of the lite core's review. Exits 1 while a responder
# on the open core sleeps before (n*U, (n+1)*U] of the bus's last transition because the model gives it no event for the bytes after a lost PID; 0 once fixed.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_diff  # noqa: E402

# another node's frame for CmdB (header and 3 data bytes) whose PID is dropped at every node; nothing follows (the commander stays parked)
tr = ["0 F 0", "0 I 0", "0 I 1", "100000 X 0 1 1 2 1", "100000 R 0 2 3 1 2 3"]
logs = repro_diff.run_both(tr, 5300000)
n = 10000
out = []
for side in ("open8", "lite"):
    for s in logs[side]["sleep"]:
        if s["ifc"] == 1:
            dt = s["t"] - s["last_event_t"]
            out.append((side, dt, n * 500 < dt <= (n + 1) * 500))
print("the responder slept (core, us after the last transition, inside the window): %s" % out)
print("tests/bench/vbus.c listener_byte() ignores a node's bytes while it waits for a sync or PID that never came (PH_SYNC, PH_PID): no event reaches the core, so the "
      "open core's idle count is not restarted by the response that follows a lost PID and the responder sleeps early by up to that response (LP-8.3, LP-11.9: every "
      "byte is an event; RV-F-29 fixed this for an idle node). The lite core's adapter in this review reports them. Not a defect of either core.")
bad = any(side == "open8" and not ok for side, dt, ok in out)
print("DEFECT PRESENT" if bad else "fixed")
sys.exit(1 if bad else 0)
