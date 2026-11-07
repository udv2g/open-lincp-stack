#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-6: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E21, E22 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E21', 'E22'], "MEDIUM test gap (port tests): a bit error with no echo byte (BERRIF only) is never injected while the PID or a response byte is written (the bench's faults change the byte or suppress the break); mutants E21 (PID) and E22 (response byte) survive. bit_error_without_echo_in_the_pid and ..._in_a_response_byte kill them.", 'bit_error_without_echo_in_the_pid'))
