#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-11: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LE05.
# Exits 1 while LE05 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_own_wake_up_awake_restarts_idle of tests/review/lite/kill_lc.inc
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LE05', 'kill_own_wake_up_awake_restarts_idle', "MINOR test gap (lite bench): LP-8.3, LP-11.9: the node's own wake-up pulse while it is awake restarts its idle count; own_wake_up_restarts_idle covers the pulse from sleep only."))
