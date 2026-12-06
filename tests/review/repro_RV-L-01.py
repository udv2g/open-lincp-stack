#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-01 (MAJOR, spec): the seam cannot tell a partial response from no response

LP-11.4 (b) a response that has not started is not an error, (c) a partial response is; LP-7.1/7.3. The open core's driver contract answers it with a query
(docs/BENCH.md item 7, LIN_DRV_GetReceiveStatus, which the S12X CPU leg implements from the engine's rx_cnt); lite-core.md section 5 lists no operation or event that
carries 'bytes received so far' to the core, and its core owns the timeouts.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

t = lc.lite()
s5 = lc.section(t, "## 5.", "## 6.")
bench = lc.read("docs/BENCH.md")
cpu = lc.read("ports/common/engine/src/linp_cpu.c")
print("open core contract (BENCH.md item 7: partial responses): %s; S12X CPU leg implements LIN_DRV_GetReceiveStatus from rx_cnt: %s"
      % ("LIN_DRV_GetReceiveStatus" in bench, "LIN_DRV_GetReceiveStatus" in cpu and "rx_cnt" in cpu))
f = []
if not lc.has(s5, r"rx_count|received so far|bytes received|RX_STARTED|response (has )?started|bytes still missing"):
    f.append("lite-core.md section 5 has no operation or event for the number of response bytes received so far; the core cannot separate LP-11.4 (b) from (c) at its own timeout")
lc.finish(f)
