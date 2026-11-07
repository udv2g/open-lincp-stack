#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-07 (MINOR, bench): the driver model uses the classic checksum for ids 62 and 63; LP-2.4, BENCH.md and the model's own comment say 60 and 61

Claim: tests/bench/vbus.c:118 selects the classic form for every id >= 60; the comment above it, docs/BENCH.md and LP-2.4 say 'ids 60 and 61'; the vendor
driver source in the snapshot (lowlevel/lin_driver.c:670) classifies only the protected ids of 60 and 61 as classic. I believe LIN 2.x names 60 and 61
(the diagnostic frames) and I cannot check it here (the standard text is not available): the profile is silent on 62 and 63 (LP-4.2 ignores them). Not a
J3068 matter. The scenario computes the enhanced checksum for ids 62 and 63 by hand and compares.
Reference: spec/lincp-profile.md LP-2.4, LP-4.2; tests/bench/vbus.c:115-130; docs/BENCH.md; lowlevel/lin_driver.c:663-694
Run from the repository root: python3 -I tests/review/repro_RV-D1-07.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
harness could not run; about 5 s; builds in a scratch directory and removes it; LINTOOLS_PAIR_SNAPSHOT=DIR builds against a checked-out copy
of the repository instead of the working tree)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d1"))
import d1lib  # noqa: E402


def main():
    return d1lib.repro(__doc__.splitlines()[2],
                       [dict(cfile="d1_pair.c", scenario="checksum_ids_62_63")])


if __name__ == "__main__":
    sys.exit(main())
