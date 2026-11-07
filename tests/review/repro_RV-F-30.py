#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-30 (found by the first Linux CI run of the exported tree, 2026-11-06): PortEngineStrictC.build() of tests/ports/s12x-xgate/port_checks.py never applied its `extra` flags
(`+ list(extra)` was inside the trailing comment of the flag list), so the trace-off compile and the jump-table check ran without -DLINP_XG_TRACE=0 -Wunused and -fno-jump-tables.
Calls build() with a stand-in compiler that records its command line and exits 0, passing one marker flag: exit 1 while the marker does not reach the compiler, 0 once it does,
2 if the test module cannot be loaded (never a verdict)."""
import os
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tests", "ports", "s12x-xgate"))
MARK = "-DRV_F_30_MARKER=1"

try:
    import port_checks
    case = port_checks.PortEngineStrictC("test_engine_is_strict_c90")
except Exception as e:  # noqa: BLE001  the module could not be loaded or has no such class: not a verdict on the defect
    print("cannot load PortEngineStrictC: %s: %s" % (type(e).__name__, e))
    sys.exit(2)

with tempfile.TemporaryDirectory() as d:
    fake = os.path.join(d, "fakecc")
    with open(fake, "w") as fh:
        fh.write("#!/bin/sh\nfor a in \"$@\"; do printf '%s\\n' \"$a\"; done > \"$0.args\"\nexit 0\n")
    os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
    try:
        case.build(d, fake, [MARK])
        with open(fake + ".args") as fh:
            args = fh.read().split("\n")
    except Exception as e:  # noqa: BLE001
        print("build() with the stand-in compiler failed: %s: %s" % (type(e).__name__, e))
        sys.exit(2)
if MARK in args:
    print("FIXED: the extra flag reached the compiler (%d arguments)" % len([a for a in args if a]))
    sys.exit(0)
print("PRESENT: build(d, cc, [%r]) ran the compiler without it (%d arguments)" % (MARK, len([a for a in args if a])))
sys.exit(1)
