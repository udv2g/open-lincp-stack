#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-11 (NIT, docs): docs/SCOPE-LIN-CP-PROFILE.md still says one periodic timer ticks both the schedule runners and the timeout services; LP-9.4 (revision 5) says one timer or two,
each tick with its own period known to the generator, and the S12X port's design has two (the RTI for l_sch_tick, the 500 us PIT0 for the timeout service). See F1-05 of docs/reviews/parts/f1-spec-rev5-6-vs-standards.md.
Static check; exits 1 while the stale sentence is there."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
text = open(os.path.join(ROOT, "docs", "SCOPE-LIN-CP-PROFILE.md"), encoding="utf-8").read()
hits = [(n + 1, l.strip()[:170]) for n, l in enumerate(text.splitlines()) if re.search(r"single periodic timer ticks both", l)]
for n, l in hits:
    print("docs/SCOPE-LIN-CP-PROFILE.md:%d: %s" % (n, l))
if hits:
    print("DEFECT PRESENT: contradicts LP-9.4 revision 5 (one timer or two)")
    sys.exit(1)
print("fixed")
sys.exit(0)
