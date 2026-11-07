#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-07

Claim: the sections the subset ignores are not syntax-checked, and mandatory sections may be missing: arbitrary words inside
`Signal_encoding_types` or `Diagnostic_signals` are accepted, and an LDF without `Node_attributes`, without `Signals`, `Frames` or
`Schedule_tables` is accepted (exit 0). (Same family as RV-C1-09, which covers the missing `LIN_language_version` and the section order.)
Reference: spec/ldf-subset.md section 2 (the subset keeps the mandatory/optional status of the sections: `Signals`, `Frames`, `Node_attributes`,
`Schedule_tables` are not in brackets) and section 4 ("Ignored sections are checked for syntax only, never for meaning").
Cause: src/lingen/ldf.py `skip_block` only balances braces; `_Parser.parse` never checks that the mandatory sections were seen.
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-07.py
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
FIX = os.path.join(ROOT, "tests", "fixtures")
BUS = os.path.join(FIX, "bus.ldf")
CFG = '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def main():
    text = open(BUS, encoding="utf-8").read()
    head = text[:text.index("Signals {")]
    cases = [
        ("words inside Signal_encoding_types", text.replace('logical_value, 0, "off";', "garbage garbage garbage ;", 1)),
        ("words inside Diagnostic_signals", text.replace("MasterReqB0: 8, 0;", "this is not a signal ;", 1)),
        ("no Node_attributes", re.sub(r"Node_attributes \{.*?\n\}\n", "", text, flags=re.S)),
        ("no Signals, Frames, Node_attributes, Schedule_tables", head),
    ]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="rv-c2-07-") as d:
        cfg = os.path.join(d, "c.toml")
        with open(cfg, "w") as fh:
            fh.write(CFG)
        for label, t in cases:
            assert t != text, label
            ldf = os.path.join(d, "x.ldf")
            with open(ldf, "w", encoding="utf-8") as fh:
                fh.write(t)
            rc, _o, err = cli(["--ldf", ldf, "--config", cfg, "--out", os.path.join(d, "out")])
            print("%-52s exit %d  %s" % (label, rc, ("rejected: " + err.strip().splitlines()[-1][:50]) if rc == 1 else "ACCEPTED"))
            bad += rc == 0
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
