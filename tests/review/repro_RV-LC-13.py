#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-13: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LF02.
# Exits 1 while LF02 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_partial_timeout_upper_bound of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LF02', 'kill_partial_timeout_upper_bound', "NIT test gap (lite bench): lite-core sections 5 and 8: a partial response's error comes no later than T_Response_Maximum + 10 bit times + 3U after the response started; truncated_response bounds it by 10 ms only."))
