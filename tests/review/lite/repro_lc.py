# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Helper of the reproducers tests/review/repro_RV-LC-NN.py (bench gaps found by mutating the lite core in the lite core's review).

Each gap is a mutant of tests/review/d2/mutants_lite.py that survives the repository's lite bench (tests/test_lite_bench.py, as
tests/review/d2/mutate.py --target lite runs it) and a kill scenario of tests/review/lite/kill_lc.inc that fails on that mutant and passes on
the unmutated core. gap(mid, scenario, text) prints both and returns the exit code of the reproducer:

    1  the gap is present: the mutant survives the repository's lite bench (the kill scenario kills it and passes on the core)
    0  fixed: something in the repository's lite bench kills the mutant
    3  the reproducer itself is broken: the kill scenario does not pass on the core or does not fail on the mutant

Work happens under build/review-lc of the repository (ignored by git); nothing in the repository is written.
"""
import json
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
MUT_DIR = os.path.join(os.path.dirname(HERE), "d2")
for _p in (MUT_DIR, os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import support  # noqa: E402
import lite_support as ls  # noqa: E402
from lite.adapt import adapt_pair  # noqa: E402
import mutate as mt  # noqa: E402
import mutants_lite  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-lc")
_W = [WORK]          # the work folder of this reproducer (one per reproducer: tests/review/run_repros.py runs several at a time)
KILL = os.path.join(HERE, "kill_lc.inc")
MODES = ("lost", "processed")
LR_SEED = 20261017


def spec_of(mid):
    for m in mutants_lite.all_hand():
        if m.id == mid:
            d = m.spec()
            d["desc"], d["hint"] = m.desc, m.hint
            return d
    for d in mt.random_mutants_lite(300, LR_SEED):
        if d["id"] == mid:
            return d
    raise SystemExit("no mutant %s" % mid)


MODEL = os.path.join(HERE, "model_lc.inc")
_INC = [KILL]


def _with_kills(bench_dir):
    """the lite version of bench_pair.c with the kill scenarios of kill_lc.inc (or the model checks of model_lc.inc) before the table, and their rows at the end of it"""
    text = adapt_pair(bench_dir)
    with open(_INC[0], encoding="utf-8") as fh:
        inc = fh.read()
    rows = [l.split("ROW:", 1)[1].rsplit("*/", 1)[0].strip() for l in inc.splitlines() if l.startswith("/* ROW:")]
    anchor = "static const scenario_t SCENARIOS[] = {"
    assert anchor in text and text.count("\n};\n\nint main(") == 1
    text = text.replace(anchor, inc + "\n" + anchor, 1)
    text = text.replace("\n};\n\nint main(", "\n" + "\n".join("    " + r for r in rows) + "\n};\n\nint main(", 1)
    if _INC[0] == CARRIERS:
        # bus2carriers.ldf packs RespError into two frames: the generator then names its reads per frame; the shared bench source reads the plain name
        text = "#define l_bool_rd_LI0_RespError() l_bool_rd_LI0_RespError_RespA()\n" + text
    return text


def build_kills(spec, tag, inc=KILL, ldf=None):
    _INC[0] = inc
    d = os.path.join(_W[0], "kill_" + tag)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    stage, applied = mt.stage_lite(spec, d)
    saved = (ls.LITE, ls.LITE_TESTS, ls.BENCH)
    try:
        if "lite" in stage:
            ls.LITE = stage["lite"]
        if "tl" in stage:
            ls.LITE_TESTS = stage["tl"]
        os.makedirs(os.path.join(d, "b"), exist_ok=True)
        return ls.build_bench(mt.CC, os.path.join(d, "b"), os.path.join(support.FIXTURES, "bench_pair.toml"), "bench_pair.c", [], adapt=_with_kills, ldf=ldf)
    finally:
        ls.LITE, ls.LITE_TESTS, ls.BENCH = saved


def run_kill(exe, scenario, args=()):
    out = []
    ok = True
    for mode in MODES:
        r = subprocess.run([exe, scenario] + [str(a) for a in args], capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, VB_FIRST_HEADER=mode, ASAN_OPTIONS="detect_leaks=0"))
        ok = ok and (r.returncode == 0)
        out.append("%s: rc=%d %s" % (mode, r.returncode, " | ".join(l for l in r.stdout.splitlines() if l.startswith(("FAIL", "  ")))[:300]))
    return ok, out


def survives(spec):
    """the repository's lite bench against the mutant, as mutate.py --target lite judges it (verdict SURVIVED or EQUIV_OBJ = the bench cannot see it)"""
    mt.TARGET = "lite"
    work = _W[0]
    os.makedirs(work, exist_ok=True)
    bpath = os.path.join(work, "baseline.json")
    if os.path.exists(bpath):
        with open(bpath, encoding="utf-8") as fh:
            base = json.load(fh)
    else:
        res = mt.evaluate_lite(None, work)
        base = {"status": res["status"], "objects": res["objects"]}
        with open(bpath, "w", encoding="utf-8") as fh:
            json.dump(base, fh)
    res = mt.evaluate_lite(spec, work)
    verdict, killers, why = mt.verdict_from(res, base["status"], base["objects"])
    return verdict, killers


CARRIERS = os.path.join(HERE, "carriers_lc.inc")
LDF2 = os.path.join(HERE, "fixtures", "bus2carriers.ldf")


def gap(mid, scenario, text, args=(), two_carriers=False):
    """two_carriers: the kill scenario is one of carriers_lc.inc, built on fixtures/bus2carriers.ldf (a responder with two response_error carriers)"""
    spec = spec_of(mid)
    _W[0] = os.path.join(WORK, mid)
    print("%s: %s" % (mid, spec["desc"]))
    print(text)
    kw = {"inc": CARRIERS, "ldf": LDF2} if two_carriers else {}
    core_ok, core_out = run_kill(build_kills(None, "core2" if two_carriers else "core", **kw), scenario, args)
    mut_ok, mut_out = run_kill(build_kills(spec, mid, **kw), scenario, args)
    print("kill scenario %s on the core:   %s" % (scenario, "passes" if core_ok else "FAILS"))
    for l in core_out:
        print("    " + l)
    print("kill scenario %s on the mutant: %s" % (scenario, "passes" if mut_ok else "fails (kills it)"))
    for l in mut_out:
        print("    " + l)
    if not core_ok or mut_ok:
        print("reproducer broken")
        return 3
    verdict, killers = survives(spec)
    print("the repository's lite bench against %s: %s %s" % (mid, verdict, ",".join(killers[:3])))
    if verdict in ("SURVIVED", "EQUIV_OBJ"):
        print("GAP PRESENT")
        return 1
    print("fixed")
    return 0


def model_defect(scenario, text):
    """A deviation of the bench's seam model (tests/lite/lite_uart.c) from the seam of spec/lite-core.md section 5: the check of model_lc.inc fails while it is
    present. Exit 1 while present, 0 once the model meets the seam."""
    print(text)
    _W[0] = os.path.join(WORK, scenario)
    ok, out = run_kill(build_kills(None, "model", MODEL), scenario)
    for l in out:
        print("    " + l)
    print("DEFECT PRESENT" if not ok else "fixed")
    return 0 if ok else 1
