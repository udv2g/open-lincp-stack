#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-18: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E37, H04, C33 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E37', 'H04', 'C33'], "MEDIUM test gap (port tests, by construction): linp_xgate_threads.c (the XGATE thread entry of each channel) and linp_isr_s12x.c (the CPU's service routine of each channel) are compiled only with LINP_TARGET_S12X: no host test builds them and the VM build only compiles and links them. A thread that runs another SCI's block (E37), a service routine that clears another channel's XGATE flag (H04) or the tick service that runs the hand-off (C33) survive. tests/review/port/check_glue_wiring.py reads the two files and kills all three.", 'check_glue_wiring.py'))
