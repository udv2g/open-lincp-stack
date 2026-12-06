# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The layering lint of the port skeleton (docs/PORT-CONTRACT.md "Layering"), one tool for every port, configured by its portspec:

  L1  the shared sources (ports/common/engine, ports/common/hal) name no part of any port (the union of the portspecs' `part_names` and `register_names`, matched at
      the start of a name and at every `_` inside one, so LINP_S08PA_CRYSTAL and LINP_ONLY_FOR_MTIM0_SC are caught), reach no register by address (a volatile cast
      of a constant, a register-address-like constant 0x0NNNU, or a constant inside a register page a portspec lists in `register_pages`), and hold no assembler
      (asm, _asm, __asm, __asm__); the one exception is the XGATE port's own hook defaults in linp_cpu.c (the `#if LINP_ENGINE_ON_XGATE` block), as the S12 SCI
      port's lint has it;
  L2  no file of the port includes a file by a path, in quotes or in angle brackets (every #include is a base name: the build's include path decides), and the
      include path the port's INTEGRATION.md states names no other port's directory (contract P4);
  L3  the port's interrupt routines (portspec `isr`) touch no register (LINP_RD, LINP_WR, a LINP_SCI_* hook, any accessor macro or function named *_RD/*_WR or
      *_rd8/*_wr8 and the like, such as a port layer's own LINP_S08_RD, volatile, or a register by the part header's name: the port's `part_names` and
      `register_names`) and no field of a block or of the shared statics (no member access at all), and call the engine; the timer's acknowledge and the like are
      functions of the port's hardware layer;
  L4  assembler only in the files the portspec names (`asm_in`).

The per-port lints (tests/ports/s12-sci/check_layering.py, tests/ports/lpc55-flexcomm/check_layering_fc.py) keep running in their suites; this one is the rule every port
gets. Returns a list of problems."""
import glob
import os
import re

from portspec import strip_comments

ADDR = re.compile(r"\b0x0[0-9A-Fa-f]{3}U\b")
VOLATILE_CAST = re.compile(r"\(\s*volatile\s+[\w\s]*\*\s*\)\s*(0x|\()")
ASM = re.compile(r"\b(?:__asm__|__asm|_asm|asm)\b")          # GCC's spelling, and CodeWarrior's for the HCS08 and the S12 (__asm, asm)
INCLUDE = re.compile(r'\s*#\s*include\s*(?:"([^"]+)"|<([^>]+)>)')
# L3: what an interrupt routine must not do itself: reach a register (LINP_RD/LINP_WR, any LINP_SCI_* hook of the hardware layer, a volatile access), or touch a field
# of the engine's blocks or the shared statics (member access by '.' or '->' on anything, linp_glob)
ISR_TOUCH = re.compile(r"\bLINP_(?:RD|WR|SCI_\w+)\s*\(|\b\w*_(?:RD|WR|rd|wr)(?:8|16|32)?\s*\(|\bvolatile\b|\blinp_glob\b|[\w\)\]]\s*(?:->|\.)\s*[A-Za-z_]")
IDENT = re.compile(r"\b[A-Za-z_]\w*")
HEX = re.compile(r"\b0[xX]([0-9A-Fa-f]+)[uUlL]*\b")
# L2/P4: a directory of ports/ in an include-path statement of the integration guide
GUIDE_INCLUDE = re.compile(r"include (?:path|directories|directory)", re.I)
PORT_DIR = re.compile(r"ports/([A-Za-z0-9_.-]+)")
NOT_A_PORT = {"common", "shims"}


def lines_of(text):
    return enumerate(text.splitlines(), start=1)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def shared_files(root):
    out = []
    for sub in (("common", "engine", "include"), ("common", "engine", "src"), ("common", "hal")):
        out += sorted(glob.glob(os.path.join(root, "ports", *sub, "*.[ch]")))
    return out


def portspecs(root):
    import tomllib
    out = []
    for spec in sorted(glob.glob(os.path.join(root, "tests", "ports", "*", "portspec.toml"))):
        with open(spec, "rb") as fh:
            out.append(tomllib.load(fh))
    return out


def names_pattern(specs):
    """the part and register names of the given portspecs as one pattern, or None"""
    pats = ["(?:%s)" % s[k] for s in specs for k in ("part_names", "register_names") if s.get(k)]
    return re.compile("|".join(pats)) if pats else None


def all_part_names(root):
    return names_pattern(portspecs(root))


def names_in(pattern, line):
    """a part name in the line: at the start of a name, or at a `_` inside one (a port's macro, LINP_S08PA_CRYSTAL; a register name inside a name)"""
    if pattern is None:
        return None
    m = pattern.search(line)
    if m:
        return m.group(0)
    for ident in IDENT.findall(line):
        for i, ch in enumerate(ident):
            if ch == "_" and i + 1 < len(ident):
                if pattern.match(ident[i + 1:]):
                    return ident
    return None


def register_pages(root):
    """(low, high) of every register page the portspecs list (`register_pages = ["0x3000-0x30FF", ...]`)"""
    out = []
    for s in portspecs(root):
        for r in s.get("register_pages", []):
            lo, hi = (int(x, 16) for x in r.split("-"))
            out.append((lo, hi))
    return out


def in_a_page(pages, line):
    for m in HEX.finditer(line):
        if len(m.group(1)) < 4:
            continue                                         # a byte or a mask written short is not an address
        v = int(m.group(1), 16)
        if any(lo <= v <= hi for lo, hi in pages):
            return m.group(0)
    return None


def shared_problems(root):
    problems = []
    parts = all_part_names(root)
    pages = register_pages(root)
    for path in shared_files(root):
        name = os.path.relpath(path, root)
        text = strip_comments(read(path))
        if os.path.basename(path) == "linp_cpu.c":
            text = re.sub(r"#if LINP_ENGINE_ON_XGATE\n#define LINP_CMD_KICK.*?\n#endif\n", lambda m: "\n" * m.group(0).count("\n"), text, count=1, flags=re.S)
        for n, l in lines_of(text):
            if names_in(parts, l):
                problems.append("L1 %s:%d names a part: %s" % (name, n, l.strip()))
            if VOLATILE_CAST.search(l) or ASM.search(l):
                problems.append("L1 %s:%d reaches a register or the CPU outside a hardware layer: %s" % (name, n, l.strip()))
            if ADDR.search(l) or in_a_page(pages, l):
                problems.append("L1 %s:%d has a register-address-like constant: %s" % (name, n, l.strip()))
    return problems


def port_problems(port):
    problems = []
    for path in port.own_sources():
        name = os.path.relpath(path, port.root)
        text = strip_comments(read(path))
        for n, l in lines_of(text):
            m = INCLUDE.match(l)
            inc = m and (m.group(1) or m.group(2))
            if inc and ("/" in inc or "\\" in inc):
                problems.append("L2 %s:%d includes a file by a path (%s): the include path decides, and names no other port's directory" % (name, n, inc))
            if ASM.search(l) and os.path.basename(path) not in port.spec.get("asm_in", []):
                problems.append("L4 %s:%d: assembler outside %s" % (name, n, ", ".join(port.spec.get("asm_in", [])) or "a file the portspec names"))
    problems += guide_include_path(port)
    own = names_pattern([port.spec])
    isr = os.path.join(port.dir, "src", port.spec["isr"])
    text = strip_comments(read(isr))
    for n, l in lines_of(text):
        if l.lstrip().startswith("#"):
            continue
        if ISR_TOUCH.search(l) or names_in(own, l):
            problems.append("L3 %s:%d: an interrupt routine touches a register or a shared field: %s" % (port.spec["isr"], n, l.strip()))
    if "linp_engine_sci(" not in text:
        problems.append("L3 %s does not call linp_engine_sci()" % port.spec["isr"])
    return problems


def guide_include_path(port):
    """P4: the include path the port's INTEGRATION.md states (a line that says "include path" or "include directories") names no other port's directory"""
    path = os.path.join(port.dir, "INTEGRATION.md")
    if not os.path.isfile(path):
        path = os.path.join(port.top_dir, "INTEGRATION.md")  # a second build's guide may be the port's
    if not os.path.isfile(path):
        return []                                            # P1's check (manifest.py) reports the missing guide
    me = os.path.basename(port.top_dir)
    problems = []
    for n, l in lines_of(read(path)):
        if not GUIDE_INCLUDE.search(l):
            continue
        for seg in re.findall(r"`([^`]*)`", l):
            m = PORT_DIR.match(seg.strip())
            if m and m.group(1) not in NOT_A_PORT and m.group(1) != me:
                problems.append("L2 %s:%d: the include path names another port's directory (%s)" % (os.path.relpath(path, port.root), n, seg))
    return problems


def check(port):
    return shared_problems(port.root) + port_problems(port)


if __name__ == "__main__":
    import sys
    from portspec import Port
    probs = check(Port(sys.argv[1]))
    for p in probs:
        print(p)
    sys.exit(1 if probs else 0)
