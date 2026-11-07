#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-10

Claim: with GCC at -O2 / -Os the generated lin_cfg.c draws `-Warray-bounds` warnings in a design whose frame data buffer has only one or two
bytes (no signals or frames, or one 1-byte frame per interface): the generic multi-byte reader `lin_cfg_raw_rd` reads
`g_lin_frame_data_buffer[buf_offset + 1U]` and `[buf_offset + 2U]`, which GCC proves out of range for such a buffer. The helper is dead code
in those designs (no accessor needs more than one byte) but is emitted unconditionally. With -Werror the build of a trivial design fails.
Reference: spec/lincp-profile.md LP-12.2 ("no warnings from our own files"); degenerate designs (zero frames, zero signals, one frame).
Cause: src/lingen/emit_core.py `_emit_helpers` is written whatever the layout (lines `lo = ... buf_offset + 1U` and `... buf_offset + 2U`); the buffer is
`max(1, size)` bytes (emit_core.py LIN_FRAME_BUF_SIZE). Suggested fix: emit the multi-byte helpers only when a signal spans bytes.
Exit status: 1 while the defect is present, 0 when it is fixed, 3 when no GNU GCC is available. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-10.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")

LDF = '''LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;
Nodes {
  Master: Cmdr, 1 ms, 0 ms;
  Slaves: Resp;
}
Signals {
}
Frames {
}
Node_attributes {
  Resp {
  }
}
Schedule_tables {
}
'''
CFG = '[core]\nstate_in_cfg = true\n[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'


def real_gcc():
    for name in ("gcc-15", "gcc-14", "gcc-13", "gcc-12", "gcc-11", "gcc"):
        path = shutil.which(name)
        if path:
            v = subprocess.run([path, "--version"], capture_output=True, text=True).stdout
            if "Free Software Foundation" in v:
                return path
    return None


def main():
    cc = real_gcc()
    if not cc:
        print("no GNU GCC found (the `gcc` of macOS is clang): cannot decide")
        return 3
    with tempfile.TemporaryDirectory(prefix="rv-c2-10-") as d:
        ldf, cfg, out = os.path.join(d, "x.ldf"), os.path.join(d, "x.toml"), os.path.join(d, "gen")
        open(ldf, "w").write(LDF)
        open(cfg, "w").write(CFG)
        env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-m", "lingen", "--ldf", ldf, "--config", cfg, "--out", out], capture_output=True, text=True, env=env)
        assert p.returncode == 0, p.stderr
        mine = []
        for opt in ("-O0", "-O2", "-Os"):
            cmd = [cc, "-std=c90", "-pedantic", "-Wall", "-Wextra", "-Dinline=", opt, "-c", "-o", os.devnull, "-I" + out,
                   "-I" + os.path.join(ROOT, "tests", "stubs")] + ["-isystem" + os.path.join(CORE, s) for s in ("include", "coreapi", "transport")] + [
                  os.path.join(out, "lin_cfg.c")]
            r = subprocess.run(cmd, capture_output=True, text=True)
            hits = [l for l in r.stderr.splitlines() if re.search(r"lin_cfg\.c:\d+:\d+: warning: ", l)]
            print("%s: %d warnings in lin_cfg.c%s" % (opt, len(hits), (" e.g. " + hits[0].split("warning: ", 1)[1][:90]) if hits else ""))
            mine += hits
    bad = bool(mine)
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
