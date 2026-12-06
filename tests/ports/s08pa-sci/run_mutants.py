# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Mutation testing of the S08PA SCI port's host tests: can they fail? The mutants are in mutants.toml beside this file; nothing in the repository is changed
(each mutant is applied to a copy under --work).

    python3 -I tests/ports/s08pa-sci/run_mutants.py check                      every mutant applies to exactly one line of today's tree (seconds)
    python3 -I tests/ports/s08pa-sci/run_mutants.py draw                       writes the seeded family (R) of mutants.toml from its seed, once (minutes)
    python3 -I tests/ports/s08pa-sci/run_mutants.py run --jobs 6 --out V.json  the control, then every mutant (tier 1, then tier 2 for a survivor)
    python3 -I tests/ports/s08pa-sci/run_mutants.py floor V.json               exit 1 while the raw kill rate is below the floor
    python3 -I tests/ports/s08pa-sci/run_mutants.py named --jobs 6             every port case a mutant names exists, and each one named as catching
                                                                               it fails on it in at least one tier-1 build (minutes)

Two families. **C (the catalogue)**: one-place edits written by hand on behaviours of the port and of the shared engine and lite adapter as the port builds
them, each anchored to the line of the hardware layer (or the shared source) that carries the behaviour, each naming the runs that must catch it.
**R (seeded operators)**: operator mutants drawn with the fixed seed of mutants.toml from every operator site of the port's own hardware layer and
interrupt routines (`include/linp_hal.h`, `src/linp_hal_s08pa.c`, `src/linp_isr_s08pa.c`) that the host builds compile; a site the host builds do not
compile (the target branch of linp_hal.h), and a mutant that does not compile under the strict flags, is not in the population.

Tier 1: every case of c/port_tests.c in four builds (8 MHz on SCI1, 20 MHz on SCI0, 8 MHz with the common counter set, 16.5888 MHz on SCI1). Killed when any
case fails. Tier 2, for a tier-1 survivor only: the suite's lite bench class (`LiteResponderOnTheS08pa.test_scenarios`: every scenario, both first-header
settings, three latencies) on a copy of the tree. The control is the unmutated copy through both tiers, which must pass. The raw kill rate is killed /
all mutants, each family counted, with nothing removed; a survivor is triaged in mutants.toml (`triage`), never dropped."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOML = os.path.join(HERE, "mutants.toml")
REL_TESTS = "tests/ports/s08pa-sci"
VARIANTS = (("8000000UL", "1", ()), ("20000000UL", "0", ()), ("8000000UL", "1", ("-DLINP_COUNTERS=1",)), ("16588800UL", "1", ()))
STRICT = ["-std=c99", "-pedantic", "-Wall", "-Wextra", "-Werror", "-O1"]
SEED_FILES = ("ports/s08pa-sci/include/linp_hal.h", "ports/s08pa-sci/src/linp_hal_s08pa.c", "ports/s08pa-sci/src/linp_isr_s08pa.c")
TIER2_K = "LiteResponderOnTheS08pa.test_scenarios"


def load():
    with open(TOML, "rb") as fh:
        return tomllib.load(fh)


def cc():
    return os.environ.get("CC", "cc")


# ---- copies ----
def copy_small(dst):
    """what tier 1 needs: ports/, the port's tests and the lite core's headers"""
    for sub in ("ports", REL_TESTS, "lite/include"):
        shutil.copytree(os.path.join(ROOT, sub), os.path.join(dst, sub), ignore=shutil.ignore_patterns("__pycache__"))


def copy_full(dst):
    """what tier 2 needs: the repository's top-level folders and files, but those in `skip` (build output and .git)"""
    skip = {"build", ".git", "out"}
    os.makedirs(dst, exist_ok=True)
    for n in os.listdir(ROOT):
        if n in skip:
            continue
        s = os.path.join(ROOT, n)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(dst, n), ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(s, os.path.join(dst, n))


def apply(tree, m):
    """the mutant's edit: line `line` of `file` must read `old`; it becomes `new`"""
    p = os.path.join(tree, m["file"])
    with open(p, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    i = m["line"] - 1
    if not (0 <= i < len(lines)) or lines[i] != m["old"]:
        raise ValueError("%s: %s line %d does not read as recorded" % (m["id"], m["file"], m["line"]))
    lines[i] = m["new"]
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# ---- tier 1 ----
def build_variant(tree, hz, sci, extra, out, warnings_fail=True):
    """one tier-1 build of c/port_tests.c on `tree`; with warnings_fail False, a warning does not stop the build (the named check, below)"""
    t = os.path.join(tree, REL_TESTS)
    incs = ["ports/s08pa-sci/include", "ports/common/engine/include", "ports/common/engine/src", REL_TESTS + "/sim", "lite/include"]
    srcs = [os.path.join(tree, "ports/s08pa-sci/src", n) for n in sorted(os.listdir(os.path.join(tree, "ports/s08pa-sci/src"))) if n.endswith(".c")]
    srcs += [os.path.join(t, "sim/s08_host.c"), os.path.join(t, "sim/s08pa_model.c"), os.path.join(t, "c/port_tests.c")]
    cmd = [cc()] + STRICT + ([] if warnings_fail else ["-Wno-error"]) + ["-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=" + hz, "-DLINP_S08PA_SCI=" + sci] + list(extra) + \
          ["-I" + os.path.join(tree, i) for i in incs] + srcs + ["-o", out]
    return subprocess.run(cmd, capture_output=True, text=True)


def tier1(tree):
    """(build_failed, [failing 'variant:case' ...])"""
    fails = []
    for k, (hz, sci, extra) in enumerate(VARIANTS):
        exe = os.path.join(tree, "pt%d" % k)
        r = build_variant(tree, hz, sci, extra, exe)
        if r.returncode != 0:
            return True, ["build %s SCI%s %s: %s" % (hz, sci, " ".join(extra), r.stderr.strip().splitlines()[-1][:200] if r.stderr.strip() else "")]
        cases = subprocess.run([exe, "list"], capture_output=True, text=True).stdout.split()
        for c in cases:
            try:
                r = subprocess.run([exe, c], capture_output=True, text=True, timeout=120)
                ok = r.returncode == 0 and r.stdout.strip() == "PASS " + c
            except subprocess.TimeoutExpired:
                ok = False
            if not ok:
                fails.append("%s/SCI%s%s:%s" % (hz, sci, "".join(extra).replace("-D", "+"), c))
    return False, fails


def case_names(tree):
    """the cases of c/port_tests.c, as its table lists them"""
    with open(os.path.join(tree, REL_TESTS, "c", "port_tests.c"), encoding="utf-8") as fh:
        return re.findall(r'\{ "([a-z0-9_]+)", t_', fh.read())


def survivor(m):
    """a mutant the catalogue triages as living (equivalent, or a gap); a triage that says a gap was closed is a killed mutant's"""
    return m.get("triage", "").startswith(("equivalent", "gap"))


def named_cases(m):
    """(the port cases named as catching the mutant, every port case the entry names anywhere, the caught_by entries of a wrong form)"""
    cb = m.get("caught_by", [])
    entries = cb if isinstance(cb, list) else [cb]
    catching, bad = [], []
    for e in entries:
        mm = re.fullmatch(r"(?:tier 1: )?port case ([a-z0-9_]+)", e)
        if mm:
            catching.append(mm.group(1))
        elif not (m["family"] == "R" and e.startswith("tier 1 (any port case")):
            bad.append(e)
    closed = re.findall(r"closed by the port case ([a-z0-9_]+)", m.get("triage", ""))
    catching += [c for c in closed if c not in catching]
    every = catching + [c for c in re.findall(r"port cases? ([a-z0-9_]+)", m.get("triage", "")) if c not in catching]
    return catching, every, bad


def named_static(muts, cases):
    """the problems a reading finds: a case that does not exist, an entry of a wrong form, a survivor said to be caught, a killed C mutant naming no case"""
    out = []
    for m in muts:
        catching, every, bad = named_cases(m)
        out += ["%s: names port case %s, which c/port_tests.c does not have" % (m["id"], c) for c in every if c not in cases]
        out += ["%s: caught_by entry %r is not `port case NAME`" % (m["id"], e) for e in bad]
        if survivor(m) and catching:
            out.append("%s: a survivor (triaged %r) names cases that catch it" % (m["id"], m["triage"][:20]))
        if m["family"] == "C" and not survivor(m) and not catching:
            out.append("%s: names no port case that catches it" % m["id"])
    return out


def named_run(m, work):
    """the named catching cases that pass on the mutant in all four tier-1 builds. Built with -Wno-error: a compiler may warn on a mutant that another
    compiler takes silently (GNU gcc's -Wtautological-compare and -Wparentheses on C-17, C-23, R-10 and R-14, which clang builds), and the check is whether
    the named case fails on the mutant, whichever compiler builds it"""
    catching, _, _ = named_cases(m)
    d = os.path.join(work, "named-" + m["id"])
    shutil.rmtree(d, True)
    copy_small(d)
    apply(d, m)
    caught = set()
    try:
        for k, (hz, sci, extra) in enumerate(VARIANTS):
            exe = os.path.join(d, "pt%d" % k)
            r = build_variant(d, hz, sci, extra, exe, warnings_fail=False)
            if r.returncode != 0:
                return ["%s: does not build (%s SCI%s %s), so no named case runs on it" % (m["id"], hz, sci, " ".join(extra))]
            for c in catching:
                if c in caught:
                    continue
                try:
                    r = subprocess.run([exe, c], capture_output=True, text=True, timeout=120)
                    ok = r.returncode == 0 and r.stdout.strip() == "PASS " + c
                except subprocess.TimeoutExpired:
                    ok = False
                if not ok:
                    caught.add(c)
    finally:
        shutil.rmtree(d, True)
    return ["%s: port case %s passes on it in all four builds" % (m["id"], c) for c in catching if c not in caught]


def named(work, jobs, only=None):
    """every port case the catalogue names exists, and every case named as catching a mutant fails on it in at least one tier-1 build"""
    data = load()
    muts = [m for m in data["mutant"] if only is None or m["id"] in only]
    problems = named_static(muts, set(case_names(ROOT)))
    runnable = [m for m in muts if named_cases(m)[0] and not survivor(m)]
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        for p in ex.map(lambda m: named_run(m, work), runnable):
            problems += p
    return len(runnable), problems


def tier2(tree):
    r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-p", "test_port_s08pa_sci.py", "-k", TIER2_K],
                       cwd=tree, capture_output=True, text=True, timeout=3600)
    tail = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode, [l for l in tail if l.startswith(("FAIL:", "ERROR:"))][:10] or tail[-3:]


def judge(m, work):
    d = os.path.join(work, m["id"])
    shutil.rmtree(d, True)
    t0 = time.time()
    res = {"id": m["id"], "family": m["family"], "what": m.get("what", "")}
    try:
        copy_small(d)
        if m["id"] != "control":
            apply(d, m)
        bf, fails = tier1(d)
        res["tier1"] = fails
        if bf:
            res.update(killed=True, by="build")
        elif fails:
            res.update(killed=True, by="tier 1")
        else:
            full = os.path.join(work, m["id"] + "-full")
            shutil.rmtree(full, True)
            copy_full(full)
            if m["id"] != "control":
                apply(full, m)
            rc, lines = tier2(full)
            res["tier2"] = lines
            res.update(killed=(rc != 0), by=("tier 2" if rc != 0 else None))
            shutil.rmtree(full, True)
    except Exception as e:  # noqa: BLE001  (a harness fault is reported, never counted as a kill)
        res.update(killed=None, by="harness: %s" % e)
    shutil.rmtree(d, True)
    res["seconds"] = round(time.time() - t0, 1)
    return res


# ---- the seeded family ----
OPS = [  # (regex of the operator in context, replacement)
    (r"(?<![=!<>])==(?!=)", "!="), (r"!=", "=="), (r"(?<![<&|])<(?![<=])", "<="), (r"(?<![->&|])>(?![>=])", ">="), (r"<=", "<"), (r">=", ">"),
    (r"&&", "||"), (r"\|\|", "&&"), (r"(?<![&])&(?![&=])(?=\s)", "|"), (r"(?<![|])\|(?![|=])(?=\s)", "&"), (r"<<", ">>"), (r">>", "<<"),
    (r"(?<=\s)\+(?=\s)", "-"), (r"(?<=\s)-(?=\s)", "+"), (r"\b0U\b", "1U"), (r"\b1U\b", "0U"), (r"\b2UL\b", "1UL"), (r"\b16UL\b", "15UL"),
]


def code_part(line):
    """the line without its comment (/* ... */ to the end, or a // comment), for finding sites"""
    i = line.find("/*")
    j = line.find("//")
    cut = min([k for k in (i, j) if k >= 0], default=len(line))
    return line[:cut]


def sites():
    out = []
    for rel in SEED_FILES:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        for n, line in enumerate(lines, 1):
            s = line.lstrip()
            if s.startswith("#") and not s.startswith("#define"):
                continue                                  # a preprocessor test, include or error: not code
            code = code_part(line)
            if s.startswith("#define"):
                m = re.match(r"\s*#define\s+\w+(\([^)]*\))?", code)
                start = m.end() if m else len(code)       # the macro's body only
            else:
                start = 0
            for rx, rep in OPS:
                for mm in re.finditer(rx, code[start:]):
                    a = start + mm.start()
                    new = line[:a] + rep + line[a + len(mm.group(0)):]
                    out.append({"file": rel, "line": n, "old": line, "new": new, "op": "%s -> %s" % (mm.group(0), rep)})
    return out


def preprocessed(tree, hz, sci, extra):
    incs = ["ports/s08pa-sci/include", "ports/common/engine/include", "ports/common/engine/src", REL_TESTS + "/sim", "lite/include"]
    h = hashlib.sha256()
    for n in sorted(os.listdir(os.path.join(tree, "ports/s08pa-sci/src"))):
        r = subprocess.run([cc(), "-E", "-P", "-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=" + hz, "-DLINP_S08PA_SCI=" + sci] + list(extra) +
                           ["-I" + os.path.join(tree, i) for i in incs] + [os.path.join(tree, "ports/s08pa-sci/src", n)], capture_output=True, text=True)
        h.update(r.stdout.encode())
    return h.hexdigest()


def compiled_and_builds(args):
    s, work, base = args
    d = os.path.join(work, "site-%s-%d-%d" % (os.path.basename(s["file"]), s["line"], abs(hash(s["new"])) % 10 ** 8))
    shutil.rmtree(d, True)
    copy_small(d)
    apply(d, dict(s, id="site"))
    reached = any(preprocessed(d, hz, sci, ex) != base[k] for k, (hz, sci, ex) in enumerate(VARIANTS))
    builds = reached and all(build_variant(d, hz, sci, ex, os.path.join(d, "pt")).returncode == 0 for hz, sci, ex in VARIANTS)
    shutil.rmtree(d, True)
    return reached, builds


def draw(work, jobs):
    meta = load()["meta"]
    d = os.path.join(work, "base")
    shutil.rmtree(d, True)
    copy_small(d)
    base = [preprocessed(d, hz, sci, ex) for hz, sci, ex in VARIANTS]
    population = sites()
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        flags = list(ex.map(compiled_and_builds, [(s, work, base) for s in population]))
    eligible = [s for s, (reached, builds) in zip(population, flags) if reached and builds]
    rng = random.Random(meta["seed"])
    chosen = rng.sample(eligible, min(meta["seeded_count"], len(eligible)))
    chosen.sort(key=lambda s: (s["file"], s["line"], s["new"]))
    return {"sites": len(population), "reached": sum(1 for r, _ in flags if r), "eligible": len(eligible)}, chosen


def toml_str(s):
    return json.dumps(s, ensure_ascii=False)


def write_seeded(stats, chosen):
    with open(TOML, encoding="utf-8") as fh:
        text = fh.read()
    head = text.split("# ---- family R")[0].rstrip() + "\n\n"
    body = ["# ---- family R: seeded operator mutants (written by `run_mutants.py draw`; do not edit by hand) ----",
            "# population: %d operator sites in %s; %d compiled by the host builds; %d of those build under the strict flags; %d drawn" % (
                stats["sites"], ", ".join(SEED_FILES), stats["reached"], stats["eligible"], len(chosen)), ""]
    for k, s in enumerate(chosen, 1):
        body += ["[[mutant]]", 'id = "R-%02d"' % k, 'family = "R"', "what = %s" % toml_str("operator %s" % s["op"]), "file = %s" % toml_str(s["file"]),
                 "line = %d" % s["line"], "old = %s" % toml_str(s["old"]), "new = %s" % toml_str(s["new"]),
                 'caught_by = "tier 1 (any port case, four builds), else tier 2 (the lite bench class)"', 'control = "control"', ""]
    with open(TOML, "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(body))


def summary(results, floor):
    muts = [r for r in results if r["id"] != "control"]
    killed = sum(1 for r in muts if r["killed"])
    harness = sum(1 for r in muts if r["killed"] is None)
    fam = {}
    for r in muts:
        f = fam.setdefault(r["family"], [0, 0])
        f[0] += 1
        f[1] += 1 if r["killed"] else 0
    rate = killed / len(muts) if muts else 0.0
    return {"mutants": len(muts), "killed": killed, "survived": len(muts) - killed - harness, "harness_faults": harness, "raw_kill_rate": round(rate, 4),
            "floor": floor, "meets_floor": rate >= floor, "by_family": {k: {"mutants": v[0], "killed": v[1]} for k, v in sorted(fam.items())},
            "killed_by_build": sum(1 for r in muts if r.get("by") == "build"), "killed_in_tier2": sum(1 for r in muts if r.get("by") == "tier 2"),
            "survivors": [r["id"] for r in muts if r["killed"] is False]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("check", "draw", "run", "floor", "named"))
    ap.add_argument("verdict", nargs="?")
    ap.add_argument("--work", default=os.path.join(ROOT, "build", "s08pa-mutants"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None, help="comma-separated mutant ids")
    a = ap.parse_args(argv)
    os.makedirs(a.work, exist_ok=True)
    data = load()
    if a.command == "check":
        bad = 0
        for m in data["mutant"]:
            with open(os.path.join(ROOT, m["file"]), encoding="utf-8") as fh:
                lines = fh.read().split("\n")
            if not (0 < m["line"] <= len(lines)) or lines[m["line"] - 1] != m["old"] or m["old"] == m["new"]:
                print("%s: does not apply (%s line %d)" % (m["id"], m["file"], m["line"]))
                bad += 1
        ids = [m["id"] for m in data["mutant"]]
        if len(set(ids)) != len(ids):
            print("duplicate ids")
            bad += 1
        print("%d mutants, %d do not apply" % (len(ids), bad))
        return 1 if bad else 0
    if a.command == "named":
        n, problems = named(a.work, a.jobs, set(a.only.split(",")) if a.only else None)
        for p in problems:
            print(p)
        print("%d mutants with named catching cases run; %d problems" % (n, len(problems)))
        return 1 if problems else 0
    if a.command == "draw":
        if any(m["family"] == "R" for m in data["mutant"]):
            print("family R is drawn already (seed %d): a drawn mutant is never redrawn or dropped" % data["meta"]["seed"], file=sys.stderr)
            return 1
        stats, chosen = draw(a.work, a.jobs)
        write_seeded(stats, chosen)
        print(json.dumps(stats))
        return 0
    if a.command == "floor":
        with open(a.verdict, encoding="utf-8") as fh:
            v = json.load(fh)
        s = v["summary"]
        print("raw kill rate %.1f %% (%d of %d), floor %.0f %%" % (100 * s["raw_kill_rate"], s["killed"], s["mutants"], 100 * s["floor"]))
        return 0 if s["meets_floor"] and v["control"]["killed"] is False else 1
    muts = data["mutant"]
    if a.only:
        keep = set(a.only.split(","))
        muts = [m for m in muts if m["id"] in keep]
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    control = judge({"id": "control", "family": "control", "what": "no edit"}, a.work)
    if control["killed"] is not False:
        print("the control fails: %s" % json.dumps(control))
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda m: judge(m, a.work), muts))
    for r, m in zip(results, muts):
        r["named"] = m.get("caught_by")
        if m.get("triage"):
            r["triage"] = m["triage"]
    rev = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain"], capture_output=True, text=True).stdout.strip() != ""
    v = {"command": "python3 -I tests/ports/s08pa-sci/run_mutants.py run --jobs %d" % a.jobs, "commit": rev, "tree_dirty": dirty,
         "seed": data["meta"]["seed"], "start_utc": start, "end_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "control": control, "summary": summary(results, data["meta"]["floor"]), "results": results}
    text = json.dumps(v, indent=1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    s = v["summary"]
    print("control %s; raw kill rate %.1f %% (%d of %d; build %d, tier 2 %d); survivors: %s" % (
        "passes" if control["killed"] is False else "FAILS", 100 * s["raw_kill_rate"], s["killed"], s["mutants"], s["killed_by_build"],
        s["killed_in_tier2"], ", ".join(s["survivors"]) or "none"))
    return 0 if control["killed"] is False else 1


if __name__ == "__main__":
    sys.exit(main())
