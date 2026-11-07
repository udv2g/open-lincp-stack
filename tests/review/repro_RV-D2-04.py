#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-04: MAJOR test gap (bench): atomic signal write on the commander side
# Exits 1 while the mutant(s) A60 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A60'], 'MAJOR test gap (bench): atomic signal write on the commander side. Mutant A60 (lin_common_api.c lin_master_update_frame_before_transmit ignores g_lin_frame_updating_flag_tbl) survives: signal_write_in_progress exercises the responder path only. Spec: LP-5.2 (a response never carries half of a new value). Kill scenario: kill_d2.c commander_signal_write_in_progress.'))
