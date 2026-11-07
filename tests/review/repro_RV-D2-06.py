#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-06: MAJOR test gap (bench): a header that is cut short at one node (sync or PID byte lost) must not leave the node in a header state
# Exits 1 while the mutant(s) A07 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A07'], 'MAJOR test gap (bench): a header that is cut short at one node (sync or PID byte lost) must not leave the node in a header state. Mutant A07 (lowlevel/lin.c lin_lld_timeout_service: the header-state frame timeout can never expire) survives; the node then never goes to sleep by inactivity. Spec: LP-8.3 (MUST sleep after 4..10 s), LP-2.5. Kill scenario: kill_d2.c lost_sync_byte_returns_to_idle.'))
