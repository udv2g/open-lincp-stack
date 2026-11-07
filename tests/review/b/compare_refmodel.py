#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Check B3 (second half): the independent oracle (tests/review/oracle.py, written first, without reading the
repository's model) against tests/refmodel.py and the 64-entry PID table of tests/test_pid.py, and
against lingen's own functions. Prints the counts; exits 1 on any disagreement.

    python3 -I tests/review/b/compare_refmodel.py        (from the repository root)
"""
import os
import random
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "tests", "review"), os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")]
import oracle                    # noqa: E402
import refmodel                  # noqa: E402
from lingen.model import compute_pid   # noqa: E402

bad = 0
src = open(os.path.join(ROOT, "tests", "test_pid.py"), encoding="utf-8").read()
table = [int(x, 16) for x in re.findall(r"0x([0-9A-F]{2})", src[src.index("STANDARD_PID"):src.index("]", src.index("STANDARD_PID"))])]
assert len(table) == 64
for fid in range(64):
    for name, got in (("oracle", oracle.pid(fid)), ("lingen", compute_pid(fid))):
        if got != table[fid]:
            print("PID mismatch id %d: %s 0x%02X, test_pid table 0x%02X" % (fid, name, got, table[fid])); bad += 1
rnd = random.Random(20261017)
n = 0
for _ in range(20000):
    ln = rnd.randint(1, 8)
    items, used = [], 0
    pos = 0
    while pos < 8 * ln:
        w = rnd.choice([1, 1, 2, 3, 4, 5, 7, 8, 9, 11, 12, 15, 16])
        gap = rnd.randint(0, 3)
        off = pos + gap
        if off + w > 8 * ln:
            break
        items.append((off, w, rnd.randrange(1 << w)))
        pos = off + w
    a = oracle.pack_initial(ln, items)      # unused bits are 1 since spec revision 4 (LIN 2.2A 2.3.3); tests/refmodel.py follows it
    b = refmodel.pack(ln, items)
    if a != b:
        print("pack mismatch", ln, items); bad += 1
    for off, w, v in items:
        if oracle.get_scalar(a, off, w) != v or refmodel.unpack(a, off, w) != v:
            print("unpack mismatch", ln, off, w, v); bad += 1
    n += 1
print("PIDs compared: 64 x 2 implementations; random layouts compared: %d; disagreements: %d" % (n, bad))
sys.exit(1 if bad else 0)
