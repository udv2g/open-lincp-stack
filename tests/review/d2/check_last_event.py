#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Guard: a helper that computes "the last event a node got" from the per-kind arrays of the bench driver model must also look at the idle bytes.

    python3 -I tests/review/d2/check_last_event.py [DIR ...]      (default: tests/)       python3 -I tests/review/d2/check_last_event.py --selftest

Since RV-B-15 the bench driver model delivers a byte that reaches a node while it is idle as a LIN_NO_EVENT callback (`emit_idle_byte`, tests/bench/vbus.c). Such a
byte restarts the core's idle count like any event, but the model counts it apart (`vb_events_t.idle_bytes`, `idle_byte_last_ns`), so `count[]` and `last_ns[]` do not
see it. A helper that takes the maximum of `last_ns[k]` over the kinds k and nothing else reads the last activity too early after a sync error (the header's PID byte then
arrives at an idle node) and any idle-time bound built on it is wrong by up to a byte time or a header. Two review harnesses had that blind spot (d1_pair.c, soak.c).

The check is lexical: in every C function that compares `last_ns[<variable>]` with something (a maximum over kinds), the text must also contain `idle_byte_last_ns`.
Dumps that only print `last_ns[k]` are not flagged. Exit status 1 and one line per function when a helper is missing the term, 0 otherwise.
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
MAX_OVER_KINDS = re.compile(r"last_ns\[\s*[a-z_]\w*\s*\]\s*>")


def functions(text):
    """Top-level blocks of a C file: (first line number, text), split where the brace depth returns to 0 (comments and strings are stripped first)."""
    plain = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    plain = re.sub(r'"(?:\\.|[^"\\\n])*"', lambda m: '"' + " " * (len(m.group(0)) - 2) + '"', plain)
    depth, start, line, first = 0, 0, 1, 1
    out = []
    for i, ch in enumerate(plain):
        if ch == "\n":
            line += 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                out.append((first, plain[start:i + 1]))
                start, first = i + 1, line
    return out


def findings(text):
    return [(ln, body) for ln, body in functions(text) if MAX_OVER_KINDS.search(body) and "idle_byte_last_ns" not in body]


def scan(dirs):
    bad = []
    for d in dirs:
        for root, dns, fns in os.walk(d):
            dns[:] = [x for x in dns if x not in (".git", "__pycache__")]
            for f in sorted(fns):
                if f.endswith((".c", ".h")):
                    p = os.path.join(root, f)
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        for ln, body in findings(fh.read()):
                            name = re.search(r"(\w+)\s*\([^;{]*\)\s*\{", body)
                            bad.append((os.path.relpath(p, ROOT), ln, name.group(1) if name else "?"))
    return bad


def selftest():
    good = "static t f(unsigned hw)\n{\n  for (k = 0; k < 16; k++) { if (e->last_ns[k] > t) { t = e->last_ns[k]; } }\n  if (e->idle_byte_last_ns > t) { t = e->idle_byte_last_ns; }\n  return t;\n}\n"
    miss = good.replace("  if (e->idle_byte_last_ns > t) { t = e->idle_byte_last_ns; }\n", "")
    dump = "static void g(void)\n{\n  for (k = 0; k < 16; k++) { printf(\"%llu\", e->last_ns[k]); }\n}\n"
    const = "static void h(void)\n{\n  if (e->last_ns[LIN_PID_OK] > t) { t = 1; }\n}\n"
    cases = [("helper with the idle term", good, 0), ("helper without it", miss, 1), ("a dump that only prints", dump, 0), ("a fixed kind, not a maximum over kinds", const, 0)]
    bad = 0
    for name, src, want in cases:
        got = len(findings(src))
        print("%-42s %s" % (name, "ok" if got == want else "WANTED %d, FOUND %d" % (want, got)))
        bad += got != want
    return 1 if bad else 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    dirs = [os.path.abspath(a) for a in argv] or [os.path.join(ROOT, "tests")]
    bad = scan(dirs)
    for rel, ln, name in bad:
        print("%s:%d: %s() takes the maximum of last_ns[kind] but does not look at idle_byte_last_ns (RV-B-15)" % (rel, ln, name))
    print("%d helper(s) without the idle-byte term" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
