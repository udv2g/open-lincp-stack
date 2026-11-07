#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Check B2: the independent oracle (tests/review/oracle.py) against the "table of valid frame identifiers" of LIN 2.2A
(section 2.8.2, all 64 rows) read from the specification text.

    python3 -I tests/review/b/lin_pid_table_check.py LIN-2.2A.pdf

Needs `pdftotext` (poppler). The PDF is a copy of the public specification and is not in the repository; nothing from it
is written anywhere but the printed result. Exit status 1 on any difference or if fewer than 64 rows are found."""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import oracle  # noqa: E402

text = subprocess.run(["pdftotext", "-layout", sys.argv[1], "-"], capture_output=True, text=True, check=True).stdout
rows = {}
for line in text.splitlines():
    m = re.match(r"^\s*(\d+)[a-c]?\s+0x([0-9A-F]{2})\s+.*?\s(\d+)\s+0x([0-9A-F]{2})\s*$", line)
    if m and int(m.group(1)) == int(m.group(2), 16) < 64 and int(m.group(3)) == int(m.group(4), 16):
        rows[int(m.group(1))] = int(m.group(4), 16)
bad = [(i, rows[i], oracle.pid(i)) for i in rows if rows[i] != oracle.pid(i)]
print("rows of the standard's PID table found: %d of 64; differences from the oracle: %s" % (len(rows), bad or "none"))
sys.exit(1 if bad or len(rows) != 64 else 0)
