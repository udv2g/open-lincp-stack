#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review check (RV-F3-18): the wiring of the S12X-only glue that no host test compiles.

linp_xgate_threads.c (the XGATE thread entry of each channel) and linp_isr_s12x.c (the CPU's service routine of each channel) are inside `#if defined(LINP_TARGET_S12X)`:
the host build (portbuild.PORT_SOURCES, LINP_TARGET_HOST) compiles neither, the models call the engine's and the CPU side's entry points directly. The S12X build on the VM compiles
and links them but runs nothing. So a thread that runs the wrong SCI's block, or a service routine that clears the wrong channel's XGATE flag, is invisible to every test. This
check reads the two files and requires, for each SCI n in 0..2 and for the tick and the command thread:

  linp_xgate_threads.c   LINP_xg_sci<n> calls linp_engine_sci(&linp_sci<n>); LINP_xg_cmd calls linp_engine_cmd(); LINP_xg_tick calls linp_engine_tick()
  linp_isr_s12x.c        LINP_isr_sci<n> clears LINP_CH_SCI<n> and calls linp_cpu_handoff(); LINP_isr_swt0 clears LINP_CH_SWT0 and calls linp_cpu_handoff();
                         LINP_isr_tick clears LINP_CH_PIT0 and calls linp_cpu_tick()

    python3 -I tests/review/port/check_glue_wiring.py [PORT_DIR]      exit status 0 = wired as listed, 1 = a mismatch is listed
"""
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def body(text, name):
    m = re.search(r"\b%s\s*\([^;{]*\)\s*\{" % re.escape(name), text)
    if not m:
        return None
    i = m.end() - 1
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    return None


def calls(b):
    """The statements of a function body, as (name, argument text) of every call, in order."""
    return [(m.group(1), m.group(2).strip()) for m in re.finditer(r"\b(\w+)\s*\(([^;]*?)\)\s*;", b)]


def check(port=PORT):
    problems = []
    thr = strip_comments(read(os.path.join(port, "src", "linp_xgate_threads.c")))
    isr = strip_comments(read(os.path.join(port, "src", "linp_isr_s12x.c")))
    want_thr = [("LINP_xg_sci%d" % n, ("linp_engine_sci", "&linp_sci%d" % n)) for n in range(3)] + [("LINP_xg_cmd", ("linp_engine_cmd", "")), ("LINP_xg_tick", ("linp_engine_tick", ""))]
    for fn, (callee, arg) in want_thr:
        b = body(thr, fn)
        if b is None:
            problems.append("linp_xgate_threads.c: %s not found" % fn)
            continue
        real = [c for c in calls(b) if c[0] != "" and not c[0].startswith("(") and c != ("void", "dataptr")]
        real = [c for c in real if c[0] not in ("void",)]
        if (callee, arg) not in real:
            problems.append("linp_xgate_threads.c: %s must call %s(%s), it calls %s" % (fn, callee, arg, real))
    want_isr = [("LINP_isr_sci%d" % n, "LINP_CH_SCI%d" % n, "linp_cpu_handoff") for n in range(3)] + [("LINP_isr_swt0", "LINP_CH_SWT0", "linp_cpu_handoff"), ("LINP_isr_tick", "LINP_CH_PIT0", "linp_cpu_tick")]
    for fn, ch, callee in want_isr:
        b = body(isr, fn)
        if b is None:
            problems.append("linp_isr_s12x.c: %s not found" % fn)
            continue
        cs = calls(b)
        if ("LINP_XGIF_CLEAR", ch) not in cs:
            problems.append("linp_isr_s12x.c: %s must clear %s (LINP_XGIF_CLEAR(%s)), it does %s" % (fn, ch, ch, [c for c in cs if c[0] == "LINP_XGIF_CLEAR"]))
        if (callee, "") not in cs:
            problems.append("linp_isr_s12x.c: %s must call %s()" % (fn, callee))
        elif [c for c in cs if c[0] == "LINP_XGIF_CLEAR"] and cs.index((callee, "")) < [i for i, c in enumerate(cs) if c[0] == "LINP_XGIF_CLEAR"][0]:
            problems.append("linp_isr_s12x.c: %s must clear the flag BEFORE the service (a SIF during the service must raise it again)" % fn)
    return problems


def main(argv):
    port = argv[0] if argv else PORT
    problems = check(port)
    for p in problems:
        print("WIRING:", p)
    print("%d wiring mismatch(es) (5 thread entries, 5 service routines)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
