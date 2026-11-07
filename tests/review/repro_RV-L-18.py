#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-18 (NIT, spec): code targets (2000, 1600) have no derivation; stack and interrupt depth are not in any budget

Section 2 gives core code at most 2000 bytes (stretch 1600) against 4199 with no estimate behind it (RAM-STRATEGY section 5 estimates RAM only and says 'Code is not the problem' on the G96: 34 636 of 61 440
banked bytes). The RAM figures exclude the stack, but the seam calls the core from the interrupt (event -> core -> operation -> engine): the depth of that chain is a new RAM consumer on a part with one interrupt level
and 2 KB to 4 KB of RAM. RAM-STRATEGY lever (f) treats the stack as a separate budget; the lite spec does not.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s2 = lc.section(t, "## 2.", "## 3.")
f = []
if not lc.has(s2, r"code target is withdrawn"):
    f.append("the code target is neither derived nor withdrawn")
if not lc.has(s2, r"\*\*Stack:\*\*"):
    f.append("the stack is not mentioned in section 2")
lc.finish(f)
