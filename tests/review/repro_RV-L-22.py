#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-22 (MINOR, spec): the no-start timeout of lite-core.md section 5 can abort a legal late response of N = 1 (and N = 3, 4 at U >= 1 ms)

Revision 2 arms a no-start timeout k_response(N) ticks after the decision; the core sees a response only when rx_count first reads above 0, i.e. when the FIRST BYTE HAS COMPLETED (rx_cnt counts completed bytes), at
the next tick. The latest legal start of a response after a nominal header is 0.4 of the frame's nominal length (LP-2.7; the spec's own figure), so the first byte completes up to 0.4*(34+10(N+1)) + 10 bit times after the PID and is seen up to one tick
later. The no-start expiry is no earlier than (k-1)*U after the decision (which is no earlier than the PID). For N = 1 at U = 500 us: expiry from 1.50 ms, sighting up to 2.15 ms: a legal response is aborted (LP-2.7: a node MUST NOT reject a
frame for a reason of length). No effect on J3068 (N = 8). The count must cover latest start + one byte + one tick (about k_response + 1 + ceil(10 bit / U) for the short frames) or the check must read rx_count before expiring at the same tick and
the timeout must be measured from the sighting of the header's end plus that slack.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

from fractions import Fraction as F
t = lc.lite()
Tb = F(1, 19200)
f = []
if "k_nostart(N) = max(k_response(N)" not in t:
    f.append("no k_nostart count in the spec")
bad = []
for U_us in (125, 250, 500, 1000, 2000, 3000):
    U = F(U_us, 10 ** 6)
    for N in range(1, 9):
        kr = int(F(14, 10) * 10 * (N + 1) * Tb / U) + 2
        kn = max(kr, int((F(236, 10) + 4 * (N + 1)) * Tb / U) + 3)
        need = (F(4, 10) * (34 + 10 * (N + 1)) + 10) * Tb + U
        if (kn - 1) * U < need:
            bad.append((U_us, N, kn))
print("at 500 us k_nostart(1..8) = %s" % [max(int(F(14, 10) * 10 * (N + 1) * Tb / F(500, 10 ** 6)) + 2, int((F(236, 10) + 4 * (N + 1)) * Tb / F(500, 10 ** 6)) + 3) for N in range(1, 9)])
if bad:
    f.append("the spec's k_nostart still expires before a legal late response is seen in %d (U, N) cases: %s" % (len(bad), bad[:4]))
lc.finish(f)
