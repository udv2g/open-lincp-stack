#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A1 (MAJOR, latent; port + link order): nothing makes the shared blocks start at even addresses, and the XGATE faults on a misaligned word access

Claim: the XGATE's word loads and stores (LDW/STW: `tick`, `t_pid`, `cmd_seen`, every 16-bit counter of linp_xgcnt_t, the trace entries) must use even addresses (MC9S12XE RM
10.8.1, p. 382: "All word accesses must work with a word aligned address"); a misaligned word access is an access error that the MMC signals to the XGATE (RM 3.4.3.1, p. 217),
the XGATE stops with XGMCTL.XGSWEF and raises its non-maskable software-error interrupt (RM 10.4.5, p. 378). The port keeps every 16-bit member at an even OFFSET inside its structures
(LINP_CHECK_SIZE, linp_shared.h) but defines the three objects linp_glob (100 bytes), linp_sciN (290 bytes) with the HC12 compiler, which packs and places objects at the next free
byte of the section (CodeWarrior HC12 manual: `#pragma align` is off by default, "The HCS12X core does not need any alignment"); the object's ADDRESS is whatever the linker finds.
The section SHARED_NEAR_DATA also holds the application's own objects: 487 bytes in a baseline build, an odd total, so at least one odd-sized
neighbour exists and the parity of every block's address depends on the link order of the application's files. The one measured link had linp_sci0 at 0x2A6E (even; INTEGRATION.md 8).
Nothing in the sources forces or checks it: no `#pragma align`, no alignment attribute or dedicated section, no run-time test of the addresses in LIN_DRV_Init. An application change that
puts an odd-sized object ahead of the port's blocks moves them all to odd addresses: the first LDW of the engine kills the XGATE (a CPU 16-bit read of `tick` at an odd address may also
take two bus cycles; not established for the XE RAM). This reproducer is a presence check for a guard (a heuristic, like RV-E-01's): it passes when the sources contain a
pragma/attribute/section/run-time test.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A1.py   (exit 1 while no guard exists, 0 when one does; instant)
"""
import os
import re
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def strip_comments(t):
    t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
    return re.sub(r"//[^\n]*", "", t)


def main():
    files = {n: portlib.read(portlib.port_file(*p)) for n, p in (("linp_shared.h", ("include", "linp_shared.h")), ("linp_data.c", ("src", "linp_data.c")),
                                                                  ("linp_cpu.c", ("src", "linp_cpu.c")), ("linp_hal.h", ("include", "linp_hal.h")))}
    code = {n: strip_comments(t) for n, t in files.items()}
    guards = []
    for n, t in code.items():
        if re.search(r"#\s*pragma\s+align\b", t):
            guards.append("%s: #pragma align" % n)
        if re.search(r"__alignof__|_Alignas|aligned\s*\(|\bALIGN\b", t):
            guards.append("%s: alignment attribute" % n)
        for m in re.finditer(r"[^;{}]*&\s*linp_(?:glob|sci[0-2])\b[^;{}]*", t):
            if re.search(r"&\s*1U?\b|%\s*2U?\b", m.group(0)):
                guards.append("%s: run-time test of an object address: %s" % (n, " ".join(m.group(0).split())[:90]))
        for m in re.finditer(r"#\s*pragma\s+DATA_SEG\s+(\w+)", t):
            if m.group(1) not in ("SHARED_NEAR_DATA", "DEFAULT"):
                guards.append("%s: dedicated section %s" % (n, m.group(1)))
    cfg = portlib.read(portlib.port_file("include", "linp_config.h"))
    trace = int(re.search(r"#define LINP_TRACE_DEPTH (\d+)U", cfg).group(1))
    cmd = int(re.search(r"#define LINP_CMD_DEPTH (\d+)U", cfg).group(1))
    evt = int(re.search(r"#define LINP_EVT_DEPTH (\d+)U", cfg).group(1))
    size_glob = 4 + 6 * trace              # LINP_CHECK_SIZE(glob, ...) in linp_shared.h
    size_inst = 82 + 12 * cmd + 14 * evt   # LINP_CHECK_SIZE(inst, ...)
    print("shared objects: linp_glob %s bytes, linp_sci<n> %d bytes (both even, so a block's address parity is that of the sum of the sizes in front of it)" % (size_glob, size_inst))
    if guards:
        print("guard found: " + "; ".join(guards))
        return portlib.FIXED
    print("no alignment guard for the three objects: no #pragma align, no attribute, no dedicated section, no address test in LIN_DRV_Init / setup_once")
    return portlib.PRESENT


if __name__ == "__main__":
    sys.exit(main())
