#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Lint of the linker map of an S12X build with the port (ports/s12x-xgate/): what the compilers cannot see because it is decided at link time.

    python3 tests/ports/s12x-xgate/port_map_lint.py MAP [MAP ...]       exit status 0 = clean, 1 = a problem, 2 = unreadable

What it checks, from the SmartLinker's map (the OBJECT-ALLOCATION and USES lines):
  * every shared block of the port (`linp_glob`, `linp_sci0`, `linp_sci1`, `linp_sci2`, whichever the build has) is at an EVEN address. The XGATE's word loads and stores (LDW,
    STW) need A[0] = 0 and a misaligned one is an access error that the MMC signals to the XGATE (reference manual chapter 10.8.1 and 3.4.3.1); the HC12 compiler packs
    objects, so the address of a block is what the linker's parameter file makes it. In an application that is `ALIGN 2[1:1]` on the RAM regions of its linker parameter file
    (objects larger than one byte are word-aligned); this lint is how a change in that file, or in the order of the application's own objects, is noticed before the XGATE stops;
  * they are in the section the XGATE can reach, `SHARED_NEAR_DATA` (RAM at CPU address + 0xC000), and their sizes are the ones of linp_shared.h for the build (the layout check
    the compilers make, seen once more in the image);
  * no XGATE function of the port (`__X_...`) uses anything that is not an XGATE function of the port or one of its shared blocks: a library routine (a multiply, a divide, a
    block copy) is a reference the XGATE image cannot satisfy.
Every address of the builds measured so far was even (0x2996, 0x29FA, 0x2B1C; 0x2A6E): that is the baseline this lint holds on to.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

OBJ_LINE = re.compile(r"^\s+(\w+)\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+(\d+)\s+(\d+)\s+(\S+)\s*$")
BLOCKS = ("linp_glob", "linp_sci0", "linp_sci1", "linp_sci2")


def expected_sizes(overrides=None):
    """sizes of the blocks from linp_shared.h and linp_config.h of this checkout (None when they cannot be derived); `overrides` = {"LINP_TRACE_DEPTH": 0, ...} for a build that sets them"""
    try:
        with open(os.path.join(ROOT, "ports", "common", "engine", "include", "linp_config.h"), encoding="utf-8") as fh:
            cfg = fh.read()
        cmd = int(re.search(r"#define LINP_CMD_DEPTH (\d+)U", cfg).group(1))
        evt = int(re.search(r"#define LINP_EVT_DEPTH (\d+)U", cfg).group(1))
        trace = int(re.search(r"#define LINP_TRACE_DEPTH (\d+)U", cfg).group(1))
        cmd = int((overrides or {}).get("LINP_CMD_DEPTH", cmd))
        evt = int((overrides or {}).get("LINP_EVT_DEPTH", evt))
        trace = int((overrides or {}).get("LINP_TRACE_DEPTH", trace))
        with open(os.path.join(ROOT, "ports", "common", "engine", "include", "linp_shared.h"), encoding="utf-8") as fh:
            shared = fh.read()
        inst_base = int(re.search(r"LINP_CHECK_SIZE\(inst, linp_inst_t, (\d+)U \+ 12U", shared).group(1))
        glob_base = int(re.search(r"LINP_CHECK_SIZE\(glob, linp_glob_t, (\d+)U \+ 6U", shared).group(1))
    except (OSError, AttributeError, ValueError):
        return None
    return {"inst": inst_base + 12 * cmd + 14 * evt, "glob": glob_base + 6 * trace}


def uses_problems(text):
    """the references of the XGATE functions the port's entry points reach (the firmware's own XGATE code, `SCI4_XGATE_ISR` and the like, is its business)"""
    problems = []
    uses = {}
    where = {}
    for n, line in enumerate(text.splitlines(), start=1):
        m = re.match(r"^(__X_\w+)\s+USES\s+(.*)$", line)
        if m:
            uses[m.group(1)] = m.group(2).split()
            where[m.group(1)] = n
    port = set(f for f in uses if re.match(r"^__X_(linp_engine_|LINP_xg_)", f))
    todo = list(port)
    while todo:
        f = todo.pop()
        for name in uses.get(f, ()):
            if name.startswith("__X_") and name in uses and name not in port:
                port.add(name)
                todo.append(name)
    for f in sorted(port):
        for name in uses[f]:
            if not (name.startswith("__X_") or name.startswith("linp_")):
                problems.append("line %d: %s uses %s, which is neither an XGATE function of the port nor one of its shared blocks (a library routine?)" % (where[f], f, name))
    return problems


def lint(text, sizes=None, cpu_engine=False):
    """problems of one map's text. With `cpu_engine` (ports/s12-sci: the byte engine runs on the CPU) there is no XGATE: the blocks have no alignment rule and no section, only their sizes
    are checked (the layout the compilers checked once more in the image) and no XGATE function of the port may exist."""
    problems = []
    found = {}
    in_alloc = False
    for line in text.splitlines():
        if line.startswith("OBJECT-ALLOCATION SECTION"):
            in_alloc = True
            continue
        if in_alloc and re.match(r"^[A-Z][A-Z-]+ SECTION", line):
            in_alloc = False
        m = OBJ_LINE.match(line)
        if in_alloc and m and m.group(1) in BLOCKS:
            found[m.group(1)] = (int(m.group(2), 16), int(m.group(4)), m.group(6))
    if "linp_glob" not in found:
        problems.append("the map names no linp_glob: it is not a map of an image with the port")
    for name, (addr, size, section) in sorted(found.items()):
        if cpu_engine:
            pass
        elif addr % 2:
            problems.append("%s is at the odd address 0x%04X: the XGATE's first word access to it is an access error (ALIGN 2[1:1] missing in the parameter file, or an object of its own in the way)" % (name, addr))
        if not cpu_engine and section != "SHARED_NEAR_DATA":
            problems.append("%s is in section %s, not SHARED_NEAR_DATA: the XGATE reaches it at CPU address + 0xC000 only if it is in unpaged RAM" % (name, section))
        if sizes:
            want = sizes["glob"] if name == "linp_glob" else sizes["inst"]
            if size != want:
                problems.append("%s is %d bytes, linp_shared.h gives %d: the layout of the CPU compiler's view and of this checkout differ" % (name, size, want))
    if cpu_engine:
        problems.extend("line %d: %s: an XGATE function of the port in a CPU-engine image" % (n, line.split()[0]) for n, line in enumerate(text.splitlines(), start=1)
                        if re.match(r"^__X_(linp_engine_|LINP_xg_)\w+\s+USES", line))
    else:
        problems.extend(uses_problems(text))
    return problems


def lint_file(path, cpu_engine=False, overrides=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        return ["cannot read %s: %s" % (path, exc)]
    return ["%s: %s" % (os.path.basename(os.path.dirname(path)) or path, p) for p in lint(text, expected_sizes(overrides), cpu_engine)]


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    bad = 0
    for path in argv:
        problems = lint_file(path)
        for p in problems:
            print("map lint: " + p)
        print("map lint: %s: %d problem(s)" % (path, len(problems)))
        bad += len(problems)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
