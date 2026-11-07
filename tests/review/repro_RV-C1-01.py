#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-01 (MINOR, generator): V-12 messages print millisecond values with %g (6 significant digits), so a delay of 10.000001 ms is reported as 'delay 10 ms ... is not a multiple of the 1 ms time base'.

Reference: spec/model.md section 7 V-12 (the message must let the author find the text at fault); src/lingen/model.py _ms() (lines 650-654), used at lines 591-593 and 604-608
Run from the repository root:  python3 -I tests/review/repro_RV-C1-01.py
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
    with tempfile.TemporaryDirectory(prefix="rvc101-") as d:
        ldf = BASE_LDF.replace("FrameA delay 10 ms;", "FrameA delay 10.000001 ms;")
        exc, res = gen(d, ldf, CMD_TOML)
    print("outcome:", "accepted" if exc is None else "%s: %s" % (type(exc).__name__, exc))
    if exc is None:
        print("the generator accepted a delay that is not a multiple of 1 ms: a different defect")
        return 1
    msg = str(exc)
    shows = "10.000001" in msg
    print("message shows the real delay 10.000001:", shows)
    return 0 if shows else 1


if __name__ == "__main__":
    sys.exit(main())
