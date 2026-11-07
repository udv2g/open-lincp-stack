#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-01: MAJOR test gap (bench): bus activity re-arming a responder's idle counter is not tested
# Exits 1 while the mutant(s) A12 survive the repository's bench scenarios, 0 once something kills them.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d2"))
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['A12'], "MAJOR test gap (bench): bus activity re-arming a responder's idle counter is not tested. Mutant A12 (lowlevel/lin.c CallbackHandler no longer re-arms idle_timeout_cnt) makes a responder go to sleep on a busy bus after about 15 s of cumulative idle time; the suite does not notice. Spec: LP-8.3 (a responder sleeps only after 4..10 s of bus inactivity). Kill scenario: tests/review/d2/kill_d2.c busy_bus_no_idle_sleep."))
