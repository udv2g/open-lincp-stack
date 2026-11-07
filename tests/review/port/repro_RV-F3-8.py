#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-8: HIGH test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E39, C17 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E39', 'C17'], "HIGH test gap (port tests): NO host test configuration uses SCI2 (hardware = 2), although a port user can choose any of the SCI instances. The engine never takes the commands of SCI2 (E39) and the tick never serves instance 2 (C17), and every repository test still passes. The repository's own bench_pair.c against tests/review/port/fixtures/pair_sci2.toml kills both (header_parity_error, readback_error_tx).", 'header_parity_error on SCI2'))
