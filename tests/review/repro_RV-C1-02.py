#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-02 (MINOR, generator): A missing or unreadable --config file ends in a Python traceback (FileNotFoundError), not in a 'file:line: message' error.

Reference: the requirement that the command line never ends in a traceback and always names file and line; docs/GENERATOR.md 'Errors' (exit 1, message on stderr); src/lingen/generate.py _read() (line 65 calls it unguarded for the configuration)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-02.py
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
    with tempfile.TemporaryDirectory(prefix="rvc102-") as d:
        ldf = os.path.join(d, "bus.ldf")
        with open(ldf, "w") as fh:
            fh.write(BASE_LDF)
        r = cli(["--ldf", ldf, "--config", os.path.join(d, "no-such.toml"), "--out", os.path.join(d, "out")], d)
    print("exit status:", r.returncode)
    print("stderr tail:", r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "(empty)")
    traceback = "Traceback" in r.stderr
    print("traceback present:", traceback)
    return 1 if (traceback or r.returncode != 1) else 0


if __name__ == "__main__":
    sys.exit(main())
