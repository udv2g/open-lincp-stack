#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-16: LOW test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) R008 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['R008'], "LOW test gap (port tests): a timeout counter armed during the replay of a tick backlog must not count the ticks older than its arming (linp_cpu.c: replay_tick - arm_tick > 0). Seeded mutant R008 ('-' -> '+') survives: no scenario holds the CPU leg off across a response. hold_off_over_a_response_does_not_time_it_out kills it (premature timeout, response lost).", 'hold_off_over_a_response_does_not_time_it_out'))
