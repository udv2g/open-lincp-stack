#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build and run the soak (tests/review/d2/soak.c) for the three bench configurations, many seeds in parallel processes.

    python3 -I tests/review/d2/soak.py [--ticks N] [--seeds K] [--seed0 S] [--jobs J] [--san] [--indep] [--configs pair,dualcmd,dualresp]
                                      [--work DIR] [--mask HEX] [--json FILE]

--ticks is per configuration and in timer ticks (TIME_OUT_UNIT_US = 500 us each), split over the seeds. The soak links the
unmodified tests/bench/vbus.c and the generated tables of tests/fixtures/bench_{pair,dualcmd,dualresp}.toml (built by the
suite's own tests/test_bench.py build()). Exit status 1 when a violation or a crash was seen. Output: one line per run, then
the aggregate: ticks, frames evaluated, faults and actions by kind, invariants checked and violated.
"""
import argparse
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (HERE, os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import support  # noqa: E402
import test_bench as tb  # noqa: E402

NAMES = {1: "pair", 2: "dualcmd", 3: "dualresp"}
CC = support.compilers()[0]


def build(cfg, work, san, mutation=None):
    d = os.path.join(work, NAMES[cfg] + ("_san" if san else "") + ("_" + mutation["id"] if mutation else ""))
    if os.path.exists(os.path.join(d, "bench")):
        return os.path.join(d, "bench")
    os.makedirs(d, exist_ok=True)
    extra = ["-DSOAK_CFG=%d" % cfg, "-O2"] + (support.sanitizer_flags(CC) if san else [])
    toml = os.path.join(support.FIXTURES, "bench_%s.toml" % NAMES[cfg])
    src = os.path.join(HERE, "soak.c")
    if mutation is None:
        return tb.build(CC, d, toml, src, extra)
    import mutate  # noqa: E402
    applied = []
    with mutate.Redirect(mutation, None, applied):
        return tb.build(CC, d, toml, src, extra)


def run_one(job):
    exe, cfg, seed, ticks, ep, mask, indep, san = job
    cmd = [exe, "--seed", str(seed), "--ticks", str(ticks), "--episode-ticks", str(ep), "--mask", mask]
    if indep and cfg != 1:
        cmd.append("--indep")
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200, env=env)
        out, err, rc = r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as exc:
        out, err, rc = (exc.stdout or ""), "timeout", -9
    return {"cfg": cfg, "seed": seed, "rc": rc, "out": out, "err": err[-3000:], "secs": time.time() - t0, "san": san}


def parse(out):
    d = {"viol": [], "faults": {}, "actions": {}, "inv": {}}
    for line in out.splitlines():
        if line.startswith("VIOLATION") or line.startswith("CRASH"):
            d["viol"].append(line)
        elif line.startswith("REPORT "):
            for k, v in re.findall(r"(\w+)=(\d+)", line):
                d[k] = int(v)
        elif line.startswith("REPORT-FAULTS"):
            for k, v in re.findall(r'"([^"]+)"=(\d+)', line):
                d["faults"][k] = int(v)
        elif line.startswith("REPORT-ACTIONS"):
            for k, v in re.findall(r'"([^"]+)"=(\d+)', line):
                d["actions"][k] = int(v)
        elif line.startswith("REPORT-SLEEP"):
            for k, v in re.findall(r"(\w+)=(\d+)", line):
                d["sleep_" + k] = int(v)
        elif line.startswith("REPORT-INV"):
            for k, a, b in re.findall(r"(\w+)=(\d+)/(\d+)", line):
                d["inv"][k] = (int(a), int(b))
    return d


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ticks", type=int, default=1000000, help="timer ticks per configuration")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2 - 1))
    ap.add_argument("--san", action="store_true", help="build with -fsanitize=address,undefined")
    ap.add_argument("--indep", action="store_true", help="dual configurations: also run the independence check (3 episodes per episode)")
    ap.add_argument("--configs", default="pair,dualcmd,dualresp")
    ap.add_argument("--episode-ticks", type=int, default=100000)
    ap.add_argument("--mask", default="0x3FF", help="enabled random actions (bit mask, see soak.c M_*)")
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "lin-d2-soak"))
    ap.add_argument("--json", default=None)
    ap.add_argument("--mutant", default=None, help="id of a mutants.py entry to build the core with (is the soak able to see it?)")
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    mutation = None
    if args.mutant:
        import mutants
        for m in mutants.all_hand():
            if m.id == args.mutant:
                mutation = m.spec()
        if mutation is None:
            raise SystemExit("unknown mutant " + args.mutant)
    wanted = [c for c, n in NAMES.items() if n in args.configs.split(",")]
    jobs = []
    for cfg in wanted:
        exe = build(cfg, args.work, args.san, mutation)
        per = max(1, args.ticks // args.seeds)
        for k in range(args.seeds):
            jobs.append((exe, cfg, args.seed0 + k, per, args.episode_ticks, args.mask, args.indep, args.san))
    t0 = time.time()
    results = []
    with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
        for r in pool.imap_unordered(run_one, jobs):
            d = parse(r["out"])
            r["parsed"] = d
            results.append(r)
            print("%-8s seed %-4d rc=%d ticks=%s frames=%s/%s violations=%d crashes=%s %.0fs%s" % (NAMES[r["cfg"]], r["seed"], r["rc"], d.get("ticks"), d.get("frames_bus0"), d.get("frames_bus1"),
                                                                                           len([v for v in d["viol"] if v.startswith("VIOLATION")]), d.get("crashes"), r["secs"],
                                                                                           ("  STDERR: " + r["err"].strip().splitlines()[0][:150]) if r["err"].strip() else ""))
            sys.stdout.flush()
    wall = time.time() - t0
    agg = {}
    viols = []
    for r in results:
        d = r["parsed"]
        a = agg.setdefault(NAMES[r["cfg"]], {"runs": 0, "ticks": 0, "frames": 0, "evaluated": 0, "episodes": 0, "faults": {}, "actions": {}, "inv": {}, "clean": 0, "park": 0, "crashes": 0, "secs": 0.0,
                                              "sleep": {}})
        a["runs"] += 1
        a["ticks"] += d.get("ticks", 0)
        a["frames"] += d.get("frames_bus0", 0) + d.get("frames_bus1", 0)
        a["evaluated"] += d.get("frames_evaluated", 0)
        a["episodes"] += d.get("episodes", 0)
        a["clean"] += d.get("clean_windows", 0)
        a["park"] += d.get("park_ticks", 0)
        a["crashes"] += d.get("crashes", 0)
        a["secs"] += r["secs"]
        for k, v in d["faults"].items():
            a["faults"][k] = a["faults"].get(k, 0) + v
        for k, v in d["actions"].items():
            a["actions"][k] = a["actions"].get(k, 0) + v
        for k, (c, v) in d["inv"].items():
            o = a["inv"].get(k, (0, 0))
            a["inv"][k] = (o[0] + c, o[1] + v)
        for k, v in d.items():
            if k.startswith("sleep_"):
                a["sleep"][k] = a["sleep"].get(k, 0) + v
        for v in d["viol"]:
            viols.append((NAMES[r["cfg"]], r["seed"], v))
        if r["rc"] not in (0, 1) or (r["rc"] != 0 and not d["viol"]):
            viols.append((NAMES[r["cfg"]], r["seed"], "run failed rc=%d: %s" % (r["rc"], r["err"].strip()[:300])))
    print()
    print("wall time %.0f s, %d runs" % (wall, len(results)))
    for name, a in agg.items():
        print("%s: %d ticks (%.0f s of bus time), %d seeds/runs, %d episodes, %d frames on the buses, %d frames evaluated by the oracle, %d fault-free windows, %d crashes, %.0f CPU s" %
              (name, a["ticks"], a["ticks"] * 0.0005, a["runs"], a["episodes"], a["frames"], a["evaluated"], a["clean"], a["crashes"], a["secs"]))
        print("   faults: " + ", ".join("%s %d" % kv for kv in a["faults"].items()))
        print("   actions: " + ", ".join("%s %d" % kv for kv in a["actions"].items()))
        print("   sleep: " + ", ".join("%s %d" % kv for kv in a["sleep"].items()))
        print("   invariants checked/violated: " + ", ".join("%s %d/%d" % (k, c, v) for k, (c, v) in a["inv"].items()))
    print("violations: %d" % len(viols))
    for name, seed, v in viols[:40]:
        print("  [%s seed %d] %s" % (name, seed, v[:300]))
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"agg": agg, "violations": viols, "wall": wall}, fh, indent=1)
    return 1 if viols else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
