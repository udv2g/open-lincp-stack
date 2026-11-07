#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-06 (MAJOR, spec): S08PA: 'at most 317' cannot hold with the engine's blocks; the 317 includes 168 bytes of frame data

A linker map of an S08PA build (module table only; the verdict below does not need it) reproduces the spec's 317 / 2405 / 313 exactly (data of lin_cfg, lin, lin_common_proto and the S08PA low-level driver module; code and const of
the eight LIN modules). The 317 contains the cable's frame buffer (lin_pFrameBuf, 168 bytes), which any core keeps. What is left for a core and its port is 149 bytes. The engine block alone
is 126 bytes at rings 2/4 without counters (RAM-STRATEGY section 7: 46 + 24 + 56), plus 21 of shared statics, plus the lite responder state (at most 20 in the spec) and flags: 338 even
with packed flags and nothing for the port's own adapter. The target only holds with direct-call mode (no rings), which the spec's 'does not use a ring in a CPU-only build' implies but
RAM-STRATEGY lever (a) lists as not built, needing engine changes and a re-entrancy review.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s2 = lc.section(t, "## 2.", "## 3.")
row = [l for l in s2.splitlines() if l.startswith("| S08PA, one responder")][0]
mp = os.environ.get("LINTOOLS_S08PA_MAP")        # optional: a linker map of an S08PA build; only a note is printed from it, the verdict is the spec arithmetic
print("linker map: %s" % (mp if mp and os.path.exists(mp) else "not given (LINTOOLS_S08PA_MAP); the spec arithmetic is checked without it"))
parts = [int(x) for x in re.findall(r"(\d+) \+ (\d+) flags \+ (\d+) \+ engine block (\d+) \+ shared (\d+) \+ adapter (\d+) = (\d+)", row)[0]]
print("the spec's S08PA sum: %s; arithmetic %d" % (parts[:6], sum(parts[:6])))
f = []
if sum(parts[:6]) != parts[6]:
    f.append("the S08PA sum in section 2 does not add up")
if not lc.has(row, r"353") or not lc.has(row, r"direct-call"):
    f.append("the row does not state both the direct-call figure and the engine-as-built figure")
lc.finish(f)
