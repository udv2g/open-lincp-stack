#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-9: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) C09 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['C09'], 'MEDIUM test gap (port tests): SLEEP must start a new epoch so that the events posted before the engine took it are dropped; sleep_beats_older_events depends on a frame being in flight at the request and mutant C09 passes it. sleep_drops_the_events_in_the_ring (CPU leg held off, events in the ring, then the request) kills it.', 'sleep_drops_the_events_in_the_ring'))
