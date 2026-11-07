#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-06

Claim: a second `Node_attributes` entry for the same node and a repeated `response_error` attribute are accepted (exit 0) and the last one
silently wins, so the first declaration is dropped without a message. (Same family as RV-C1-08, which covers a second `Master:` / `Slaves:`
line in `Nodes`; the Node_attributes forms are not covered there.)
Reference: spec/ldf-subset.md section 3.6 (per slave the subset parses the attributes with the LIN 9.2.2.2 syntax: one entry per slave, one value per
attribute) and section 3.2 ("Names are unique across both"); the parser already rejects a duplicate top-level section.
Cause: src/lingen/ldf.py parse_node_attributes (no per-node and no per-key duplicate check; `resp_err = values[0].text` overwrites) and
src/lingen/model.py build_bus (`resp_err[na.node] = sig.name` overwrites).
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-06.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
FIX = os.path.join(ROOT, "tests", "fixtures")
BUS, DUAL = os.path.join(FIX, "bus.ldf"), os.path.join(FIX, "dual.toml")


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def main():
    text = open(BUS, encoding="utf-8").read()
    attr = "    response_error = RespError;"
    cases = [
        ("response_error given twice", text.replace(attr, attr + "\n    response_error = RespFlag;", 1)),
        ("two Node_attributes entries for Resp", text.replace("  Spare {", "  Resp {\n    LIN_protocol = \"2.1\";\n  }\n  Spare {", 1)),
        ("configured_NAD given twice", text.replace("configured_NAD = 0x01;", "configured_NAD = 0x01;\n    configured_NAD = 0x02;", 1)),
    ]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="rv-c2-06-") as d:
        for label, t in cases:
            assert t != text, label
            ldf = os.path.join(d, "x.ldf")
            with open(ldf, "w", encoding="utf-8") as fh:
                fh.write(t)
            rc, _o, err = cli(["--ldf", ldf, "--config", DUAL, "--out", os.path.join(d, "out")])
            print("%-40s exit %d  %s" % (label, rc, ("rejected: " + err.strip().splitlines()[-1][:60]) if rc == 1 else "ACCEPTED silently"))
            bad += rc == 0
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
