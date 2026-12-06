#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-30: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LR276.
# Exits 1 while LR276 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_no_activity_after_gts_sleep of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LR276', 'kill_no_activity_after_gts_sleep', "NIT test gap (lite bench): LP-7.4 a: the entry point at the end of the go-to-sleep slot sends no header and is not bus activity; no scenario reads a sleeping commander's status word after its go-to-sleep slot."))
