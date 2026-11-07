#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-09 (MINOR, generator): LIN_language_version is not checked for presence (and the top-level sections may come in any order); only a present, wrong value is refused.

Reference: spec/ldf-subset.md section 2 (order and mandatory status of LIN 9.2 kept) and 3.1 ('MUST each be 2.1 or 2.2'); src/lingen/model.py build_bus() lines 151-154 check protocol version and speed only
Run from the repository root:  python3 -I tests/review/repro_RV-C1-09.py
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
    bad = 0
    with tempfile.TemporaryDirectory(prefix="rvc109-") as d:
        exc, res = gen(d, BASE_LDF.replace('LIN_language_version = "2.1";\n', ""), CMD_TOML)
    print("missing LIN_language_version:", "accepted" if exc is None else "refused: %s" % exc)
    bad += exc is None
    i, j, k = BASE_LDF.index("Signals {"), BASE_LDF.index("Frames {"), BASE_LDF.index("Schedule_tables")
    swapped = BASE_LDF[:i] + BASE_LDF[j:k] + BASE_LDF[i:j] + BASE_LDF[k:]
    with tempfile.TemporaryDirectory(prefix="rvc109-") as d:
        exc, res = gen(d, swapped, CMD_TOML)
    print("Frames before Signals:", "accepted" if exc is None else "refused: %s" % exc)
    bad += exc is None
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
