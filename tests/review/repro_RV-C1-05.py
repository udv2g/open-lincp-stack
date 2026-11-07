#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-05 (MINOR, generator): For valid TOML written with dotted keys, inline tables or quoted keys the generator reports every configuration error at line 1 instead of the line of the key.

Reference: spec/config.md first paragraph ('Every error names the file and the line of the key'); src/lingen/config.py _scan_lines() lines 96-109 (_RE_KEY does not accept dots or quotes, tables are found by header lines only)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-05.py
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
    cases = [
        ("dotted keys", '# a comment\ninterface.LI0.node = "M"\ninterface.LI0.role = "bogus"\ninterface.LI0.hardware = 0\n', 3),
        ("inline table", '# a comment\n[interface]\nLI0 = { node = "M", role = "bogus", hardware = 0 }\n', 3),
        ("quoted key", '# a comment\n[interface.LI0]\nnode = "M"\nrole = "commander"\n"hardware" = -1\n', 5),
    ]
    bad = 0
    for label, toml, want in cases:
        with tempfile.TemporaryDirectory(prefix="rvc105-") as d:
            exc, res = gen(d, BASE_LDF, toml)
        got = getattr(exc, "line", None)
        print("%-12s reported line %s, the offending key is on line %d  (%s)" % (label, got, want, exc))
        if not isinstance(exc, GenError) or got != want:
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
