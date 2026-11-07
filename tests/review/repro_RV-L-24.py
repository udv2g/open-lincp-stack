#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-24 (NIT, spec): stale figures after revision 2: section 2 code (3516, 4642) against 3340 and 4516 measured; rx_count 'data and checksum' against the engine's rx_cnt

(a) lite-core.md section 2 quotes the first measurement (3516 bytes, a 16 % saving, 4642 on the HCS08); lite/DESIGN.md section 9 measures the revision-2 core at 3340 (-20 %) and 4516. (c) section 8 repeats a miscount of 72 'scenario functions' (61 scenarios in bench_pair.c). (b) Section 5 and DESIGN section 10 define rx_count as
'data and checksum' bytes; the engine's rx_cnt (linp_engine.c on_byte) counts completed bytes capped at 8 and, in mode RX, at the NUMBER OF DATA BYTES asked for, so the checksum byte is not counted and a complete response reads n. The core only
needs 'above zero', so nothing breaks; the definition should say what the engine gives.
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
if not lc.has(t, r"3340 bytes for two commanders") or not lc.has(t, r"4516 bytes for one responder"):
    f.append("section 2 does not carry the revision-2 code figures")
if lc.has(s5, r"rx_count[^\n]{0,200}data and checksum") or not lc.has(s5, r"at most `n`"):
    f.append("rx_count is not defined as the engine's rx_cnt (at most n)")
if lc.has(t, r"classification\*{0,2} of the 72 scenario"):
    f.append("section 8 still says 72 scenario functions")
lc.finish(f)
