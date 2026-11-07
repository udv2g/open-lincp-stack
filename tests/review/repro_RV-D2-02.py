#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-02: MAJOR test gap (bench): only the real go-to-sleep command may put a responder to sleep
# Exits 1 while the mutant(s) A33 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A33'], 'MAJOR test gap (bench): only the real go-to-sleep command may put a responder to sleep. Mutant A33 (lin_common_proto.c lin_update_rx: any id-60 frame sleeps the responder, whatever its first data byte) survives the suite. Spec: LP-8.1 (data 00 FF.., responders act on byte 1), LP-4.2. Kill scenario: kill_d2.c id60_nonzero_first_byte_ignored.'))
