#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-29: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LA20.
# Exits 1 while LA20 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_invalid_schedule_handle_ignored of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LA20', 'kill_invalid_schedule_handle_ignored', 'NIT test gap (lite bench): lite-core section 4 (LP-3), DESIGN 3: l_sch_set with a handle beyond the last schedule is ignored; no scenario passes an invalid handle (LA20, LR017, LR170 accept it and run past the schedule table).'))
