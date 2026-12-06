#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-06: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LC12.
# Exits 1 while LC12 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_tst_clr_pair_loses_nothing of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LC12', 'kill_tst_clr_pair_loses_nothing', 'NIT test gap (lite bench): lite/DESIGN.md section 5 claims the tst/clr pair loses no frame that completes between them; no bench scenario checks the claim.'))
