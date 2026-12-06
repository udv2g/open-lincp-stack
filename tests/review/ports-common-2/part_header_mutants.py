# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Mutants of the RM-versus-header checker (tools/check_part_header.py), second review of the shared port code. For each
port a synthetic header is written from the port's own facts (the values our tables give, in the forms the checker reads: a placed object, a
mask define, a vector number, an SDK define). The control: the checker passes it. Each mutant changes ONE value of that header (an address, a bit, a
vector, a base) and the checker must fail and name that fact; one mutant per kind and port. A link-map mutant does the same for --map.

    python3 -I -m unittest discover -s tests/review/ports-common-2 -p part_header_mutants.py -v"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CHECK = os.path.join(ROOT, "tools", "check_part_header.py")
WORK = os.path.join(ROOT, "build", "review-pc2-part-header")
PORTS = ("s12x-xgate", "s08pa-sci", "s12-sci", "lpc55-flexcomm")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import check_part_header as cph  # noqa: E402


def run(port, header, extra=()):
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        js = os.path.join(d, "out.json")
        r = subprocess.run([sys.executable, "-I", CHECK, port, "--header", header, "--json", js] + list(extra), capture_output=True, text=True)
        rows = []
        if os.path.isfile(js):
            with open(js) as fh:
                rows = json.load(fh)["rows"]
        return r.returncode, rows, r.stdout + r.stderr


def facts(port):
    with open(os.path.join(ROOT, "tools", "part_header", port + ".toml"), "rb") as fh:
        return tomllib.load(fh)["fact"]


def our_rows(port):
    """the checker's rows against an empty header: each fact with our value"""
    os.makedirs(WORK, exist_ok=True)
    empty = os.path.join(WORK, "empty.h")
    open(empty, "w").close()
    _, rows, _ = run(port, empty)
    return rows


def vector_number(fact, value):
    for n in range(0, 512):
        if cph.arith(fact.get("transform", "n"), n) == value:
            return n
    raise AssertionError("no vector number gives %r" % value)


def header_lines(port, rows, change=None):
    """the synthetic header; `change` = (index, delta) adds delta to one fact's value"""
    fs = facts(port)
    seen, out = {}, []
    for i, (f, r) in enumerate(zip(fs, rows)):
        v = r["our_value"]
        if change and change[0] == i:
            v = v + change[1]
        name, kind = f["header"], f["kind"]
        key = (kind, name)
        if key in seen:
            continue                                     # one definition per name: the first fact's (a fact of another build agrees or is optional)
        seen[key] = v
        if kind == "address":
            out.append("extern volatile unsigned char _%s @0x%X;" % (name, v - f.get("offset", 0)))
        elif kind == "mask":
            out.append("#define %s 0x%XU" % (name, v))
        elif kind == "vector":
            out.append("#define VectorNumber_%s %d" % (name, vector_number(f, v)))
        elif kind == "define":
            out.append("#define %s (0x%Xu)" % (name, v))
    return "\n".join(out) + "\n"


def first_of(port, kind):
    """the index of the first fact of `kind` that names no build (so the default configuration is the one compared) and whose header name no other fact shares"""
    fs = facts(port)
    names = [f["header"] for f in fs]
    for i, f in enumerate(fs):
        if f["kind"] == kind and not f.get("build") and names.count(f["header"]) == 1:
            return i
    return None


def write(text, name):
    os.makedirs(WORK, exist_ok=True)
    p = os.path.join(WORK, name)
    with open(p, "w") as fh:
        fh.write(text)
    return p


class PartHeaderChecker(unittest.TestCase):
    def test_control_our_own_values_pass(self):
        for port in PORTS:
            with self.subTest(port=port):
                rows = our_rows(port)
                code, got, out = run(port, write(header_lines(port, rows), "%s-control.h" % port))
                bad = [g for g in got if g["result"] not in ("agree", "optional, not in the header")]
                self.assertEqual(bad, [], out[-1500:])
                self.assertEqual(code, 0, out[-1500:])

    def test_each_wrong_value_is_caught(self):
        for port in PORTS:
            rows = our_rows(port)
            for kind, delta in (("address", 1), ("mask", 0x100), ("vector", 1), ("define", 0x1000)):
                i = first_of(port, kind)
                if i is None:
                    continue
                with self.subTest(port=port, kind=kind, fact=facts(port)[i]["header"]):
                    code, got, out = run(port, write(header_lines(port, rows, (i, delta)), "%s-%s.h" % (port, kind)))
                    self.assertEqual(code, 1, out[-800:])
                    self.assertNotEqual(got[i]["result"], "agree", got[i])
                    others = [g for j, g in enumerate(got) if j != i and g["result"] not in ("agree", "optional, not in the header")]
                    self.assertEqual(others, [], "only the mutated fact may fail")

    def test_a_wrong_placement_in_the_link_map_is_caught(self):
        port = "s12x-xgate"
        rows = our_rows(port)
        fs = facts(port)
        i = first_of(port, "address")
        hdr = write(header_lines(port, rows), "map-control.h")
        objs = []
        for f, r in zip(fs, rows):
            if f["kind"] == "address":
                objs.append(("_" + f["header"], r["our_value"] - f.get("offset", 0)))
        def map_text(shift):
            lines = ["OBJECT-ALLOCATION SECTION", "     Name               Module                 Addr   hSize   dSize     Ref    Section   RLIB"]
            for k, (o, a) in enumerate(objs):
                a2 = a + (2 if (shift and k == 0) else 0)
                lines.append("     %s %X 1 1 1 .abs_section_%X" % (o, a2, a2))
            return "\n".join(lines) + "\n"
        code, got, out = run(port, hdr, ["--map", write(map_text(False), "control.map")])
        self.assertEqual(code, 0, "control map: " + out[-1200:])
        code, got, out = run(port, hdr, ["--map", write(map_text(True), "shifted.map")])
        self.assertEqual(code, 1, out[-800:])
        self.assertNotEqual(got[i]["result"], "agree", got[i])


if __name__ == "__main__":
    unittest.main()
