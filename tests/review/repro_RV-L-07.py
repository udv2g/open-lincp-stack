#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-07 (MAJOR, spec): the seam is not 'the engines' vocabulary' as claimed: signatures differ, one event is invented, 'no ring' needs a different engine

lite-core.md section 5: 'so that the ports need a thin adapter and the engines do not change'. Against linp_shared.h and the engine and CPU-leg sources: (1) ACTIVITY is not an engine event;
SYNC_OK is an engine event the seam omits (harmless); (2) INIT takes the divisor in two argument bytes and no role, SEND and RECV need the frame sequence of the PID event and the engine drops a stale
decision, so the adapter has per-interface state (fseq, epoch, 'in PID callback') that cpu[] holds today: the 28-byte cpu[] entry does not 'merge' with the core's state; (3) 'does not use a ring in a CPU-only build'
is RAM-STRATEGY lever (a), not built, which changes the engine (evt_head/evt[] posting) and re-enters it: an operation called from inside event() runs while the engine is mid-byte, and cmd_post runs the
engine in place (LINP_CMD_KICK) inside the critical section. 'Safe against its own interrupt' (section 5) is not 're-entrant from its own event'.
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
if not lc.has(s5, r"adapter is not empty") or not lc.has(s5, r"frame sequence and epoch"):
    f.append("the adapter's duties (frame sequence, epoch) are not stated")
if not lc.has(s5, r"synthesises `?ACTIVITY"):
    f.append("ACTIVITY is not said to be synthesised by the adapter")
if not lc.has(s5, r"queued until `?event\(\)`? returns"):
    f.append("operations from within event(): no queueing rule")
if lc.has(t, r"engines do not change\.") and not lc.has(s5, r"The engines do not change, \*\*except\*\*"):
    f.append("the claim that the engines do not change has no exception for direct-call delivery")
lc.finish(f)
