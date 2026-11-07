#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-15 (MINOR, spec): section 4 has no rows for LP-1, 2, 4; section 6 does not say the frame table carries the go-to-sleep entry

Section 4's table has rows for LP-3, 5/6, 7, 8, 9, 10, 11, 12 and a blanket 'every requirement applies'. LP-1 (roles), LP-2 (wire: break, parity, read-back, T_Frame limits) and LP-4 (id 60 sleeps a responder, id 61 and the reserved ids are
ignored, LP-4.3 API availability) have lite-specific consequences: a responder must receive id 60 (a table entry), a commander must send it (the go-to-sleep slot), ids 61, 62, 63 are ignored by absence. Section 6 lists the frame table's
columns and the go-to-sleep slot's tick count but not the id-60 entry (the open core's G-6 counts it; model.md section 5 orders it last). Capacity (LP-12) is 'as written' with no statement of the lite core's own limits.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s4 = lc.section(t, "## 4.", "## 5.")
s6 = lc.section(t, "## 6.", "## 7.")
rows = re.findall(r"^\| (LP-[\d, \-/]+)", s4, re.M)
print("rows of section 4: %s" % rows)
f = []
fam = set(int(re.match(r"LP-(\d+)", r).group(1)) for r in rows)
if not (fam & {1, 2, 4}) and not lc.has(s6, r"id 60|go-to-sleep entry|master request"):
    f.append("no row for LP-1, LP-2 or LP-4 and the frame table of section 6 does not carry the go-to-sleep (id 60) entry or say how ids 61..63 are ignored")
lc.finish(f)
