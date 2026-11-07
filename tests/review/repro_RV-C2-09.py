#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-09

Claim: the generated lin_cfg.c is not warning-free under `-Wconversion` (clang: -Wsign-conversion is part of it; GCC reports the same lines when
-fsanitize is given): in the signal writer `lin_cfg_sig_wr` the expressions `(value << shift) & 0xFFU` and `(value >> sh) & 0xFFU` mix an `int` (the
promoted `l_u16`) with an unsigned constant, and `mbits = (rem >= 8U) ? (l_u8)0xFFU : (l_u8)(...)` assigns an `int` conditional to `l_u8`
without a cast. On a 16-bit-int target the promotion is to `unsigned int` and nothing is wrong (checked with clang --target=msp430), so this is
a host-compiler warning, but LP-12.2 asks for "no warnings from our own files" and the review builds the generated files with `-Wconversion -Werror`.
Reference: spec/lincp-profile.md LP-12.2 ("no warnings from our own files").
Cause: src/lingen/emit_core.py `_emit_helpers` (lines `part = (l_u8)((value << shift) & 0xFFU);`, `part = (l_u8)((value >> sh) & 0xFFU);`,
`mbits = (rem >= 8U) ? ...`); the same text is in every generated lin_cfg.c. Suggested fix: do the arithmetic on `(unsigned int)value`.
Exit status: 1 while the defect is present, 0 when it is fixed, 3 when no clang is available. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-09.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
FIX = os.path.join(ROOT, "tests", "fixtures")
CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")
BUS, DUAL = os.path.join(FIX, "bus.ldf"), os.path.join(FIX, "dual.toml")


def main():
    cc = shutil.which("clang")
    if not cc:
        print("no clang found: cannot decide")
        return 3
    with tempfile.TemporaryDirectory(prefix="rv-c2-09-") as d:
        out = os.path.join(d, "gen")
        env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-m", "lingen", "--ldf", BUS, "--config", DUAL, "--out", out], capture_output=True, text=True, env=env)
        assert p.returncode == 0, p.stderr
        cmd = [cc, "-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Wshadow", "-Wdeclaration-after-statement", "-Dinline=", "-fsyntax-only",
               "-I" + out, "-I" + os.path.join(ROOT, "tests", "stubs")] + ["-isystem" + os.path.join(CORE, s) for s in ("include", "coreapi", "transport")] + [
              os.path.join(out, "lin_cfg.c")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        mine = [l for l in r.stderr.splitlines() if re.match(r"^%s:\d+:\d+: (warning|error)" % re.escape(os.path.join(out, "lin_cfg.c")), l)]
        for l in mine:
            print(l.replace(out + os.sep, ""))
        print("%d diagnostics in the generated lin_cfg.c" % len(mine))
    bad = bool(mine)
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
