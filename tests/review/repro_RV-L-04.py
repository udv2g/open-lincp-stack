#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-04 (MAJOR, spec): ACTIVITY is narrower than LP-11.9, is not an engine event, and its effect on the commander's bit 4 is undefined

lite-core.md line 90: ACTIVITY = 'any byte or edge seen while the node is idle and nothing else applies'. LP-11.9 asks an event for EVERY byte received or transmitted. A frame cut off after its
third data byte followed by a silent bus is one of the seven last-event kinds of T:idle_window_from_transition (4 s < t < 10 s from the LAST transition): the core's last event is then PID_OK and, if
the response timeout restarts nothing, the node sleeps (n*U, (n+1)*U] after PID_OK, i.e. up to about 2 ms (header remainder plus three bytes at 19.2 kbit/s) BEFORE the last transition's 4 s: a
node configured at 4001 ms realises less than 4 s with no V-19 margin warning. The engines have no ACTIVITY event (an 'activity' counter that the CPU leg turns into LIN_NO_EVENT once per tick,
whatever the mode), and the open core excludes that event from the commander's bit 4 (LP-7.4 b): the lite spec does not say whether ACTIVITY counts for bit 4 (LP-7.4 d).
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
shared = lc.read("ports/common/engine/include/linp_shared.h")
print("engine has an ACTIVITY event: %s; engine counts every byte in every mode (field 'activity')" % bool(re.search(r"LINP_EV_ACTIVITY", shared)))
bit = 8 * 0.0000520833 * 1000
print("cut-off frame, three data bytes: last transition is ~%.1f ms after PID_OK (3 bytes x 10 bits + response space)" % (3 * 10 * 52.0833e-3 + 4 * 52.0833e-3))
f = []
if lc.has(s5, r"ACTIVITY[^\n]*while the node is idle and nothing else applies"):
    f.append("ACTIVITY is defined only for an idle node, narrower than LP-11.9 ('every byte it receives or transmits'): bytes of a response that is later cut off restart nothing")
if not lc.has(s5, r"ACTIVITY[^\n]*(bit 4|activity bit|LP-7.4)"):
    f.append("nothing says whether ACTIVITY counts as the commander's bus activity (LP-7.4 b, d); the open core does not count its port's synthetic LIN_NO_EVENT")
lc.finish(f)
