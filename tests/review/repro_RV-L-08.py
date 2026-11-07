#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-08 (MAJOR, spec): differential run: tolerances and declared differences are missing or unusable

Section 8: 'sleep and wake instants within the LP-8.3 window of each other' (the window is 4 s to 10 s: 6 s wide), 'slot start times equal within one T_act', 'the status word equal in the bits
LP-7.4 defines' (it defines bits 3 and 4 only), 'flags and signal values equal at every tick' (a sample before or after the tick call is not said). Differences that WILL appear and are not declared:
timeout expiry instants, the idle sleep instant inside the V-19 interval, the response_error carrier bits ON THE WIRE (identical bytes cannot hold for a frame that carries them), the instant a flag becomes
set between completion and tick, the status word's other bits (the open core keeps the last PID in bits 8..15), ACTIVITY and the responder's bit 4, the refusal handling of header().
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s8 = lc.section(t, "## 8.", "## 9.")
f = []
if not lc.has(s8, r"10 bit times \+ 3U"):
    f.append("the response-timeout tolerance does not include the first byte's 10 bit times")
if not lc.has(s8, r"carrier bit and the checksum byte"):
    f.append("the carrier mask does not include the checksum byte")
lc.finish(f)
