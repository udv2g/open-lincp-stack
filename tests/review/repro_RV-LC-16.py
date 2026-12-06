#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-16: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LG02.
# Exits 1 while LG02 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_idle_sleep_reaches_the_port of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LG02', 'kill_idle_sleep_reaches_the_port', "MINOR test gap (lite bench): LP-9, LP-8.3: the driver tick's operations go to the right interface's port. With them sent to interface 0, a responder's idle sleep leaves its own port awake and the commander's asleep; the seam model hides both (a header from sleep works, a break wakes either way)."))
