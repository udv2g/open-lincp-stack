#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-03: severity of V-23 (a responder whose node has no response_error attribute) was stated two ways: spec/model.md section 7 says I
(informational, printed only with --verbose, accepted deviation G-1); spec/ldf-subset.md section 3.6 said "warning". The implementation follows model.md (informational).
Expected: one severity everywhere. Exits non-zero while the defect is present."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
rd = lambda n: open(os.path.join(ROOT, "spec", n), encoding="utf-8").read()
model_sev = re.search(r"^\| V-23 \|.*?\| (\w+) \|", rd("model.md"), re.M).group(1)
sub = "warning" if re.search(r"without `response_error` is allowed but then cannot meet LP-7\.2: warning", rd("ldf-subset.md")) else "not stated"
print("model.md: %s; ldf-subset.md: %s" % (model_sev, sub))
sys.exit(0 if sub == "not stated" else 1)
