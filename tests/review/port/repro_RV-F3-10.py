#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-10: MEDIUM test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) C21, C22 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['C21', 'C22'], 'MEDIUM test gap (port tests): what the CPU side does after a response timeout (ABORT to the engine, node state back to idle) is not observed. Mutant C22 leaves the node in RECV_DATA (a responder never sleeps again), C21 leaves the engine receiving (a spurious short-response error at the next break). node_is_idle_after_a_response_timeout and no_short_response_after_a_timeout kill them.', 'node_is_idle_after_a_response_timeout'))
