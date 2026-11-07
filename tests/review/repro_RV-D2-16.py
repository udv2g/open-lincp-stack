#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-16: NIT test gap (bench), found by mutating patch 0006: the commander's activity record must not be written by a RESPONDER on another interface.
# Exits 1 while mutants A81 and A83 survive the repository's bench scenarios (all three bench programs, the control builds and the status-trace comparison
# do not use a commander and a responder on separate buses in one core), 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A81', 'A83'], "NIT test gap (bench): patch 0006 keeps the commander's 'driver event or own wake-up pulse since the last tick' record in the commander's block (lin_master_data_t). A81 (a responder's driver events set it, the commander-role test dropped) and A83 (a responder's own wake-up pulse sets it) survive every repository scenario, because the bench never runs a commander and a responder in one core on separate buses; with them a commander on a silent bus would report bus activity whenever the responder on another interface is busy (LIN 2.2A 7.2.5.8). tests/review/d2/kill_d2.c responder_activity_is_not_commander_activity kills both."))
