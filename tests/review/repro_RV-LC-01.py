#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-01: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LA06.
# Exits 1 while LA06 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_null_keeps_slot_in_progress of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LA06', 'kill_null_keeps_slot_in_progress', 'MINOR test gap (lite bench): LP-3.3, G-11: selecting NULL mid-slot must not end the slot in progress. null_then_schedule_waits_for_the_slot passes on the mutant because the bus model refuses the early header while the frame is on the wire; nothing checks that the frame of that slot completes.'))
