# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The mutation catalogue of the S12 SCI port's lite build (tests/ports/s12-sci/mutants-lite.toml), run against its host suite: can the suite fail?

    python3 -I tests/ports/s12-sci/sci_lite_mutants.py check                         every edit applies, exactly once, to a fresh copy (seconds)
    python3 -I tests/ports/s12-sci/sci_lite_mutants.py control [--out F]             the tiers on an unmutated copy: every run must pass
    python3 -I tests/ports/s12-sci/sci_lite_mutants.py run [--jobs N] [--out F] [ID ...]   every mutant (or the named ones), and the control first
    python3 -I tests/ports/s12-sci/sci_lite_mutants.py draw --seed S --n N            the operator sites and a draw of N (prints [[mutant]] tables; used once,
                                                                                     the draw is recorded in the catalogue and never re-drawn)

Each mutant edits a scratch copy of ports/s12-sci/lite/src with the shared lite adapter (ports/common/engine/src/linp_adapt_lite.c) copied beside its wrapper (the
wrapper's quoted #include finds the copy first); the repository is never edited. It is then judged:
  DISCARDED       the copy does not build: a compile error or a warning (-Werror) in one of the build's sources, with the suite's strict flags, for SCI0 and SCI1
                  and for SCI0 to SCI2. Not counted.
  KILLED, tier 1  a run fails: test_scenarios of LiteCommanderOnThePort, ...TimTick, LiteTwoCommandersOnThePort, ...TimTick (every scenario, both first-header
                  settings, the latencies), LiteFailedInitOnThePort, LiteTickTimerUnit (the tick timer on a TIM model of its own), and the shared adapter's rules test (tests/ports/common/lite_two.py LiteTwoInterfacesRules,
                  on the copy of the adapter).
  KILLED, tier 2  else: the sweeps (LiteCommanderOnThePort.test_sweeps) and the sanitized classes' scenarios fail.
The family `break14` edits the S12SCIV5 sequences of the 14-bit break (ports/common/hal/linp_sci_v5.h, copied into the scratch folder, which comes first on
the port's include path) and is judged with LINP_BREAK_BITS 14: it builds for SCI0 and SCI1 and for SCI0 to SCI2 with 14, and its tier 1 is test_scenarios of
LiteCommanderOnThePortBreak14 and LiteTwoCommandersOnThePortBreak14 (each with the application's SCICR1.LOOPS set after init, which must stay), its tier 2
the Break14 sweeps. The control runs both families' tiers.
  SURVIVED        both tiers pass. The catalogue's `triage` says why (equivalent, model cannot show, or gap).
The raw kill rate is the killed over everything that builds. The floor is 85 %. Scratch copies go under build/lite-mutants/ of this checkout."""
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _p in (HERE, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tests", "ports", "common")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CATALOGUE = os.path.join(HERE, "mutants-lite.toml")
WORK = os.path.join(ROOT, "build", "lite-mutants")
ADAPTER = os.path.join(ROOT, "ports", "common", "engine", "src", "linp_adapt_lite.c")
A = "linp_adapt_lite.c"
FLOOR = 85.0
TIER1 = [("LiteCommanderOnThePort", "test_scenarios"), ("LiteCommanderOnThePortTimTick", "test_scenarios"),
         ("LiteTwoCommandersOnThePort", "test_scenarios"), ("LiteTwoCommandersOnThePortTimTick", "test_scenarios"),
         ("LiteFailedInitOnThePort", "test_failed_init_safe"), ("LiteTickTimerUnit", "test_tick_timer"), ("rules", "test_rules")]
TIER2 = [("LiteCommanderOnThePort", "test_sweeps"), ("LiteCommanderOnThePortSanitized", "test_scenarios"),
         ("LiteTwoCommandersOnThePortSanitized", "test_scenarios")]
TIER1_B14 = [("LiteCommanderOnThePortBreak14", "test_scenarios"), ("LiteTwoCommandersOnThePortBreak14", "test_scenarios")]
TIER2_B14 = [("LiteCommanderOnThePortBreak14", "test_sweeps")]
SEQ = os.path.join(ROOT, "ports", "common", "hal", "linp_sci_v5.h")
OPS = {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">", "&&": "||", "||": "&&", "+": "-", "-": "+"}
DRAW_FILES = ("linp_hal_s12l.c", "linp_isr_s12l.c", "linp_engine_s12l.c", "linp_data_s12l.c", A)


def load():
    with open(CATALOGUE, "rb") as fh:
        return tomllib.load(fh)


def scratch(d):
    import sci_lite_tests as T
    src = os.path.join(d, "src")
    shutil.copytree(T.LITE_SRC, src)
    shutil.copy(ADAPTER, os.path.join(src, A))
    shutil.copy(SEQ, os.path.join(src, os.path.basename(SEQ)))       # the break14 family's file: the copy is found first (sci_lite_tests.EXTRA_PORT_INCS)
    return src


def tiers(m):
    """(tier 1, tier 2) of a mutant; the control (None) runs both families'"""
    if m is None:
        return TIER1 + TIER1_B14, TIER2 + TIER2_B14
    return (TIER1_B14, TIER2_B14) if m["family"] == "break14" else (TIER1, TIER2)


def apply(src, m):
    """the mutant's edits on the copy: [[edit]] old/new (old exactly once) or line/old/new (that line is old)"""
    for e in m["edit"]:
        p = os.path.join(src, e["file"])
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
        if "line" in e:
            lines = text.split("\n")
            if lines[e["line"] - 1] != e["old"]:
                raise AssertionError("%s: %s line %d is not %r" % (m["id"], e["file"], e["line"], e["old"]))
            lines[e["line"] - 1] = e["new"]
            text = "\n".join(lines)
        else:
            if text.count(e["old"]) != 1:
                raise AssertionError("%s: the text it edits is in %s %d times, not once: %r" % (m["id"], e["file"], text.count(e["old"]), e["old"][:80]))
            text = text.replace(e["old"], e["new"])
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)


def builds(src, break_bits=13):
    """None when the copy builds as the suite builds it (lite_support.build_bench: a compile error or a warning in any of the port's sources fails), for SCI0 and
    SCI1 and for SCI0 to SCI2; else the first message"""
    import sci_lite_tests as T
    import lite_support
    from lite.adapt import adapt_pair
    from support import compilers, FIXTURES
    saved = T.LITE_SRC, T.EXTRA_PORT_INCS
    T.LITE_SRC, T.EXTRA_PORT_INCS = src, [src]
    extra = ["-DLINP_BREAK_BITS=%d" % break_bits] if break_bits != 13 else []
    try:
        for scis in ((0, 1), (0, 1, 2)):
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                try:
                    lite_support.build_bench(compilers()[0], d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", [], adapt=adapt_pair,
                                             driver=T.driver(scis, True, extra))
                except AssertionError as exc:
                    return "SCIs %s: %s" % (scis, " ".join(str(exc).split())[:400])
    finally:
        T.LITE_SRC, T.EXTRA_PORT_INCS = saved
    return None


def run_tests(src, tests):
    """[(class, method, failed, first message)] of the suite's tests on the copy"""
    import sci_lite_tests as T
    import lite_two
    saved, real, saved_incs = T.LITE_SRC, lite_two.driver, T.EXTRA_PORT_INCS

    def first(*a, **k):
        r = dict(real(*a, **k))
        r["incs"] = [src] + list(r["incs"])
        return r
    out = []
    T.LITE_SRC, T.EXTRA_PORT_INCS = src, [src]
    lite_two.driver = first
    try:
        for cname, meth in tests:
            cls = lite_two.LiteTwoInterfacesRules if cname == "rules" else getattr(T, cname)
            t0 = time.time()
            res = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(unittest.TestSuite([cls(meth)]))
            bad = res.failures + res.errors
            msg = ""
            if bad:
                msg = [x for x in bad[0][1].strip().splitlines() if x.strip()][-1][:400]
            out.append((cname, meth, bool(bad), msg, round(time.time() - t0, 1), len(res.skipped)))
            if bad:
                break
    finally:
        T.LITE_SRC, lite_two.driver, T.EXTRA_PORT_INCS = saved, real, saved_incs
    return out


def judge(m):
    """the verdict of one mutant (or of the control when m is None), in a scratch copy"""
    os.makedirs(WORK, exist_ok=True)
    t0 = time.time()
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        src = scratch(d)
        t1, t2 = tiers(m)
        if m is not None:
            apply(src, m)
            why = builds(src, 14 if m["family"] == "break14" else 13)
            if why:
                return {"id": m["id"], "verdict": "DISCARDED", "why": why, "seconds": round(time.time() - t0, 1)}
        r1 = run_tests(src, t1)
        killed = [x for x in r1 if x[2]]
        r2 = [] if killed else run_tests(src, t2)
        killed = killed or [x for x in r2 if x[2]]
    v = {"id": m["id"] if m else "control", "runs": [list(x) for x in r1 + r2], "seconds": round(time.time() - t0, 1)}
    if killed:
        v.update(verdict="KILLED, tier %d" % (1 if not r2 else 2), by="%s.%s" % killed[0][:2], message=killed[0][3])
    else:
        v["verdict"] = "SURVIVED" if m else "PASS"
    return v


def child(mid, out):
    cat = load()
    m = None if mid == "control" else next(x for x in cat["mutant"] if x["id"] == mid)
    v = judge(m)
    with open(out, "w") as fh:
        json.dump(v, fh)


def run_all(ids, jobs, out):
    cat = load()
    mutants = [m for m in cat["mutant"] if not ids or m["id"] in ids]
    os.makedirs(WORK, exist_ok=True)
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rev = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def one(mid):
        f = os.path.join(WORK, "v-%s.json" % mid)
        log = os.path.join(WORK, "v-%s.log" % mid)
        with open(log, "w") as lf:
            subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "one", mid, f], stdout=lf, stderr=subprocess.STDOUT)
        try:
            with open(f) as fh:
                v = json.load(fh)
        except (OSError, ValueError):
            v = {"id": mid, "verdict": "ERROR", "why": "the child left no verdict (log %s)" % log}
        print("%-6s %-16s %s" % (mid, v["verdict"], v.get("by", v.get("why", ""))), flush=True)
        return v

    control = one("control")
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(one, [m["id"] for m in mutants]))
    by_id = {m["id"]: m for m in mutants}
    for v in results:
        m = by_id[v["id"]]
        v.update(family=m["family"], what=m["what"], expected=m.get("catch", ""), triage=m.get("triage", ""))
    built = [v for v in results if v["verdict"] not in ("DISCARDED", "ERROR")]
    killed = [v for v in built if v["verdict"].startswith("KILLED")]
    rate = round(100.0 * len(killed) / len(built), 1) if built else 0.0
    fam = {}
    for f in sorted({v["family"] for v in results}):
        b = [v for v in built if v["family"] == f]
        fam[f] = {"built": len(b), "killed": len([v for v in b if v["verdict"].startswith("KILLED")])}
    verdict = {
        "command": "python3 -I tests/ports/s12-sci/sci_lite_mutants.py run --jobs %d" % jobs, "base_commit": rev, "catalogue": os.path.relpath(CATALOGUE, ROOT),
        "seed": cat["draw"]["seed"], "start_utc": start, "end_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "control": control, "mutants": len(results), "built": len(built), "killed": len(killed),
        "survived": [v["id"] for v in built if v["verdict"] == "SURVIVED"], "discarded": [v["id"] for v in results if v["verdict"] == "DISCARDED"],
        "errors": [v["id"] for v in results if v["verdict"] == "ERROR"], "raw_kill_rate_percent": rate, "floor_percent": FLOOR,
        "floor": "MET" if rate >= FLOOR else "NOT MET", "families": fam, "results": results,
        "exit_code": 0 if control.get("verdict") == "PASS" and rate >= FLOOR and not any(v["verdict"] == "ERROR" for v in results) else 1,
    }
    with open(out, "w") as fh:
        json.dump(verdict, fh, indent=1)
    print("control %s; %d mutants, %d build, %d killed: raw kill rate %.1f %% against %.0f %% (%s); survivors %s; discarded %s" % (
        control.get("verdict"), len(results), len(built), len(killed), rate, FLOOR, verdict["floor"], verdict["survived"], verdict["discarded"]))
    return verdict["exit_code"]


def strip_comments(line, in_comment):
    """the code of a source line with comments and string literals blanked, and whether a block comment is still open after it"""
    out, i = [], 0
    while i < len(line):
        if in_comment:
            j = line.find("*/", i)
            if j < 0:
                return "".join(out), True
            out.append(" " * (j + 2 - i))
            i, in_comment = j + 2, False
        elif line.startswith("/*", i):
            in_comment = True
        elif line.startswith("//", i):
            break
        elif line[i] in "\"'":
            q, j = line[i], i + 1
            while j < len(line) and line[j] != q:
                j += 2 if line[j] == "\\" else 1
            out.append(" " * (j + 1 - i))
            i = j + 1
        else:
            out.append(line[i])
            i += 1
    return "".join(out), in_comment


TOKEN = re.compile(r"[A-Za-z_]\w*|0[xX][0-9A-Fa-f]+[uUlL]*|\d+[uUlL]*|->|\+\+|--|<<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=|[^\s]")


def host_lines(src):
    """{file: set of line numbers} of the copy's sources that the default host build (SCI0 and SCI1) compiles, from the preprocessor's line markers"""
    import sci_lite_tests as T
    from support import compilers
    import lite_support
    from support import FIXTURES, BUS_LDF, generate_into, write
    gen = os.path.join(os.path.dirname(src), "gen")
    generate_into(BUS_LDF, write(os.path.dirname(src), "lite.toml", lite_support.lite_config(os.path.join(FIXTURES, "bench_pair.toml"))), gen)
    incs = ["-I" + x for x in [os.path.join(lite_support.LITE_TESTS, "compat"), os.path.join(lite_support.LITE, "include"), gen, T.P("s12-sci", "lite", "include"),
                               src] + T.port_incs()[1:] + [T.T("ports", "s12-sci", "sim"), T.COMPAT]]
    seen = {}
    for n in sorted(os.listdir(src)):
        if not n.endswith(".c") or n == A:
            continue
        r = subprocess.run([compilers()[0], "-E"] + T.port_defines((0, 1)) + incs + [os.path.join(src, n)], capture_output=True, text=True, check=True)
        cur, ln = None, 0
        for line in r.stdout.split("\n"):
            mk = re.match(r'# (\d+) "([^"]+)"', line)
            if mk:
                ln, cur = int(mk.group(1)), os.path.basename(mk.group(2)) if os.path.dirname(os.path.abspath(mk.group(2))) == src else None
                continue
            if cur and line.strip():
                seen.setdefault(cur, set()).add(ln)
            ln += 1
    return seen


def sites(src):
    """[(file, line, column of the operator, operator, the line)]: every binary operator of OPS on a line the host build compiles"""
    live = host_lines(src)
    out = []
    for n in DRAW_FILES:
        with open(os.path.join(src, n), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        in_c = False
        for i, raw in enumerate(lines, 1):
            code, in_c = strip_comments(raw, in_c)
            if i not in live.get(n, ()) or code.lstrip().startswith("#"):
                continue
            prev = None
            for t in TOKEN.finditer(code):
                tok = t.group(0)
                if tok in OPS and (tok not in "+-" or (prev is not None and (re.match(r"[\w)\]]", prev[-1]) is not None))):
                    out.append((n, i, t.start(), tok, raw))
                prev = tok
    return out


def draw(seed, n):
    with tempfile.TemporaryDirectory(dir=(os.makedirs(WORK, exist_ok=True) or WORK)) as d:
        src = scratch(d)
        all_sites = sites(src)
    picked = sorted(random.Random(seed).sample(range(len(all_sites)), n))
    print("# %d operator sites in %s (lines the default host build compiles); drawn %d with random.Random(%d).sample" % (len(all_sites), ", ".join(DRAW_FILES), n, seed))
    for k, idx in enumerate(picked, 1):
        f, line, col, op, raw = all_sites[idx]
        new = raw[:col] + OPS[op] + raw[col + len(op):]
        print('\n[[mutant]]\nid = "R%02d"\nfamily = "operator"\nwhat = "%s:%d `%s` -> `%s` (site %d of %d)"\ncatch = "any run of tier 1 or 2"' % (
            k, f, line, op, OPS[op], idx, len(all_sites)))
        print("[[mutant.edit]]\nfile = %s\nline = %d\nold = %s\nnew = %s" % (json.dumps(f), line, json.dumps(raw), json.dumps(new)))


def check():
    cat = load()
    ids = [m["id"] for m in cat["mutant"]]
    assert len(ids) == len(set(ids)), "duplicate ids"
    for m in cat["mutant"]:
        with tempfile.TemporaryDirectory(dir=(os.makedirs(WORK, exist_ok=True) or WORK)) as d:
            apply(scratch(d), m)
    print("%d mutants: every edit applies once" % len(ids))
    return 0


def main(argv):
    cmd = argv[0] if argv else "check"
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    if cmd == "check":
        return check()
    if cmd == "one":
        child(argv[1], argv[2])
        return 0
    if cmd == "control":
        v = judge(None)
        with open(opt("--out", os.path.join(WORK, "control.json")), "w") as fh:
            json.dump(v, fh, indent=1)
        print(json.dumps(v, indent=1))
        return 0 if v["verdict"] == "PASS" else 1
    if cmd == "draw":
        draw(int(opt("--seed", "0")), int(opt("--n", "30")))
        return 0
    if cmd == "run":
        skip = {"--jobs", "--out"}
        ids = [a for i, a in enumerate(argv[1:], 1) if not a.startswith("--") and argv[i - 1] not in skip]
        return run_all(ids, int(opt("--jobs", "4")), opt("--out", os.path.join(WORK, "verdict.json")))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
