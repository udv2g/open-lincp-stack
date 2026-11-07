#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-02 (MINOR, core): the countdown of the running slot is kept across the NULL schedule, the go-to-sleep schedule and l_ifc_init

Claim: l_sch_tick keeps the ticks left in the running slot in next_transmit_tick (coreapi/lin_common_api.c:276, 296, 334) and does not count
in the NULL schedule (:273). After l_sch_set(NULL) in the middle of a slot, after the go-to-sleep schedule, or after a second l_ifc_init, the first
header of the next schedule waits for the rest of that old slot (up to n-1 ticks: 7-8 ms on the bench pair) instead of starting at the next tick.
Reference: spec/lincp-profile.md LP-3.3 (a schedule that is selected starts at its beginning; silent on the latency); LIN 2.2A 7.2.4.2 as the profile cites it
Run from the repository root: python3 -I tests/review/repro_RV-D1-02.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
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
                       [dict(cfile="d1_pair.c", scenario="stale_slot_after_null"),
                        dict(cfile="d1_pair.c", scenario="stale_slot_after_goto_sleep")])


if __name__ == "__main__":
    sys.exit(main())
