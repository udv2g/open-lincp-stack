# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The manifest check (docs/PORT-CONTRACT.md "The manifest"): ports/<port>/MANIFEST.toml, schema 1 or 2.

P1 (every port): the port's directory has include/, src/, README.md, DESIGN.md and INTEGRATION.md, and its host suite tests/ports/<port>/ has the portspec and the
model directory the portspec names. A second build in a subdirectory (portspec `port_dir = "<port>/<build>"`) has its own include/, src/ and manifest; its documents
may be the port's.

Schema 1 (every manifest): `schema`, `port` (the directory), `title`; [[files]] groups with exactly `from`, `to`, `names`, `what`, every named file existing, `from`
under ports/ or tests/stubs, no two files landing on one vendored path; [external] names with a reason. Schema 2 adds, each checked:
  M1  `core` is "open" or "lite"; `cpu`, `part`, `toolchain` are strings;
  M2  `interrupt_model` is "ONE_LEVEL" or "RAISED_DOORBELL" (the build's own value is irq_model.py's check);
  M3  `switches` names only switches of the engine (ports/common/DESIGN.md section 3);
  M4  every [[toolchain_supplied]] has `name`, `role` (derivative-header, start-up, device-source: the part's register definitions as a source file, or
      runtime-library: the compiler's run-time library) and `use = "in place"`, and no file of that name is anywhere in the repository;
  M5  every [[resource]] has `kind` (uart, timer, timer-channel, clock-gate, pin-route), `instance` and `what`; one that a configuration chooses has `selected_by`
      ("MACRO=VALUE") and the port's configuration has that value (the instance is the one the config selects);
  M4  (version 1) every [[own]] has `name`, `role` (derivative-header or start-up), `path` (the file, under the port's directory and shipped by a [[files]] group)
      and `source` (the reference manual it is generated from, with its revision), and the file names that source in its text; no role is both [[own]] and
      [[toolchain_supplied]];
  M6  every [[isr]] has `vector` and `routine`, and the routine is defined in the port's sources; (version 1) a hand-kept vector list the manifest names
      (`vector_list`, a path under the port's directory) agrees with [[isr]]: a .json list ({vector: routine}) pair for pair, any other file by the routine
      names it holds (every [[isr]] routine is in it, and every name in it that starts with the routines' prefix `isr_prefix`, default "LINP_isr_", is an
      [[isr]] routine);
  M7  [board_hook] names only linp_board_lin_pins and linp_board_lin_phy, each `required` true or false (the prototypes are board_hook.py's check).
M8 for a lite-core port (the repository's vendoring check knows only the open core's tree): every file of the port's include/ and src/ is named by a
[[files]] group, and every quoted include of a shipped file is shipped, in the lite core's lite/include, or declared [external] (and then only under an #if).
Returns a list of problems."""
import os
import re
import subprocess

from portspec import strip_comments

GROUP_KEYS = {"from", "to", "names", "what"}
SWITCHES = {"LINP_DIRECT_CALL", "LINP_ROLE_SET", "LINP_ONE_INSTANCE", "LINP_COUNTERS", "LINP_HAS_BIT_ERROR", "LINP_HAS_BREAK_WINDOW", "LINP_CUT_FRAME",
            "LINP_EDGE_ACTIVITY", "LINP_NO_ID", "LINP_IRQ_MODEL"}
RESOURCE_KINDS = {"uart", "timer", "timer-channel", "clock-gate", "pin-route"}
TOOLCHAIN_ROLES = {"derivative-header", "start-up", "device-source", "runtime-library"}
OWN_ROLES = {"derivative-header", "start-up"}                  # contract version 1, M4: a port's own register header and start-up file
BOARD_HOOKS = {"linp_board_lin_pins", "linp_board_lin_phy"}


def schema1(port):
    m = port.manifest
    where = os.path.relpath(port.manifest_path, port.root)
    if m is None:
        return ["%s does not exist" % where]
    problems = []
    if m.get("schema") not in (1, 2):
        problems.append("%s: schema must be 1 or 2" % where)
    under = os.path.relpath(port.dir, os.path.join(port.root, "ports")).replace(os.sep, "/")      # "s12-sci", or "s12-sci/lite" for a second build
    if m.get("port") != under:
        problems.append("%s: port is %r, the directory under ports/ is %r" % (where, m.get("port"), under))
    if not isinstance(m.get("title"), str):
        problems.append("%s: title must be a string" % where)
    seen = {}
    for i, g in enumerate(m.get("files", []), start=1):
        if set(g) != GROUP_KEYS:
            problems.append("%s: [[files]] group %d must have exactly the keys %s" % (where, i, ", ".join(sorted(GROUP_KEYS))))
            continue
        if not (g["from"].startswith("ports/") or g["from"] == "tests/stubs"):
            problems.append("%s: [[files]] group %d: from %s is not under ports/ or tests/stubs" % (where, i, g["from"]))
        for n in g["names"]:
            src = "%s/%s" % (g["from"], n)
            dest = "%s/%s" % (g["to"], n)
            if not os.path.isfile(port.path(src)):
                problems.append("%s names %s, which does not exist" % (where, src))
            if dest in seen:
                problems.append("%s: %s and %s both land in %s" % (where, seen[dest], src, dest))
            seen[dest] = src
    if not m.get("files"):
        problems.append("%s: there must be at least one [[files]] group" % where)
    for name, why in m.get("external", {}).items():
        if not isinstance(why, str) or not why:
            problems.append("%s: [external] %s needs a reason" % (where, name))
    return problems


def tracked_names(root):
    r = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout:
        return {os.path.basename(p) for p in r.stdout.splitlines()}
    out = set()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "build")]
        out |= set(files)
    return out


def defined_routines(port):
    names = set()
    for path in port.own_sources():
        if path.endswith(".c"):
            with open(path, encoding="utf-8") as fh:
                text = strip_comments(fh.read())
            names |= set(re.findall(r"^\s*(?:interrupt\s+\w*\s*)?void\s+(\w+)\s*\(\s*void\s*\)\s*$", text, re.M))
    return names


def schema2(port):
    m = port.manifest
    if m is None or m.get("schema") != 2:
        return []
    where = os.path.relpath(port.manifest_path, port.root)
    problems = []
    if m.get("core") not in ("open", "lite"):
        problems.append("M1 %s: core is %r, not \"open\" or \"lite\"" % (where, m.get("core")))
    for k in ("cpu", "part", "toolchain"):
        if not isinstance(m.get(k), str) or not m.get(k):
            problems.append("M1 %s: %s must be a string" % (where, k))
    if m.get("interrupt_model") not in ("ONE_LEVEL", "RAISED_DOORBELL"):
        problems.append("M2 %s: interrupt_model is %r, not \"ONE_LEVEL\" or \"RAISED_DOORBELL\"" % (where, m.get("interrupt_model")))
    for k in m.get("switches", {}):
        if k not in SWITCHES:
            problems.append("M3 %s: switches names %s, which is not a switch of the engine" % (where, k))
    names = tracked_names(port.root)
    for t in m.get("toolchain_supplied", []):
        if t.get("role") not in TOOLCHAIN_ROLES or t.get("use") != "in place" or not t.get("name"):
            problems.append("M4 %s: [[toolchain_supplied]] %r needs name, role (%s) and use = \"in place\"" % (where, t.get("name"), ", ".join(sorted(TOOLCHAIN_ROLES))))
        elif os.path.basename(t["name"]) in names:
            problems.append("M4 %s: %s is supplied by the toolchain and used in place, but a file of that name is in the repository" % (where, t["name"]))
    macros = None
    for r in m.get("resource", []):
        if r.get("kind") not in RESOURCE_KINDS or not r.get("instance") or not r.get("what") or ("selected_by" in r and "=" not in str(r["selected_by"])):
            problems.append("M5 %s: [[resource]] %r needs kind (%s), instance, what, and selected_by = \"MACRO=VALUE\" unless the port fixes the instance" % (
                where, r.get("instance"), ", ".join(sorted(RESOURCE_KINDS))))
            continue
        if "selected_by" not in r:
            continue                                         # an instance the port fixes (no configuration chooses it)
        if macros is None:
            try:
                macros = port.macros(port.spec["engine_unit"])
            except (OSError, RuntimeError) as exc:
                problems.append("M5 %s: the configuration cannot be read to check [[resource]] selections: %s" % (where, str(exc)[:300]))
                break
        name, value = r["selected_by"].split("=", 1)
        from portspec import resolve
        got = resolve(macros, name) if name in macros else None
        if got is None or re.sub(r"[()\s]|[uUlL]+\b", "", got) != re.sub(r"[()\s]|[uUlL]+\b", "", value):
            problems.append("M5 %s: [[resource]] %s is selected by %s, but the port's configuration gives %s" % (where, r["instance"], r["selected_by"], got))
    problems += own_files(port, where)
    routines = defined_routines(port)
    for i in m.get("isr", []):
        if not i.get("vector") or not i.get("routine"):
            problems.append("M6 %s: [[isr]] needs vector and routine" % where)
        elif i["routine"] not in routines:
            problems.append("M6 %s: [[isr]] routine %s is not defined in the port's sources" % (where, i["routine"]))
    problems += vector_list(port, where)
    for k, v in m.get("board_hook", {}).items():
        if k not in BOARD_HOOKS or not isinstance(v, dict) or not isinstance(v.get("required"), bool):
            problems.append("M7 %s: [board_hook] %s: only %s, each with required = true or false" % (where, k, " and ".join(sorted(BOARD_HOOKS))))
    return problems


def own_files(port, where):
    """M4, contract version 1: a port's own register header and start-up file (generated from the reference manual only)"""
    m = port.manifest
    problems = []
    shipped = set()
    for g in m.get("files", []):
        if set(g) == GROUP_KEYS:
            shipped |= {"%s/%s" % (g["from"], n) for n in g["names"]}
    supplied = {t.get("role") for t in m.get("toolchain_supplied", [])}
    top = os.path.relpath(port.top_dir, port.root).replace(os.sep, "/")
    for o in m.get("own", []):
        name, path, source = o.get("name"), o.get("path"), o.get("source")
        if o.get("role") not in OWN_ROLES or not name or not path or not source:
            problems.append("M4 %s: [[own]] %r needs name, role (%s), path and source (the reference manual and its revision)" % (where, name, ", ".join(sorted(OWN_ROLES))))
            continue
        if o["role"] in supplied:
            problems.append("M4 %s: the %s is both the port's own (%s) and toolchain-supplied: a build has one" % (where, o["role"], name))
        if os.path.basename(path) != name:
            problems.append("M4 %s: [[own]] %s: its path %s does not end in that name" % (where, name, path))
        if not (path + "/").startswith(top + "/"):
            problems.append("M4 %s: [[own]] %s: %s is not under the port's directory %s" % (where, name, path, top))
        if not os.path.isfile(port.path(path)):
            problems.append("M4 %s: [[own]] %s: %s does not exist" % (where, name, path))
            continue
        if path not in shipped:
            problems.append("M4 %s: [[own]] %s: %s is not named by a [[files]] group, so the vendoring would not carry it" % (where, name, path))
        with open(port.path(path), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        if source not in text:
            problems.append("M4 %s: [[own]] %s does not name its source %r in its text" % (where, path, source))
    return problems


def list_names(text, prefix):
    return set(re.findall(r"\b%s\w*" % re.escape(prefix), text)) if prefix else set()


def vector_list(port, where):
    """M6, contract version 1: a hand-kept vector list is checked against [[isr]], not copied from it"""
    import json
    m = port.manifest
    rel = m.get("vector_list")
    if rel is None:
        return []
    top = os.path.relpath(port.top_dir, port.root).replace(os.sep, "/")
    if not isinstance(rel, str) or not (rel + "/").startswith(top + "/") or not os.path.isfile(port.path(rel)):
        return ["M6 %s: vector_list %r is not a file under the port's directory %s" % (where, rel, top)]
    isr = {i.get("vector"): i.get("routine") for i in m.get("isr", [])}
    want = set(isr.values())
    with open(port.path(rel), encoding="utf-8") as fh:
        text = fh.read()
    problems = []
    if rel.endswith(".json"):
        try:
            got = json.loads(text)
        except ValueError as exc:
            return ["M6 %s: vector_list %s is not JSON: %s" % (where, rel, exc)]
        if not isinstance(got, dict):
            return ["M6 %s: vector_list %s must be one object {vector: routine}" % (where, rel)]
        for v in sorted(set(isr) | set(got)):
            if isr.get(v) != got.get(v):
                problems.append("M6 %s: vector %s is %s in [[isr]] and %s in %s" % (where, v, isr.get(v), got.get(v), rel))
        return problems
    prefix = m.get("isr_prefix", "LINP_isr_")
    names = list_names(text, prefix)
    for r in sorted(want - names):
        problems.append("M6 %s: [[isr]] routine %s is not in the vector list %s" % (where, r, rel))
    for r in sorted(names - want):
        problems.append("M6 %s: the vector list %s names %s, which is not an [[isr]] routine" % (where, rel, r))
    return problems


def layout(port):
    """P1: the files every port has"""
    problems = []
    rel = os.path.relpath(port.dir, port.root)
    for sub in ("include", "src"):
        if not os.path.isdir(os.path.join(port.dir, sub)):
            problems.append("P1 %s has no %s/" % (rel, sub))
    for doc in ("README.md", "DESIGN.md", "INTEGRATION.md"):
        if not (os.path.isfile(os.path.join(port.dir, doc)) or os.path.isfile(os.path.join(port.top_dir, doc))):
            problems.append("P1 %s has no %s" % (rel, doc))          # a second build in a subdirectory may keep its documents in the port's
    model = port.spec.get("model")
    if not model or not os.path.isdir(port.path(model)):
        problems.append("P1 %s: the portspec's model directory %r does not exist" % (os.path.relpath(port.spec_path, port.root), model))
    return problems


QUOTED = re.compile(r'^\s*#\s*include\s*"([^"]+)"')


def quoted_includes(text):
    """[(line, name, #if depth)] of the quoted includes of a C file. A header's include guard (its first directive `#ifndef X`, then `#define X`) is not
    counted: an include inside the guard only is an unconditional include"""
    lines = strip_comments(text).splitlines()
    directives = [(n, l.strip()) for n, l in enumerate(lines, start=1) if l.strip().startswith("#")]
    guard = None
    if len(directives) >= 2:
        g = re.match(r"#\s*ifndef\s+(\w+)\s*$", directives[0][1])
        if g and re.match(r"#\s*define\s+%s\s*$" % re.escape(g.group(1)), directives[1][1]):
            guard = directives[0][0]
    out, stack = [], []
    for n, line in enumerate(lines, start=1):
        d = line.strip()
        if re.match(r"#\s*if", d):
            stack.append(n != guard)
        elif re.match(r"#\s*endif", d):
            if stack:
                stack.pop()
        m = QUOTED.match(line)
        if m:
            out.append((n, m.group(1), sum(stack)))
    return out


def lite_vendoring(port):
    """M8 for a lite-core port"""
    m = port.manifest
    if m is None or port.get("core") != "lite":
        return []
    where = os.path.relpath(port.manifest_path, port.root)
    shipped = {}
    for g in m.get("files", []):
        if set(g) == GROUP_KEYS:
            for n in g["names"]:
                shipped["%s/%s" % (g["from"], n)] = n
    problems = []
    rel = os.path.relpath(port.dir, port.root)
    for sub in ("include", "src"):
        d = os.path.join(port.dir, sub)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not n.startswith(".") and "%s/%s/%s" % (rel, sub, n) not in shipped:
                problems.append("M8 %s/%s/%s is not named by %s" % (rel, sub, n, where))
    lite_inc = os.path.join(port.root, "lite", "include")
    provided = set(shipped.values()) | (set(os.listdir(lite_inc)) if os.path.isdir(lite_inc) else set())
    external = m.get("external", {})
    for src in sorted(shipped):
        path = port.path(src)
        if not (src.endswith((".c", ".h")) and os.path.isfile(path)):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for line, name, depth in quoted_includes(text):
            if name in external:
                if depth < 1:
                    problems.append('M8 %s:%d includes "%s", which is not shipped (%s), outside an #if' % (src, line, name, external[name]))
            elif name not in provided:
                problems.append('M8 %s:%d includes "%s", which %s does not ship, the lite core does not have, and [external] does not declare' % (src, line, name, where))
    return problems


def check(port):
    return layout(port) + schema1(port) + schema2(port) + lite_vendoring(port)
