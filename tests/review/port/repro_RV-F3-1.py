#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-1: LOW test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E01, E02 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E01', 'E02'], "LOW test gap (port tests): the engine's counters are saturating 16-bit (linp_shared.h) and no scenario drives one to 65535. Mutants E01 (saturates at 65534) and E02 (wraps to 0) survive. counters_saturate in tests/review/port/kill_port.c kills both.", 'counters_saturate'))
