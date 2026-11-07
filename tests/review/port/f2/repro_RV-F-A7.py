#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A7 (MINOR, port + docs): LIN_DRV_Init checks XGMCTL.XGE only; the XGATE-to-CPU interrupts the whole hand-off depends on also need XGMCTL.XGIE

Claim: every event, every command acknowledgement and every timeout tick reaches the CPU as an XGATE channel interrupt raised with SIF, and "this will result in a CPU interrupt ... if the
XGIE and channel RQST bits are set" (MC9S12XE RM 6.4.3.1, p. 273); XGIE is "a global interrupt enable for the XGATE module: 0 = all outgoing XGATE interrupts disabled" (RM 10.3.1.1, p. 361; 10.5.2,
p. 379). linp_hal.h defines LINP_XGATE_RUNNING() as `(XGMCTL & 0x0080) != 0` (XGE only) and LIN_DRV_Init uses it as the "XGATE is on" test of LP-11.10. With XGE set and XGIE clear (an application
that writes XGMCTL = 0x8080, or an XGE-only enable in a debug build) l_ifc_init returns 0, the engine runs and counts (xg.brk, xg.rx_ok grow, `tick` advances) and the CPU never receives a hand-off or
a tick: no PID_OK, no response, no timeout, no idle sleep, and nothing says why. A setup that writes 0xFBC1 (XGE|XGFRZ|XGIE) works; INTEGRATION.md names `XGMCTL.XGE`
(2 item 7, 3.5) and never XGIE; the models' CPU leg (sim.c cpu_dispatch) does not test XGIE or the channel's RQST bit, so no host test can show it.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A7.py   (exit 1 while the check tests XGE only and the document is silent on XGIE, 0 when either is fixed; instant)
"""
import os
import re
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    hal = portlib.read(portlib.port_file("include", "linp_hal.h"))
    integ = portlib.read(portlib.port_file("INTEGRATION.md"))
    design = portlib.read(portlib.port_file("DESIGN.md"))
    m = re.search(r"#define\s+LINP_XGATE_RUNNING\(\)\s*\(\(LINP_XGMCTL_REG\s*&\s*(0x[0-9A-Fa-f]+)U?\)\s*!=\s*0U?\)", hal)
    if not m:
        print("cannot find the S12X definition of LINP_XGATE_RUNNING() in linp_hal.h: the harness needs updating")
        return portlib.CANNOT
    mask = int(m.group(1), 16)
    xgie_checked = (mask & 0x0001) != 0
    doc_mentions = len(re.findall(r"XGIE", integ)) + len(re.findall(r"XGIE", design))
    print("LINP_XGATE_RUNNING() tests XGMCTL & 0x%04X (XGE is bit 7 = 0x0080, XGIE is bit 0 = 0x0001): XGIE checked: %s" % (mask, xgie_checked))
    print("INTEGRATION.md + DESIGN.md mention XGIE %d time(s)" % doc_mentions)
    return portlib.PRESENT if (not xgie_checked and doc_mentions == 0) else portlib.FIXED


if __name__ == "__main__":
    sys.exit(main())
