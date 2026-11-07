#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-23 (MINOR, spec): header timeout is stated for the commander only; a responder whose sync byte never comes has no stated way back to IDLE

lite-core.md section 5: 'Header timeout (commander)'. The same text says waiting keeps a node out of IDLE and stops the idle window. A responder after BREAK_OK and no sync byte (RV-D2-06, the scenario
lost_sync_byte_returns_to_idle) is in the same case; the lite code arms the header timeout for both roles (lite_core.c, BREAK_OK), the spec does not say so.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
f = []
if not lc.has(s5, r"Header timeout \(both roles"):
    f.append("the header timeout is not stated for the responder")
lc.finish(f)
