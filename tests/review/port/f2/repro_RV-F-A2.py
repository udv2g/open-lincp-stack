#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A2 (MINOR, port tests): the static single-writer check (tests/ports/s12x-xgate/check_single_writer.py) is lexical and misses writes it cannot see

Claim: DESIGN.md 3.1 and the check's docstring present check_single_writer.py as "static, type-aware" enforcement of the one-writer rule. It matches `root->member... <assign-op>` for
the roots `p`, `sh` and the three named objects, in four files. It does not see a write through an alias pointer, a helper that is handed `&field`, a cast to bytes, a pointer to a ring
entry, a library call such as memset, or a macro whose body hides the lvalue (`((q)->cmd_head = 1U)`: the `)` between root and `->` defeats the pattern), and it does not scan
linp_isr_s12x.c or linp_xgate_threads.c at all. Each mutation below is a single-line change of a copy of the port in a temporary directory; all of them violate the rule (the CPU
writes a field of the engine, or the engine one of the CPU) and the static check reports nothing. The dynamic check of the models (sim.c, compares the two regions of the block at every XGATE thread
boundary) DOES stop a run in which M1 or M5 executes (verified, status 3), so the rule is enforced only for code paths the host scenarios reach.
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A2.py   (exit 1 while the static check misses any of them, 0 when it catches all, 2 if the control is not caught; instant)
"""
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402

import check_single_writer as csw  # noqa: E402

PUBLISH = "sh->cmd_head = nx;                               /* published last */"
TAKE = "t = p->cmd_tail;\n        do_cmd("


def mutated(edits):
    """check() on a copy of the port with `edits` = [(file, old, new)] applied; returns the problems list"""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "p")
        shutil.copytree(csw.PORT, p)
        for fname, old, new in edits:
            path = os.path.join(p, "src", fname)
            text = portlib.read(path)
            if old not in text:
                raise RuntimeError("the text a mutation edits is not in %s any more: %r" % (fname, old[:60]))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new, 1))
        problems, _, _ = csw.check(p)
        return problems


MUTATIONS = [
    ("M0 control: direct member write `sh->mode = 1U` in linp_cpu.c (must be caught)", [("linp_cpu.c", PUBLISH, PUBLISH + " sh->mode = 1U;")]),
    ("M1 CPU writes the engine's `mode` through a local alias pointer", [("linp_cpu.c", PUBLISH, PUBLISH + " { volatile uint8_t *z = &sh->mode; *z = 0U; }")]),
    ("M2 CPU writes the engine's `mode` through a helper handed `&sh->mode`", [("linp_cpu.c", "static uint8_t cmd_post(", "static void poke8(volatile uint8_t *x, uint8_t v) { *x = v; }\nstatic uint8_t cmd_post("),
                                                                          ("linp_cpu.c", PUBLISH, PUBLISH + " poke8(&sh->mode, 0U);")]),
    ("M3 engine writes the CPU's `cmd_head` inside a macro", [("linp_engine.c", "static void take_cmds(linp_inst_t *p)", "#define LINP_POKE_HEAD(q) ((q)->cmd_head = 1U)\nstatic void take_cmds(linp_inst_t *p)"),
                                                           ("linp_engine.c", TAKE, "t = p->cmd_tail;\n        LINP_POKE_HEAD(p);\n        do_cmd(")]),
    ("M4 CPU writes the engine's `evt_head` as a byte through a cast of `sh`", [("linp_cpu.c", PUBLISH, PUBLISH + " ((volatile uint8_t *)sh)[9] = 0U;")]),
    ("M5 CPU writes an engine ring entry through a pointer to it", [("linp_cpu.c", PUBLISH, PUBLISH + " { linp_evt_t *e = &sh->evt[0]; e->ev = 0U; }")]),
    ("M6 CPU clears engine counters with memset", [("linp_cpu.c", PUBLISH, PUBLISH + " (void)memset((void *)&sh->cnt, 0, 4);")]),
]


def main():
    missed = []
    for i, (label, edits) in enumerate(MUTATIONS):
        try:
            problems = mutated(edits)
        except (RuntimeError, OSError) as e:
            print("cannot apply %s: %s" % (label, e))
            return portlib.CANNOT
        caught = bool(problems)
        print("%-95s %s" % (label, "caught" if caught else "NOT SEEN by the static check"))
        if i == 0 and not caught:
            print("the control mutation is not caught: the harness is broken")
            return portlib.CANNOT
        if i > 0 and not caught:
            missed.append(label.split()[0])
    if missed:
        print("the static check misses %d of %d violating mutations: %s" % (len(missed), len(MUTATIONS) - 1, ", ".join(missed)))
        return portlib.PRESENT
    return portlib.FIXED


if __name__ == "__main__":
    sys.exit(main())
