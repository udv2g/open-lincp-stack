#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-17: NIT test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LB02.
# Exits 1 while LB02 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_commander_ignores_foreign_gts_header of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LB02', 'kill_commander_ignores_foreign_gts_header', "NIT test gap (lite bench): lite-core section 4 (LP-8), DESIGN 6: a commander sends the go-to-sleep command only in its own go-to-sleep slot; no scenario gives a commander another node's id-60 header."))
