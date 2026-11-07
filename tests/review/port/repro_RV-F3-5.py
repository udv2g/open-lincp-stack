#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-5: LOW test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E20 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E20'], 'LOW test gap (port tests): a header that finds a receiver with no response byte yet is not a short response; every scenario ends the receive (timeout) before the next break. Mutant E20 (short response also at zero bytes) survives. break_in_rx_without_bytes_is_no_short_response kills it.', 'break_in_rx_without_bytes_is_no_short_response'))
