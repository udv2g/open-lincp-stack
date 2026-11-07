#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-03

Claim: TOML inputs that tomllib rejects with an exception other than TOMLDecodeError (a deeply nested array: RecursionError; an integer
of more than 4300 digits: ValueError) escape as Python tracebacks instead of `file:line` diagnostics.
Reference: docs/GENERATOR.md (exit status 1 on any input error); spec/config.md (every error names the file and the line of the key).
Cause: src/lingen/config.py `parse_config_text` catches only `tomllib.TOMLDecodeError` around `tomllib.loads`.
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-03.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
BUS = os.path.join(ROOT, "tests", "fixtures", "bus.ldf")


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def tail(text):
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1] if lines else "(no output)"


def main():
    bad = 0
    cases = (("array nested 100000 deep", "x = " + "[" * 100000 + "]" * 100000 + "\n"),
             ("integer of 5000 digits", "[core]\ntimeout_unit_us = " + "9" * 5000 + "\n"))
    with tempfile.TemporaryDirectory(prefix="rv-c2-03-") as d:
        for label, text in cases:
            cfg = os.path.join(d, "c.toml")
            with open(cfg, "w") as fh:
                fh.write(text)
            rc, _so, err = cli(["--ldf", BUS, "--config", cfg, "--out", os.path.join(d, "out")])
            ok = "Traceback" not in err and rc == 1 and err.startswith(cfg + ":")
            print("%-26s exit %d  %s" % (label, rc, ("diagnostic: " if ok else "TRACEBACK: ") + tail(err)[:90]))
            bad += not ok
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
