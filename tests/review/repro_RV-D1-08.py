#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-08 (NIT, core): a commander reports 'bus activity' in the status word on every tick, also when parked in the NULL schedule on a silent bus

Claim: l_sch_tick calls lin_update_word_status_lin21 with the event PID_OK (coreapi/lin_common_api.c:362), which sets the bus-activity bit for any event
except the idle timeout (coreapi/lin_lin21_proto.c:92-96). LP-7.4 makes the status word optional and an application need not read it. LIN 2.2A 7.2.5.8:
'Bus activity will be set if the node has detected bus activity on the bus',
with 2.6.3 defining activity as transitions between recessive and dominant; the status word is read-reset. A silent bus is therefore 'no activity'.
Resolved by patching the core (patch 0006).
Reference: spec/lincp-profile.md LP-7.4; coreapi/lin_lin21_proto.c:92-96
Run from the repository root: python3 -I tests/review/repro_RV-D1-08.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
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
                       [dict(cfile="d1_pair.c", scenario="commander_bus_activity_bit")])


if __name__ == "__main__":
    sys.exit(main())
