#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A8 (NIT, port): the ring and trace depths must be powers of two (linp_config.h says so) and nothing enforces it

Claim: ev_post, take_cmds, cmd_post, drain and the trace writers index their rings with `(index + 1) & (DEPTH - 1)`. LINP_CMD_DEPTH, LINP_EVT_DEPTH and LINP_TRACE_DEPTH are -D-able build options
("powers of two" in the comment of linp_config.h) and LINP_CHECK_SIZE is written in terms of them, so a value such as 6 passes every compile-time check on both compilers and gives a ring that
reuses two slots and drops events (with LINP_EVT_DEPTH=6U the bench scenario model_first_header_switch fails with VB_FIRST_HEADER=processed and the realistic latencies LINP_SIM_XG_LAT_NS=25000,
LINP_SIM_CPU_LAT_NS=250000, where it passes with 8U).
This reproducer compiles the engine the way tests/ports/s12x-xgate/port_checks.py does (strict C90, S12X hardware layer) with a non-power-of-two depth and reports whether the compiler accepts it.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A8.py   (exit 1 while the build is accepted, 0 when it is refused at compile time, 2 if no compiler; about 2 s)
"""
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    import support  # noqa: E402
    ccs = support.compilers()
    if not ccs:
        print("no C compiler found")
        return portlib.CANNOT
    accepted = []
    for macro in ("LINP_EVT_DEPTH=6U", "LINP_CMD_DEPTH=12U", "LINP_TRACE_DEPTH=12U"):
        with tempfile.TemporaryDirectory() as d:
            obj = os.path.join(d, "engine.o")
            flags = ["-std=c90", "-pedantic-errors", "-Wall", "-Wextra", "-Wconversion", "-Werror", "-Wno-int-to-pointer-cast", "-Wno-unknown-pragmas", "-O1", "-DLINP_TARGET_S12X=1", "-D" + macro]
            r = subprocess.run([ccs[0]] + flags + ["-I", portlib.port_file("include"), "-I", portlib.COMMON_INC, "-I", portlib.COMMON_HAL, "-c", portlib.port_file("src", "linp_engine.c"), "-o", obj], capture_output=True, text=True)
            print("%-22s engine compiles (strict C90, S12X layer): %s" % (macro, "yes" if r.returncode == 0 else "no: " + r.stderr.strip().splitlines()[0][:100]))
            if r.returncode == 0:
                accepted.append(macro)
    if accepted:
        print("accepted without a diagnostic: %s" % ", ".join(accepted))
        return portlib.PRESENT
    return portlib.FIXED


if __name__ == "__main__":
    sys.exit(main())
