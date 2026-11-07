#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-02: spec/ldf-subset.md section 6 says the validators are "V-01..V-21", but spec/model.md section 7 defines V-01..V-23
(V-22 unmapped signal, V-23 responder without response_error). Expected: the range in ldf-subset.md matches model.md.
Exits non-zero while the defect is present."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
model = open(os.path.join(ROOT, "spec", "model.md"), encoding="utf-8").read()
last = max(int(x) for x in re.findall(r"^\| V-(\d\d) ", model, re.M))
sub = open(os.path.join(ROOT, "spec", "ldf-subset.md"), encoding="utf-8").read()
m = re.search(r"V-01\.\.V-(\d\d)", sub)
print("model.md defines V-01..V-%02d; ldf-subset.md says V-01..V-%s" % (last, m.group(1) if m else "?"))
sys.exit(0 if m and int(m.group(1)) == last else 1)
