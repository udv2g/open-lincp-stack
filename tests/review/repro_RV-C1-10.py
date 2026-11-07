#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-10 (MINOR, generator): config time_base_ms is read through a binary float (Fraction(str(float))), not exactly as written: digits beyond about 16 are lost, so a value that is valid under exact arithmetic is refused.

Reference: spec/config.md section 3 ('read exactly as written') and model.md section 2 ('never binary floating point'); src/lingen/config.py line 238 (Fraction(str(v)) after tomllib has produced a float)
Run from the repository root:  python3 -I tests/review/repro_RV-C1-10.py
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
Node_attributes {
  S1 {
    LIN_protocol = "2.1";
    configured_NAD = 0x01;
    initial_NAD = 0x01;
    product_id = 0x7FFF, 0x0001, 0;
    P2_min = 50 ms;
    ST_min = 0 ms;
    N_As_timeout = 1000 ms;
    N_Cr_timeout = 1000 ms;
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
    # (revised for spec revision 4, which checks the slot against the DECLARED base at the LDF level too, V-12c.)
    # declared 0.125 ms, N = 4: T_Frame_Maximum = 6.125 ms; the delay 6.25 ms is n = 50 declared bases, valid at the LDF level.
    # T_act written one part in 1e19 above 0.1225 ms makes 50 * T_act strictly greater than 6.125 ms: valid under exact
    # arithmetic (LP-3.2: strict); read through a binary double it is 0.1225 and the slot would be equal to the limit and refused.
    ldf = BASE_LDF.replace("Master: M, 1 ms", "Master: M, 0.125 ms").replace("FrameA: 1, M, 8", "FrameA: 1, M, 4").replace(
        "FrameA delay 10 ms;\n    FrameB delay 10 ms;", "FrameA delay 6.25 ms;")
    toml = CMD_TOML + "time_base_ms = 0.12250000000000000001\n"
    with tempfile.TemporaryDirectory(prefix="rvc110-") as d:
        exc, res = gen(d, ldf, toml)
    print("outcome:", "accepted" if exc is None else "refused: %s" % exc)
    return 1 if exc is not None else 0


if __name__ == "__main__":
    sys.exit(main())
