#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C1-06 (MINOR, generator): Several errors do not point at the text at fault: the V-15 aggregate limits (signal flags, schedule tables, frame entries, buffer) are always reported at line 1 of the configuration, and the go-to-sleep-slot error blames the configuration's interface table when the offending time base is the LDF's Master line.

Reference: spec/model.md section 7 intro ('Every message starts file:line:; the file is the one holding the text at fault'); src/lingen/model.py lines 733-741 (GenError(cfg.path, 1, ...)) and 711-716 (go-to-sleep slot: lines.get('time_base_ms', lines['']))
Run from the repository root:  python3 -I tests/review/repro_RV-C1-06.py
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
    bad = 0
    # (a) 255 one-bit signals published by the commander, signal_flags = "all": 255 flags, the limit is 254
    sigs, frames, k = [], [], 0
    for fi in range(4):
        body = []
        for j in range(64):
            if k < 255:
                sigs.append("  B%d: 1, 0, M, S1;" % k)
                body.append("    B%d, %d;" % (k, j))
                k += 1
        frames.append("  Fr%d: %d, M, 8 {\n%s\n  }" % (fi, fi + 1, "\n".join(body)))
    ldf = BASE_LDF.split("Signals {")[0] + "Signals {\n" + "\n".join(sigs) + "\n}\nFrames {\n" + "\n".join(frames) + \
        "\n}\nNode_attributes {\n  S1 {\n    LIN_protocol = \"2.1\";\n    configured_NAD = 0x01;\n    initial_NAD = 0x01;\n    product_id = 0x7FFF, 0x0001, 0;\n    P2_min = 50 ms;\n    ST_min = 0 ms;\n    N_As_timeout = 1000 ms;\n    N_Cr_timeout = 1000 ms;\n  }\n}\nSchedule_tables {\n  Norm {\n    Fr0 delay 10 ms;\n  }\n}\n"
    toml = '# top comment\n[core]\ntimeout_unit_us = 500\n\n[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\nsignal_flags = "all"\n'
    want = toml.split("\n").index('signal_flags = "all"') + 1
    with tempfile.TemporaryDirectory(prefix="rvc106-") as d:
        exc, res = gen(d, ldf, toml)
    print("(a) V-15 signal flags: %s" % exc)
    if exc is None or getattr(exc, "line", None) != want:
        print("    expected the line of the signal_flags key (%d)" % want)
        bad += 1
    # (b) time base from the LDF (0.03 ms): the go-to-sleep slot needs 302 bases
    ldf2 = BASE_LDF.replace("Master: M, 1 ms", "Master: M, 0.03 ms").replace("FrameA: 1, M, 8", "FrameA: 1, M, 1").replace(
        "FrameA delay 10 ms;\n    FrameB delay 10 ms;", "FrameA delay 3.96 ms;")
    with tempfile.TemporaryDirectory(prefix="rvc106-") as d:
        exc, res = gen(d, ldf2, "# c\n[core]\ntimeout_unit_us = 500\n\n" + CMD_TOML)
    print("(b) go-to-sleep slot: %s" % exc)
    if exc is None or os.path.basename(getattr(exc, "file", "")) != "bus.ldf" or getattr(exc, "line", None) != 6:
        print("    expected bus.ldf:6 (the Master line holds the time base), got %s:%s" % (os.path.basename(getattr(exc, "file", "?")), getattr(exc, "line", "?")))
        bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
