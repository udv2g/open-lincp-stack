#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-09 (MAJOR, spec): PID_OK decision: no time bound, and 'no loops over frames' contradicts a frame table without an id index

LP-11.5 and section 5: the core decides 'before the response's first byte is due'; no number is given (the responder's first byte may follow after the response space; the bench model uses 4 bit
times, 208 us; the S12X engine measures the decision latency, 'dec_max'), and section 7 says the core's reaction per event adds to the application's longest interrupt on the S08. Section 5 also says
the event call is short 'and has no loops over frames', but section 6's frame table has no id-to-index map (64 bytes of const per interface, or a binary search): a lookup by the 6-bit id from the
event is a loop over up to 60 entries.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
s6 = lc.section(t, "## 6.", "## 7.")
f = []
if not lc.has(s5, r"PID_OK.{0,700}(\d+ ?(us|µs|bit times|ms)|response space)"):
    f.append("no time bound for the decision after PID_OK (a number of microseconds or bit times, or the response space)")
if lc.has(s5, r"no loops over frames") and not lc.has(s6, r"(id|identifier)[^\n]{0,40}(index|lookup|map|binary search)"):
    f.append("'no loops over frames' but the frame table of section 6 has no id-to-index lookup: say how the core finds the entry for an id")
lc.finish(f)
