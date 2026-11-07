#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-10: MINOR test gap (bench): bits of the status word are never read
# Exits 1 while the mutant(s) A55,A65,A37,A38 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A55', 'A65', 'A37', 'A38'], 'MINOR test gap (bench): bits of the status word are never read. Mutants A55 (last PID byte shifted), A65 (bus-activity bit inverted), A37/A38 (successful-transfer bit not set on receive / on transmit) survive. Spec: LP-7.4 (optional bits; no J3068 clause reads them): reported so that the gap is known, not because a firmware needs them.'))
