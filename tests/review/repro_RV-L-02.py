#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-02 (MAJOR, spec): timeouts: no header-timeout rule, no origin, no expiry convention, no generator constants

lite-core.md section 5 'Time' gives the core 'header and response timeouts per LP-11.4'. LP-11.4 has response rules only ((a) (b) (c)); no requirement states a header timeout, its
length, or the event that starts it. The origin of the response timeout is not stated in seam terms (no event marks the start of a response), the expiry convention that V-19 and the
idle window depend on ('expires on tick n+1', model.md V-19, lincp-profile.md LP-8.3 'Rule') is not said for the lite core, and section 6 lists no tick count for either timeout among
the generated constants (they depend on core.timeout_unit_us and on N).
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
if not lc.has(s5, r"header timeout[^\n]{0,80}(armed when|arms it when) `?header\(\)`? is accepted"):
    f.append("no header timeout rule (value, start, action)")
if not lc.has(s5, r"armed at the \*\*first tick at which `rx_count` reads above 0|armed at the \*\*first tick"):
    f.append("the origin of the response timeout is not stated")
if not lc.has(s5, r"k-th following|expires at the \*\*k-th"):
    f.append("the counter convention (expiry at the k-th tick, hence (n*U, (n+1)*U]) is not stated")
if not lc.has(s6, r"timeout counts[^\n]{0,60}k_header"):
    f.append("section 6 does not list the timeout counts among the generated constants")
lc.finish(f)
