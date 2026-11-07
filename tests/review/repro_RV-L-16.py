#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-16 (MINOR, spec): '69 % of a commander's RAM ... (171 + 9 + 46 + 33)': the listed bytes are 41 %, the 69 % includes the 176 bytes of signal data

Section 1 attributes 69 % of a commander's RAM to the core's own per-interface state and the generated tables and lists 171 + 9 + 46 + 33 = 259 bytes. 259 of 635 is 41 %. RAM-STRATEGY section 2 gets 69 % (435 of 635) by adding the
frame data buffer (176 bytes), which section 2 of the lite spec itself says is 'the application's signals and is the same on any core'. The saving (215 to 230 per interface) is computed on the 259 and is
unaffected; the headline is.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
listed = 171 + 9 + 46 + 33
total = 172 + 28 + 171 + 9 + 176 + 46 + 33
print("listed %d of %d = %.1f %%; with the frame data %d of %d = %.1f %%" % (listed, total, 100.0 * listed / total, listed + 176, total, 100.0 * (listed + 176) / total))
f = []
if lc.has(t, r"69 ?% of a commander.s RAM") and lc.has(t, r"171 \+ 9 \+ 46 \+ 33"):
    f.append("69 %% is quoted for bytes that make %.0f %%" % (100.0 * listed / total))
lc.finish(f)
