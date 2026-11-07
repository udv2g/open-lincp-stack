#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-06 (MINOR, spec): idle_timeout_ms 10000 (allowed by config.md) puts a responder to sleep after the 10 s that LP-8.3 allows

Claim: the core expires its idle counter on tick n+1 (lowlevel/lin.c:447) and restarts it at the callback of the last event, so a responder configured
for N ms sleeps in (N, N + 0.5 ms] after that event, plus up to one byte time between the last bus transition and the event. At 4000 ms that is
never early (fine); at 10000 ms it is always late against 'at most 10 s'. Either the range should end at 9999 ms or LP-8.3 should state a tolerance.
Reference: spec/lincp-profile.md LP-8.3; spec/config.md section 3 (idle_timeout_ms 4000..10000); lowlevel/lin.c:447
Run from the repository root: python3 -I tests/review/repro_RV-D1-06.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
harness could not run; about 6 s; builds in a scratch directory and removes it; LINTOOLS_PAIR_SNAPSHOT=DIR builds against a checked-out copy
of the repository instead of the working tree)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d1"))
import d1lib  # noqa: E402


def main():
    toml = d1lib.pair_toml_with(extra_li1="idle_timeout_ms = 10000\n")
    try:
        return d1lib.repro(__doc__.splitlines()[2],
                           [dict(cfile="d1_pair.c", toml=toml, scenario="responder_idle_window", args=(10000, 250))])
    except Exception as exc:                      # noqa: BLE001  since spec revision 4 the generator refuses the value (V-19)
        if "V-19" in str(exc):
            print("fixed (exit 0): the generator refuses idle_timeout_ms 10000: %s" % str(exc).splitlines()[-1][-240:])
            return 0
        raise


if __name__ == "__main__":
    sys.exit(main())
