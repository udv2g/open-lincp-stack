#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review check (RV-F3-15): the order in which the port publishes to the other side of the CPU/XGATE interface.

The host models run an XGATE thread to completion between two CPU instructions (sim.c: run_thread), and the CPU side's four test points sit where the CPU side
has finished filling an entry and not yet published it. So the host tests cannot show a publication in the wrong order INSIDE a thread (the CPU cannot look
at a half-written event while the thread runs) or in the CPU side's producer before the test point; on the part the two really run in parallel. The rules
(DESIGN.md 3.2/3.3, comments in the sources) are checked here on the source text of the port instead:

  linp_engine.c  ev_post          every store to the event entry (e->...) comes BEFORE `p->evt_head = nx` ("published last"), and nothing follows the publication
                 take_cmds        do_cmd() BEFORE `p->cmd_tail = ...` ("the slot is free only now: the CPU may rewrite it")
                 linp_engine_cmd  LINP_XG_SWT_CLEAR() BEFORE the first take_cmds() ("the trigger is cleared FIRST, then the rings are drained")
  linp_cpu.c     cmd_post         every store to sh->cmd[h].* BEFORE `sh->cmd_head = nx`, and the trigger LINP_CPU_TRIGGER_XGATE() AFTER it
                 drain            process_evt() BEFORE `sh->evt_tail = ...` ("the entry stays the CPU's until now")

    python3 -I tests/review/port/check_publish_order.py [PORT_DIR]      exit status 0 = the order holds, 1 = a violation is listed
"""
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")


sys.path.insert(0, os.path.join(ROOT, "tests", "ports", "s12x-xgate"))
from check_single_writer import ring_build  # noqa: E402  (the switch blocks of the shared engine resolved to the ring build, which this check is about)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return ring_build(fh.read())


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def body(text, name):
    """The text of function `name` (from its opening brace to the matching closing one), or None."""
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


def positions(text, pattern):
    return [m.start() for m in re.finditer(pattern, text)]


def check(port=PORT):
    problems = []
    eng = strip_comments(read(os.path.join(os.path.dirname(port), "common", "engine", "src", "linp_engine.c")))
    cpu = strip_comments(read(os.path.join(os.path.dirname(port), "common", "engine", "src", "linp_cpu.c")))

    def need(fn_text, fn, what):
        if fn_text is None:
            problems.append("%s: function not found" % what)
        return fn_text

    b = need(body(eng, "ev_post"), "ev_post", "linp_engine.c ev_post")
    if b:
        pub = positions(b, r"p->evt_head\s*=\s*nx\s*;")
        stores = positions(b, r"\be->\w+(?:\[[^\]]*\])?\s*=[^=]")
        if len(pub) != 1:
            problems.append("ev_post: expected exactly one `p->evt_head = nx;`, found %d" % len(pub))
        elif not stores or any(s > pub[0] for s in stores):
            problems.append("ev_post: a store to the event entry comes AFTER the publication `p->evt_head = nx;` (the CPU could read a half-written entry)")
    b = need(body(eng, "take_cmds"), "take_cmds", "linp_engine.c take_cmds")
    if b:
        run = positions(b, r"\bdo_cmd\s*\(")
        rel = positions(b, r"p->cmd_tail\s*=(?!=)\s*\(")
        if len(run) != 1 or len(rel) != 1 or run[0] > rel[0]:
            problems.append("take_cmds: do_cmd() must come BEFORE `p->cmd_tail = ...` (the slot is released only after the command is executed)")
    b = need(body(eng, "linp_engine_cmd"), "linp_engine_cmd", "linp_engine.c linp_engine_cmd")
    if b:
        clr = positions(b, r"LINP_XG_SWT_CLEAR\s*\(\)")
        take = positions(b, r"\btake_cmds\s*\(")
        if len(clr) != 1 or not take or clr[0] > take[0]:
            problems.append("linp_engine_cmd: LINP_XG_SWT_CLEAR() must come BEFORE the first take_cmds() (a command queued after the clear sets the trigger again)")
    b = need(body(cpu, "cmd_post"), "cmd_post", "linp_cpu.c cmd_post")
    if b:
        pub = positions(b, r"sh->cmd_head\s*=\s*nx\s*;")
        stores = positions(b, r"sh->cmd\[h\]\.\w+(?:\[[^\]]*\])?\s*=[^=]")
        trig = positions(b, r"LINP_CPU_TRIGGER_XGATE\s*\(\)")
        if len(pub) != 1:
            problems.append("cmd_post: expected exactly one `sh->cmd_head = nx;`, found %d" % len(pub))
        else:
            if not stores or any(s > pub[0] for s in stores):
                problems.append("cmd_post: a store to the command entry comes AFTER the publication `sh->cmd_head = nx;` (the XGATE could take a half-written command)")
            if len(trig) != 1 or trig[0] < pub[0]:
                problems.append("cmd_post: the software trigger must be set AFTER the command is published")
    b = need(body(cpu, "drain"), "drain", "linp_cpu.c drain")
    if b:
        run = positions(b, r"\bprocess_evt\s*\(")
        rel = positions(b, r"sh->evt_tail\s*=\s*\(")
        if len(run) != 1 or len(rel) != 1 or run[0] > rel[0]:
            problems.append("drain: process_evt() must come BEFORE `sh->evt_tail = ...` (the entry stays the CPU's until it is served)")
    return problems


def main(argv):
    port = argv[0] if argv else PORT
    problems = check(port)
    for p in problems:
        print("ORDER:", p)
    print("%d publication-order violation(s) (5 functions checked)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
