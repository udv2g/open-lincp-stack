#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-09 (MINOR, spec V-19 / LP-8.3 / config.md section 5): the generator accepts idle times whose realised interval ends at EXACTLY 10.000 s, with no margin.

LIN 2.2A 2.6.3 (p. 48): a slave enters bus sleep 'earliest 4 s and latest 10 s' of bus inactivity, inactivity measured from the last transition. The core's idle count restarts in
the driver callback, later than the last transition by the event latency (0.23 to 0.26 ms measured on the bench; RV-D1-06 measured 10000.26 ms; a UART callback comes up to about 0.45 ms
after a byte's last edge), and a real timer has its own error (50 ppm is 0.5 ms over 10 s). Revision 6 accepts (n+1)*U = 10.000 s exactly, so the worst case from the last transition
is 10.000 s plus that latency, over 'latest 10 s': no port can sit on the closed end. Revision 4 refused 10000 ms at 500 us for an excess of 0.5 ms; revision 6 accepts a possible
excess of about 0.26 ms: inconsistent. See F1-01 of docs/reviews/parts/f1-spec-rev5-6-vs-standards.md.
Expected: a configuration whose realised upper end (n+1)*U equals or exceeds 10 s is refused, or the rule carries a declared port latency (one proposal is the open upper end: loses
only 9999 ms at 1000 us and 9997 / 9998 ms at 2000 us). Actual: the three values below are accepted. Exits 1 while any of them is accepted, 0 when all are refused.
Runs the generator through its command line (python3 -I, a throwaway LDF and configuration in a temporary directory) using tests/review/b/v19_table.py's runner."""
import os
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "b"))
import v19_table as v  # noqa: E402

CASES = ((9999, 1000), (9997, 2000), (9998, 2000))      # (idle_timeout_ms, timeout_unit_us): (n+1)*U = 10.000 s exactly
with tempfile.TemporaryDirectory(prefix="rvb09_") as work:
    with open(os.path.join(work, "c.ldf"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(v.LDF)
    accepted = []
    for t, u in CASES:
        kind = v.run_generator(work, t, u)[0]
        print("idle_timeout_ms %d at timeout_unit_us %d (realised interval ends at exactly 10000.0 ms): generator %s" % (t, u, "ACCEPTS" if kind == "ok" else "refuses (%s)" % kind))
        if kind == "ok":
            accepted.append((t, u))
if accepted:
    print("DEFECT PRESENT: %d of %d zero-margin configurations accepted" % (len(accepted), len(CASES)))
    sys.exit(1)
print("fixed: no configuration whose upper end is exactly 10 s is accepted")
sys.exit(0)
