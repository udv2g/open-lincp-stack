#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-26: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LR016.
# Exits 1 while LR016 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_sch_tick_return_value_full_cycle of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LR016', 'kill_sch_tick_return_value_full_cycle', 'MINOR test gap (lite bench): LP-3.6: l_sch_tick returns the 1-based entry the next call starts, else 0. sch_tick_return_value samples a few ticks of one schedule; a wrong value at the wrap of a schedule (LR016, LR190) or for the go-to-sleep schedule (LR100) survives.'))
