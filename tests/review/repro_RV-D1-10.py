#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-10 (MINOR, bench): the driver model never delivers a framing error, a short-response event or an overrun, so the core's handling of them is untested

Claim: tests/bench/vbus.c has no emit site for LIN_FRAME_ERROR, LIN_LAST_RESPONSE_SHORT_ERROR, LIN_RX_OVERRUN or LIN_SYNC_OK, and its break is always 13 bits +
1 delimiter, so lowlevel/lin.c:554-561 (the framing-error and short-response translation) is never executed by any bench scenario (gcov, docs/reviews/parts/d1-report.md
section 3), and nothing in the bench can tell a port that detects a break at 10 bits from one that needs 13. A real UART reports framing errors first of all
(noise, a break at the wrong moment, a baud-rate error): the first board will produce them. Needed: faults that make the model emit these events, and a break
length parameter.
Reference: spec/lincp-profile.md LP-7.1, LP-2.3, LP-11.3; docs/BENCH.md (what the model covers)
Run from the repository root: python3 -I tests/review/repro_RV-D1-10.py   (static check; exit 1 while one of the events has no emit site; < 1 s)
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    print(__doc__.splitlines()[2])
    with open(os.path.join(ROOT, "tests", "bench", "vbus.c"), encoding="utf-8") as fh:
        src = fh.read()
    missing = []
    for ev in ("LIN_FRAME_ERROR", "LIN_LAST_RESPONSE_SHORT_ERROR", "LIN_RX_OVERRUN", "LIN_SYNC_OK", "LIN_BAUDRATE_ADJUSTED"):
        sites = len(re.findall(r"emit\s*\([^;]*\b%s\b" % ev, src))
        print("emit sites of %-30s %d" % (ev, sites))
        if sites == 0:
            missing.append(ev)
    has_break_len = bool(re.search(r"break_bits|vb_set_break", src))
    print("break length is a model parameter: %s" % has_break_len)
    if missing or not has_break_len:
        print("DEFECT PRESENT: no emit site for %s%s (exit 1)" % (", ".join(missing), "" if has_break_len else "; fixed 13-bit break"))
        return 1
    print("fixed (exit 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
