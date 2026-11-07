#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-11 (MINOR, spec): a refused header(): 'the core retries or reports an error per LP-11.10' is undefined

Section 5: operations return non-zero 'if the port cannot do it now (the core retries or reports an error per LP-11.10)'. LP-11.10 is the failed-initialisation rule. The refusal that
matters is header() while a frame is still on the bus (the open core's LIN_TX_BUSY; LP-7.4 (a): a header the driver refused does not count as activity). Whether the core retries at the next
tick, drops the slot, or sets an error, and what the status word and the schedule do, decides wire timing, so it decides the differential run.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
f = []
if lc.has(t, r"the core retries or reports an error per LP-11.10") and not lc.has(t, r"refus(ed|al)[^\n]{0,160}(slot|header|retr)"):
    f.append("the handling of a refused header() (retry, drop the slot, error, status bits, activity bit) is not specified; LP-11.10 does not cover it")
lc.finish(f)
