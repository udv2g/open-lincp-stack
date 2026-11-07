#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-A-05: building the S12 port showed that a port
must also define LIN_ProcessParity, LIN_MakeChecksumByte and LIN_AutoBaudCapture, and that lin_j2602_proto.c must be linked, but the
port contract in docs/BENCH.md (section "The LIN_DRV_* contract") and spec LP-11 do not name them. Expected: the contract a port
implementer reads lists them. Actual: neither file does. Exits non-zero while the defect is present."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
missing = []
for rel in ("docs/BENCH.md", "spec/lincp-profile.md"):
    t = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    for name in ("LIN_ProcessParity", "LIN_MakeChecksumByte", "LIN_AutoBaudCapture"):
        if name not in t:
            missing.append("%s lacks %s" % (rel, name))
print("\n".join(missing) or "contract names all three functions")
sys.exit(1 if missing else 0)
