# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: docs/PORT-CONTRACT.md K4, the G96 builds (full and lite) name their bus clock.

Usage: python3 -I tests/review/tier1-fixes/repro_g96_clock.py TREE
For TREE (a copy of the repository), compiles the S12 SCI port's configuration headers in the order every source of the full build uses them
(linp_s12sci_config.h, linp_config.h, linp_hal.h), and the lite build's (linp_s12l_config.h first), for a G96 with no LINP_BUS_HZ and an XET256 with none.
Passes when the G96 builds stop with the message that LINP_BUS_HZ has no default (not only the part-limit check) and the XET256 build compiles with 48 MHz."""
import os
import subprocess
import sys
import tempfile

tree = os.path.abspath(sys.argv[1])
cc = os.environ.get("CC", "cc")
INC = [os.path.join(tree, *p) for p in (("ports", "s12-sci", "include"), ("ports", "common", "engine", "include"), ("ports", "common", "hal"))]
LITE_INC = [os.path.join(tree, "ports", "s12-sci", "lite", "include")] + INC


def compile_(first, incs, defines, extra=""):
    with tempfile.TemporaryDirectory(dir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "build")) as d:
        src = os.path.join(d, "t.c")
        with open(src, "w") as fh:
            fh.write('#include "%s"\n#include "linp_config.h"\n#include "linp_hal.h"\n%s\nint main(void){return 0;}\n' % (first, extra))
        r = subprocess.run([cc, "-fsyntax-only", "-std=c99"] + ["-I" + i for i in incs] + ["-D" + x for x in defines] + [src], capture_output=True, text=True)
        return r.returncode, r.stderr


bad = 0
for label, first, incs in (("full", "linp_s12sci_config.h", INC), ("lite", "linp_s12l_config.h", LITE_INC)):
    rc, err = compile_(first, incs, ["LINP_PART_G96=1"])
    errs = [l.split("error:")[1].strip() for l in err.splitlines() if "error:" in l]
    names = rc != 0 and any(("LINP_BUS_HZ: name" in e) and ("no def" in e) for e in errs)
    print("G96 %s build, no LINP_BUS_HZ: %s; first error: %s" % (label, "stops: no default, names LINP_BUS_HZ" if names else ("stops, but only on the part limit" if rc else "COMPILES"), errs[0][:110] if errs else "-"))
    bad += not names
rc, err = compile_("linp_s12sci_config.h", INC, ["LINP_PART_XET256=1"], '_Static_assert(LINP_BUS_HZ == 48000000UL, "48 MHz");')
print("XET256 full build, no LINP_BUS_HZ: %s" % ("compiles at 48 MHz" if rc == 0 else "FAILS: " + err[:200]))
bad += rc != 0
print("%s: %s" % (tree, "pass" if bad == 0 else "FAIL (%d)" % bad))
sys.exit(1 if bad else 0)
