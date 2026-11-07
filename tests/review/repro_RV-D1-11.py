#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-11 (NIT, patch): patches/0001 names the wrong test file for its control test and no checksum of the patch is recorded anywhere

Claim: (a) the patch header says the control test (the scenario still fails without the patch) is in tests/test_patches.py; it is
tests/test_bench.py, class BenchStockCoreControl; (b) upstream/SHA256SUMS pins the vendored snapshot, but nothing pins patches/*.patch (neither
patches/README.md nor any test records a digest), so a change to the patch is not noticed by a test that compares against a recorded value (the git history
is the only record).
Reference: patches/README.md ("every patch has a test that fails without it"); tests/test_patches.py
Run from the repository root: python3 -I tests/review/repro_RV-D1-11.py   (exit 1 while either is true; < 1 s)
"""
import glob
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def main():
    print(__doc__.splitlines()[2])
    bad = 0
    patch = os.path.join(ROOT, "patches", "0001-commander-no-idle-sleep.patch")
    text = read(patch)
    m = re.search(r"fails without it\s*\((tests/test_patches\.py)\)", text)
    print("patch header says the control test is in: %s" % (m.group(1) if m else "<not stated>"))
    tp = read(os.path.join(ROOT, "tests", "test_patches.py"))
    tb = read(os.path.join(ROOT, "tests", "test_bench.py"))
    if m and "BenchStockCoreControl" not in tp and "BenchStockCoreControl" in tb:
        print("(a) the control test is not in tests/test_patches.py (it is BenchStockCoreControl in tests/test_bench.py)")
        bad += 1
    digest = hashlib.sha256(open(patch, "rb").read()).hexdigest()
    recorded = False
    for f in glob.glob(os.path.join(ROOT, "patches", "*")) + glob.glob(os.path.join(ROOT, "tests", "test_patches.py")) + [os.path.join(ROOT, "upstream", "SHA256SUMS")]:
        if f != patch and digest in read(f):
            recorded = True
    print("(b) SHA-256 of the patch %s is recorded: %s" % (digest[:16], recorded))
    if not recorded:
        bad += 1
    if bad:
        print("DEFECT PRESENT (exit 1)")
        return 1
    print("fixed (exit 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
