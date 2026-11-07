#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-19 (MINOR, spec, bench): section 8: 'every scenario not specific to the open core' is not classified; 17 of 72 scenario functions of bench_pair.c use open-core internals or events the seam lacks

tests/bench/bench_pair.c: 17 of its 72 functions touch g_lin_* tables (the open core's atomicity mechanism, flag handle table, user configuration array), l_ifc_goto_sleep (which lite does not provide: interface-names.md), vb_inject_event or the driver's LIN_NO_EVENT (timeouts are the lite core's own, so 'commander_timeout_is_not_activity' has no premise on the seam). Section 8 says every scenario that is
not specific to the open core is run against lite; without a list the claim cannot be checked (and the mutation kill rate of the lite core is measured on whatever subset is picked).
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
readme = lc.read("tests/lite/README.md")
needed = ["truncated_response", "signal_write_in_progress", "table_properties", "driver_config_untouched", "two_publishers_arbitration", "goto_sleep_api", "timeout_phase", "injected_events"]
f = []
if not all(n in readme for n in needed):
    f.append("tests/lite/README.md does not name the scenarios")
s8 = lc.section(t, "## 8.", "## 9.")
if not lc.has(s8, r"classification\*{0,2} of the \d+ scenario"):
    f.append("section 8 does not state the classification rule")
lc.finish(f)
