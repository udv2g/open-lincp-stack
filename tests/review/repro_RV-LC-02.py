#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-02: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LA07.
# Exits 1 while LA07 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_init_keeps_countdown of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LA07', 'kill_init_keeps_countdown', 'MINOR test gap (lite bench): LP-3.3 (lite-core section 4, DESIGN 3): l_ifc_init leaves the slot countdown alone. sch_start_latency case 2 waits 80 ms after the re-initialisation, so the countdown has run out with or without the mutant.'))
