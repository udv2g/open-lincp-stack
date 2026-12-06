#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-09: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LD05.
# Exits 1 while LD05 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_nostart_timeout_not_activity of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LD05', 'kill_nostart_timeout_not_activity', "MINOR test gap (lite bench): LP-7.4 e: the lite core's own no-start timeout is not bus activity. commander_timeout_is_not_activity injects the open core's timeout event, which on the seam is ACTIVITY; it never reaches the lite core's timeout."))
