#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-07: MINOR test gap (bench, driver model): the model's own fault delivery is not checked
# Exits 1 while the mutant(s) C04,C22 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['C04', 'C22'], "MINOR test gap (bench, driver model): the model's own fault delivery is not checked. Mutant C04 (vbus.c: a fault is seen by every node whatever its listener mask) and C22 (wired-AND arbitration replaced by 'last driver wins') both survive. Spec: LP-2.6, LP-9.2 (the model must be right for the dual-interface tests to mean anything). Kill scenarios: kill_d2.c fault_for_one_listener_only, two_publishers_arbitration."))
