#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-21: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LB15.
# Exits 1 while LB15 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_own_header_echo_sets_no_error of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LB15', 'kill_own_header_echo_sets_no_error', "NIT test gap (lite bench): lite-core section 5 (DD-11): an echo mismatch of the commander's own header sets no status bit; only core_unit.c checks it (the shared bench cannot, the open core sets bit 0, G-19)."))
