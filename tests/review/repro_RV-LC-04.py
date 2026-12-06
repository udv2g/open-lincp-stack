#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-04: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LC07.
# Exits 1 while LC07 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_signal_read_atomic of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LC07', 'kill_signal_read_atomic', "MINOR test gap (lite bench): LP-5.2: a signal read that spans bytes takes the critical section. signal_write_in_progress counts the pair for a write only; the seam model's balance check prints FAIL but never fails a run (mutant LI17, which removes it, is equivalent)."))
