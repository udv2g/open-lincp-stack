#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A4 (MINOR, port): the engine's `orphan` counter counts the response bytes of every frame the node ignores, not only "bytes with no break in front"

Claim: ports/s12x-xgate/INTEGRATION.md section 6 check 10 (the soak) expects the engine's counters `fe ovr nf csum rdbk berr hdr shrt orphan evdrop stale` to be all 0
on a clean bus; linp_shared.h and DESIGN.md 4 define `orphan` as "bytes that arrived with nothing to say (no break)". In linp_engine.c on_byte(), the idle branch
(`else { LINP_SAT_INC(p->cnt.orphan); }`) is also where the response bytes of a frame this node answered IGNORE for end up: on a bus with a third node (the LDF's "Spare"),
a clean bus gives a non-zero `orphan` (2 per frame of id 40 with a one-byte response) and the documented criterion fails. On the bench's two-node pair every frame
belongs to one of the two nodes, which is why the first bench read showed 0.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A4.py   (exit 1 while present, 0 when fixed, 2 if it cannot run; about 20 s)
"""
import os
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    def go(exe):
        rc, out = portlib.run_scenario(exe, "orphan_semantics")
        print(out.strip())
        return portlib.PRESENT if rc != 0 else portlib.FIXED
    return portlib.with_build(go)


if __name__ == "__main__":
    sys.exit(main())
