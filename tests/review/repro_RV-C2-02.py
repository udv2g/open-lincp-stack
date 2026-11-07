#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-02

Claim: the four output files are written one after the other with no staging: when writing fails part-way, the files already written
stay (and replace the previous generation), so the directory mixes a new lin_cfg.h with an old frames.json, or holds three of the four
files of a failed run, while the exit status says failure.
Reference: docs/GENERATOR.md and spec/config.md section 6 (exit 1: nothing written); every output carries the sha256 of its inputs
precisely so that the files of one generation can be matched.
Cause: src/lingen/generate.py, the loop `for name, text in files.items(): open(...).write(text)` (no temporary directory, no rename,
no clean-up on failure).
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-02.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
FIX = os.path.join(ROOT, "tests", "fixtures")
BUS, DUAL, SINGLE = os.path.join(FIX, "bus.ldf"), os.path.join(FIX, "dual.toml"), os.path.join(FIX, "single.toml")
C_FILES = ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h")


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def main():
    bad = 0
    with tempfile.TemporaryDirectory(prefix="rv-c2-02-") as d:
        # A: an earlier good generation (single.toml); then a run with dual.toml that cannot write frames.json (a directory is in the way)
        out = os.path.join(d, "out")
        rc, _o, _e = cli(["--ldf", BUS, "--config", SINGLE, "--out", out])
        assert rc == 0, "the first, good run failed"
        old = {n: open(os.path.join(out, n), "rb").read() for n in C_FILES}
        os.remove(os.path.join(out, "frames.json"))
        os.makedirs(os.path.join(out, "frames.json"))
        rc, _o, _e = cli(["--ldf", BUS, "--config", DUAL, "--out", out])
        changed = [n for n in C_FILES if open(os.path.join(out, n), "rb").read() != old[n]]
        print("A: the failed run (exit %d) replaced %s of the previous generation: %s" % (rc, changed, "MIXED GENERATION" if changed else "untouched"))
        bad += rc != 0 and bool(changed)
        # B: a first run into a fresh directory that fails on the last file leaves the first three behind
        out2 = os.path.join(d, "out2")
        os.makedirs(os.path.join(out2, "frames.json"))
        rc, _o, _e = cli(["--ldf", BUS, "--config", DUAL, "--out", out2])
        left = [n for n in C_FILES if os.path.isfile(os.path.join(out2, n))]
        print("B: the failed run (exit %d) left behind: %s" % (rc, left or "nothing"))
        bad += rc != 0 and bool(left)
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
