#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-27 (found by mutation testing of the port as RV-F3-17; mutants E43): wake_pulse_uart has no length between 495 and 520 us, where a wake-up pulse arrives as a byte 0x00 WITH a framing error (stop bit sampled dominant).
Runs tests/review/port/repro_RV-F3-17.py, which applies the mutant(s) to a throw-away copy of ports/s12x-xgate/ and runs every job of the repository's host tests for the port
(see docs/reviews/parts/f3-port-mutants.md section 5.1): exit 1 while a mutant survives, 0 once the repository's tests kill it, 2 if the harness cannot run (a failure of the unmutated port is
exit 2, never a kill). This wrapper passes the status through (one to two minutes)."""
import os
import subprocess
import sys

sys.dont_write_bytecode = True
here = os.path.dirname(os.path.abspath(__file__))
r = subprocess.run([sys.executable, "-I", os.path.join(here, "port", "repro_RV-F3-17.py")], capture_output=True, text=True)
out = (r.stdout + r.stderr).rstrip().splitlines()
print("\n".join(out[-4:]))
sys.exit(r.returncode)
