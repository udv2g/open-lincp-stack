# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The board-hook check (docs/PORT-CONTRACT.md "The board hook"): a port whose portspec says `board_hook = "required"` has include/linp_board.h, and its prototypes are
exactly the contract's (B1): `void linp_board_lin_pins(unsigned slot);` always, `void linp_board_lin_phy(unsigned slot, unsigned on);` only behind
LINP_BOARD_HAS_PHY_HOOK; the header declares nothing else (B2): no variable, type or macro beyond its include guard and that #if. A port with `board_hook = "none"` has no linp_board.h (B3). Board facts (pins, the transceiver)
are the application's, in its implementation of the hook. Returns a list of problems."""
import os
import re

from portspec import strip_comments

PINS = "void linp_board_lin_pins(unsigned slot);"
PHY = "void linp_board_lin_phy(unsigned slot, unsigned on);"


def check(port):
    path = os.path.join(port.dir, "include", "linp_board.h")
    want = port.spec.get("board_hook", "none")
    if want == "none":
        return ["B3 %s: the portspec says no board hook, but include/linp_board.h exists" % port.name] if os.path.isfile(path) else []
    if not os.path.isfile(path):
        return ["B1 %s: the board hook is required and include/linp_board.h does not exist" % port.name]
    with open(path, encoding="utf-8") as fh:
        text = strip_comments(fh.read())
    norm = lambda s: re.sub(r"\s+", " ", s).strip()  # noqa: E731
    code = re.sub(r"(?m)^\s*#.*$", "", text)                       # the declarations, with the preprocessor lines out of the way
    decls = [norm(d) + ";" for d in re.findall(r"([A-Za-z_][^;{}]*\([^;{}]*\))\s*;", code)]
    problems = []
    if PINS not in decls:
        problems.append("B1 %s: linp_board.h does not declare %s" % (port.name, PINS))
    m = re.search(r"#if\s+defined\(LINP_BOARD_HAS_PHY_HOOK\)\s*&&\s*LINP_BOARD_HAS_PHY_HOOK\s*\n(.*?)#endif", text, re.S)
    if PHY in decls and not (m and PHY in [norm(d) + ";" for d in re.findall(r"([A-Za-z_][^;{}]*\([^;{}]*\))\s*;", m.group(1))]):
        problems.append("B1 %s: %s is declared outside #if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK" % (port.name, PHY))
    for d in decls:
        if d not in (PINS, PHY):
            problems.append("B2 %s: linp_board.h declares %s, which is not the board hook's" % (port.name, d))
    for stmt in code.split(";"):                                   # a variable, a type or any other declaration that is not a prototype
        st = norm(stmt)
        if st and (st + ";") not in decls:
            problems.append("B2 %s: linp_board.h declares %s;, which is not the board hook's (board facts are the application's)" % (port.name, st))
    guard = None
    for line in text.splitlines():
        d = norm(line)
        if not d.startswith("#"):
            continue
        d = re.sub(r"^#\s*", "#", d)
        m = re.match(r"#ifndef (\w+)$", d)
        if m and guard is None:
            guard = m.group(1)
            continue
        if d in ("#define %s" % guard, "#endif", "#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK"):
            continue
        problems.append("B2 %s: linp_board.h has %s: the header declares the hook and nothing else (a board fact as a macro is the application's)" % (port.name, d))
    return problems
