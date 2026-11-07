#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A5 (NIT, port): LIN_DRV_GetTransmitStatus reports 0 bytes remaining while an 8-byte response is on the wire

Claim: linp_cpu.c LIN_DRV_GetTransmitStatus tests `(c->sh->n < 8U)` before computing `n + 1 - k` (the engine's `n` is 0xFF before the decision and 1..8 after it); for a
response of 8 data bytes the test is false and the function returns 0 remaining for the whole frame. The J3068 frames all have 8 data bytes. The open core does not call the
function (docs/BENCH.md lists 17 functions without it), so nothing misbehaves today.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A5.py   (exit 1 while present, 0 when fixed, 2 if it cannot run; about 20 s)
"""
import os
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    def go(exe):
        rc, out = portlib.run_scenario(exe, "get_transmit_status_8")
        print(out.strip())
        return portlib.PRESENT if rc != 0 else portlib.FIXED
    return portlib.with_build(go)


if __name__ == "__main__":
    sys.exit(main())
