#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-08 (MAJOR, generator): A second 'Master:' (or 'Slaves:') line inside Nodes is accepted and silently replaces the first: with a duplicate Master line the generated tables use the second master's time base.

Reference: spec/ldf-subset.md section 2/3.2 and LIN 2.2A 9.2.2 (one Master and one Slaves entry); src/lingen/ldf.py parse_nodes() lines 263-288 (no duplicate check; master, tb, jit and slaves are overwritten)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-08.py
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
    import json
    ldf = BASE_LDF.replace("  Master: M, 1 ms, 0 ms;\n", "  Master: M, 1 ms, 0 ms;\n  Master: M, 5 ms, 0 ms;\n")
    with tempfile.TemporaryDirectory(prefix="rvc108-") as d:
        exc, res = gen(d, ldf, CMD_TOML)
        used = None
        if exc is None:
            doc = json.load(open(os.path.join(d, "out", "frames.json")))
            used = doc["interfaces"][0].get("declared_time_base_ms")
    print("outcome:", "accepted, declared time base used = %s ms (the first Master line says 1 ms)" % used if exc is None else "refused: %s" % exc)
    return 1 if exc is None else 0


if __name__ == "__main__":
    sys.exit(main())
