#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-12: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) C24 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['C24'], 'MEDIUM test gap (port tests): a response cut off after exactly ONE byte is a partial response (the core compares rxSize with the bytes remaining from LIN_DRV_GetReceiveStatus); truncated_response cuts it after eight. Mutant C24 (one byte too many remaining) survives. one_byte_partial_response_is_an_error kills it.', 'one_byte_partial_response_is_an_error'))
