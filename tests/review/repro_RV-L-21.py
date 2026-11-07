#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-21 (MINOR, spec): section 6 omits the response_error carrier table that LP-7.2 needs

LP-7.2: every responder publishes response_error in one or more frames (J3068: EvResponseError, in two EV frames), set on any error, cleared when a carrier is transmitted successfully, the same value in all carriers. A native
implementation needs, per responder interface, the carriers (frame, byte, bit); the open core's G-1 is exactly the failure to do this safely. Section 6 lists the frame, schedule and per-interface constants and does not list the carrier table
(lite/DESIGN.md section 2 adds one, 4 bytes each). model.md V-08/V-23 and the status of the V-23 message for lite are in RV-L-14.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s6 = lc.section(t, "## 6.", "## 7.")
f = []
if not lc.has(s6, r"carrier|response_error[^\n]{0,160}(byte|bit|offset|frame)"):
    f.append("section 6 does not list the response_error carriers (frame, byte, bit) among the generated constants")
lc.finish(f)
