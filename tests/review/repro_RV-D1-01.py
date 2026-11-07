#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-01 (MAJOR, core): a commander sets the frame flag before the received data is visible in the signal

Claim: for a commander interface the core sets the frame flag at RX completion (coreapi/lin_common_proto.c:273) but copies the data into the signal
buffer only in the next l_sch_tick (coreapi/lin_common_api.c:116-135, called at :254). A reader that tests the flag and then reads the signal gets the
previous frame's data. An application that tests a flag before it ticks, in one timer interrupt, runs into this: on the bench pair at an application's 1.083 ms timer
tick about one frame in five is consumed with the previous frame's data. Responders are not affected (data first, flag second).
Reference: spec/lincp-profile.md LP-6.1, LP-5.3 (silent on the order); lowlevel/coreapi code lines above
Run from the repository root: python3 -I tests/review/repro_RV-D1-01.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
harness could not run; about 10 s; builds in a scratch directory and removes it; LINTOOLS_PAIR_SNAPSHOT=DIR builds against a checked-out copy
of the repository instead of the working tree)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d1"))
import d1lib  # noqa: E402


def main():
    fw = os.path.join(HERE, "d1", "fixtures", "bus_1083.ldf")
    return d1lib.repro(__doc__.splitlines()[2],
                       [dict(cfile="d1_pair.c", scenario="flag_before_data_commander"),
                        dict(cfile="d1_fw.c", ldf=fw, scenario="firmware_order_lincp_then_tick")])


if __name__ == "__main__":
    sys.exit(main())
