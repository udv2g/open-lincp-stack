# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Portability audit of C sources for an 8-bit CPU (the HCS08). A heuristic scan: it lists lines a reviewer must look at, it does not decide.
Categories: L32 (32-bit types, L/UL literals), SHIFT (shift by a non-constant count: a loop on the S08), MULDIV (multiplication, division, modulo with a non-constant operand: a library call or
a loop), LIB (library calls: memcpy, memset, memcmp, strlen, printf, abs, malloc ...), PROMO (~ and << 8 on bytes: int promotion), FNPTR (calls through function pointers), ARGS (functions with
three or more parameters: stack arguments on the HCS08), BITF (bit-fields), STRUCTVAL (struct passed or returned by value), STATICLOCAL (static locals: the S08 has no reentrancy anyway but they cost direct-page decisions).
Each category prints file:line and the count; `--per-byte NAME,NAME` marks the functions that run per received byte (the list from lite/DESIGN.md) and prints their hits first.
    python3 -I tests/review/lite/hcs08_audit.py [FILE ...]     (default: lite/**/*.c lite/**/*.h)   exit 0 always (it is a list)"""
import glob
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
STRIP = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
LIBS = r"\b(memcpy|memset|memmove|memcmp|strlen|strcpy|strcmp|printf|sprintf|snprintf|malloc|calloc|free|abs|labs|qsort|assert)\s*\("
RULES = [
    ("L32", re.compile(r"\b(long|uint32_t|int32_t|l_u32|l_s32)\b|\b\d+[uU]?[lL]\b|\b0[xX][0-9a-fA-F]+[uU]?[lL]\b")),
    ("SHIFT", re.compile(r"(<<|>>)\s*(?!\d+[uU]?\b)[A-Za-z_(]")),
    ("MULDIV", re.compile(r"[A-Za-z_\)\]]\s*[*/%]\s*[A-Za-z_(]")),
    ("LIB", re.compile(LIBS)),
    ("PROMO", re.compile(r"~\s*[A-Za-z_(]|<<\s*8\b")),
    ("FNPTR", re.compile(r"\(\s*\*\s*[A-Za-z_][\w\.\->\[\]]*\s*\)\s*\(|->\s*\w*(cb|callback|fn|func)\w*\s*\(")),
    ("BITF", re.compile(r"^\s*(unsigned|int|l_u\d+)\s+\w+\s*:\s*\d+\s*;")),
    ("STATICLOCAL", re.compile(r"^\s{4,}static\s+(?!const\b)[\w ]+\s+\w+(\[.*\])?\s*(=|;)")),
]
FUNC = re.compile(r"^[A-Za-z_][\w \*]*\s+\**([A-Za-z_]\w*)\s*\(([^;{)]*)\)\s*$")


def scan(path, per_byte):
    text = STRIP.sub(lambda m: "\n" * m.group(0).count("\n"), open(path, encoding="utf-8", errors="replace").read())
    hits = []
    cur = None
    lines = text.split("\n")
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith("#"):
            continue
        m = FUNC.match(line) if (n < len(lines) and lines[n].strip() == "{") else None
        if m:
            cur = m.group(1)
            params = [p for p in m.group(2).split(",") if p.strip() and p.strip() != "void"]
            if len(params) >= 3:
                hits.append(("ARGS", n, cur, "%d parameters" % len(params)))
            if re.search(r"\bstruct \w+ \w+\s*(,|$)", m.group(2)) and "*" not in m.group(2):
                hits.append(("STRUCTVAL", n, cur, "struct by value"))
        decl = re.match(r"\s*(static\s+)?(const\s+)?(volatile\s+)?(void|l_u8|l_u16|l_bool|unsigned|int|char|struct|lite_\w+_t|linp_\w+)\b[^=;]*\*+\s*\w+\s*(\[|=|;|,|\))", line) is not None
        for cat, rx in RULES:
            if cat == "MULDIV" and decl:
                continue
            if rx.search(line):
                hits.append((cat, n, cur, line.strip()[:90]))
    return [(c, n, f, s, f in per_byte) for c, n, f, s in hits]


def main(argv):
    per_byte = set()
    if "--per-byte" in argv:
        i = argv.index("--per-byte")
        per_byte = set(argv[i + 1].split(","))
        argv = argv[:i] + argv[i + 2:]
    paths = argv or sorted(glob.glob(os.path.join(ROOT, "lite", "**", "*.[ch]"), recursive=True))
    total = {}
    for p in paths:
        hs = scan(p, per_byte)
        print("== %s: %d hits" % (os.path.relpath(p, ROOT), len(hs)))
        for c, n, f, s, pb in sorted(hs, key=lambda h: (not h[4], h[0], h[1])):
            total[c] = total.get(c, 0) + 1
            print("  %s%-11s %5d  %-26s %s" % ("*" if pb else " ", c, n, f or "-", s))
    print("totals: " + ", ".join("%s %d" % kv for kv in sorted(total.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
