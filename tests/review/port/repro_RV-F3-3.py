#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-3: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) E13, E33 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['E13', 'E33'], "MEDIUM test gap (port tests): a decision that arrives for an older frame is dropped by the frame sequence; stale_decision accepts any of three counters and then only checks that the link recovers, so a sequence that never advances (E13) or a decision accepted for any sequence (E33) survives: the late SEND goes onto the bus in the next frame's slot. stale_decision_does_not_transmit kills both.", 'stale_decision_does_not_transmit'))
