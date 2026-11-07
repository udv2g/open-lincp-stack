#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-13 (MINOR, spec): the critical-section pair is required by section 4 but absent from the seam

Section 4 (LP-10) says the lite core DOES call the critical-section pair 'the application or port supplies' (LP-10.3, LIN 7.2.6 l_sys_irq_disable/restore). Section 5 lists the whole seam and the pair is not in it;
interface-names.md says l_sys_irq_* are 'not provided'; the open core's own declarations take the interface and keep no saved mask, so they do not nest. Who supplies the pair on the G96
and the S08PA, with what signature, is undefined.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
names = lc.read("spec/interface-names.md")
print("interface-names.md says l_sys_irq_* are not provided: %s" % bool(re.search(r"l_sys_irq_\*` \(see", names)))
f = []
if not lc.has(s5, r"critical[- ]section|irq_disable|cs_enter|interrupt mask|disable interrupts"):
    f.append("section 5 (the seam) has no critical-section operation although section 4 LP-10 makes the core call it")
lc.finish(f)
