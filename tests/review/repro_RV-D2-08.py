#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-08: MINOR test gap (bench): the return value of l_sch_tick is untested
# Exits 1 while the mutant(s) A53 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A53'], 'MINOR test gap (bench): the return value of l_sch_tick is untested. Mutant A53 (lin_common_api.c: next-entry number off by one) survives. Spec: LP-3.6 (LIN 7.2.4.1). Kill scenario: kill_d2.c sch_tick_return_value.'))
