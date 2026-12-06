#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-39: NIT spec (lite-core.md section 8, declared differences), found by the differential run of the lite core's review. Exits 1 while section 8
# leaves out four differences the run shows (DD-3, the tst/clr pair, a flag cleared or taken between a completion and the tick, the node state at the tick that sends
# a header from sleep), 0 once it declares them.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lite"))
import lc  # noqa: E402

sec = lc.section(lc.lite(), "## 8.", "## 9.")
found = []
if not lc.has(sec, r"(DD-3|identifier is complete|when the tick sends the header|read(s)? (its|the) response)"):
    found.append("section 8 says every frame slot carries identical bytes, but a commander's response is read at PID_OK on the lite core and when the tick sends the "
                 "header on the open core (lite/DESIGN.md DD-3, allowed by LP-5.2): an application write between the two differs on the wire (70 of 2100 traces of the "
                 "differential run, all explained by it). Expected: DD-3 among the declared differences")
if not lc.has(sec, r"(tst/clr|l_flg_clr|the pair)"):
    found.append("section 8 declares 'the atomic flag take' only; the lite core's tst/clr pair also keeps a flag that a frame set between the test and the clear "
                 "(lite/DESIGN.md section 5), which the open core's pair clears (35 traces). Expected: the pair among the declared differences")
if not lc.has(sec, r"(clears? or takes?|clear or take|take or clear)[^.]*between"):
    found.append("the flag rule of section 8 ('after each l_sch_tick: equal') does not hold when the application clears or takes a flag between a completion and the "
                 "next tick: the lite core set it at the completion (DD-2), the open core sets it at that tick, so after the tick the open core shows it and the lite "
                 "core does not. Expected: that case among the declared differences")
if not lc.has(sec, r"(header from sleep|from sleep)"):
    found.append("section 8 compares the node state after each tick; at the tick that sends a header from sleep the open core is already awake and the lite core "
                 "wakes at its own break 14 bit times later (section 5: WAKEUP then BREAK_OK): the 306 traces whose differences go away only when the go-to-sleep requests are removed, 4 of 4 minimised being this. Expected: that tick exempted from the state compare")
lc.finish(found)
