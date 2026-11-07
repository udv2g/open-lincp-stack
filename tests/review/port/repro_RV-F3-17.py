#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-17: LOW test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E43 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E43'], "LOW test gap (port tests): wake_pulse_uart covers 100 us to 6 ms but no length between 495 and 520 us, where a wake-up pulse reaches the SCI as a byte 0x00 WITH a framing error (the stop bit is sampled dominant): mutant E43 (a framing-error byte does not wake a sleeping node) survives. The repository's own wake_pulse_uart scenario at 500 us kills it: add 500 to WAKE_LENGTHS in tests/ports/s12x-xgate/port_own.py.", "wake_pulse_uart 500 (the repository's own scenario)"))
