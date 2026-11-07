#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-15: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E07, E42, E45, C32 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E07', 'E42', 'E45', 'C32'], "MEDIUM test gap (port tests, by construction): the host models run an XGATE thread to completion between two CPU instructions, so a publication in the wrong order inside the engine's thread or inside the CPU side's producer (event ring head before the entry, command slot released before the command ran, software trigger cleared after the drain, command ring head before the entry) cannot be seen. Mutants E07, E42, E45, C32 survive. tests/review/port/check_publish_order.py checks the order on the source text and kills all four.", 'check_publish_order.py'))
