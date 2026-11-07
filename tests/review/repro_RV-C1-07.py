#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-07 (MINOR, generator): Node_attributes accepts any keyword (a typo such as 'respons_error' is silently ignored, so the response_error signal is dropped); the spec says any keyword other than the listed ones is a syntax error.

Reference: spec/ldf-subset.md section 3.6 ('Any other keyword is a syntax error'); src/lingen/ldf.py parse_node_attributes() lines 359-378 (key is never checked against the list)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-07.py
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
    ldf = BASE_LDF.replace("  SigB: 8, 0, S1, M;\n", "  SigB: 8, 0, S1, M;\n  Err1: 1, 0, S1, M;\n").replace(
        "    SigB, 0;\n", "    SigB, 0;\n    Err1, 8;\n").replace(
        "Schedule_tables {", "Node_attributes {\n  S1 {\n    respons_error = Err1;\n    totally_unknown = 5 ms;\n  }\n}\nSchedule_tables {")
    with tempfile.TemporaryDirectory(prefix="rvc107-") as d:
        exc, res = gen(d, ldf, CMD_TOML + '[interface.LI1]\nnode = "S1"\nrole = "responder"\nhardware = 1\n')
    print("outcome:", "accepted (unknown keywords ignored)" if exc is None else "%s" % exc)
    return 1 if exc is None else 0


if __name__ == "__main__":
    sys.exit(main())
