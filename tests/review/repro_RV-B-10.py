#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-10 (NIT, spec LP-8.3): an arithmetic slip in the prose. 10000 ms at a 3000 us tick is 3334 ticks, the node sleeps after more than 10002 ms and by 10005 ms (interval (10002, 10005] ms):
LP-8.3 calls 10.002 s 'at the latest', which is the earliest. (The generator's message and tests/test_generator_rules.py are right: see F1-02 of docs/reviews/parts/f1-spec-rev5-6-vs-standards.md.)
Static check of spec/lincp-profile.md; exits 1 while the sentence names 10.002 s as the latest."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
text = open(os.path.join(ROOT, "spec", "lincp-profile.md"), encoding="utf-8").read()
hits = [(n + 1, l.strip()[:160]) for n, l in enumerate(text.splitlines()) if re.search(r"3334 ticks[^.]*10\.002 s at the latest", l)]
for n, l in hits:
    print("spec/lincp-profile.md:%d: %s" % (n, l))
if hits:
    print("DEFECT PRESENT: '10.002 s at the latest' (it is the earliest; the latest is 10.005 s)")
    sys.exit(1)
print("fixed")
sys.exit(0)
