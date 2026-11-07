#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-08 (spec and generator): bits of a published frame that no signal covers are initialised to 0 and so are transmitted as 0.
LIN 2.2A section 2.3.3: every bit a frame does not use or define is recessive (1). SAE J3068 Appendix D marks the unused
bits of SeVersionList as reserved with the value 1 (bits 8 and 15, byte 1). spec/model.md section 5 says "frame bytes not covered by any
signal are 0". Expected: uncovered bits are 1 in the initial frame buffer (the buffer is what the core transmits, and nothing
ever writes bits that no signal owns). Actual: 0 (SeVersionList byte 1 is generated as 0x00).
This script generates a minimal LDF with one frame of two bytes in which a 4-bit signal leaves 12 bits uncovered, and reads the
initial buffer row from the generated lin_cfg.c. Exits non-zero while the uncovered bits are 0."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LDF = """LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;
Nodes {
  Master: M, 1 ms, 0 ms;
  Slaves: S1;
}
Signals {
  A: 4, 5, M, S1;
}
Frames {
  F: 1, M, 2 {
    A, 0;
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
  S {
    F delay 10 ms;
  }
}
"""
CFG = '[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n'
with tempfile.TemporaryDirectory(prefix="rv-b-08-") as d:
    open(os.path.join(d, "t.ldf"), "w").write(LDF)
    open(os.path.join(d, "t.toml"), "w").write('[core]\npatches = ["commander-no-idle-sleep"]\n' + CFG)
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
    r = subprocess.run([sys.executable, "-m", "lingen", "--ldf", os.path.join(d, "t.ldf"), "--config", os.path.join(d, "t.toml"), "--out", os.path.join(d, "out")],
                       cwd=d, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print("generator failed:", r.stderr.strip()[:200]); sys.exit(2)
    c = open(os.path.join(d, "out", "lin_cfg.c"), encoding="utf-8").read()
m = re.search(r"g_lin_frame_data_buffer\[[^\]]*\]\s*=\s*\{(.*?)\};", c, re.S)
vals = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]+)U", m.group(1))]
expect = [0xF5, 0xFF]            # A = 5 in bits 0..3, the other twelve bits recessive
print("initial buffer of frame F: %s; LIN 2.2A 2.3.3 requires %s" % (["0x%02X" % v for v in vals[:2]], ["0x%02X" % v for v in expect]))
sys.exit(0 if vals[:2] == expect else 1)
