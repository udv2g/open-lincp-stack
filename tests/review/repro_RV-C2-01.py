#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-01

Claim: an `ldf` value in the configuration that contains a NUL character (TOML escape \\u0000), with no `--ldf` given, makes the generator
end in a Python traceback (ValueError: embedded null byte) instead of a `file:line: cannot read LDF` diagnostic: the read of the LDF
catches OSError only. (Same family as RV-C1-02 / RV-C1-03, which cover a missing `--config` and an unwritable `--out`; found here by the
configuration fuzzer, case "ldf = a<NUL>b".)
Reference: docs/GENERATOR.md (exit status 1 on any input error, message on stderr; every message starts `<file>:<line>: `).
Cause: src/lingen/generate.py `generate()` wraps `_read(path)` in `except OSError`; `open()` raises ValueError for a path with a NUL.
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-01.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def tail(text):
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1] if lines else "(no output)"


def main():
    with tempfile.TemporaryDirectory(prefix="rv-c2-01-") as d:
        cfg = os.path.join(d, "nul.toml")
        with open(cfg, "w") as fh:
            fh.write('[interface.LI0]\nldf = "a\\u0000b"\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n')
        rc, _out, err = cli(["--config", cfg, "--out", os.path.join(d, "out")])
        ok = "Traceback" not in err and rc == 1 and err.startswith(cfg + ":")
        print("NUL in ldf: exit %d  %s" % (rc, ("diagnostic: " if ok else "TRACEBACK: ") + tail(err)[:100]))
    print("fixed" if ok else "defect present")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
