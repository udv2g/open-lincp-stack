#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-03: MAJOR test gap (bench): a frame flag is cleared only by the application
# Exits 1 while the mutant(s) A41 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A41'], 'MAJOR test gap (bench): a frame flag is cleared only by the application. Mutant A41 (lin_common_proto.c lin_handle_error clears the frame flag of a frame that errs) survives the suite. Spec: LP-6.1. Kill scenario: kill_d2.c flag_survives_a_later_error.'))
