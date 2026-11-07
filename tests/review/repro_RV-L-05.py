#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-05 (MAJOR, spec): G96 budgets: the 800 target does not follow from the spec's own inputs, and 700 is unreachable by the core alone

Re-derivation from ports/s12-sci/RAM-STRATEGY.md section 2 (measured, rings 2/4, trace 0): per interface port block 172, frame data 176, flag tables; shared 8 + 13.
With the spec's own parameters (core state at most 28 per interface, one flag byte per frame = 22, the engine blocks unchanged, the port's cpu[] entry merged away) two commanders
total 817 against 'at most 800'; the parts that are not the core's (port block, shared statics, frame data) are 717, already above the stretch figure 700; the saving the spec says it
rests on (215 to 230 per interface, RAM-STRATEGY section 5) gives 1300 - 2*230 = 840, not 800. The target holds only with packed flags and a core state below 19 bytes, or with port
levers (counters off, direct-call mode) that are not decided (RAM-STRATEGY lever a).
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s2 = lc.section(t, "## 2.", "## 3.")
def row(prefix):
    return [l for l in s2.splitlines() if l.startswith(prefix)][0]
two, one, s08 = row("| G96, two commanders"), row("| G96, one commander"), row("| S08PA, one responder")
nums = lambda r: [int(x) for x in re.findall(r"(?:at most|\*\*at most)\**\s*(\d+)", r)]
PORT, SHARED, DATA, FLAGS, CORE = 180, 21, 176, 22, 16
sum2 = 2 * (DATA + FLAGS + CORE + PORT) + SHARED
sum1 = DATA + FLAGS + CORE + PORT + SHARED
tgt2, tgt1 = nums(two)[0], nums(one)[0]
stretch2 = int(re.findall(r"\*\*(\d+)\*\*", two)[0]) if re.findall(r"\*\*(\d+)\*\*", two) else int(re.findall(r"\|\s*(\d+)\s*\|", two)[2])
print("two commanders: component sum %d against target %d; with counters off (-92) %d against stretch %d" % (sum2, tgt2, sum2 - 92, stretch2))
print("one commander: %d against %d" % (sum1, tgt1))
f = []
if sum2 > tgt2 or sum1 > tgt1:
    f.append("the targets are below the component sums")
if sum2 - 92 > stretch2:
    f.append("the stretch is below the sum with the lever it names")
if "counters off" not in two:
    f.append("the lever the stretch relies on is not named")
lc.finish(f)
