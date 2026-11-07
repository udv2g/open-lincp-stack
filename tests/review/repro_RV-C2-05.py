#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-C2-05

Claim: a section name with a single trailing newline passes the section-name check and is written into the generated C: with
`data_section = "XGATE_DATA\\n"` (TOML escape) and the default gnu style, lin_cfg.c contains `__attribute__((section("XGATE_DATA<newline>")))`,
a string literal broken by a line end, so the generated file does not compile.
Reference: spec/config.md section 2 (data_section / const_section name a section; section_style "gnu" writes the name inside
`__attribute__((section("NAME")))`); requirement: nothing may produce invalid C.
Cause: src/lingen/config.py `_RE_SECTION_NAME = re.compile(r"^[A-Za-z0-9_.,$\\-]+$")` is applied with `.match`; `$` also matches in front of a
final "\\n".
Exit status: 1 while the defect is present, 0 when it is fixed. Run from the repository root:
    python3 -I tests/review/repro_RV-C2-05.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
BUS = os.path.join(ROOT, "tests", "fixtures", "bus.ldf")


def cli(args):
    env = dict(os.environ, PYTHONPATH=SRC, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout, p.stderr


def tail(text):
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1] if lines else "(no output)"


def main():
    cfg_text = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                'data_section = "XGATE_DATA\\n"\nconst_section = "XGATE_CONST\\n"\n')
    with tempfile.TemporaryDirectory(prefix="rv-c2-05-") as d:
        cfg = os.path.join(d, "c.toml")
        with open(cfg, "w") as fh:
            fh.write(cfg_text)
        out = os.path.join(d, "out")
        rc, _so, err = cli(["--ldf", BUS, "--config", cfg, "--out", out])
        if rc != 0:
            print("configuration rejected (exit %d): %s" % (rc, tail(err)[:100]))
            print("fixed")
            return 0
        text = open(os.path.join(out, "lin_cfg.c")).read()
        broken = [l for l in text.split("\n") if 'section("' in l and '")))' not in l]
        print("accepted (exit 0); lines with an unterminated section string literal: %d" % len(broken))
        for l in broken[:2]:
            print("   " + l.strip()[:110])
    bad = bool(broken)
    print("defect present" if bad else "fixed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
