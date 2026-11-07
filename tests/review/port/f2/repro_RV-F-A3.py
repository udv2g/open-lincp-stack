#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A3 (MINOR, port tests): the XGATE C subset check (tests/ports/s12x-xgate/check_xgate_subset.py) is lexical and misses constructs the XGATE compiler cannot or should not take

Claim (DESIGN.md 2, README of the tests): the check keeps the engine inside the subset "so that a host build catches the common violations at once". It tokenises the engine's .c file and
linp_proto.h only (never linp_hal.h, linp_shared.h or linp_xgate_threads.c), drops every preprocessor line (so a macro body is never examined) and exempts every identifier that begins with
`LINP_` from the "calls an undefined function" rule. The XGATE has no multiply, divide or 32-bit shift instruction (MC9S12XE RM 10.8.2.2 and 10.8.2.4, p. 386: ADD, SUB, AND, OR, shifts of 0..15 by an
immediate or by RS[3:0]); the compiler's answers (a runtime-library call that is not linked: a link error, L1822; a constant table in flash that the XGATE cannot read: a silent wrong value, for
`1 << n` when optimising for time with hidef.h, XGATE Compiler Manual p. 218, option -Oilib) are not what the host check looks for. The snippets below each break the documented subset and
pass the check; the engine contains none of them today (the licensed compiler's build of the real engine, no message, is the actual evidence). The control must be caught.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A3.py   (exit 1 while any snippet passes, 0 when all are caught, 2 if the control is not caught; instant)
"""
import os
import sys
import tempfile

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402

import check_xgate_subset as cxs  # noqa: E402

HELPERS = ("linp_pid_make", "linp_pid_check", "linp_checksum")
PRE = '#include "linp_shared.h"\n#include "linp_hal.h"\n'
SNIPPETS = [
    ("S0 control: `a * b` between two variables (must be caught)", "static linp_u8 f(linp_u8 a, linp_u8 b) { return (linp_u8)(a * b); }"),
    ("S1 a multiplication hidden in a LINP_ macro", "#define LINP_SCALE(x) ((x) * 3U)\nstatic linp_u16 f(linp_u16 a) { return (linp_u16)LINP_SCALE(a); }"),
    ("S2 a division hidden in a macro", "#define LINP_HALVE(x) ((x) / 2U)\nstatic linp_u16 f(linp_u16 a) { return (linp_u16)LINP_HALVE(a); }"),
    ("S3 32-bit arithmetic through an unsigned long literal (no `long` keyword)", "static linp_u16 f(linp_u16 a) { return (linp_u16)((a + 100000UL) >> 16); }"),
    ("S4 a structure assignment (the compiler calls a block-copy routine)", "static void f(linp_inst_t *p, linp_inst_t *q) { p->cnt = q->cnt; }"),
    ("S5 a variable `1U << n` (a constant-table lookup under -Ot with hidef.h)", "static linp_u16 f(linp_u8 n) { return (linp_u16)(1U << n); }"),
    ("S6 a shift count that can exceed 15 (the XGATE uses RS[3:0] only)", "static linp_u16 f(linp_u16 a, linp_u8 n) { return (linp_u16)(a >> (n + 8U)); }"),
    ("S7 a loop whose bound is not a constant (the documented rule: every loop has a constant bound)", "static linp_u8 f(linp_inst_t *p, linp_u8 n) { linp_u8 i; linp_u8 s = 0U; for (i = 0U; i < n; i++) { s = (linp_u8)(s + p->pend[i]); } return s; }"),
]


def main():
    missed = []
    for i, (label, body) in enumerate(SNIPPETS):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.c")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(PRE + body + "\n")
            problems, _ = cxs.check(path, extra_defined=HELPERS)
        print("%-100s %s" % (label, "caught" if problems else "passes the check"))
        if i == 0 and not problems:
            print("the control is not caught: the harness is broken")
            return portlib.CANNOT
        if i > 0 and not problems:
            missed.append(label.split()[0])
    # what the check never opens
    scanned = ("linp_engine.c", "linp_proto.h")
    print("files the check scans by default: %s; never scanned: linp_hal.h and linp_shared.h (every macro the engine uses, every type it names), linp_xgate_threads.c" % ", ".join(scanned))
    if missed:
        print("%d of %d violating snippets pass: %s" % (len(missed), len(SNIPPETS) - 1, ", ".join(missed)))
        return portlib.PRESENT
    return portlib.FIXED


if __name__ == "__main__":
    sys.exit(main())
