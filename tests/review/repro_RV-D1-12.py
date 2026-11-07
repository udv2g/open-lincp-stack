#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-12 (NIT, bench): DEV_ASSERT is a no-op in the bench's SDK stand-in, so no bench run checks the core's assertions

Claim: tests/stubs/fsl_common.h defines DEV_ASSERT(x) as ((void)0). The profile's build compiles 21 assertions (12 in lowlevel/lin.c, 9 in coreapi/lin_common_api.c: interface and schedule index checks; the 51
in the transport and diagnostic layers are compiled out); none is evaluated by the bench. Every bench and the audit
scenarios (about 70 runs) were built with a DEV_ASSERT that aborts: no assertion fires, so this is hardening, not a hidden bug; but a port with a real DEV_ASSERT (the
SDK's) is the first place one could.
Reference: tests/stubs/fsl_common.h:15; upstream/mcux-lin_stack (grep DEV_ASSERT)
Run from the repository root: python3 -I tests/review/repro_RV-D1-12.py   (static check; exit 1 while DEV_ASSERT is a no-op; < 1 s)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    print(__doc__.splitlines()[2])
    with open(os.path.join(ROOT, "tests", "stubs", "fsl_common.h"), encoding="utf-8") as fh:
        src = fh.read()
    m = re.search(r"(?m)^#define\s+DEV_ASSERT\(x\)\s+(.*)$", src)
    print("DEV_ASSERT(x) is defined as: %s" % (m.group(1) if m else "<not defined>"))
    if m and m.group(1).strip() == "((void)0)":
        print("DEFECT PRESENT: DEV_ASSERT does nothing in the bench (exit 1)")
        return 1
    print("fixed (exit 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
