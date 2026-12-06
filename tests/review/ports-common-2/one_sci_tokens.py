# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Token identity of the one-SCI lite builds between two revisions of the repository (the second review of the shared port code): the S08PA port's five units in the builds its portspec
lists, each preprocessed (cc -E -P) in the older tree (BASE_TREE) and in the newer tree (TIP_TREE) with the same
flags, then compared token for token. Prints one line per unit and, for a unit that differs, every differing hunk of the token stream.

    python3 -I tests/review/ports-common-2/one_sci_tokens.py BASE_TREE TIP_TREE

BASE_TREE and TIP_TREE are extracted trees (git archive). Exit 0 = every unit token-equal, 1 = a difference, 2 = could not run."""
import difflib
import os
import re
import shutil
import subprocess
import sys

TOKEN = re.compile(r"0[xX][0-9A-Fa-f]+[uUlL]*|\d+[uUlL]*|[A-Za-z_]\w*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\S")


def cc():
    return os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")


def units(tree):
    """(label, src, args) of the one-SCI lite builds"""
    p = lambda *a: os.path.join(tree, *a)  # noqa: E731
    out = []
    s08_incs = [p("ports", "s08pa-sci", "include"), p("ports", "s08pa-sci", "src"), p("ports", "common", "engine", "include"), p("ports", "common", "hal"),
                p("ports", "common", "engine", "src"), p("tests", "ports", "s08pa-sci", "sim"), p("lite", "include"), p("tests", "ports", "common", "c", "lite"),
                p("tests", "stubs")]
    base = ["-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=8000000UL"]
    for label, defs in (("s08pa field build", []), ("s08pa SCI0, counters 1", ["-DLINP_S08PA_SCI=0", "-DLINP_COUNTERS=1"]),
                        ("s08pa SCI1, counters 2", ["-DLINP_S08PA_SCI=1", "-DLINP_COUNTERS=2"])):
        for n in sorted(os.listdir(p("ports", "s08pa-sci", "src"))):
            if n.endswith(".c"):
                out.append((label, "ports/s08pa-sci/src/" + n, base + defs + ["-I" + i for i in s08_incs]))
    # the lite bench's own one-SCI units (tests/ports/common/c/lite/, over the S12 SCI model) need the bench's generated core configuration; they are not
    # compared here (the lite bench runs them)
    return out


def pp(tree, src, args):
    r = subprocess.run([cc(), "-E", "-P", "-w"] + args + [os.path.join(tree, src)], capture_output=True, text=True)
    if r.returncode != 0:
        return None, r.stderr
    return TOKEN.findall(r.stdout), ""


def main(argv):
    if len(argv) != 2 or not cc():
        print(__doc__)
        return 2
    base, tip = argv
    bad = 0
    for (label, src, args_b), (_, _, args_t) in zip(units(base), units(tip)):
        a, ea = pp(base, src, args_b)
        b, eb = pp(tip, src, args_t)
        if a is None or b is None:
            print("NOT RUN  %s / %s: %s" % (label, src, (ea or eb).strip().splitlines()[:2]))
            bad = 2 if bad == 0 else bad
            continue
        if a == b:
            print("EQUAL    %s / %s (%d tokens)" % (label, src, len(a)))
            continue
        bad = 1
        print("DIFFERS  %s / %s (%d / %d tokens)" % (label, src, len(a), len(b)))
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op != "equal":
                print("    %s base[%d:%d] %r -> tip %r   (after: %s)" % (op, i1, i2, " ".join(a[i1:i2])[:300], " ".join(b[j1:j2])[:300], " ".join(a[max(0, i1 - 10):i1])))
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
