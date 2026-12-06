#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-03 (MAJOR, spec): order of port events against timeout_tick() is not stated

LP-11.4 (a): a response of nominal length N must be received without timeout at every tick phase. That holds only if an event the port has seen before a tick is delivered to the
core before that tick's timeout_tick(): the S12X CPU leg does it explicitly (linp_cpu.c linp_cpu_tick: 'what the engine saw before this tick comes first'), and the bench found the defect
once (T:timeout_phase_sweep). lite-core.md section 5 says events come 'in bus order' and names two tick entry points, but gives the port no rule for their relative order.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
cpu = lc.read("ports/common/engine/src/linp_cpu.c")
print("S12X CPU leg drains events posted before a tick first: %s" % ("comes first" in cpu))
f = []
if not lc.has(s5, r"(before|ahead of|first).{0,120}(timeout_tick|the tick)|(timeout_tick|the tick).{0,120}(after|behind).{0,60}event"):
    f.append("lite-core.md section 5 states no order between event() and timeout_tick(): an event seen before a tick must be delivered before it (LP-11.4 a)")
lc.finish(f)
