#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-A-04: the open core cannot be built by the S12(X) compiler as it stands (no declaration after a statement: 21 DEV_ASSERT
statements in lowlevel/lin.c and coreapi/lin_common_api.c precede declarations; spec G-7 item 3 calls for a small core patch).
Expected: patches/ carries that adaptation, so an application's real build and any build helper use the same
patched core. Actual: patches/ has only 0001; a build helper deletes the DEV_ASSERT lines with sed in a scratch copy (and the
stub DEV_ASSERT is ((void)0), which the compiler also rejects before a declaration, so a port that defines it empty does not help).
Exits non-zero while the defect is present."""
import glob
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
hits = [p for p in glob.glob(os.path.join(ROOT, "patches", "*.patch")) if "DEV_ASSERT" in open(p, encoding="utf-8", errors="replace").read()]
print("patches touching DEV_ASSERT:", [os.path.basename(p) for p in hits] or "none")
sys.exit(0 if hits else 1)
