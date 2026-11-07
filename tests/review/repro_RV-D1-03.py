#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-03 (MINOR, core): no range check on the 'frame not found' index 0xFF in lin_update_tx and lin_handle_error: out-of-bounds read and write

Claim: lin_get_frame_index returns 0xFF for an id the node does not own. lin_update_rx checks it (coreapi/lin_common_proto.c:234); lin_update_tx does
not (:371-381: lin_update_tx_flags reads frame_tbl[255], then g_lin_frame_flag_handle_tbl[0xFF] = true writes element 255 of a 13-element array) and
lin_handle_error does not (:440, :470, :507: frame_tbl[255] read). Nothing in lin_driver.h obliges the port to report only the node's own ids with an
error or completion event. The scenario reports a TX completion for id 50 and sees the write at index 255.
Reference: coreapi/lin_common_proto.c lines above; include/lin_driver.h (no such obligation)
Run from the repository root: python3 -I tests/review/repro_RV-D1-03.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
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
                       [dict(cfile="d1_pair.c", scenario="unknown_id_events")])


if __name__ == "__main__":
    sys.exit(main())
