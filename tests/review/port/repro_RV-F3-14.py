#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-14: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) H05, H06 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['H05', 'H06'], 'MEDIUM test gap (port tests): a wrong register bit, offset, address or XGATE channel number is invisible to the host tests because the engine and the register-level models share the macros of linp_hal.h. Mutants H05 (RDRF = 0x10) and H06 (SCI2 channel 0x44) survive. tests/review/port/check_hal_constants.py compares the macros with the reference manual and kills both.', 'check_hal_constants.py'))
