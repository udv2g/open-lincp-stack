#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-28: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LR124.
# Exits 1 while LR124 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_init_keeps_status of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LR124', 'kill_init_keeps_status', 'NIT test gap (lite bench): lite/DESIGN.md sections 3 and 6 (LIN 7.2.5.8): the status word is sticky until read and l_ifc_init does not clear it; no scenario re-initialises with an unread status word.'))
