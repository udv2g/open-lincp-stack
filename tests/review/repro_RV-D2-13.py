#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-D2-13 (bench, MINOR): what the driver model vbus.h/vbus.c does not offer, found while writing the soak.
#   (a) no framing error: LIN_FRAME_ERROR is never emitted, so the core's LIN_LLD_FRAME_ERR path (lin_handle_error) cannot be reached from any bench
#       scenario (the soak injects it through the callback seam: LIN_DRV_InstallCallback returns the core's own callback);
#   (b) vb_add_fault() returns void and silently drops a fault when its 32-slot table is full (a test that adds the 33rd believes it is injecting);
#   (c) nothing tells a test which faults were consumed (a fault whose byte index does not exist in the frame stays in the table for ever).
# Exits 1 while (a) holds (the core path is unreachable), 0 when the model can raise a framing error. Static check of tests/bench/vbus.c.
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src = open(os.path.join(ROOT, "tests", "bench", "vbus.c"), encoding="utf-8").read()
hdr = open(os.path.join(ROOT, "tests", "bench", "vbus.h"), encoding="utf-8").read()
emits = re.findall(r"emit\([^;]*LIN_FRAME_ERROR[^;]*\);", src)
print("(a) emit(..., LIN_FRAME_ERROR, ...) call sites in tests/bench/vbus.c: %d" % len(emits))
add = re.search(r"void vb_add_fault\(const vb_fault_t \*f\)\s*\{(.*?)\n\}", src, re.S)
print("(b) vb_add_fault returns void and, with no free slot, returns without a trace: %s" % bool(add and "return;" in add.group(1) and "MAX_FAULTS" in add.group(1)))
print("(c) the header has a query for consumed faults: %s" % bool(re.search(r"vb_(fault|faults)_(used|consumed|count)", hdr)))
if not emits:
    print("RESULT: defect present: the driver model cannot raise a framing error; LIN_LLD_FRAME_ERR is dead code for the bench")
    sys.exit(1)
print("RESULT: (a) closed")
sys.exit(0)
