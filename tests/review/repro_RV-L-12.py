#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-12 (MINOR, spec): section 4 over-specifies flag/data timing against LP-6.1 and promises a flag pair LP-6.2 calls racy; the atomic take has no name

(a) Section 4: 'the flag and the data of a received frame appear together at the commander's tick, data first'. LP-6.1: 'The profile's requirement is the order, not that moment' and an earlier delivery is allowed; holding data to the
tick needs a staging buffer (9 bytes per commander), which the section 6 list of mutable objects ('and nothing else') does not have. (b) Section 4 says the carried-over pair
l_flg_tst/l_flg_clr 'is implemented so that this holds'; LP-6.2 says the pair 'stays ... documented as racy' and track B provides an atomic test-and-clear. (c) That atomic operation is nowhere named in
interface-names.md, so no application can call it ('source compatibility is the first requirement'; the design invents a name). (d) LP-10.2 'writes staged per frame and interface' against section 6's 'nothing else'.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
names = lc.read("spec/interface-names.md")
prof = lc.read("spec/lincp-profile.md")
f = []
if lc.has(t, r"appear together at the commander.s tick") and lc.has(prof, r"requirement is the order, not that moment"):
    f.append("section 4 requires data and flag at the commander's tick; LP-6.1 says the requirement is the order only: pick one (earlier delivery saves 9 bytes per commander)")
if lc.has(t, r"carried-over pair .{0,40}stays and is implemented so that this holds") and lc.has(prof, r"documented as racy"):
    f.append("section 4 says the l_flg_tst/l_flg_clr pair is made safe; LP-6.2 says it stays racy and documented so")
if not lc.has(names, r"take|test-?and-?clear"):
    f.append("interface-names.md names no atomic test-and-clear: the operation LP-6.2 requires cannot be called by the application")
if lc.has(t, r"writes staged per frame") and lc.has(t, r"and nothing else"):
    f.append("'writes staged per frame' (LP-10.2) against 'nothing else' mutable: state the mechanism (read-modify-write under the critical-section pair?)")
lc.finish(f)
