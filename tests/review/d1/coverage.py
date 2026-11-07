# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Line and branch coverage (gcov) of the vendored core and the generated configuration under the host bench.

Builds each bench program with --coverage -O0 in a scratch directory (never in the repository), runs every scenario, the
timer-phase sweep (63 parameter sets, as tests/stage_c_benches.py does) and, with --d1, the review scenarios of
tests/review/d1, then merges the gcov data per source file. Needs a real gcc and its gcov (Apple's `gcc` is clang):

    python3 -I tests/review/d1/coverage.py --cc gcc-15 --gcov gcov-15 [--d1] [--out report.md] [--scratch DIR]

Takes about two minutes. Nothing is written into the repository except what --out names.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import d1lib  # noqa: E402
from d1lib import BENCH, DUALCMD_TOML, DUALRESP_TOML, PAIR_TOML, REVERSED_TOML, build, list_scenarios, read, run_scenario  # noqa: E402

# (label, toml text, C file, group). Groups: "bench" = the repository's own benches, "d1" = review scenarios
PROGRAMS = [
    ("bench_pair", read(PAIR_TOML), os.path.join(BENCH, "bench_pair.c"), "bench"),
    ("bench_dualcmd", read(DUALCMD_TOML), os.path.join(BENCH, "bench_dualcmd.c"), "bench"),
    ("bench_dualresp", read(DUALRESP_TOML), os.path.join(BENCH, "bench_dualresp.c"), "bench"),
    ("d1_pair", read(PAIR_TOML), os.path.join(HERE, "d1_pair.c"), "d1"),
    ("d1_rev", REVERSED_TOML, os.path.join(HERE, "d1_rev.c"), "d1"),
]

# parameter sets for the scenarios flagged "args"
ARGS = {
    "timeout_phase": [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)],
    "wake_pulse_thresholds": [(l,) for l in (100, 149, 151, 249, 250, 400, 5000, 6000)],
    "gts_case": [(c,) for c in range(11)],
    "responder_idle_instant": [(5000, 0), (5000, 499)],
    "responder_idle_reset_by_activity": [(0,), (1,), (2,)],
    "commander_parked_long": [(40,)],
    "rev_commander_parked_long": [(40,)],
}


def gcov_json(gcov, obj, cwd):
    r = subprocess.run([gcov, "-b", "-c", "--json-format", "--stdout", obj], cwd=cwd, capture_output=True, text=True)
    docs = []
    dec = json.JSONDecoder()
    s = r.stdout
    i = 0
    while i < len(s):
        while i < len(s) and s[i] in " \r\n\t":
            i += 1
        if i >= len(s):
            break
        d, j = dec.raw_decode(s, i)
        docs.append(d)
        i = j
    return docs


def rel(path, work):
    path = os.path.realpath(path if os.path.isabs(path) else os.path.join(work, path))
    for marker in ("core" + os.sep, "gen" + os.sep):
        k = path.find(os.sep + marker)
        if k >= 0 and path.startswith(work):
            return path[k + 1:].replace(os.sep, "/")
    if path.endswith("vbus.c"):
        return "bench/vbus.c"
    return None


def run_all(exe, label):
    """Every scenario, every parameter set; twice when the model has the first-header switch (VB_FIRST_HEADER=lost, the default, and
    processed), once otherwise."""
    ran = 0
    modes = [None]
    with open(os.path.join(BENCH, "vbus.c"), encoding="utf-8") as fh:
        if "VB_FIRST_HEADER" in fh.read():
            modes = [{"VB_FIRST_HEADER": "lost"}, {"VB_FIRST_HEADER": "processed"}]
    for env in modes:
        for name, flags in list_scenarios(exe):
            if "args" in flags:
                for a in ARGS.get(name, []):
                    run_scenario(exe, name, a, env=env)
                    ran += 1
            else:
                run_scenario(exe, name, env=env)
                ran += 1
    return ran


def unpatch(name, n):
    """Line numbers of core/lowlevel/lin.c in the build copy include patches/0001 (+3 lines after line 446); report them in the
    numbering of the vendored file upstream/mcux-lin_stack/lowlevel/lin.c. The patch's own lines (447-450 in the copy) are
    reported as line 447."""
    if name == "core/lowlevel/lin.c":
        if n > 450:
            return n - 3
        if n > 446:
            return 447
    return n


def collect(work, gcov):
    """{file: {line: [count, [branch counts...]]}} for the core, the generated config and the driver model."""
    out = {}
    for fn in sorted(os.listdir(work)):
        if not fn.endswith(".o"):
            continue
        obj = os.path.join(work, fn)
        if not os.path.exists(obj[:-2] + ".gcda"):
            continue
        for doc in gcov_json(gcov, obj, work):
            for f in doc.get("files", []):
                name = rel(f["file"], work)
                if name is None:
                    continue
                tgt = out.setdefault(name, {})
                for ln in f.get("lines", []):
                    n = unpatch(name, ln["line_number"])
                    br = [b["count"] for b in ln.get("branches", [])]
                    cur = tgt.get(n)
                    if cur is None:
                        tgt[n] = [ln["count"], br]
                    else:
                        cur[0] = max(cur[0], ln["count"])
                        for k, c in enumerate(br):
                            if k < len(cur[1]):
                                cur[1][k] = max(cur[1][k], c)
                            else:
                                cur[1].append(c)
    return out


def merge(a, b):
    """Union of two collect() results: a line is covered if either run covered it (branch slots matched by index)."""
    out = {f: {n: [v[0], list(v[1])] for n, v in lines.items()} for f, lines in a.items()}
    for f, lines in b.items():
        tgt = out.setdefault(f, {})
        for n, v in lines.items():
            cur = tgt.get(n)
            if cur is None:
                tgt[n] = [v[0], list(v[1])]
            else:
                cur[0] = max(cur[0], v[0])
                for k, c in enumerate(v[1]):
                    if k < len(cur[1]):
                        cur[1][k] = max(cur[1][k], c)
                    else:
                        cur[1].append(c)
    return out


def stats(cov):
    rows = []
    for f in sorted(cov):
        lines = cov[f]
        nl = len(lines)
        cl = sum(1 for v in lines.values() if v[0] > 0)
        nb = sum(len(v[1]) for v in lines.values())
        cb = sum(1 for v in lines.values() for c in v[1] if c > 0)
        rows.append((f, nl, cl, nb, cb))
    return rows


def ranges(nums):
    nums = sorted(nums)
    out = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else "%d-%d" % (nums[i], nums[j]))
        i = j + 1
    return ", ".join(out)


def table(rows, only=None):
    lines = ["| file | lines | covered | line % | branches | taken | branch % |", "|---|---:|---:|---:|---:|---:|---:|"]
    tl = tc = tb = tt = 0
    for f, nl, cl, nb, cb in rows:
        if only and not only(f):
            continue
        lines.append("| `%s` | %d | %d | %.1f | %d | %d | %s |" % (f, nl, cl, 100.0 * cl / nl if nl else 0.0, nb, cb, ("%.1f" % (100.0 * cb / nb)) if nb else "n/a"))
        tl += nl
        tc += cl
        tb += nb
        tt += cb
    lines.append("| **total** | %d | %d | %.1f | %d | %d | %s |" % (tl, tc, 100.0 * tc / tl if tl else 0.0, tb, tt, ("%.1f" % (100.0 * tt / tb)) if tb else "n/a"))
    return "\n".join(lines)


def is_core(f):
    return f.startswith("core/") and not f.startswith("core/include/lin_driver") or f.startswith("gen/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cc", default="gcc-15")
    ap.add_argument("--gcov", default="gcov-15")
    ap.add_argument("--d1", action="store_true", help="also run the review scenarios (tests/review/d1)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--scratch", default=None)
    ap.add_argument("--annotate", action="store_true", help="print the source text of every uncovered line")
    ap.add_argument("--json", default=None, help="write the merged per-line data here")
    args = ap.parse_args()
    base = tempfile.mkdtemp(prefix="d1cov-", dir=args.scratch)
    per = {}
    ran = {}
    gensrc = {}
    try:
        for label, toml, cfile, group in PROGRAMS:
            if group == "d1" and not args.d1:
                continue
            work = os.path.join(base, label)
            exe, gen, core = build(work, toml, [cfile], cc=args.cc, opt="-O0", extra_flags=["--coverage"])
            ran[label] = run_all(exe, label)
            per[label] = (group, collect(os.path.realpath(work), args.gcov))
            with open(os.path.join(gen, "lin_cfg.c"), encoding="utf-8") as fh:
                gensrc[label] = fh.read().split("\n")
            print("%s: %d runs" % (label, ran[label]), file=sys.stderr)
        text = []
        text.append("Programs run: " + ", ".join("%s (%d runs)" % (k, v) for k, v in ran.items()))
        union_bench = {}
        union_all = {}
        for label, (group, cov) in per.items():
            text.append("\n### %s\n" % label)
            text.append(table(stats(cov), lambda f: is_core(f)))
            if args.annotate and "gen/lin_cfg.c" in cov:
                g = cov["gen/lin_cfg.c"]
                unc = sorted(n for n, v in g.items() if v[0] == 0)
                text.append("\n`gen/lin_cfg.c` of %s, lines never executed: %s" % (label, ranges(unc) or "none"))
                for n in unc:
                    text.append("    %d: %s" % (n, gensrc[label][n - 1].strip()))
            union_all = merge({k: v for k, v in union_all.items()}, {k: v for k, v in cov.items() if k != "gen/lin_cfg.c"})
            if group == "bench":
                union_bench = merge(union_bench, {k: v for k, v in cov.items() if k != "gen/lin_cfg.c"})
        text.append("\n### Union over the repository's three benches\n")
        text.append(table(stats(union_bench), lambda f: is_core(f)))
        if args.d1:
            text.append("\n### Union over the benches and the audit scenarios\n")
            text.append(table(stats(union_all), lambda f: is_core(f)))
        srcdir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "upstream", "mcux-lin_stack")
        text.append("\n### Uncovered lines, union over everything run (lin.c lines in the numbering of the vendored file)\n")
        for f in sorted(union_all):
            if not is_core(f):
                continue
            unc = [n for n, v in union_all[f].items() if v[0] == 0]
            ub = [(n, [k for k, c in enumerate(v[1]) if c == 0]) for n, v in union_all[f].items() if v[0] > 0 and any(c == 0 for c in v[1])]
            text.append("* `%s`: lines never executed: %s" % (f, ranges(unc) or "none"))
            text.append("  lines executed with an untaken branch: %s" % (ranges([n for n, _ in ub]) or "none"))
            if f.startswith("core/") and args.annotate:
                try:
                    with open(os.path.join(srcdir, f[len("core/"):]), encoding="utf-8", errors="replace") as fh:
                        src = fh.read().split("\n")
                except OSError:
                    src = []
                for n in sorted(unc):
                    if 0 < n <= len(src):
                        text.append("    %d: %s" % (n, src[n - 1].strip()))
                for n, ks in sorted(ub):
                    if 0 < n <= len(src):
                        text.append("    %d (branches %s untaken): %s" % (n, ",".join(str(k) for k in ks), src[n - 1].strip()))
        res = "\n".join(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(res + "\n")
        else:
            print(res)
        if args.json:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump({"bench": union_bench, "all": union_all}, fh)
    finally:
        if not os.environ.get("LINTOOLS_PAIR_KEEP"):
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
