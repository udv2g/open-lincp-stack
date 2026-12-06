#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-18: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LB07.
# Exits 1 while LB07 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_completion_of_another_id_while_receiving of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LB07', 'kill_completion_of_another_id_while_receiving', 'NIT test gap (lite bench): LP-11.3: an event naming another id is ignored; foreign_id_event_ignored injects them only while the node is idle, not while it receives a frame.'))
