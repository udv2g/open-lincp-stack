#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-31: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LF13.
# Exits 1 while LF13 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_dropped_partial_is_error of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LF13', 'kill_dropped_partial_is_error', 'MINOR test gap (lite bench): LP-7.1, lite-core section 5: a partial response dropped at the next entry point (before its own timeout, at some phases of the driver tick) is an error in response; no scenario sweeps the tick phase with a responder that stops mid-response and checks bit 0 (LF13, LR090 and LR165 drop it silently).'))
