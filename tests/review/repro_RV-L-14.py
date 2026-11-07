#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-14 (MINOR, spec): 'all validators V-01..V-23 run unchanged' is contradicted by model.md; config keys have no lite meaning

Section 6: 'all validators V-01..V-23 run unchanged'. model.md: V-14 'track A shares arrays', V-15 'capacity limits of the chosen core (track A: ...)', V-16 'track A does not wire it' (a message that is false
for lite), V-19 commander row (the 65535-tick warning of the stock core), V-23 'a core that wires it natively, track B, raises this to a warning'. config.md keys with no stated meaning for lite: const_tables = false
(identifier lists and driver configurations do not exist), signal_flags 'subscribed'/'all', data_section on an XGATE-visible name, idle_timeout_ms for a commander, V-15's own limits (frame index, schedule and slot counts).
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
model = lc.read("spec/model.md")
f = []
if lc.has(t, r"all validators V-01\.\.V-23 run unchanged"):
    rows = [l.split("|")[1].strip() for l in model.splitlines() if re.match(r"\| V-(14|15|16|19|23) ", l) and re.search(r"track A|track B|stock", l)]
    print("model.md rows that name a track or the stock core: %s" % rows)
    f.append("section 6 says V-01..V-23 are unchanged; model.md rows %s depend on the core" % rows)
if not lc.has(t, r"signal_flags[^\n]{0,80}(error|reject|not accepted)"):
    f.append("meaning of signal_flags = 'subscribed'/'all' and of const_tables = false for core.kind = 'lite' is not stated")
lc.finish(f)
