#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-12 (core, MINOR): when the application selects another schedule while the go-to-sleep command is on the bus, the responders sleep
# but the commander does not (lin_update_tx decides from the schedule that is active at the end of the frame), against LP-8.2 ("when that
# frame has completed the commander enters bus sleep"). Exits 1 while the commander stays awake, 0 when it sleeps.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

rc, out = repro_lib.run_kill_scenario(1, "commander_sleeps_after_gts_despite_schedule_switch")
print(out.strip())
if rc != 0:
    print("RESULT: defect present: the responder sleeps, the commander (LI0) is not in sleep mode 1.5 ms after its go-to-sleep frame completed")
    sys.exit(1)
print("RESULT: fixed")
sys.exit(0)
