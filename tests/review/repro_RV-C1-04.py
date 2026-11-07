#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-04 (MINOR, generator): A non-ASCII digit character (one for which str.isdigit() is true, such as U+00B2 or U+0663) in an LDF crashes the tokenizer with AttributeError instead of 'file:line: unexpected character'.

Reference: the requirement of never a traceback, always a GenError with file and line; src/lingen/lexer.py line 88 (ch.isdigit()) and lines 101-103 (_RE_DEC.match() may return None)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-04.py
Exit status 1 while the defect is present, 0 when it is fixed. Writes only to a temporary directory.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

BASE_LDF = """LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;
Nodes {
  Master: M, 1 ms, 0 ms;
  Slaves: S1;
}
Signals {
  SigA: 8, 0, M, S1;
  SigB: 8, 0, S1, M;
}
Frames {
  FrameA: 1, M, 8 {
    SigA, 0;
  }
  FrameB: 2, S1, 8 {
    SigB, 0;
  }
}
Schedule_tables {
  Norm {
    FrameA delay 10 ms;
    FrameB delay 10 ms;
  }
}
"""
CMD_TOML = """[interface.LI0]
node = "M"
role = "commander"
hardware = 0
"""


def cli(args, cwd):
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
    return subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, cwd=cwd, env=env)


def gen(d, ldf_text, toml_text):
    """-> (exception or None, Result or None); files bus.ldf / gen.toml in directory d."""
    from lingen.generate import generate
    with open(os.path.join(d, "bus.ldf"), "w", newline="") as fh:
        fh.write(ldf_text)
    with open(os.path.join(d, "gen.toml"), "w", newline="") as fh:
        fh.write(toml_text)
    cwd = os.getcwd()
    os.chdir(d)
    try:
        try:
            return None, generate(["bus.ldf"], "gen.toml", "out")
        except Exception as exc:               # noqa: BLE001  (the point is to see what comes out)
            return exc, None
    finally:
        os.chdir(cwd)


def main():
    from lingen.diag import GenError
    bad = 0
    for ch in ("\u00b2", "\u0663", "\u2467"):
        with tempfile.TemporaryDirectory(prefix="rvc104-") as d:
            exc, res = gen(d, BASE_LDF.replace("Master: M, 1 ms", "Master: M, %s ms" % ch), CMD_TOML)
        kind = "accepted" if exc is None else type(exc).__name__
        print("U+%04X in the master time base: %s %s" % (ord(ch), kind, "" if exc is None else str(exc)[:70]))
        if not isinstance(exc, GenError):
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
