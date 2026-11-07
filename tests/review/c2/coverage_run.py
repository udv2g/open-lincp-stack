#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Line and branch coverage of src/lingen under the existing suite, without coverage.py and without touching the repository.

Collection uses sys.monitoring (Python 3.12+: LINE and BRANCH events, a location is disabled after its first hit, so the suite runs at
close to full speed). Child processes started as `python -m lingen` by the tests (test_cli, test_determinism, test_bench) are covered too:
this wrapper patches subprocess.Popen so that such a command line starts the same module through a small bootstrap that collects in the
child and writes its hits to a file next to the parent's. Other children (C programs, tools/*.py that import lingen) are not covered.

  cd <repository root> && python3 -I tests/review/c2/coverage_run.py --out DIR [--tests "discover -s tests"] [-k PATTERN]

Output: DIR/coverage.json (per file: executable lines, executed lines, possible and taken branch arcs, uncovered line list with text)
and DIR/coverage.txt (a table and the uncovered lines). Branch coverage counts the two outcomes of every conditional jump instruction
of the compiled code (loop exits included) by (line, successor line) arc, which is close to coverage.py's arc measure but not identical.
"""
import argparse
import dis
import json
import os
import subprocess
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.path.join(ROOT, "src", "lingen")

mon = sys.monitoring
TOOL = mon.COVERAGE_ID
LINES = set()          # (filename, line)
ARCS = set()           # (filename, from_line, to_line)
_line_cache = {}


def _lines_of(code):
    key = id(code)
    t = _line_cache.get(key)
    if t is None:
        t = sorted((s, e, ln) for s, e, ln in code.co_lines() if ln is not None)
        _line_cache[key] = (code, t)
        return t
    return t[1]


def _line_at(code, off):
    best = None
    for s, e, ln in _lines_of(code):
        if s <= off < e:
            return ln
        if s <= off:
            best = ln
    return best


def on_line(code, line):
    if not code.co_filename.startswith(SRC):
        return mon.DISABLE
    LINES.add((code.co_filename, line))
    return mon.DISABLE


def on_branch(code, src, dst):
    if not code.co_filename.startswith(SRC):
        return mon.DISABLE
    a, b = _line_at(code, src), _line_at(code, dst)
    ARCS.add((code.co_filename, a, b))
    return mon.DISABLE


def start():
    mon.use_tool_id(TOOL, "c2cov")
    ev = mon.events
    mon.register_callback(TOOL, ev.LINE, on_line)
    mask = ev.LINE
    if hasattr(ev, "BRANCH_LEFT"):
        mon.register_callback(TOOL, ev.BRANCH_LEFT, on_branch)
        mon.register_callback(TOOL, ev.BRANCH_RIGHT, on_branch)
        mask |= ev.BRANCH_LEFT | ev.BRANCH_RIGHT
    elif hasattr(ev, "BRANCH"):
        mon.register_callback(TOOL, ev.BRANCH, on_branch)
        mask |= ev.BRANCH
    mon.set_events(TOOL, mask)


def stop():
    mon.set_events(TOOL, 0)


def dump(path):
    with open(path, "w") as fh:
        json.dump({"lines": sorted(LINES), "arcs": sorted((f, a or 0, b or 0) for f, a, b in ARCS)}, fh)


CHILD_BOOT = r'''
import sys, os, runpy, json
sys.path.insert(0, %(here)r)
import coverage_run as cr
cr.start()
sys.argv = ["lingen"] + sys.argv[1:]
try:
    runpy.run_module("lingen", run_name="__main__")
finally:
    cr.stop()
    cr.dump(os.path.join(%(out)r, "child-%%d.json" %% os.getpid()))
'''


def patch_subprocess(outdir):
    real_init = subprocess.Popen.__init__

    def init(self, args, *a, **kw):
        if isinstance(args, (list, tuple)) and len(args) >= 3 and list(args[1:3]) == ["-m", "lingen"] and os.path.basename(str(args[0])).startswith("python"):
            args = [args[0], "-c", CHILD_BOOT % {"here": HERE, "out": outdir}] + list(args[3:])
        real_init(self, args, *a, **kw)

    subprocess.Popen.__init__ = init


# ---------------------------------------------------------------------------------------------------------------- analysis
def executable(path):
    """(executable lines, possible arcs) of one source file from its compiled code."""
    src = open(path).read()
    code = compile(src, path, "exec")
    lines = set()
    arcs = set()

    def walk(c):
        ls = [(s, e, ln) for s, e, ln in c.co_lines() if ln is not None]
        for _s, _e, ln in ls:
            if ln > 0:                       # line 0 is the interpreter's RESUME pseudo-line of a module
                lines.add(ln)
        ins = list(dis.get_instructions(c))
        by_off = {i.offset: i for i in ins}
        lineof = {}
        for s, e, ln in ls:
            for off in range(s, e, 2):
                lineof[off] = ln
        for k, i in enumerate(ins):
            if i.opname.startswith(("POP_JUMP_IF", "FOR_ITER", "JUMP_IF", "END_ASYNC_FOR", "SEND")) and i.jump_target is not None:
                a = lineof.get(i.offset)
                tgt = lineof.get(i.jump_target)
                j = k + 1
                while j < len(ins) and ins[j].opname in ("NOT_TAKEN", "CACHE", "EXTENDED_ARG"):     # 3.14 puts NOT_TAKEN after the jump
                    j += 1
                nxt = lineof.get(ins[j].offset) if j < len(ins) else None
                if a is not None and tgt is not None and nxt is not None:
                    arcs.add((a, tgt))
                    arcs.add((a, nxt))
        for const in c.co_consts:
            if isinstance(const, types.CodeType):
                walk(const)
    walk(code)
    # lines holding only a docstring, "pass"-less module docstring and the like are executable too; leave as the compiler says
    return lines, arcs, src.split("\n")


def analyse(outdir, hits_lines, hits_arcs):
    report = {"files": {}}
    total_l = total_c = total_b = total_bc = 0
    text = []
    for fn in sorted(os.listdir(SRC)):
        if not fn.endswith(".py"):
            continue
        path = os.path.join(SRC, fn)
        lines, arcs, src_lines = executable(path)
        cov = {ln for (f, ln) in hits_lines if f == path}
        carcs = {(a, b) for (f, a, b) in hits_arcs if f == path}
        # an arc counts only for pairs the code can produce; arcs observed that are not conditional jumps do not enter the ratio
        poss = {x for x in arcs if x[0] != x[1] or True}
        taken = poss & carcs
        miss = sorted(lines - cov)
        report["files"][fn] = {"lines": len(lines), "covered": len(lines & cov), "branch_arcs": len(poss), "branch_taken": len(taken),
                               "uncovered": [(ln, src_lines[ln - 1].strip()[:110]) for ln in miss],
                               "arcs_missing": sorted(poss - carcs)}
        total_l += len(lines)
        total_c += len(lines & cov)
        total_b += len(poss)
        total_bc += len(taken)
    report["total"] = {"lines": total_l, "covered": total_c, "branch_arcs": total_b, "branch_taken": total_bc}
    text.append("%-14s %6s %8s %7s | %8s %8s %7s" % ("file", "lines", "covered", "pct", "branches", "taken", "pct"))
    for fn, d in report["files"].items():
        text.append("%-14s %6d %8d %6.1f%% | %8d %8d %6.1f%%" % (fn, d["lines"], d["covered"], 100.0 * d["covered"] / max(1, d["lines"]), d["branch_arcs"],
                                                               d["branch_taken"], 100.0 * d["branch_taken"] / max(1, d["branch_arcs"])))
    t = report["total"]
    text.append("%-14s %6d %8d %6.1f%% | %8d %8d %6.1f%%" % ("TOTAL", t["lines"], t["covered"], 100.0 * t["covered"] / max(1, t["lines"]), t["branch_arcs"],
                                                           t["branch_taken"], 100.0 * t["branch_taken"] / max(1, t["branch_arcs"])))
    text.append("")
    for fn, d in report["files"].items():
        if d["uncovered"]:
            text.append("== %s: %d uncovered lines" % (fn, len(d["uncovered"])))
            for ln, s in d["uncovered"]:
                text.append("  %4d  %s" % (ln, s))
    with open(os.path.join(outdir, "coverage.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    with open(os.path.join(outdir, "coverage.txt"), "w") as fh:
        fh.write("\n".join(text) + "\n")
    return report, "\n".join(text[:text.index("")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tests", default="discover -s tests", help="arguments after `python -m unittest`")
    ap.add_argument("--analyse-only", action="store_true", help="only merge the *.json hit files already in --out")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    if not args.analyse_only:
        os.chdir(ROOT)
        patch_subprocess(args.out)
        start()
        import time
        t0 = time.time()
        try:
            prog = unittest.main(module=None, argv=["unittest"] + args.tests.split(), exit=False, verbosity=1)
        finally:
            stop()
        dump(os.path.join(args.out, "parent.json"))
        print("suite run: %d tests, %d failures, %d errors, %d skipped, %.0f s" % (prog.result.testsRun, len(prog.result.failures), len(prog.result.errors),
                                                                              len(prog.result.skipped), time.time() - t0))
    lines, arcs = set(), set()
    for fn in os.listdir(args.out):
        if fn.endswith(".json") and fn not in ("coverage.json",):
            d = json.load(open(os.path.join(args.out, fn)))
            lines |= {(f, ln) for f, ln in d["lines"]}
            arcs |= {(f, a, b) for f, a, b in d["arcs"]}
    report, table = analyse(args.out, lines, arcs)
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
