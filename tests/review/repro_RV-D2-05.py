#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-05: MAJOR test gap (bench): per-interface node state in the timeout service
# Exits 1 while the mutant(s) A20 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A20'], 'MAJOR test gap (bench): per-interface node state in the timeout service. Mutant A20 (lowlevel/lin.c lin_lld_timeout_service reads s_lin_state_array[0] for every interface) survives: no scenario lets one responder interface idle out while the other sleeps. Spec: LP-9.1, LP-9.2. Kill scenario: kill_d2.c idle_sleep_while_the_other_interface_sleeps (bench_dualresp configuration).'))
