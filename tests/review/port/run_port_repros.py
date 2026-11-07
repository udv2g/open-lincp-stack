#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The runner of the host-claims reproducers moved to tests/review/port/f2/run_f2.py (the reproducers live in f2/); this file only forwards to it."""
import os
import subprocess
import sys

sys.exit(subprocess.run([sys.executable, "-I", "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "f2", "run_f2.py")] + sys.argv[1:]).returncode)
