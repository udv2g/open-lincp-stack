#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Determinism and hygiene audit (review item C6): the generator's command line against environment, paths and output-directory states.

Sections (each prints PASS/FAIL lines and a final JSON file):
  determinism   byte-identical output over PYTHONHASHSEED 0/1/random, LC_ALL C and de_DE.UTF-8, other cwd, absolute / relative /
                symlinked input paths; the diagnostics too; and a scan of every output for paths, user and host names, times, versions
  outdir        output directory missing, empty, non-empty, with older outputs, read-only, a file, under a symlink, with a read-only
                output file; partial output after a failure half-way through writing; permissions and timestamps
  race          two processes writing one directory; a reader polling while a writer runs
  cli           usage errors, missing files, empty arguments
  pyversion     static scan of src/lingen for syntax and library use newer than the requires-python of pyproject.toml (3.11)

  python3 -I tests/review/c2/hygiene.py --work DIR
"""
import argparse
import ast
import concurrent.futures
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c2common as C                      # noqa: E402
import compile_matrix as M                # noqa: E402

RESULTS = []


def check(section, name, ok, detail=""):
    RESULTS.append({"section": section, "name": name, "ok": bool(ok), "detail": detail})
    print("%s %-11s %s%s" % ("PASS" if ok else "FAIL", section, name, (" -- " + detail) if detail and not ok else ""), flush=True)


def digests(out):
    return C.outputs(out)


# ------------------------------------------------------------------------------------------------------------ determinism
def determinism(work, cfgs):
    base = os.path.join(work, "h_det")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    problems = []
    n_runs = 0
    leak_hits = []
    user, host = getpass.getuser(), socket.gethostname()
    for name, ldfs, toml in cfgs:
        ref_out = os.path.join(base, name + "_ref")
        r0 = C.run_cli(ldfs, toml, ref_out, work, env_extra={"PYTHONHASHSEED": "0", "LC_ALL": "C"})
        if r0["status"] != 0:
            continue
        ref = digests(ref_out)
        variants = [("hashseed1", {"PYTHONHASHSEED": "1"}, None), ("hashseed-random", {}, None), ("LC_ALL=de_DE.UTF-8", {"LC_ALL": "de_DE.UTF-8", "LANG": "de_DE.UTF-8"}, None),
                    ("LC_ALL=C", {"LC_ALL": "C"}, None), ("TZ=Pacific/Auckland", {"TZ": "Pacific/Auckland"}, None),
                    ("PYTHONUTF8=0 LANG=C", {"PYTHONUTF8": "0", "LC_ALL": "C", "LANG": "C"}, None)]
        for label, env, _ in variants:
            out = os.path.join(base, "%s_%s" % (name, re.sub(r"\W", "_", label)))
            r = C.run_cli(ldfs, toml, out, work, env_extra=env)
            n_runs += 1
            if r["status"] != 0 or digests(out) != ref:
                problems.append((name, label))
            if r["stderr"] != r0["stderr"]:
                problems.append((name, label + " (diagnostics differ)"))
        # other cwd, relative paths, symlinks
        cwd = os.path.join(base, "cwd_" + name)
        os.makedirs(os.path.join(cwd, "deep", "er"))
        link = os.path.join(cwd, "linkdir")
        os.symlink(os.path.dirname(os.path.abspath(ldfs[0])), link)
        out = os.path.join(base, name + "_rel")
        rel_l = [os.path.relpath(p, cwd) for p in ldfs]
        rel_t = os.path.relpath(toml, cwd)
        r = C.run_cli(rel_l, rel_t, os.path.relpath(out, cwd), work, cwd=cwd)
        n_runs += 1
        if r["status"] != 0 or digests(out) != ref:
            problems.append((name, "relative paths from another cwd"))
        out = os.path.join(base, name + "_sym")
        r = C.run_cli([os.path.join(link, os.path.basename(p)) for p in ldfs], toml, out, work, cwd=os.path.join(cwd, "deep", "er"))
        n_runs += 1
        if r["status"] != 0 or digests(out) != ref:
            problems.append((name, "symlinked ldf path"))
        # scan the reference output for what must not be there
        for fn in C.OUT_FILES:
            text = open(os.path.join(ref_out, fn), encoding="utf-8").read()
            for what, pat in (("user name", user), ("host name", host.split(".")[0]), ("home", os.path.expanduser("~")), ("work dir", work),
                              ("source dir", os.path.dirname(os.path.abspath(ldfs[0]))), ("repository", C.ROOT), ("python version", sys.version.split()[0]),
                              ("tmp", "/private/tmp"), ("/Users", "/Users"), ("a date", None), ("a time", None)):
                if what == "a date":
                    m = re.search(r"\b(19|20)\d\d-\d\d-\d\d\b", text)
                    if m and "2026" not in m.group() or (m and fn == "frames.json"):
                        leak_hits.append((name, fn, what, m.group()))
                elif what == "a time":
                    m = re.search(r"\b\d\d:\d\d:\d\d\b", text)
                    if m:
                        leak_hits.append((name, fn, what, m.group()))
                elif pat and pat in text:
                    leak_hits.append((name, fn, what, pat))
    check("determinism", "byte-identical output and diagnostics over %d runs (hash seed, locale, TZ, cwd, relative, symlink)" % n_runs, not problems, str(problems[:6]))
    check("determinism", "no path, user, host, time or Python version in any output file", not leak_hits, str(leak_hits[:6]))
    # the banner digest is of content only: same content, different file names
    return n_runs


# ----------------------------------------------------------------------------------------------------------------- outdir
def outdir(work):
    base = os.path.join(work, "h_out")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    ldf, toml = M.BUS, os.path.join(C.FIXTURES, "dual.toml")
    toml2 = os.path.join(C.FIXTURES, "single.toml")

    def run(out, t=toml, **kw):
        return C.run_cli([ldf], t, out, work, **kw)

    def tb(r):
        return "Traceback" in r["stderr"]

    # missing nested directory
    out = os.path.join(base, "a", "b", "c")
    r = run(out)
    check("outdir", "missing nested output directory is created", r["status"] == 0 and os.path.exists(os.path.join(out, "lin_cfg.c")), r["stderr"][-200:])
    # existing, non-empty with unrelated files: kept
    out = os.path.join(base, "nonempty")
    os.makedirs(out)
    open(os.path.join(out, "keep.txt"), "w").write("x")
    r = run(out)
    check("outdir", "existing non-empty directory: unrelated file kept, outputs written", r["status"] == 0 and os.path.exists(os.path.join(out, "keep.txt")))
    # overwrite: second run with another config replaces all four files consistently
    r = run(out, toml2)
    d = digests(out)
    h = re.search(r"sha256:([0-9a-f]{64})", open(os.path.join(out, "lin_cfg.h")).read()).group(1)
    j = json.load(open(os.path.join(out, "frames.json")))["inputs_sha256"]
    check("outdir", "overwriting: all four files belong to the second run", r["status"] == 0 and h == j and len(d) == 4)
    # out is a file
    f = os.path.join(base, "afile")
    open(f, "w").write("x")
    r = run(f)
    check("outdir", "--out names an existing file: a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r), r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else "")
    # out below a file
    r = run(os.path.join(f, "sub"))
    check("outdir", "--out below a file: a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r), r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else "")
    # read-only directory
    ro = os.path.join(base, "ro")
    os.makedirs(ro)
    os.chmod(ro, 0o555)
    r = run(ro)
    check("outdir", "read-only output directory: a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r), r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else "")
    os.chmod(ro, 0o755)
    # read-only parent
    rop = os.path.join(base, "rop")
    os.makedirs(rop)
    os.chmod(rop, 0o555)
    r = run(os.path.join(rop, "new"))
    check("outdir", "cannot create the output directory (read-only parent): a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r), r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else "")
    os.chmod(rop, 0o755)
    # under a symlink
    real = os.path.join(base, "real")
    os.makedirs(real)
    os.symlink(real, os.path.join(base, "lnk"))
    r = run(os.path.join(base, "lnk", "out"))
    check("outdir", "output below a symlinked directory is written through the link", r["status"] == 0 and os.path.exists(os.path.join(real, "out", "lin_cfg.c")))
    os.symlink(os.path.join(base, "nowhere"), os.path.join(base, "dangling"))
    r = run(os.path.join(base, "dangling"))
    check("outdir", "--out is a dangling symlink: a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r) or r["status"] == 0, r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else "")
    # failure half-way through writing: lin_cfg.c is read-only (an old build), the new header is already written
    half = os.path.join(base, "half")
    r = run(half, toml2)
    old = digests(half)
    os.chmod(os.path.join(half, "lin_cfg.c"), 0o444)
    os.chmod(half, 0o755)
    r = run(half, toml)
    new_h = re.search(r"sha256:([0-9a-f]{64})", open(os.path.join(half, "lin_cfg.h")).read()).group(1)
    old_c = re.search(r"sha256:([0-9a-f]{64})", open(os.path.join(half, "lin_cfg.c")).read()).group(1)
    mixed = new_h != old_c
    check("outdir", "an unwritable second file leaves no mixed old/new generation behind", not (r["status"] != 0 and mixed),
          "exit %s; lin_cfg.h is from the new run (%s...), lin_cfg.c from the old (%s...)%s" % (r["status"], new_h[:8], old_c[:8], "; traceback" if tb(r) else ""))
    os.chmod(os.path.join(half, "lin_cfg.c"), 0o644)
    # a failure during the writing of the last file: frames.json is a directory
    half2 = os.path.join(base, "half2")
    os.makedirs(os.path.join(half2, "frames.json"))
    r = run(half2, toml)
    left = [n for n in C.OUT_FILES if os.path.isfile(os.path.join(half2, n))]
    check("outdir", "failure while writing the fourth file leaves nothing from the run (all or nothing)", not (r["status"] != 0 and left),
          "exit %s, left behind: %s%s" % (r["status"], left, "; traceback" if tb(r) else ""))
    # permissions and timestamps
    out = os.path.join(base, "perm")
    r = C.run_cli([ldf], toml, out, work, env_extra={})
    modes = {n: oct(stat.S_IMODE(os.stat(os.path.join(out, n)).st_mode)) for n in C.OUT_FILES}
    now = time.time()
    ages = {n: now - os.stat(os.path.join(out, n)).st_mtime for n in C.OUT_FILES}
    check("outdir", "output files are plain data files (no execute bit), mtime is the run time", all(m in ("0o644", "0o664", "0o600") for m in modes.values()) and max(ages.values()) < 120, str(modes))
    # umask 077 run
    out = os.path.join(base, "perm077")
    cmd = "umask 077; exec %s -m lingen --ldf %s --config %s --out %s" % (sys.executable, ldf, toml, out)
    subprocess.run(["sh", "-c", cmd], env=C.env_for(work), capture_output=True)
    modes = {n: oct(stat.S_IMODE(os.stat(os.path.join(out, n)).st_mode)) for n in C.OUT_FILES}
    check("outdir", "umask 077 is honoured", all(m == "0o600" for m in modes.values()), str(modes))
    # failing run leaves no output directory
    out = os.path.join(base, "failrun")
    bad = os.path.join(base, "bad.ldf")
    open(bad, "w").write("LIN_description_file;\nbroken")
    r = C.run_cli([bad], toml, out, work)
    check("outdir", "input error: exit 1 and the output directory is not created", r["status"] == 1 and not os.path.exists(out), r["stderr"][:120])
    out2 = os.path.join(base, "failrun2")
    os.makedirs(out2)
    open(os.path.join(out2, "lin_cfg.c"), "w").write("OLD")
    r = C.run_cli([bad], toml, out2, work)
    check("outdir", "input error into an existing directory leaves its old files untouched", r["status"] == 1 and open(os.path.join(out2, "lin_cfg.c")).read() == "OLD")


# ------------------------------------------------------------------------------------------------------------------ race
def race(work):
    base = os.path.join(work, "h_race")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    fwdir = os.path.join(C.APP_DIR, "lingen")
    fw = os.path.join(fwdir, sorted(x for x in os.listdir(fwdir) if x.endswith(".toml"))[0]) if os.path.isdir(fwdir) and any(x.endswith(".toml") for x in os.listdir(fwdir)) else ""
    jobs = [([M.BUS], os.path.join(C.FIXTURES, "dual.toml")), ([M.BUS], os.path.join(C.FIXTURES, "single.toml"))]
    if fw and os.path.exists(M.FWLDF):
        jobs.append(([M.FWLDF], fw))
    out = os.path.join(base, "shared")
    inconsistent = 0
    errors = 0
    N = 25
    for i in range(N):
        with concurrent.futures.ThreadPoolExecutor(3) as ex:
            futs = [ex.submit(C.run_cli, l, t, out, work) for (l, t) in jobs]
            rs = [f.result() for f in futs]
        errors += sum(1 for r in rs if r["status"] != 0 or "Traceback" in r["stderr"])
        try:
            hs = set()
            for n in ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h"):
                hs.add(re.search(r"sha256:([0-9a-f]{64})", open(os.path.join(out, n)).read()).group(1))
            hs.add(json.load(open(os.path.join(out, "frames.json")))["inputs_sha256"])
            if len(hs) != 1:
                inconsistent += 1
        except (ValueError, OSError, AttributeError):
            inconsistent += 1
    check("race", "three runs writing one directory at once end with files of a single run (%d trials)" % N, inconsistent == 0, "%d inconsistent final states, %d failed runs" % (inconsistent, errors))
    # a reader polling while a writer works: does it ever see an empty or truncated file?
    out2 = os.path.join(base, "reader")
    C.run_cli([M.BUS], jobs[0][1], out2, work)
    stop = threading.Event()
    seen = {"short": 0, "bad_json": 0, "polls": 0}

    def reader():
        full = {n: os.path.getsize(os.path.join(out2, n)) for n in C.OUT_FILES}
        while not stop.is_set():
            seen["polls"] += 1
            for n in C.OUT_FILES:
                try:
                    data = open(os.path.join(out2, n), "rb").read()
                except OSError:
                    continue
                if len(data) == 0 or (n != "frames.json" and not data.rstrip().endswith((b"*/", b"#endif /* LIN_CFG_H */", b"#endif /* LIN_APP_NAMES_H */")) and n.endswith(".h")):
                    seen["short"] += 1
                if n == "frames.json":
                    try:
                        json.loads(data.decode("utf-8"))
                    except ValueError:
                        seen["bad_json"] += 1
    th = threading.Thread(target=reader)
    th.start()
    for _ in range(25):
        C.run_cli(jobs[-1][0], jobs[-1][1], out2, work)
    stop.set()
    th.join()
    check("race", "a concurrent reader never sees an empty or truncated output file (%d polls)" % seen["polls"], seen["short"] == 0 and seen["bad_json"] == 0, str(seen))


# ------------------------------------------------------------------------------------------------------------------- cli
def cli(work):
    base = os.path.join(work, "h_cli")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    toml = os.path.join(C.FIXTURES, "dual.toml")
    ldf = M.BUS

    def tb(r):
        return "Traceback" in r["stderr"]

    def last(r):
        return r["stderr"].strip().splitlines()[-1] if r["stderr"].strip() else ""

    r = C.run_cli([ldf], "/nonexistent/x.toml", os.path.join(base, "o1"), work)
    check("cli", "--config names a missing file: a file:line diagnostic, exit 1", r["status"] == 1 and not tb(r), last(r))
    r = C.run_cli([ldf], base, os.path.join(base, "o2"), work)
    check("cli", "--config names a directory: a diagnostic, exit 1", r["status"] == 1 and not tb(r), last(r))
    r = C.run_cli(["/nonexistent.ldf"], toml, os.path.join(base, "o3"), work)
    check("cli", "--ldf names a missing file: a diagnostic, exit 1", r["status"] == 1 and not tb(r), last(r))
    r = C.run_cli([base], toml, os.path.join(base, "o4"), work)
    check("cli", "--ldf names a directory: a diagnostic, exit 1", r["status"] == 1 and not tb(r), last(r))
    r = C.run_cli([ldf], toml, "", work)
    check("cli", "--out '' (empty): a diagnostic, not a traceback", r["status"] in (1, 2) and not tb(r), last(r))
    r = C.run_cli([ldf, ldf], toml, os.path.join(base, "o5"), work)
    check("cli", "two --ldf files and an interface without an ldf key: exit 1 with file:line (spec/config.md section 6)", r["status"] == 1 and not tb(r) and ":" in last(r), last(r))
    r = subprocess.run([sys.executable, "-m", "lingen"], capture_output=True, text=True, env=C.env_for(work), cwd=work)
    check("cli", "no arguments: usage message, exit 2", r.returncode == 2 and "Traceback" not in r.stderr)
    r = subprocess.run([sys.executable, "-m", "lingen", "--version"], capture_output=True, text=True, env=C.env_for(work), cwd=work)
    check("cli", "--version prints a version and exits 0", r.returncode == 0 and "lin-tools" in r.stdout)
    r = subprocess.run([sys.executable, "-I", "-m", "lingen", "--version"], capture_output=True, text=True, env=C.env_for(work), cwd=work)
    check("cli", "INFO only: `PYTHONPATH=src python3 -I -m lingen` cannot find the package (-I ignores PYTHONPATH); docs say `python3 -m lingen` with src on PYTHONPATH",
          True, "exit %d: %s" % (r.returncode, r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""))
    print("     (informational) -I run: exit %d, %s" % (r.returncode, r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "ok"))
    r = C.run_cli([ldf], toml, os.path.join(base, "o6"), work, extra_args=["--no-such-flag"])
    check("cli", "unknown flag: exit 2, usage", r["status"] == 2 and not tb(r))
    r = C.run_cli([ldf], toml, os.path.join(base, "o7"), work, extra_args=["--verbose"])
    check("cli", "--verbose prints info lines and exits 0", r["status"] == 0 and "info:" in r["stderr"])
    # stdout/stderr split: warnings on stderr, `wrote` lines on stdout
    r = C.run_cli([ldf], toml, os.path.join(base, "o8"), work)
    check("cli", "warnings go to stderr, 'wrote' lines to stdout", "warning:" in r["stderr"] and r["stdout"].count("wrote ") == 4)


# ------------------------------------------------------------------------------------------------------------ pyversion
def pyversion():
    src = os.path.join(C.SRC, "lingen")
    findings = []
    names312 = {"batched": "itertools.batched (3.12)", "override": "typing.override (3.12)", "walk": "pathlib.Path.walk (3.12)",
                "sumprod": "math.sumprod (3.12)", "splitroot": "os.path.splitroot (3.12)", "monitoring": "sys.monitoring (3.12)",
                "TypeAliasType": "typing.TypeAliasType (3.12)", "get_annotations": "annotationlib / 3.14", "annotationlib": "annotationlib (3.14)",
                "Template": "string.templatelib (3.14)", "ReadOnly": "typing.ReadOnly (3.13)", "TypeIs": "typing.TypeIs (3.13)",
                "copy_replace": "copy.replace (3.13)", "removeprefix": "str.removeprefix (3.9, fine)", "UTC": "datetime.UTC (3.11, fine)",
                "NoReturn": "", "pairwise": "itertools.pairwise (3.10, fine)", "StrEnum": "enum.StrEnum (3.11, fine)", "tomllib": "tomllib (3.11, fine)",
                "fromisoformat": "", "zoneinfo": "", "ExceptionGroup": "ExceptionGroup (3.11, fine)", "TaskGroup": "asyncio.TaskGroup (3.11, fine)",
                "set_int_max_str_digits": "int string limit (3.11 on, fine)", "exact_div": "", "randbytes": "random.randbytes (3.9, fine)",
                "process_cpu_count": "os.process_cpu_count (3.13)", "is_junction": "Path.is_junction (3.12)", "cache": "functools.cache (3.9, fine)"}
    bad = {"batched", "override", "walk", "sumprod", "splitroot", "monitoring", "TypeAliasType", "get_annotations", "annotationlib", "Template",
           "ReadOnly", "TypeIs", "copy_replace", "process_cpu_count", "is_junction"}
    for fn in sorted(os.listdir(src)):
        if not fn.endswith(".py"):
            continue
        text = open(os.path.join(src, fn)).read()
        try:
            tree = ast.parse(text, feature_version=(3, 11))
        except SyntaxError as exc:
            findings.append("%s:%s: not parseable as 3.11: %s" % (fn, exc.lineno, exc.msg))
            continue
        full = ast.parse(text)
        for node in ast.walk(full):
            if isinstance(node, ast.TypeAlias if hasattr(ast, "TypeAlias") else ()):
                findings.append("%s:%d: PEP 695 type statement (3.12)" % (fn, node.lineno))
            if hasattr(ast, "TypeVar") and isinstance(node, (ast.FunctionDef, ast.ClassDef)) and getattr(node, "type_params", None):
                findings.append("%s:%d: PEP 695 generic syntax (3.12)" % (fn, node.lineno))
            if isinstance(node, ast.Attribute) and node.attr in bad:
                findings.append("%s:%d: %s" % (fn, node.lineno, names312.get(node.attr, node.attr)))
            if isinstance(node, ast.ImportFrom) and node.names and any(a.name in bad for a in node.names):
                findings.append("%s:%d: import of %s" % (fn, node.lineno, [a.name for a in node.names if a.name in bad]))
            if isinstance(node, ast.JoinedStr):
                # f-strings reusing the enclosing quote inside the replacement field only parse on 3.12+
                seg = ast.get_source_segment(text, node) or ""
                if seg[:2] in ('f"', "f'") and seg[1] in seg[2:-1] and re.search(r"\{[^}]*" + re.escape(seg[1]), seg):
                    findings.append("%s:%d: f-string reuses its own quote inside {}: 3.12+ (PEP 701)" % (fn, node.lineno))
        for m in re.finditer(r"^\s*(match\s+\S.*:|except\*)", text, re.M):
            findings.append("%s: %s (3.10/3.11 syntax: fine, noted)" % (fn, m.group(1).strip()[:30]))
    # library surface used: every attribute of the imported stdlib modules, listed for the report
    mods = {}
    for fn in sorted(os.listdir(src)):
        if fn.endswith(".py"):
            for node in ast.walk(ast.parse(open(os.path.join(src, fn)).read())):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        mods.setdefault(a.name, set()).add(fn)
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    mods.setdefault(node.module, set()).add(fn)
    real = [f for f in findings if "fine" not in f]
    check("pyversion", "no syntax or library use newer than 3.11 in src/lingen (ast with feature_version=(3,11), name scan)", not real, "; ".join(real[:6]))
    return {"findings": findings, "imports": {k: sorted(v) for k, v in mods.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    ap.add_argument("--only", default=None, help="comma-separated: determinism,outdir,race,cli,pyversion")
    args = ap.parse_args()
    work = C.work_dir(args.work)
    only = set((args.only or "determinism,outdir,race,cli,pyversion").split(","))
    out = {}
    if "determinism" in only:
        cfgs = [c for c in M.configs(work) if os.path.exists(c[2])]
        out["determinism_runs"] = determinism(work, cfgs)
    if "outdir" in only:
        outdir(work)
    if "race" in only:
        race(work)
    if "cli" in only:
        cli(work)
    if "pyversion" in only:
        out["pyversion"] = pyversion()
    out["results"] = RESULTS
    with open(os.path.join(work, "hygiene.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print("\n%d checks, %d failed" % (len(RESULTS), sum(1 for r in RESULTS if not r["ok"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
