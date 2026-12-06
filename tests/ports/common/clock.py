# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The start-up clock check (docs/PORT-CONTRACT.md "The start-up clock and trim", version 1): the manifest's [clock] table, schema 2.

  K1  [clock] has `constant` (the build constant the baud divisor and the tick come from), `default` ("none", or the value the port gives it when the application
      does not), `set_by` and `tolerance`;
  K2  `set_by` is "application": the application sets up the clock source and its trim before the LIN interface's init, and the port takes the bus clock as a
      build constant;
  K3  the constant is in force in the port's engine unit (the portspec's host build), and LINP_BUS_HZ, which the divisor is computed from, has its value;
  K4  `default` is the truth: with the constant taken out of the portspec's defines, "none" stops the build with a message that names it, and a value is the
      value the port's configuration gives;
  K5  `tolerance` names where the port states its baud tolerance (LP-2.1, 1.5 %) with its clock source and temperature range ("<document> section <n>", a
      document of the port's directory): that section exists and gives a percentage and a temperature in °C.
A port written before version 1 (its manifest in PRE_V1) keeps a default clock (K4) and may give tolerance "not stated" (K5, a warning, never a pass); any other
port gives default "none" and states its tolerance, or fails.
Returns a list of problems; a problem that starts with "warning:" is reported and does not fail the check."""
import os
import re

from portspec import resolve

KEYS = ("constant", "default", "set_by", "tolerance")

# the manifests of the builds written before contract version 1, which K4 and K5 name: their default clock and their "not stated" tolerance are allowed (K5 a
# warning). The list only shrinks: a port leaves it in the change that removes its default and states its tolerance.
PRE_V1 = frozenset((
    "ports/s12x-xgate/MANIFEST.toml",
    "ports/s12-sci/MANIFEST.toml",
    "ports/lpc55-flexcomm/MANIFEST.toml",
))


def norm(v):
    return re.sub(r"[()\s]|[uUlL]+\b", "", str(v))


def section_text(path, number):
    """the text of the section `number` ("3.1") of a Markdown document: from its heading to the next heading of the same or a higher level"""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    start, level = None, None
    for i, line in enumerate(lines):
        h = re.match(r"(#+)\s+%s\.?\s" % re.escape(number), line)
        if start is None and h:
            start, level = i, len(h.group(1))
        elif start is not None and re.match(r"#{1,%d}\s" % level, line):
            return "\n".join(lines[start:i])
    return "\n".join(lines[start:]) if start is not None else None


def check(port):
    m = port.manifest
    if m is None or m.get("schema") != 2:
        return []
    where = os.path.relpath(port.manifest_path, port.root)
    pre_v1 = where.replace(os.sep, "/") in PRE_V1
    c = m.get("clock")
    if not isinstance(c, dict) or any(not isinstance(c.get(k), str) or not c.get(k) for k in KEYS):
        return ["K1 %s: [clock] needs %s (strings)" % (where, ", ".join(KEYS))]
    problems = []
    if c["set_by"] != "application":
        problems.append("K2 %s: [clock] set_by is %r: in contract version 1 the application owns the clock source and its trim" % (where, c["set_by"]))
    unit = port.spec.get("engine_unit")
    name = c["constant"]
    try:
        macros = port.macros(unit)
    except (OSError, RuntimeError) as exc:
        return problems + ["K3 %s: the engine unit %s cannot be preprocessed: %s" % (where, unit, str(exc)[:300])]
    if name not in macros:
        problems.append("K3 %s: the clock constant %s is not defined in the port's engine unit %s" % (where, name, unit))
    elif "LINP_BUS_HZ" not in macros or norm(resolve(macros, "LINP_BUS_HZ")) != norm(resolve(macros, name)):
        problems.append("K3 %s: LINP_BUS_HZ (%s) is not the clock constant %s (%s)" % (where, macros.get("LINP_BUS_HZ"), name, resolve(macros, name)))
    undef = [name, "LINP_BUS_HZ"]
    try:
        bare = port.macros(unit, undef=undef)
        got = norm(resolve(bare, name)) if name in bare else None
        if c["default"] == "none":
            problems.append("K4 %s: [clock] default is \"none\", but the build without %s compiles (%s = %s)" % (where, name, name, got))
        elif got != norm(c["default"]):
            problems.append("K4 %s: [clock] default is %s, but the port's configuration gives %s" % (where, c["default"], got))
        elif not pre_v1:
            problems.append("K4 %s: the build without %s compiles (%s = %s): a port written against contract version 1 gives no default clock (default "
                            "\"none\", the build stops with a message that names the constant)" % (where, name, name, got))
    except RuntimeError as exc:
        if c["default"] != "none":
            problems.append("K4 %s: [clock] default is %s, but the build without %s stops: %s" % (where, c["default"], name, str(exc)[:200]))
        elif name not in str(exc):
            problems.append("K4 %s: the build without %s stops, but its message does not name it: %s" % (where, name, str(exc)[:200]))
    tol = c["tolerance"]
    if tol == "not stated" and not pre_v1:
        problems.append("K5 %s: [clock] tolerance is not stated: a port written against contract version 1 states its baud tolerance with its clock source "
                        "and temperature range" % where)
    elif tol == "not stated":
        problems.append("warning: K5 %s: [clock] tolerance is not stated: the port does not yet state its baud tolerance with its clock source and temperature "
                        "range (a warning in contract version 1)" % where)
    else:
        t = re.match(r"(\S+)\s+section\s+([\d.]+)$", tol)
        doc = t and next((p for p in (os.path.join(port.dir, t.group(1)), os.path.join(port.top_dir, t.group(1))) if os.path.isfile(p)), None)
        text = section_text(doc, t.group(2)) if doc else None
        if text is None:
            problems.append("K5 %s: [clock] tolerance %r is not \"<document> section <n>\" of a document of the port that has that section" % (where, tol))
        elif not re.search(r"\d\s?%", text) or not re.search(r"\d\s?°C", text):
            problems.append("K5 %s: %s gives no percentage or no temperature in °C: the baud tolerance with its clock source and temperature range" % (where, tol))
    return problems
