#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-20: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LB14.
# Exits 1 while LB14 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_overrun_is_an_error_at_once of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LB14', 'kill_overrun_is_an_error_at_once', "NIT test gap (lite bench): LP-7.1, lite-core section 5 (DD-5): a receive overrun in a frame the node receives is an error at once; injected_events injects one only on an idle node and no scenario uses the model's overrun fault."))
