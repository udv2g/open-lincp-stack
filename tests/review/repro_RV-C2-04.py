#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-04

Claim: generation time is quadratic in the number of warnings, because `Design.warn` de-duplicates with `text not in self.warnings` on a
list. An LDF with 50,000 signals that no frame uses (one V-22 warning each) takes about 16 s, 100,000 signals about a minute; the
fuzz requirement is "never a hang" and a 20 s limit per case.
Reference: docs/GENERATOR.md (V-22 is a warning, not an error); requirement: never a hang.
Cause: src/lingen/model.py Design.warn and Design.info (list membership test for every message).
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-04.py
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lingen.model import Design  # noqa: E402


def main():
    times = {}
    for n in (4000, 16000):
        d = Design(None, [])
        t0 = time.process_time()
        for i in range(n):
            d.warn("some.ldf:%d: signal 'S%d' is not mapped to any frame; no accessors are generated" % (i + 10, i))
        times[n] = time.process_time() - t0
        print("%6d distinct warnings: %.3f s CPU" % (n, times[n]))
    ratio = times[16000] / max(times[4000], 1e-6)
    print("time ratio for 4x the warnings: %.1f (linear is about 4, quadratic about 16)" % ratio)
    bad = ratio > 8.0
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
