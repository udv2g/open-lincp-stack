#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-14: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LF03.
# Exits 1 while LF03 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_partial_timeout_from_response_start of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LF03', 'kill_partial_timeout_from_response_start', "MINOR test gap (lite bench): LP-11.4 c: the partial-response timeout counts from the response's start. truncated_response measures from the PID with a 4-bit response space, so a count from the decision passes; a legal late response (40 bits) shows it."))
