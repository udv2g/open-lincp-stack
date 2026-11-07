#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-12 (NIT, spec LP-7.4 / section 14, docs/BENCH.md): the test name T:commander_status_otherwise_unchanged is cited as existing ('all seven exist') but no scenario has that name; the scenario is
commander_status_trace in tests/bench/bench_pair.c, and docs/BENCH.md does not map the T: name to it (F1-10 of docs/reviews/parts/f1-spec-rev5-6-vs-standards.md). Static check; exits 1 while the T: name has neither a scenario of that name
nor a line in docs/BENCH.md that maps it."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
name = "commander_status_otherwise_unchanged"
bench = open(os.path.join(ROOT, "tests", "bench", "bench_pair.c"), encoding="utf-8").read()
doc = open(os.path.join(ROOT, "docs", "BENCH.md"), encoding="utf-8").read()
has_scenario = bool(re.search(r'\{\s*"%s"' % name, bench))
mapped = any(name in l and "commander_status_trace" in l for l in doc.splitlines())
print("scenario named %s in bench_pair.c: %s; docs/BENCH.md maps it to commander_status_trace: %s" % (name, has_scenario, mapped))
if not (has_scenario or mapped):
    print("DEFECT PRESENT: the T: name is cited by the spec and mapped nowhere")
    sys.exit(1)
print("fixed")
sys.exit(0)
