# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: LR152 (the seeded lite-core mutant `||` -> `&&` in error_frame) against TREE's core_unit.c, plain and sanitized.
Usage: python3 -I tests/review/tier1-fixes/repro_lr152.py TREE    exit 0 when the mutant is killed in both builds and the unmutated core passes."""
import os
import subprocess
import sys
import tempfile

tree = os.path.abspath(sys.argv[1])
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LITE = os.path.join(tree, "lite")
LT = os.path.join(tree, "tests", "lite")
MINI = os.path.join(LT, "fixtures", "mini")
ORIG = "if ((fi == LITE_NONE) || (c->frames[fi].dir == LITE_DIR_IGNORE))"
cc = os.environ.get("CC", "cc")
with open(os.path.join(LITE, "src", "lite_core.c"), encoding="utf-8") as fh:
    src = fh.read()
assert src.count(ORIG) == 1
bad = 0
with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "build")) as d:
    for label, text in (("unmutated", src), ("LR152", src.replace(ORIG, ORIG.replace("||", "&&")))):
        core = os.path.join(d, "lite_core.c")
        with open(core, "w", encoding="utf-8") as fh:
            fh.write(text)
        for san in ([], ["-fsanitize=address,undefined", "-fno-omit-frame-pointer"]):
            exe = os.path.join(d, "unit")
            r = subprocess.run([cc, "-std=c99", "-O1"] + san + ["-I" + os.path.join(LITE, "include"), "-I" + MINI, "-I" + os.path.join(LITE, "src"),
                                os.path.join(LT, "core_unit.c"), core, os.path.join(MINI, "lite_cfg.c"), "-o", exe], capture_output=True, text=True)
            assert r.returncode == 0, r.stderr[:2000]
            r = subprocess.run([exe], capture_output=True, text=True, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
            ok = r.returncode == 0 and "core_unit: ok" in r.stdout
            want = (label == "unmutated")
            print("%-9s %-9s %s" % (label, "sanitized" if san else "plain", "passes" if ok else "FAILS (killed)"))
            bad += ok != want
print("%s: %s" % (tree, "LR152 killed in both builds" if bad == 0 else "LR152 SURVIVES or the core fails (%d)" % bad))
sys.exit(1 if bad else 0)
