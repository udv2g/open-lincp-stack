#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-14 (core / port contract, MINOR): a responder that wakes itself with l_ifc_wake_up goes back to sleep within 0.1..2 s although LP-8.3 allows sleep
# only after 4..10 s of bus inactivity. The core re-arms its idle counter only inside its driver callback (lowlevel/lin.c CallbackHandler, last statement);
# the driver model (vbus.c LIN_DRV_SendWakeupSignal) gives the node that sends the pulse no event, so a counter that an earlier sleep left half-run
# (application sleep request, no callback since) is still low when the node is awake again. Found by the soak (tests/review/d2/soak.c, --mask 0x7FF).
# Exits 1 while the node falls asleep early (the scenario fails), 0 when it stays awake for the 3 s it must.
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

rc, out = repro_lib.run_kill_scenario(1, "idle_counter_rearmed_by_own_wake_up")
print(out.strip())
if rc != 0:
    print("RESULT: defect present: the responder is asleep again after less than 3 s of silence that followed its own wake-up pulse")
    sys.exit(1)
print("RESULT: fixed")
sys.exit(0)
