#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-11: MINOR test gap (bench): properties of the generated tables that no bench scenario observes: B14 flag offset outside the flag table, B26 go-to-sleep slot of 4 ticks (shorter than T_Frame_Maximum(8), LP-8
# Exits 1 while the mutant(s) B14,B26,B31,B45 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['B14', 'B26', 'B31', 'B45'], "MINOR test gap (bench): properties of the generated tables that no bench scenario observes: B14 flag offset outside the flag table, B26 go-to-sleep slot of 4 ticks (shorter than T_Frame_Maximum(8), LP-8.2), B31 initial value of a subscribed signal read before reception (LP-5.3), B45 baud rate of the second interface (LP-2.1). The generator's own tests cover some of these (tests/test_config_and_slot_rules.py, test_frames_json.py); the bench cannot see any of them."))
