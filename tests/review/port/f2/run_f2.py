#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Run the nine host-claims reproducers (repro_RV-F-A1.py .. A9.py in this directory) and print one line each: PRESENT (the defect is there, exit 1 of the script),
FIXED (exit 0) or ERROR (the harness could not run, exit 2 or anything else).

    python3 -I tests/review/port/f2/run_f2.py [RV-F-A1 ...] [--strict]

--strict: exit 1 while any defect is present. Standard library only. The reproducers import portlib.py and build port_f.c from the directory above (tests/review/port/)."""
import glob
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))


def main(argv):
    strict = "--strict" in argv
    want = [a for a in argv if not a.startswith("--")]
    present = 0
    for path in sorted(glob.glob(os.path.join(HERE, "repro_RV-F-A*.py"))):
        name = os.path.basename(path)[len("repro_"):-len(".py")]
        if want and name not in want:
            continue
        t0 = time.time()
        r = subprocess.run([sys.executable, "-I", "-B", path], capture_output=True, text=True, cwd=ROOT)
        state = {0: "FIXED", 1: "PRESENT", 2: "ERROR"}.get(r.returncode, "ERROR(%d)" % r.returncode)
        present += state == "PRESENT"
        print("%-10s %-8s %5.1fs" % (name, state, time.time() - t0))
    return 1 if (strict and present) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
