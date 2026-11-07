#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-09: MINOR test gap (bench): no bench configuration puts a frame that the commander subscribes at the very end of the frame buffer
# Exits 1 while the mutant(s) A57 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A57'], "MINOR test gap (bench): no bench configuration puts a frame that the commander subscribes at the very end of the frame buffer. Mutant A57 (lin_common_api.c lin_master_update_signal: '<=' becomes '<' in the buffer-end test, so such a frame is never copied to the signals) survives. Spec: LP-5.3 (a frame received without error reaches its signals). The last frame of the buffer is the commander's own CmdC (published) in bench_pair and bench_dualcmd."))
