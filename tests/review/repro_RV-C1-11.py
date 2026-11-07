#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-11 (MINOR, generator): The responder idle timeout is rounded up to whole driver ticks without regard to the 4..10 s window: 10000 ms at timeout_unit_us = 3000 becomes 3334 ticks = 10.002 s, above the 10 s upper limit of LP-8.3.

Reference: spec/lincp-profile.md LP-8.3 ('at least 4 s and at most 10 s'), spec/config.md section 5; src/lingen/model.py line 506 (ceiling division, no check of the realised time against 10000 ms); spec silent on the rounding direction
Run from the repository root:  python3 -I tests/review/repro_RV-C1-11.py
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
    import re
    toml = '[core]\ntimeout_unit_us = 3000\n[interface.LI0]\nnode = "S1"\nrole = "responder"\nhardware = 0\nidle_timeout_ms = 10000\n'
    with tempfile.TemporaryDirectory(prefix="rvc111-") as d:
        exc, res = gen(d, BASE_LDF, toml)
        if exc is not None:
            print("refused:", exc)
            return 0
        text = open(os.path.join(d, "out", "lin_cfg.c")).read()
    m = re.search(r"s_lin_ids_LI0, (\d+)U", text)
    ticks = int(m.group(1))
    print("idle ticks %d x 3000 us = %.3f s (the window is 4..10 s)" % (ticks, ticks * 3000 / 1e6))
    return 1 if not 4_000_000 <= ticks * 3000 <= 10_000_000 else 0


if __name__ == "__main__":
    sys.exit(main())
