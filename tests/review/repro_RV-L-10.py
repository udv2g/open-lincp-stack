#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-10 (MINOR, spec): event contract: READBACK_ERROR also reports the node's own header, the id field is 0 for non-frame events, the wake-up event order is not listed

Section 5 defines READBACK_ERROR as 'the response had that error'. The engine raises it from the commander's own header too (break, sync and PID echo: linp_engine.c readback_error, modes HB, HS, HP) with id = the id being sent, and raises SYNC_ERROR, FRAME_ERROR (header phase), BREAK_OK and WAKEUP with id 0, a legal frame id. LP-11.3: an event naming an id the
node does not own must be ignored; an id of 0 that means 'none' is taken as frame 0 by a core that indexes by it. The seam must say which events carry an id and what the core does with it (proposal: result events use the
core's own frame in progress; the id is checked against it).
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
if not lc.has(s5, r"READBACK_ERROR`? is also raised for a mismatch in the node.s own"):
    f.append("READBACK_ERROR for the node's own header is not stated")
if not lc.has(s5, r"`id` meaningful"):
    f.append("no column says which events carry a meaningful id")
if not lc.has(s5, r"`WAKEUP`, then `BREAK_OK`"):
    f.append("the wake-up event order is not listed")
lc.finish(f)
