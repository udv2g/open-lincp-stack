#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-13 (NIT, spec LP-11.10 / bench): LP-11.10 (revision 4) says that after a failed l_ifc_init every other call on the interface, and it NAMES l_ifc_wake_up among them, is a no-op or
returns a start value and never stores through an uninitialised pointer. The bench scenario that tests the sentence, failed_init_safe (T:failed_init_safe), calls l_sch_set, l_sch_tick,
l_ifc_goto_sleep, the status and the signal and flag accessors, but not l_ifc_wake_up (F1-04 of docs/reviews/parts/f1-spec-rev5-6-vs-standards.md); patch 0004 does not
mention it either. The call was run on the patched core under the sanitizers (tests/review/d2/kill_d2.c failed_init_then_wake_up, no hardware instance 0 so the driver's init fails):
it IS a safe no-op in the bench's driver model, so this is a coverage gap in a sentence of the profile, not a crash; on a real port it depends on LIN_DRV_SendWakeupSignal refusing an
uninitialised instance (the S12X port guards it) and LP-11 does not require that of a port.
Expected: failed_init_safe calls l_ifc_wake_up on the failed interface, or LP-11.10 is narrowed. Actual: it does not. Static check; exits 1 while the scenario does not call it."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
text = open(os.path.join(ROOT, "tests", "bench", "bench_pair.c"), encoding="utf-8").read()
m = re.search(r"static int failed_init_safe\(void\)\s*\{(.*?)\n\}", text, re.S)
body = m.group(1) if m else ""
calls = re.findall(r"\b(l_ifc_\w+|l_sch_\w+|l_flg_\w+)\(", body)
print("failed_init_safe calls: %s" % sorted(set(calls)))
if "l_ifc_wake_up" not in calls:
    print("DEFECT PRESENT: LP-11.10 names l_ifc_wake_up, the scenario that tests the sentence does not call it")
    sys.exit(1)
print("fixed")
sys.exit(0)
