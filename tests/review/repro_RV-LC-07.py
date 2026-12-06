#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-07: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LC14.
# Exits 1 while LC14 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_take_clears of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LC14', 'kill_take_clears', 'MINOR test gap (lite bench): LP-6.2 (T:frame_flag_take_no_loss): no bench scenario calls l_flg_take at all; a take that does not clear survives the bench (core_unit.c covers it).'))
