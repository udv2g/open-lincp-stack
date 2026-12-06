#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-27: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LR150.
# Exits 1 while LR150 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_gts_with_any_entry of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LR150', 'kill_gts_with_any_entry', 'NIT test gap (lite bench): lite-core section 4 (LP-3), DD-4: the go-to-sleep schedule takes any entry; selected with entry 2 it must still send the command. No scenario selects it with an entry above 1.'))
