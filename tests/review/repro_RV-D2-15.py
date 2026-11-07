#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-15: NIT test gap (bench), found by mutating patch 0006: l_ifc_init clears the commander's "driver event since the last tick" flag.
# Exits 1 while mutant A77 (that clearing line removed) survives the repository's bench scenarios, 0 once something kills it.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A77'], "NIT test gap (bench): patch 0006 keeps a flag 'driver event since the last tick' in lin_master_data_t and l_ifc_init clears it. Mutant A77 (the clearing line removed) survives: after traffic, an event that no tick has taken yet, and l_ifc_init on a silent bus, the first tick of the re-initialised commander would report bus activity (LIN 2.2A 7.2.5.8). tests/review/d2/kill_d2.c init_clears_commander_activity_flag kills it."))
