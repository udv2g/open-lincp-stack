#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-03 (same defect as RV-F-A1 of the port's host-claims harness): the shared blocks of the port (linp_glob, linp_sci<n>) are not provably at even addresses; a misaligned XGATE word access is an access error.
Runs tests/review/port/f2/repro_RV-F-A1.py (see docs/reviews/parts/f2-port-host-claims.md section 9 for the expected and actual behaviour) and passes its exit status through:
1 while the defect is present, 0 when fixed, 2 if the harness could not run."""
import os
import subprocess
import sys

sys.dont_write_bytecode = True
here = os.path.dirname(os.path.abspath(__file__))
r = subprocess.run([sys.executable, "-I", os.path.join(here, "port", "f2", "repro_RV-F-A1.py")], capture_output=True, text=True)
out = (r.stdout + r.stderr).rstrip().splitlines()
print("\n".join(out[-6:]))
sys.exit(r.returncode)
