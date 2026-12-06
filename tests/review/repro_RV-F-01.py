#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-01 (NIT, port instrumentation): the port's frame totals are 16-bit saturating counters, so a soak cannot show 'one break per frame' beyond minutes.

Bench evidence: on a board running the port, brk = rx_ok = tx_ok = dec_n reads 65535 (the ceiling) in every sample of a one-hour soak after the
first 5 minutes (first sample at t = 7 s: brk 35163; about 100 breaks per second), and still hours later. The error counters (fe, ovr, nf, csum, rdbk, berr,
hdr, shrt, ...) are right as 16-bit saturating counters (any non-zero value stays non-zero), but the totals that make 'breaks = frames received + frames sent' checkable
(INTEGRATION.md section 6, checks 3 and 4) and the decision count are lost after 5 to 10 minutes, so a long soak cannot confirm them.
Expected: the totals brk, rx_ok, tx_ok (and dec_n) are wider than 16 bits (or wrap-aware with a documented epoch), so that an hour of traffic (360,000 frames) does not saturate them.
Actual: ports/common/engine/include/linp_shared.h declares them as linp_u16. Static check; exits 1 while any of the four is 16 bits, 0 when all are 32 bits or wider.
"""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
hdr = open(os.path.join(ROOT, "ports", "common", "engine", "include", "linp_shared.h"), encoding="utf-8").read()
bad = []
for name in ("brk", "rx_ok", "tx_ok", "dec_n"):
    m = re.search(r"\b(linp_u16|linp_u32|unsigned long|unsigned short|uint16_t|uint32_t)\s+%s\s*;" % name, hdr)
    typ = m.group(1) if m else None
    print("field %-6s declared as %s" % (name, typ))
    if typ is None or typ in ("linp_u16", "unsigned short", "uint16_t"):
        bad.append(name)
if bad:
    print("DEFECT PRESENT: %s saturate at 65535 (about 10 minutes at 100 frames per second)" % ", ".join(bad))
    sys.exit(1)
print("fixed: the totals are wider than 16 bits")
sys.exit(0)
