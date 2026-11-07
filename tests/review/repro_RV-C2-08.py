#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-08

Claim: a Unicode line separator (U+2028, U+2029, U+0085) inside a configuration comment shifts every later "file:line" of a configuration error by
one (or more), because the line scanner splits the text with `str.splitlines()` while TOML only knows LF and CRLF. (RV-C1-05 covers the other
cause of wrong lines, dotted keys / inline tables / quoted keys; this one is separate and silent: the line is plausible but wrong.)
Reference: spec/config.md ("Every error names the file and the line of the key"); TOML 1.0 (a newline is LF or CRLF; U+2028 and U+0085 are
allowed inside comments and strings and are not newlines).
Cause: src/lingen/config.py `_scan_lines` uses `text.splitlines()`; tomllib's own line numbers (invalid-TOML errors) are right.
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-08.py
"""
import os
import re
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


def main():
    body = '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = -1\n'          # the offending key is on line 5
    bad = 0
    with tempfile.TemporaryDirectory(prefix="rv-c2-08-") as d:
        for sep, name in ((" ", "U+2028 LINE SEPARATOR"), (" ", "U+2029 PARAGRAPH SEPARATOR"), ("\u0085", "U+0085 NEXT LINE")):
            cfg = os.path.join(d, "c.toml")
            with open(cfg, "w", encoding="utf-8") as fh:
                fh.write("# a comment with a %s in the middle\n" % ("a" + sep + "b") + body)
            rc, _o, err = cli(["--ldf", BUS, "--config", cfg, "--out", os.path.join(d, "out")])
            m = re.match(re.escape(cfg) + r":(\d+): ", err)
            got = int(m.group(1)) if m else None
            print("%-28s reported line %s, the key `hardware = -1` is on line 5  %s" % (name, got, "ok" if got == 5 else "WRONG LINE"))
            bad += got != 5
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
