#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Guard: a function parameter that the code never reads but a comment inside the function names (RV-F-30).

    python3 -I tests/review/check_commented_param.py [DIR ...]      (default: tests/)       python3 -I tests/review/check_commented_param.py --selftest

RV-F-30: `build(self, d, cc, extra=())` of the XGATE port's strict-C test ended its flag list with `] # a trailing comment + list(extra)`: the `+ list(extra)` was
part of the comment, so the parameter was never applied and the two tests that passed flags (the trace-off build, the jump-table check) ran without them for
eighteen days. A linter that flags every unused parameter has 38 hits in tests/ on the fixed tree (labels, `quiet`, `kw`, the `__exit__` arguments: none a defect), so this guard asks
for the one shape that is a code line swallowed by a comment: in a Python function, a parameter (other than self, cls) with no use in the body, nested functions
included, whose name occurs as a word in a comment on one of the function's lines. On the tree before the fix of 2026-11-06 it flags exactly that function;
on the fixed tree it flags nothing. Exit status 1 and one line per parameter when found, 0 otherwise.
"""
import ast
import io
import os
import re
import sys
import tokenize

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def findings(src):
    """[(line of the comment, function name, parameter)] for one source text; a syntax or tokenizer error gives no findings."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    comments = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                comments.append((tok.start[0], tok.string))
    except tokenize.TokenError:
        pass
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = fn.args
        names = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
        used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        last = max((getattr(n, "end_lineno", None) or fn.lineno) for n in ast.walk(fn))
        for name in names:
            if name in ("self", "cls") or name in used:
                continue
            for line, text in comments:
                if fn.lineno <= line <= last and re.search(r"\b%s\b" % re.escape(name), text):
                    out.append((line, fn.name, name))
                    break
    return sorted(out)


def scan(dirs):
    bad = []
    for d in dirs:
        for root, dns, fns in os.walk(d):
            dns[:] = [x for x in dns if x not in (".git", "__pycache__")]
            for f in sorted(fns):
                if f.endswith(".py"):
                    p = os.path.join(root, f)
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        for line, fn, name in findings(fh.read()):
                            bad.append((os.path.relpath(p, ROOT), line, fn, name))
    return bad


def selftest():
    swallowed = "def build(d, extra=()):\n    flags = [\"-O1\"]   # the casts are 16-bit + list(extra)\n    return flags\n"
    applied = "def build(d, extra=()):\n    flags = [\"-O1\"] + list(extra)   # the casts are 16-bit\n    return flags\n"
    dead = "def build(d, extra=()):\n    return [\"-O1\"]\n"
    nested = "def build(d, extra=()):\n    def inner():\n        return list(extra)   # extra flags\n    return inner()\n"
    docstring = "def build(d, extra=()):\n    \"\"\"extra is ignored\"\"\"\n    return []\n"
    method = "class T:\n    def build(self, d, extra=()):\n        flags = []   # + list(extra)\n        return flags\n"
    cases = [("flag list ends in the comment", swallowed, 1), ("parameter applied, comment elsewhere", applied, 0), ("dead parameter, no comment", dead, 0),
             ("used in a nested function", nested, 0), ("named in a docstring only (not a comment)", docstring, 0), ("method, self ignored", method, 1)]
    bad = 0
    for name, src, want in cases:
        got = len(findings(src))
        print("%-44s %s" % (name, "ok" if got == want else "WANTED %d, FOUND %d" % (want, got)))
        bad += got != want
    return 1 if bad else 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    dirs = [os.path.abspath(a) for a in argv] or [os.path.join(ROOT, "tests")]
    bad = scan(dirs)
    for rel, line, fn, name in bad:
        print("%s:%d: %s(): parameter '%s' is never used in the code but a comment names it (RV-F-30)" % (rel, line, fn, name))
    print("%d parameter(s) named only in a comment" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
