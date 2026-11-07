#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-20 (NIT, spec): provenance wording: the seam's events are the open core's lin_event_id_t one for one and the frame table has its fields; 'ours entirely' needs the exception stated

Checks 1 and 3 of the similarity review find no flagged run and no vendor-only identifier. Check 3 reads: LIN_LIx_TIME_BASE_US (section 6) is not in interface-names.md (it is in model.md section 2). Separately: section 3 says
'No code, structure, comment or table is taken from the open core'; the section 5 event list is the open core's public lin_event_id_t (all 12 names other than ACTIVITY correspond one for one, with the same numbers in linp_shared.h) and the frame table's fields (length,
direction, buffer offset, flag offset) are those of its public frame structure. Both are public BSD and functional (the engines already speak it); no breach. The sentence should say 'except the event vocabulary, which is the engines' and the
core's public one' so that a later similarity check against upstream/ has a stated baseline. The protected-identifier and flag-index columns of the table are derivable (flash only).
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
names = lc.read("spec/interface-names.md")
drv = lc.read("upstream/mcux-lin_stack/include/lin_driver.h")
up = set(re.findall(r"LIN_(\w+?)\s*=\s*0x", drv))
s5 = lc.section(t, "## 5.", "## 6.")
seam = set()
for l in s5.split("**Events (port to core).**")[1].split("**Time.**")[0].splitlines():
    if l.startswith("|"):
        seam |= set(re.findall(r"`([A-Z_]+)(?:\(|`)", l.split("|")[1]))
common = sorted(x for x in seam if x in up or x in ("BREAK_OK", "SHORT_RESPONSE", "WAKEUP"))
print("seam events %d, of which in the open core's lin_event_id_t (BREAK_OK = RECV_BREAK_FIELD_OK, SHORT_RESPONSE = LAST_RESPONSE_SHORT_ERROR, WAKEUP = WAKEUP_SIGNAL): %d" % (len(seam), len(common)))
f = []
if "LIN_LIx_TIME_BASE_US" in t and "LIN_LIx_TIME_BASE_US" not in names:
    f.append("check 3: LIN_LIx_TIME_BASE_US is used by lite-core.md and is not in interface-names.md")
s3 = lc.section(t, "## 3.", "## 4.")
if lc.has(s3, r"No code, structure, comment or table is taken from the open core") and not lc.has(s3, r"event (names|vocabulary)|except the"):
    f.append("section 3 says nothing is taken from the open core in structure; the event vocabulary and table fields are, by design: state the exception")
lc.finish(f)
