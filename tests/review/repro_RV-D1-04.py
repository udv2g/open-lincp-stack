#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-04 (MINOR, core): a failed l_ifc_init leaves schedule_start_entry_ptr NULL, and l_sch_set then stores through it

Claim: l_ifc_init sets master_data.schedule_start_entry_ptr only inside the success branch (coreapi/lin_common_api.c:430-451); l_sch_set stores through it
without a check (:95), so an application that ignored a failed init (LP-11.1: a port that returns the named LIN_SUCCESS makes init fail) writes at address
0 + schedule handle. On the host that is a SIGSEGV; on the S12X the register block starts at address 0, so it is a write into I/O registers.
Reference: spec/lincp-profile.md LP-11.1; coreapi/lin_common_api.c lines above
Run from the repository root: python3 -I tests/review/repro_RV-D1-04.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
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
                       [dict(cfile="d1_pair.c", scenario="ifc_init_failure")])


if __name__ == "__main__":
    sys.exit(main())
