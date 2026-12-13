# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: the idle-window scenarios on an external node.

Usage: python3 -I tests/review/tier1-fixes/repro_idle_window.py TREE {lpc55|lite} [--exact]
  TREE     a copy of the repository (git archive of a commit, extracted under build/)
  lpc55    the LPC55 port's ring build (tests/ports/lpc55-flexcomm/fc_build.py of TREE)
  lite     the lite core on its seam driver model (tests/lite_support.py of TREE)
  --exact  first rewrite TREE's bench_pair.c so that check (c) is the exact one for every node (t_event == origin), as before the fix
Runs idle_window_complete, idle_window_cut_header and idle_window_cut_response at phases 0, 250, 499 (first header "lost"); prints
each result and t_event - origin; exit 0 when all pass."""
import os
import re
import sys
import tempfile
import shutil

tree = os.path.abspath(sys.argv[1])
which = sys.argv[2]
exact = "--exact" in sys.argv
sys.path.insert(0, os.path.join(tree, "tests"))
sys.path.insert(0, os.path.join(tree, "tests", "ports", "lpc55-flexcomm"))

import support  # noqa: E402
from support import compilers, run  # noqa: E402

assert os.path.abspath(support.ROOT) == tree, support.ROOT

if exact:
    p = os.path.join(tree, "tests", "bench", "bench_pair.c")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    if "vb_is_external(HW1)" in s:
        s2 = s.replace("if (!vb_is_external(HW1))", "if (1)", 1)
        assert s2 != s
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s2)
        print("bench_pair.c: check (c) made exact for every node")

cc = compilers()[0]
d = tempfile.mkdtemp(prefix="t1r-idle-", dir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "build"))
try:
    toml = os.path.join(support.FIXTURES, "bench_pair.toml")
    if which == "lpc55":
        import fc_build
        exe = fc_build.build(cc, d, toml, "bench_pair.c")
    else:
        import lite_support
        from lite.adapt import adapt_pair
        exe = lite_support.build_bench(cc, d, toml, "bench_pair.c", [], ldf=None, adapt=adapt_pair)
    env = dict(os.environ, VB_FIRST_HEADER="lost", ASAN_OPTIONS="detect_leaks=0")
    bad = 0
    for name in ("idle_window_complete", "idle_window_cut_header", "idle_window_cut_response"):
        for ph in ("0", "250", "499"):
            r = run([exe, name, ph], env=env)
            m = re.findall(r"[^\n]*(?:t_event|event)[^\n]*", r.stdout)
            print("%-26s phase %-3s %s  %s" % (name, ph, "PASS" if r.returncode == 0 else "FAIL", (m[-1].strip()[:160] if m else "")))
            bad += r.returncode != 0
    print("%s %s%s: %d failing" % (tree, which, " exact" if exact else "", bad))
    sys.exit(1 if bad else 0)
finally:
    shutil.rmtree(d, ignore_errors=True)
