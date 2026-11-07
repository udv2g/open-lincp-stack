#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-25 (NIT, spec): 'takes effect before event() returns' cannot be met by an engine on the XGATE (commands go through a ring)

lite-core.md section 5: an operation called from within event() 'takes effect, in order, before event() returns'. On the S12X port the engine runs on the XGATE and the CPU leg posts a command to a ring and triggers the engine (linp_cpu.c cmd_post);
the effect is asynchronous. A CPU-engine port can meet the sentence (LINP_CMD_KICK runs the command in place). What the core needs is 'accepted in order, and the events it causes are delivered after event() returns'.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
f = []
if lc.has(s5, r"takes effect, in order, before `?event\(\)`? returns"):
    f.append("the unachievable guarantee is still there")
if not lc.has(s5, r"only guarantees the order"):
    f.append("the XGATE case ('only guarantees the order') is not stated")
lc.finish(f)
