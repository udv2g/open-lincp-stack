#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A9 (NIT, port): a late XGATE tick thread loses PIT time-outs silently; "lossless" (DESIGN.md 3.6) holds for the CPU leg only

Claim: the PIT's time-out flag PITTF is one bit per channel (MC9S12XE RM 17.3.0.6, p. 666-667; "if flag clearing by writing a one and flag setting happen in the same bus clock cycle, the flag
remains set"); when the XGATE thread of channel 0x3D starts more than one period (500 us) after the time-out, two time-outs merge into one flag and linp_engine_tick counts one. The CPU's
replay (linp_cpu_tick) works from the engine's counter and cannot see the loss; `tick_lost` counts only replays beyond LINP_TICK_REPLAY_MAX; no engine counter looks at the PIT's own count
(PITCNT) or at TCNT to notice. Every core timeout then runs long by the lost fraction (the host model with 700 us of XGATE start latency counts 999 ticks in a second instead of 2000 and every
counter reads 0). With only short XGATE threads besides the tick (a thread time of 9 us was measured on a bench), this needs another XGATE
thread of the same priority that runs longer than 500 us, or a halted XGATE (XGMCTL.XGFRZ is set by a setup that writes 0xFBC1 and PITFRZ is not: a breakpoint under the BDM debugger loses ticks the same way).
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A9.py   (exit 1 while the loss is not reported anywhere, 0 when tick + tick_lost accounts for the elapsed time; about 10 s)
"""
import os
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    def go(exe):
        rc, out = portlib.run_scenario(exe, "tick_loss_is_silent")
        print(out.strip())
        return portlib.PRESENT if rc != 0 else portlib.FIXED
    return portlib.with_build(go)


if __name__ == "__main__":
    sys.exit(main())
