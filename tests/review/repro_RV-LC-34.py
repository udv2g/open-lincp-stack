#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-34: NIT spec (lite-core.md section 5, counter convention), found by the differential harness of the lite core's review.
# Exits 1 while section 5 does not say what an event at the instant of a driver tick does to the interval it states, 0 once it does.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lite"))
import lc  # noqa: E402

sec = lc.section(lc.lite(), "## 5.", "## 6.")
found = []
if not lc.has(sec, r"(same instant|at the instant of|coincid\w*|exactly at a (driver )?tick)"):
    found.append("section 5 says a counter armed with k gives an elapsed time in ((k-1)*U, k*U] 'whatever the phase'; an event delivered at the instant of a driver tick "
                 "(before that tick's timeout_tick(), as the order rule requires) arms the idle count so that it expires exactly (k-1)*U = n*U later, the open end of the "
                 "interval (2 of 2100 traces of this review's harness: a byte ending exactly on a tick). LP-8.3 still holds (n*U >= T_cfg >= 4 s). Expected: the interval "
                 "stated as [(k-1)*U, k*U] when the event is at a tick, or the event counted after that tick")
lc.finish(found)
