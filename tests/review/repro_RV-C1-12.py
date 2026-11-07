#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-12 (MINOR, generator): Two --ldf files with the same base name are not detected: the configuration's 'ldf' key selects by base name, so the second file is silently ignored and both interfaces use the first; an --ldf that no interface selects is ignored without a word.

Reference: spec/config.md section 6 and docs/GENERATOR.md ('several --ldf select by file name'); src/lingen/generate.py resolve_ldfs() lines 31-53 (by_base.setdefault, line 37, keeps the first)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-12.py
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
    with tempfile.TemporaryDirectory(prefix="rvc112-") as d:
        for sub, tb in (("d1", "1"), ("d2", "2")):
            os.makedirs(os.path.join(d, sub))
            with open(os.path.join(d, sub, "bus.ldf"), "w") as fh:
                fh.write(BASE_LDF.replace("Master: M, 1 ms", "Master: M, %s ms" % tb))
        cfg = os.path.join(d, "gen.toml")
        with open(cfg, "w") as fh:
            fh.write('[interface.LI0]\nldf = "bus.ldf"\nnode = "M"\nrole = "commander"\nhardware = 0\n')
        r = cli(["--ldf", os.path.join(d, "d1", "bus.ldf"), "--ldf", os.path.join(d, "d2", "bus.ldf"), "--config", cfg, "--out", os.path.join(d, "out")], d)
        used = None
        if r.returncode == 0:
            used = json.load(open(os.path.join(d, "out", "frames.json")))["interfaces"][0].get("declared_time_base_ms")
    print("exit status %d; declared time base used: %s ms (d1/bus.ldf says 1, d2/bus.ldf says 2)" % (r.returncode, used))
    print("stderr:", r.stderr.strip()[:200] or "(empty)")
    return 1 if r.returncode == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
