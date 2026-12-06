# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Hand-written mutants of the 14-bit break sequences (ports/common/hal/linp_sci_v5.h, LINP_BREAK_BITS 14), run against the lite build's break-14 classes.

The lite mutation catalogue (tests/ports/s12-sci/mutants-lite.toml) edits only the lite build's own sources and the shared adapter, and its runner builds the
default (13-bit) configuration, so no mutant of the catalogue reaches the 14-bit sequences. This script writes a mutated copy of linp_sci_v5.h under
build/break14-mutants/<id>/ and puts that folder first on the port's include path (an -I in the port's flags comes before the suite's own), then runs

    tier 1  LiteCommanderOnThePortBreak14.test_scenarios and LiteTwoCommandersOnThePortBreak14.test_scenarios (and
            LiteCommanderOnThePortBreak14LoopBits.test_scenarios where the tree has that class)
    tier 2  (when tier 1 passes) LiteCommanderOnThePortBreak14.test_sweeps

    python3 -I tests/review/s12-sci-break14/break14_mutants.py [--jobs N] [--out FILE] [ID ...]

The repository is never edited. The control (an unmutated copy on the same path) runs first and must pass.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SEQ = os.path.join(ROOT, "ports", "common", "hal", "linp_sci_v5.h")
WORK = os.path.join(ROOT, "build", "break14-mutants")
SUITE = os.path.join(ROOT, "tests", "ports", "s12-sci")

# (id, block, what, edit): block is "break" or "put" (the 14-bit macro the edit is confined to) or "file"; edit maps the block's text to the mutant's
def _drop(sub):
    return lambda t: "".join(l for l in t.splitlines(True) if sub not in l) if sum(sub in l for l in t.splitlines()) == 1 else None


def _rep(old, new):
    return lambda t: t.replace(old, new) if t.count(old) == 1 else None


def _drl_first(t):
    lines = t.splitlines(True)
    head, body = lines[0], lines[1:]
    drl = [l for l in body if "LINP_SCI_DRL" in l]
    if len(drl) != 1:
        return None
    rest = [l for l in body if l is not drl[0]]
    # the DRL line was the last statement (no continuation): give it one, and end the new last line instead
    first = drl[0].rstrip() + "; \\\n"
    rest[-1] = re.sub(r";?\s*\\\s*$", "\n", rest[-1])
    return "".join([head, first] + rest)


MUTANTS = [
    ("K01", "break", "break: the AMAP = 0 write left out (the SCICR1 write reaches SCIACR2)", _drop("/* AMAP = 0: SCICR1 visible */")),
    ("K02", "break", "break: M set with & instead of |", _rep("| LINP_CR1_M)", "& LINP_CR1_M)")),
    ("K03", "break", "break: AMAP not set again after M", _drop("/* alternate registers again */")),
    ("K04", "break", "break: AMAP set again without BRK13 (an 11-bit break)", _rep("(linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13));  /* alternate registers again */",
                                                                               "(linp_u8)(LINP_SR2_AMAP));  /* alternate registers again */")),
    ("K05", "break", "break: SCICR1 written whole with M (its other bits not kept)", _rep("(linp_u8)(LINP_RD(p, LINP_SCI_CR1) | LINP_CR1_M)", "(linp_u8)LINP_CR1_M")),
    ("K06", "put", "put: the AMAP = 0 write left out", _drop("LINP_WR(p, LINP_SCI_SR2, LINP_SR2_BRK13);")),
    ("K07", "put", "put: M not cleared", _drop("LINP_CR1_M)))")),
    ("K08", "put", "put: SCICR1 & M instead of & ~M", _rep("& (0xFFU ^ LINP_CR1_M)", "& LINP_CR1_M")),
    ("K09", "put", "put: AMAP not set again", _drop("(linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13));")),
    ("K10", "put", "put: AMAP set again without BRK13", _rep("(linp_u8)(LINP_SR2_AMAP | LINP_SR2_BRK13)", "(linp_u8)(LINP_SR2_AMAP)")),
    ("K11", "put", "put: SCICR1 written 0 (its other bits not kept)", _rep("(linp_u8)(LINP_RD(p, LINP_SCI_CR1) & (0xFFU ^ LINP_CR1_M))", "0U")),
    ("K12", "put", "put: the byte written before M is cleared", _drl_first),
    ("K13", "file", "selector: 14 never selects the 14-bit sequences", _rep("#if LINP_BREAK_BITS == 14", "#if LINP_BREAK_BITS == 15")),
]


def block_span(text, block):
    if block == "file":
        return 0, len(text)
    start = text.index("#if LINP_SCI_BREAK_14")
    name = {"break": "#define LINP_SCI_SEQ_BREAK(p)", "put": "#define LINP_SCI_SEQ_PUT(p, b)"}[block]
    s = text.index(name, start)
    e = s
    while True:                           # the macro ends at the first line without a continuation
        nl = text.index("\n", e)
        if not text[e:nl].rstrip().endswith("\\"):
            return s, nl + 1
        e = nl + 1


def mutate(text, block, edit):
    s, e = block_span(text, block)
    new = edit(text[s:e])
    if new is None or new == text[s:e]:
        raise ValueError("edit does not apply exactly once")
    return text[:s] + new + text[e:]


RUNNER = r'''
import os, sys, unittest
sys.path.insert(0, %(tests)r); sys.path.insert(0, %(suite)r)
import sci_lite_tests as T
import lite_support
from support import compilers, sanitizer_flags
MUT = os.environ["BREAK14_MUT_DIR"]
def exe(self, d, hw, scis):
    cc = compilers()[0]
    toml = T.fixture(d, self.base, hw)
    return lite_support.build_bench(cc, d, toml, self.source, [], adapt=self.adapt,
                                    driver=T.driver(scis, self.bench_tick, ["-I" + MUT, "-DLINP_BREAK_BITS=%%d" %% self.break_bits]))
for n in ("LiteCommanderOnThePortBreak14", "LiteTwoCommandersOnThePortBreak14", "LiteCommanderOnThePortBreak14LoopBits"):
    if hasattr(T, n):
        getattr(T, n).exe = exe
names = [n for n in sys.argv[1:] if hasattr(T, n.split(".")[0])]
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n, T) for n in names)
r = unittest.TextTestRunner(verbosity=1, failfast=True).run(suite)
sys.exit(0 if r.wasSuccessful() else 1)
'''
TIER1 = ["LiteCommanderOnThePortBreak14.test_scenarios", "LiteTwoCommandersOnThePortBreak14.test_scenarios",
         "LiteCommanderOnThePortBreak14LoopBits.test_scenarios"]       # the last one only in a tree that has it
TIER2 = ["LiteCommanderOnThePortBreak14.test_sweeps"]


def run_tier(d, names):
    env = dict(os.environ, BREAK14_MUT_DIR=d)
    r = subprocess.run([sys.executable, "-I", "-c", RUNNER % {"suite": SUITE, "tests": os.path.join(ROOT, "tests")}] + names, cwd=ROOT, env=env, capture_output=True, text=True, timeout=3600)
    return r.returncode, (r.stdout + r.stderr)[-1500:]


def judge(mid, what, text):
    d = os.path.join(WORK, mid)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    with open(os.path.join(d, "linp_sci_v5.h"), "w", encoding="utf-8") as fh:
        fh.write(text)
    t0 = time.time()
    rc, out = run_tier(d, TIER1)
    v = {"id": mid, "what": what}
    if rc != 0:
        v.update(verdict="DISCARDED" if "compile" in out and "failed" in out else "KILLED, tier 1", tail=out)
    else:
        rc2, out2 = run_tier(d, TIER2)
        v.update(verdict="KILLED, tier 2" if rc2 != 0 else "SURVIVED", tail=out2)
    v["seconds"] = round(time.time() - t0, 1)
    return v


def main(argv):
    jobs, out, only = 3, None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--jobs":
            jobs = int(argv[i + 1]); i += 2
        elif argv[i] == "--out":
            out = argv[i + 1]; i += 2
        else:
            only.append(argv[i]); i += 1
    base = open(SEQ, encoding="utf-8").read()
    control = judge("control", "the unmutated sequences on the same include path", base)
    print("control:", control["verdict"], flush=True)
    results = [control]
    if control["verdict"] != "SURVIVED":
        print(control["tail"])
        return 2
    todo = [(m, b, w, e) for m, b, w, e in MUTANTS if not only or m in only]
    with ThreadPoolExecutor(jobs) as ex:
        for v in ex.map(lambda t: judge(t[0], t[2], mutate(base, t[1], t[3])), todo):
            print(v["id"], v["verdict"], "-", v["what"], flush=True)
            results.append(v)
    built = [v for v in results[1:] if v["verdict"] != "DISCARDED"]
    killed = [v for v in built if v["verdict"].startswith("KILLED")]
    summary = {"control": control["verdict"], "mutants": len(results) - 1, "built": len(built), "killed": len(killed),
               "survived": [v["id"] for v in built if v["verdict"] == "SURVIVED"]}
    print(json.dumps(summary))
    if out:
        json.dump({"summary": summary, "results": results}, open(out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
