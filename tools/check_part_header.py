#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The part-header check: a port's own part tables (written from the reference manual, the host models' facts) against the part header of the
toolchain or SDK that a target build includes, read where it is installed.

    python3 -I tools/check_part_header.py PORT --header FILE [--header FILE ...] [--map FILE] [--facts FILE] [--json FILE] [--names FILE]

PORT is a directory of ports/; its facts are tools/part_header/PORT.toml (or --facts). FILE is the part header (`-` reads it from standard input, so
it can be streamed from a build host without a copy). Every fact is one value of our tables, an expression of the port's own macros that the host
compiler evaluates in the port's host configuration (the portspec's defines and the vendored tree), and the name the header gives it:

  address   the address of a register: the header's placement of the object that NAME is defined on (`extern volatile T _OBJ @...;` and
            `#define NAME _OBJ.Byte`), plus `offset` for a byte of a 16-bit object (big-endian, as the reference manual's map gives it)
  mask      a bit: `#define NAME value`
  vector    an interrupt: `#define VectorNumber_NAME n`, through `transform` (an expression of n, e.g. "0x7F - n" for an XGATE channel)
  define    an SDK value: `#define NAME (value)` or an enumerator `NAME = value,` (a base address, an interrupt number)

Facts may name a build (`build = "sci0"`, defined in [builds] as extra defines, and `!NAME` for a portspec define it drops: a value our tables give only
in that configuration). With --map (a SmartLinker map of a target build that links the part's device source), each register object's address is the one the
link placed (its `.abs_section_<address>`), and a register object of an address fact that the map does not list fails: the check then shows the build's
own placement, not only the header's text. A fact whose header
name the header does not have fails unless it says `optional = true` (an instance only some parts have). The facts also carry
the reference manual's name (`rm`); every fact whose `rm` and header name differ is listed as a naming difference (instance numbering, suffixes):
--names writes that list. Exit status 0 when every fact agrees, 1 when one does not, 2 when the port, the facts or a header cannot be read."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (COMMON, os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

KINDS = ("address", "mask", "vector", "define")
NUM = r"(0[xX][0-9A-Fa-f]+|\d+)[uUlL]*"
PLACE = re.compile(r"^\s*extern\s+(?:volatile\s+)?\w+(?:\s+\w+)*?\s+(_\w+)\s*@\s*\(?\s*(?:(\w+)\s*\+\s*)?" + NUM + r"\s*\)?\s*;", re.M)
DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+(.+?)[ \t]*$", re.M)
ENUM = re.compile(r"^\s*(\w+)\s*=\s*(-?\s*(?:0[xX][0-9A-Fa-f]+|\d+)[uUlL]*)\s*,?", re.M)


class Unreadable(Exception):
    pass


def num(text):
    m = re.fullmatch(r"\(?\s*" + NUM + r"\s*\)?", text.strip())
    return int(m.group(1), 0) if m else None


def header_tables(texts):
    """{object: address}, {name: define body}, {enumerator: value} of the header text(s)"""
    objects, defines, enums = {}, {}, {}
    for text in texts:
        text = re.sub(r"/\*.*?\*/|//[^\n]*", " ", text.replace("\r", ""), flags=re.S)
        for name, body in DEFINE.findall(text):
            defines.setdefault(name, body)
        for obj, base, addr in PLACE.findall(text):
            b = 0
            if base:
                b = num(defines.get(base, "")) if base in defines else None
                if b is None:
                    continue
            objects[obj] = b + int(addr, 0)
        for name, value in ENUM.findall(text):
            v = num(value.replace(" ", "").lstrip("-"))
            if v is not None:
                enums[name] = -v if value.strip().startswith("-") else v
    return objects, defines, enums


MAP_OBJECT = re.compile(r"(?m)^\s+(_\w+)\s+([0-9A-Fa-f]+)\s+\d+\s+\d+\s+\d+\s+\.abs_section_[0-9A-Fa-f]+\s*$")


def map_objects(text):
    """{object: address} of the register objects a SmartLinker map places (OBJECT-ALLOCATION, sections .abs_section_<address>)"""
    out = {}
    for obj, addr in MAP_OBJECT.findall(text.replace("\r", "")):
        out.setdefault(obj, int(addr, 16))
    return out


def header_value(fact, tables):
    """the header's value of a fact, or None when the header does not have the name; raises Unreadable when it has it in a form this reader does not know"""
    objects, defines, enums = tables
    name = fact["header"]
    kind = fact["kind"]
    if kind == "address":
        if "_" + name in objects and name not in defines:
            return objects["_" + name] + fact.get("offset", 0)
        body = defines.get(name)
        if body is None:
            return objects.get("_" + name)
        m = re.match(r"(_\w+)(?:\.\w+)*$", body)
        if not m or m.group(1) not in objects:
            raise Unreadable("%s is defined as %s, which is not a placed object of the header" % (name, body))
        return objects[m.group(1)] + fact.get("offset", 0)
    if kind == "mask":
        body = defines.get(name)
        if body is None:
            return None
        v = num(body)
        if v is None:
            raise Unreadable("%s is %s, not a number" % (name, body))
        return v
    if kind == "vector":
        body = defines.get("VectorNumber_" + name)
        if body is None:
            return None
        n = num(body)
        if n is None:
            raise Unreadable("VectorNumber_%s is %s, not a number" % (name, body))
        return arith(fact.get("transform", "n"), n)
    if kind == "define":
        if name in defines:
            v = num(re.sub(r"\(\s*\w+\s*\*\s*\)", "", defines[name]))
            if v is None:
                raise Unreadable("%s is %s, not a number" % (name, defines[name]))
            return v
        return enums.get(name)
    raise Unreadable("unknown kind %r" % kind)


def arith(expr, n):
    """an integer expression of n: digits, n, + - * ( ) and hex"""
    if not re.fullmatch(r"[\sn0-9a-fA-FxX+\-*()]+", expr):
        raise Unreadable("transform %r is not a plain expression of n" % expr)
    return int(eval(expr, {"__builtins__": {}}, {"n": n}))          # noqa: S307  (checked above: digits, n and + - * ( ) only)


def our_values(port, facts, defines, unit=None, undefines=()):
    """{index: value} of every fact's `ours`, evaluated by the host compiler in the port's host configuration (the macros at the end of `unit`, by default
    the portspec's engine unit)"""
    import portspec
    cc = portspec.cc()
    if not cc:
        raise Unreadable("no host C compiler")
    unit = unit or port.spec["engine_unit"]
    defines = [x for x in defines if x.split("=")[0] not in undefines]
    with tempfile.TemporaryDirectory() as d:
        tree = port.vendor(os.path.join(d, "tree"))
        incs = ["-I" + os.path.join(tree, "port", "include"), "-I" + os.path.join(tree, "port", "src"), "-I" + port.path(port.spec["model"])]
        import support
        extra = []
        if port.get("core") == "lite":
            incs += ["-I" + os.path.join(port.root, "lite", "include"), "-I" + support.STUBS]
        else:                                                     # a unit of the CPU side includes the core and its configuration: a bench configuration
            gen = os.path.join(d, "gen")
            support.generate_into(support.BUS_LDF, os.path.join(support.FIXTURES, "bench_dualcmd.toml"), gen)
            core = support.core_copy(os.path.join(d, "core"), patches=True)
            incs += ["-I" + gen] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport")] + ["-I" + support.STUBS]
            extra = list(support.patch_macros())
        r = subprocess.run([cc, "-dM", "-E"] + ["-D" + x for x in defines] + extra + incs + [os.path.join(tree, "port", "src", unit)], capture_output=True, text=True)
        if r.returncode != 0:
            raise Unreadable("%s does not preprocess on the host: %s" % (unit, r.stderr[:600]))
        macros = "\n".join(l for l in r.stdout.splitlines() if re.match(r"#define (?!__)\w", l) and not re.match(r"#define (?:linp_|lin_)[a-z]", l))
        prog = os.path.join(d, "facts.c")
        with open(prog, "w") as fh:
            fh.write("#include <stdio.h>\n" + macros + "\n#define linp_u8 unsigned char\n#define linp_u16 unsigned short\n#define linp_u32 unsigned long\n"
                     "int main(void)\n{\n")
            for i, f in enumerate(facts):
                fh.write('    printf("%%d %%llu\\n", %d, (unsigned long long)(%s));\n' % (i, f["ours"]))
            fh.write("    return 0;\n}\n")
        exe = os.path.join(d, "facts")
        r = subprocess.run([cc, "-std=c99", "-w", prog, "-o", exe], capture_output=True, text=True)
        if r.returncode != 0:
            raise Unreadable("our facts do not evaluate: " + r.stderr[:1200])
        out = subprocess.run([exe], capture_output=True, text=True).stdout
    return {int(a): int(b) for a, b in (l.split() for l in out.splitlines())}


def naming(rm, header):
    """how the header's name differs from the reference manual's: [] when they are the same, else a list of "suffix _MASK" (_BASE, _IRQn), "instance number",
    "separator" (an underscore the other has not) or "other" (a different name)"""
    h, out = header, []
    r = re.sub(r"\s+", "_", rm.strip())
    for suffix in ("_MASK", "_BASE", "_IRQn"):
        if h.endswith(suffix) and not r.endswith(suffix):
            h, out = h[:-len(suffix)], ["suffix %s" % suffix]
            break
    if h == r:
        return out
    flat = lambda x: x.replace("_", "")  # noqa: E731
    hd = re.sub(r"(?<=[A-Za-z])\d+(?=[A-Z_]|$)", "", h, count=1)
    if hd != h and flat(hd) == flat(r):
        return out + ["instance number"] + ([] if hd == r else ["separator"])
    if flat(h) == flat(r):
        return out + ["separator"]
    return out + ["other"]


def check(port_name, header_texts, facts_path=None, root=ROOT, map_text=None):
    """(rows, problems): one row per fact {kind, ours, rm, header, our value, header value, result}"""
    import portspec
    port = portspec.Port(port_name, root=root)
    facts_path = facts_path or os.path.join(root, "tools", "part_header", port_name + ".toml")
    with open(facts_path, "rb") as fh:
        spec = tomllib.load(fh)
    facts = spec.get("fact", [])
    for f in facts:
        if f.get("kind") not in KINDS or not f.get("ours") or not f.get("header"):
            raise Unreadable("%s: every [[fact]] needs kind (%s), ours and header: %r" % (facts_path, ", ".join(KINDS), f))
    ours = {}
    builds = spec.get("builds", {})
    for build in sorted({f.get("build", "") for f in facts}):
        idx = [i for i, f in enumerate(facts) if f.get("build", "") == build]
        if build and build not in builds:
            raise Unreadable("%s: a fact names the build %r, which [builds] does not define" % (facts_path, build))
        bdefs = [d for d in builds.get(build, []) if not d.startswith("!")]
        bundef = [d[1:] for d in builds.get(build, []) if d.startswith("!")]
        final = {}
        for d in port.spec.get("defines", []) + spec.get("defines", []) + bdefs:
            final[d.split("=")[0]] = d                               # a later define of a name replaces the earlier one
        for u in spec.get("undefines", []) + bundef:
            final.pop(u, None)
        vals = our_values(port, [facts[i] for i in idx], list(final.values()), spec.get("unit"))
        ours.update({idx[k]: v for k, v in vals.items()})
    tables = header_tables(header_texts)
    if map_text is not None:
        placed = map_objects(map_text)
        if not placed:
            raise Unreadable("the map lists no register object (.abs_section_<address>): does the build link the part's device source?")
        tables = (placed, tables[1], tables[2])           # the addresses the link placed; the names and bits stay the header's
    rows, problems = [], []
    for i, f in enumerate(facts):
        row = {"kind": f["kind"], "ours": f["ours"], "rm": f.get("rm", ""), "header": f["header"], "our_value": ours.get(i)}
        try:
            hv = header_value(f, tables)
        except Unreadable as exc:
            row.update(header_value=None, result="unreadable")
            problems.append("%s %s: %s" % (f["kind"], f["header"], exc))
            rows.append(row)
            continue
        row["header_value"] = hv
        if hv is None:
            row["result"] = "not in the header" + (" (optional)" if f.get("optional") else "")
            if not f.get("optional"):
                problems.append("%s %s: our %s is 0x%X, and the header has no %s" % (f["kind"], f["header"], f["ours"], ours.get(i, 0), f["header"]))
        elif hv != ours.get(i):
            row["result"] = "DISAGREE"
            problems.append("%s %s: ours (%s) is 0x%X, the header's is 0x%X" % (f["kind"], f["header"], f["ours"], ours.get(i, 0), hv))
        else:
            row["result"] = "agree"
        rows.append(row)
    return rows, problems


def names_list(rows):
    out = []
    for r in rows:
        how = naming(r["rm"], r["header"]) if r["rm"] else []
        if how:
            out.append(dict(r, how=", ".join(how)))
    return out


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("port")
    ap.add_argument("--header", action="append", required=True)
    ap.add_argument("--facts")
    ap.add_argument("--map", help="a SmartLinker map of a target build: the register objects' addresses are the link's")
    ap.add_argument("--json")
    ap.add_argument("--names", help="write the naming differences (reference manual against header) to this file, one per line")
    a = ap.parse_args(argv)
    texts = []
    try:
        for h in a.header:
            if h == "-":
                texts.append(sys.stdin.read())
            else:
                with open(h, encoding="latin-1") as fh:
                    texts.append(fh.read())
        map_text = None
        if a.map:
            with open(a.map, encoding="latin-1") as fh:
                map_text = fh.read()
        rows, problems = check(a.port, texts, a.facts, map_text=map_text)
    except (OSError, KeyError, Unreadable, tomllib.TOMLDecodeError) as exc:
        print("check_part_header: %s" % exc, file=sys.stderr)
        return 2
    for r in rows:
        hv = r.get("header_value")
        print("%-7s %-26s %-18s ours 0x%04X  header %-8s %s" % (r["kind"], r["header"], r["rm"], r["our_value"] or 0,
                                                              ("0x%04X" % hv) if hv is not None else "-", r["result"]))
    for p in problems:
        print("PROBLEM " + p)
    diffs = names_list(rows)
    print("%d fact(s): %d agree, %d problem(s); %d naming difference(s) between the reference manual and the header" % (
        len(rows), sum(1 for r in rows if r["result"] == "agree"), len(problems), len(diffs)))
    counts = {}
    for r in diffs:
        counts[r["how"]] = counts.get(r["how"], 0) + 1
    for how, n in sorted(counts.items()):
        print("  naming: %-40s %d" % (how, n))
    if a.names:
        with open(a.names, "w") as fh:
            fh.write("# kind\treference manual\theader\thow they differ\tvalue\n")
            for r in diffs:
                fh.write("%s\t%s\t%s\t%s\t0x%X\n" % (r["kind"], r["rm"], r["header"], r["how"], r["our_value"] or 0))
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"port": a.port, "rows": rows, "problems": problems, "naming_differences": counts, "result": "fail" if problems else "pass"}, fh, indent=2)
            fh.write("\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
