#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Mutation testing of the host bench (can the bench fail?).

A mutant is one textual change to a throw-away build of the core (family a), of the generated tables (family b: lin_cfg.c / lin_cfg.h
edited after generation) or of the driver model tests/bench/vbus.c (family c), plus a seeded batch of mechanical core mutants (family r).
It is judged by the scenarios the real suite runs: the bench programs are built by tests/test_bench.py build() itself (its function is
called, only core_copy(), generate_into() and BENCH are redirected for the duration of one build), every scenario of bench_pair,
bench_dualcmd and bench_dualresp runs in its own process, the timer-phase sweep runs with the suite's own parameter grids, and the
stock-core control builds run too.  Statuses are compared with the unmutated build:

    KILLED     some scenario that passes on the unmutated build fails (or hangs, or crashes), or a strict expected-fail starts to pass
    SURVIVED   the whole result is unchanged
    DISCARDED  the mutant does not compile (or draws a warning in our own files: the suite's build gate)
    EQUIV_OBJ  every object file is byte-identical to the unmutated build (the change is compiled out: equivalent by construction)

Survivors get a second pass with the suite's sanitizer flags (ASan+UBSan), like BenchPairSanitized; a survivor killed there counts as
KILLED (the suite runs those classes), flagged 'san'.  Nothing in the repository or in upstream/ is modified: all work happens in a
work directory (default $TMPDIR/lin-d2-work, pass --work to choose, e.g. a scratch directory).

    python3 -I tests/review/d2/mutate.py check                   every catalogue entry applies exactly where it says
    python3 -I tests/review/d2/mutate.py baseline                run the unmutated build, print the status map
    python3 -I tests/review/d2/mutate.py run [--family a|b|c|r|all] [--jobs N] [--seed S] [--random N] [--ids A01,B03] [--work DIR]
    python3 -I tests/review/d2/mutate.py san                     second pass for survivors (sanitizers); also part of 'run'
    python3 -I tests/review/d2/mutate.py report [--md]           kill-rate tables and the survivor list from the log (resumable log)
    python3 -I tests/review/d2/mutate.py one ID                  run one mutant verbosely

Target (the lite core's review): --target lite judges mutants of the lite core (lite/src/lite_core.c, family LA..LG), of its generated
tables (lite_cfg.c edited after generation, LH), of the bench's seam driver model (tests/lite/lite_uart.c, LI) and seeded mechanical edits of the
core (LR), by the suites tests/test_lite_bench.py runs (the same programs, parameter grids and sanitized classes), built by tests/lite_support.py
build_bench() itself with only LITE, LITE_TESTS, BENCH and generate_into redirected. Catalogue: tests/review/d2/mutants_lite.py. Statuses as above.
"""
import argparse
import hashlib
import json
import multiprocessing
import os
import random
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
TESTS = os.path.join(ROOT, "tests")
for _p in (HERE, TESTS, os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import support  # noqa: E402  (tests/support.py)
import test_bench as tb  # noqa: E402  (tests/test_bench.py: build())
import mutants  # noqa: E402

CC = support.compilers()[0] if support.compilers() else "cc"
SCEN_TIMEOUT = 90          # seconds per scenario process (a hang is a kill)
MUTANT_DEADLINE = 420      # seconds for all suites of one mutant

# the suite's own parameter grids for the timer-phase sweep (BenchPairPhases and BenchPairSanitized)
SWEEP = sorted(set([(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)] +
                   [(p, sp) for p in (0, 100, 250, 499) for sp in (0, 4, 8)]))

FIX = support.FIXTURES
# name, configuration, bench program, patches applied, scenario filter (None: all)
SUITES = [
    ("pair", os.path.join(FIX, "bench_pair.toml"), "bench_pair.c", True, None),
    ("dualcmd", os.path.join(FIX, "bench_dualcmd.toml"), "bench_dualcmd.c", True, None),
    ("dualresp", os.path.join(FIX, "bench_dualresp.toml"), "bench_dualresp.c", True, None),
    ("stock", os.path.join(FIX, "bench_pair.toml"), "bench_pair.c", False, ("commander_no_idle_sleep", "commander_header_from_sleep")),
    ("last", os.path.join(FIX, "bench_last.toml"), "bench_last.c", True, None),      # RV-D2-09: a commander-subscribed frame last in the buffer
    # the idle window at both ends of LP-8.3 (what tests/test_bench.py BenchPairIdle4000 and BenchPairIdle9999 run: only the window scenario)
    ("idle4000", os.path.join(FIX, "bench_pair_idle4000.toml"), "bench_pair.c", True, ("responder_idle_sleep_window",)),
    ("idle9999", os.path.join(FIX, "bench_pair_idle9999.toml"), "bench_pair.c", True, ("responder_idle_sleep_window",)),
]
SUITE_EXTRA = {"idle4000": ["-DIDLE_MS=4000"], "idle9999": ["-DIDLE_MS=9999"]}     # compiler flags of a suite (the repository's classes pass the same)
SUITE_LDF = {"last": os.path.join(FIX, "bus_last.ldf")}                               # the suites that do not use tests/fixtures/bus.ldf
SUITE_NAMES = [s[0] for s in SUITES]

TARGET = "open"        # set by --target
import lite_support as ls  # noqa: E402  (tests/lite_support.py: build_bench())
from lite.adapt import adapt_pair, adapt_last, adapt_pair_two_carriers, carrier_scenarios, CARRIERS_LDF  # noqa: E402  (tests/lite/adapt.py)
# name, configuration, bench program, adapter, LDF, compiler flags, which test methods of tests/test_lite_bench.py the class runs
LITE_SUITES = [
    ("pair", os.path.join(FIX, "bench_pair.toml"), "bench_pair.c", adapt_pair, None, [], "all"),
    ("dualcmd", os.path.join(FIX, "bench_dualcmd.toml"), "bench_dualcmd.c", None, None, [], "all"),
    ("dualresp", os.path.join(FIX, "bench_dualresp.toml"), "bench_dualresp.c", None, None, [], "all"),
    ("idle4000", os.path.join(FIX, "bench_pair_idle4000.toml"), "bench_pair.c", adapt_pair, None, ["-DIDLE_MS=4000"], "idle"),
    ("idle9999", os.path.join(FIX, "bench_pair_idle9999.toml"), "bench_pair.c", adapt_pair, None, ["-DIDLE_MS=9999"], "idle"),
    ("last", os.path.join(FIX, "bench_last.toml"), "bench_last.c", adapt_last, os.path.join(FIX, "bus_last.ldf"), [], "last"),
    ("carriers", os.path.join(FIX, "bench_pair.toml"), "bench_pair.c", adapt_pair_two_carriers, CARRIERS_LDF, [], "carriers"),   # LiteBenchPairTwoCarriers
]
LITE_SAN_SUITES = ("pair", "dualcmd", "dualresp")      # the *Sanitized classes of tests/test_lite_bench.py
LITE_PULSES = (100, 149, 150, 151, 200, 249, 250, 260, 5000, 6000)


class MutationError(Exception):
    pass


class BuildFailed(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------------------
def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def find_nth(text, old, nth):
    idx = -1
    for _ in range(nth):
        idx = text.find(old, idx + 1)
        if idx < 0:
            return -1
    return idx


def apply_text(path, old, new, nth, must=True):
    """Replace the nth occurrence of old in the file; returns the 1-based line of the replacement, or None if absent and not must."""
    text = read(path)
    idx = find_nth(text, old, nth)
    if idx < 0:
        if must:
            raise MutationError("%s: pattern not found (occurrence %d): %r" % (os.path.basename(path), nth, old[:70]))
        return None
    write(path, text[:idx] + new + text[idx + len(old):])
    return text.count("\n", 0, idx) + 1


class Redirect(object):
    """Context manager: make tests/test_bench.py build() compile the mutant instead of the pristine tree."""

    def __init__(self, spec, benchdir, applied):
        self.spec = spec
        self.benchdir = benchdir
        self.applied = applied           # list that receives (target file, line) of each application

    def __enter__(self):
        self.saved = (tb.core_copy, tb.generate_into, tb.BENCH)
        spec = self.spec
        applied = self.applied
        if spec is not None and spec["target"].startswith("core:"):
            rel = spec["target"][5:]

            def core_copy(dest, patches=True):
                support.core_copy(dest, patches=patches)
                line = apply_text(os.path.join(dest, rel), spec["old"], spec["new"], spec["nth"], must=patches)
                if line is not None:
                    applied.append((rel, line))
                return dest
            tb.core_copy = core_copy
        if spec is not None and spec["target"].startswith("gen:"):
            name = spec["target"][4:]

            def generate_into(ldf, cfg, out):
                r = support.generate_into(ldf, cfg, out)
                line = apply_text(os.path.join(out, name), spec["old"], spec["new"], spec["nth"], must=False)
                if line is not None:
                    applied.append((name, line))
                return r
            tb.generate_into = generate_into
        if self.benchdir:
            tb.BENCH = self.benchdir
        return self

    def __exit__(self, *exc):
        tb.core_copy, tb.generate_into, tb.BENCH = self.saved


def stage_bench(spec, d):
    """A scratch copy of tests/bench/ with a vbus mutation applied (family c); returns (dir, applied)."""
    dst = os.path.join(d, "bench")
    shutil.copytree(os.path.join(TESTS, "bench"), dst)
    applied = []
    if spec is not None and spec["target"].startswith("bench:"):
        name = spec["target"][6:]
        line = apply_text(os.path.join(dst, name), spec["old"], spec["new"], spec["nth"])
        applied.append((name, line))
    return dst, applied


# ---------------------------------------------------------------------------------------------------------------------------
def classify(rc, out, err):
    if rc != 0:
        return "fail"
    if "runtime error" in err or "AddressSanitizer" in err:
        return "fail"
    return "pass"


def first_failure(out, err):
    for line in (out + "\n" + err).splitlines():
        if line.startswith("FAIL") or "runtime error" in line or "ERROR: AddressSanitizer" in line or "failed" in line:
            return line.strip()[:160]
    return ""


MODES = tuple(getattr(tb, "FIRST_HEADER_MODES", ("lost",)))
# test_bench.py test_wake_pulse_thresholds: the pulse lengths (us) run against bench_pair under both first-header modes
PULSES = (100, 149, 150, 151, 200, 249, 250, 260, 5000, 6000)


def run_scenarios(exe, suite, filt, san, deadline, status, detail):
    base_env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")

    def one(key, args, mode):
        left = deadline - time.time()
        if left <= 0:
            status[key] = "hang"
            detail.setdefault(key, "mutant deadline")
            return
        env = dict(base_env, VB_FIRST_HEADER=mode)
        try:
            r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=min(SCEN_TIMEOUT, max(5, left)), env=env)
        except subprocess.TimeoutExpired:
            status[key] = "hang"
            detail.setdefault(key, "timeout")
            return
        st = classify(r.returncode, r.stdout, r.stderr)
        if r.returncode < 0:
            st = "fail"
        status[key] = st
        if st == "fail":
            detail[key] = first_failure(r.stdout, r.stderr) or ("rc=%d" % r.returncode)

    try:
        lst = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=30, env=base_env)
    except subprocess.TimeoutExpired:
        status["%s/list" % suite] = "hang"
        return
    rows = [line.split() for line in lst.stdout.splitlines() if line.strip()]
    if lst.returncode != 0 or not rows:
        status["%s/list" % suite] = "fail"
        return
    for name, *flags in rows:
        if filt is not None and name not in filt:
            continue
        if "args" in flags:
            if suite == "pair" and name == "timeout_phase":
                grid = SWEEP if not san else [(p, sp) for p in (0, 100, 250, 499) for sp in (0, 4, 8)]
                for p, sp in grid:
                    one("%s/%s(%d,%d)@lost" % (suite, name, p, sp), [name, str(p), str(sp)], "lost")
            elif name == "responder_idle_sleep_window":
                for ph in (0, 250, 499):
                    one("%s/%s(%d)@lost" % (suite, name, ph), [name, str(ph)], "lost")
            elif suite == "pair" and name == "wake_pulse_thresholds":
                for n in PULSES:
                    for mode in MODES:
                        one("%s/%s(%d)@%s" % (suite, name, n, mode), [name, str(n)], mode)
            continue
        for mode in MODES:
            one("%s/%s@%s" % (suite, name, mode), [name], mode)


def build_suite(d, suite, toml, src, patches, san, benchdir, spec, applied):
    extra = support.sanitizer_flags(CC) if san else []
    extra = list(extra) + SUITE_EXTRA.get(suite, [])
    if san and not extra:
        raise BuildFailed("no sanitizer support")
    os.makedirs(d, exist_ok=True)
    with Redirect(spec, benchdir, applied):
        try:
            return tb.build(CC, d, toml, src, extra, patches=patches, ldf=SUITE_LDF.get(suite))
        except AssertionError as exc:
            raise BuildFailed(str(exc))
        except MutationError:
            raise


def objects_digest(d):
    out = {}
    for name in sorted(os.listdir(d)):
        if name.endswith(".o"):
            with open(os.path.join(d, name), "rb") as fh:
                out[name] = hashlib.sha1(fh.read()).hexdigest()
    return out


def evaluate(spec, work, san=False, suites=None, keep=False, want_objects=True):
    """Build and run the suites for one mutant (spec None: the unmutated build). Returns a result dict."""
    if TARGET == "lite":
        return evaluate_lite(spec, work, san=san, suites=suites, keep=keep)
    t0 = time.time()
    deadline = t0 + MUTANT_DEADLINE
    tag = (spec["id"] if spec else "baseline") + ("_san" if san else "")
    mdir = os.path.join(work, "m_" + tag)
    shutil.rmtree(mdir, ignore_errors=True)
    os.makedirs(mdir)
    benchdir = None
    applied = []
    res = {"status": {}, "detail": {}, "objects": {}, "applied": applied, "build": "ok", "reason": ""}
    try:
        if spec is not None and spec["target"].startswith("bench:"):
            benchdir, ap = stage_bench(spec, mdir)
            applied.extend(ap)
        for name, toml, src, patches, filt in SUITES:
            if suites is not None and name not in suites:
                continue
            if spec is not None and spec["target"].startswith("gen:") and name == "stock":
                continue
            sdir = os.path.join(mdir, name)
            try:
                exe = build_suite(sdir, name, toml, src, patches, san, benchdir, spec, applied)
            except BuildFailed as exc:
                res["build"] = "failed"
                res["reason"] = ("%s: %s" % (name, str(exc).replace("\n", " ")[:300]))
                return res
            res["objects"][name] = objects_digest(sdir)
            if want_objects and spec is not None and name != "stock":
                pass
            run_scenarios(exe, name, filt, san, deadline, res["status"], res["detail"])
            if not keep:
                for f in os.listdir(sdir):
                    if f.endswith(".o"):
                        pass
    except MutationError as exc:
        res["build"] = "inapplicable"
        res["reason"] = str(exc)
        return res
    finally:
        res["secs"] = round(time.time() - t0, 1)
        if not keep:
            shutil.rmtree(mdir, ignore_errors=True)
    return res


# ---- the lite target ---------------------------------------------------------------------------------------------------------
def lite_runs(src, kind, san):
    """The parameterised runs (scenario, list of argument lists, first-header modes) that the class of tests/test_lite_bench.py for this suite makes."""
    text = read(os.path.join(TESTS, "bench", src))      # has_scenario() of the test reads the original bench source

    def has(n):
        return n in text
    m1, m2 = MODES[:1], MODES
    out = []
    windows = [(n, [[p] for p in (0, 100, 250, 400, 499)], m1) for n in ("idle_window_complete", "idle_window_cut_header", "idle_window_cut_response")] if has("idle_window_cut_header") else []
    if kind == "carriers":                               # LiteBenchPairTwoCarriers: its own scenarios only, no sweeps
        return out
    if kind == "idle":
        if has("responder_idle_sleep_window"):
            out.append(("responder_idle_sleep_window", [[0], [250], [499]], m1))
        return out + windows
    if has("driver_config_untouched"):
        out.append(("driver_config_untouched", [[0]], m2))
    if kind == "last":
        return out + windows
    if src == "bench_pair.c":
        out.append(("no_start_timeout_never_early", [[p, sp] for p in range(0, 500, 20) for sp in (4, 12, 21)] + [[499, 21], [1, 21], [250, 21]], m1))
    if has("wake_pulse_thresholds"):
        out.append(("wake_pulse_thresholds", [[n] for n in LITE_PULSES], m2))
    if has("flag_implies_data"):
        out.append(("flag_implies_data", [[p, o] for p in (2000, 2100, 2250) for o in range(0, 2000, 250)], m1))
    if has("sch_start_latency"):
        out.append(("sch_start_latency", [[0], [1], [2]], m2))
    if has("responder_idle_sleep_window"):
        out.append(("responder_idle_sleep_window", [[0], [250], [499]], m1))
    if has("timeout_phase"):
        grid = ([[p, sp] for p in (0, 100, 250, 499) for sp in (0, 4, 8)] if san else
                [[p, sp] for p in range(0, 500, 25) for sp in (0, 4, 8)] + [[499, 8], [1, 8], [250, 8]])
        out.append(("timeout_phase", grid, m1))
    return out + windows


def run_scenarios_lite(exe, suite, src, kind, san, deadline, status, detail):
    base_env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")

    def one(key, args, mode):
        left = deadline - time.time()
        if left <= 0:
            status[key] = "hang"
            detail.setdefault(key, "mutant deadline")
            return
        try:
            r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=min(SCEN_TIMEOUT, max(5, left)), env=dict(base_env, VB_FIRST_HEADER=mode))
        except subprocess.TimeoutExpired:
            status[key] = "hang"
            detail.setdefault(key, "timeout")
            return
        st = classify(r.returncode, r.stdout, r.stderr)
        status[key] = st
        if st == "fail":
            detail[key] = first_failure(r.stdout, r.stderr) or ("rc=%d" % r.returncode)

    try:
        lst = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=30, env=base_env)
    except subprocess.TimeoutExpired:
        status["%s/list" % suite] = "hang"
        return
    rows = [line.split() for line in lst.stdout.splitlines() if line.strip()]
    if lst.returncode != 0 or not rows:
        status["%s/list" % suite] = "fail"
        return
    if kind == "carriers":                               # LiteBenchPairTwoCarriers.test_scenarios: the scenarios of lite_carriers_scenarios.inc, both first-header models
        for name in carrier_scenarios():
            for mode in MODES:
                one("%s/%s@%s" % (suite, name, mode), [name], mode)
    elif kind != "idle":                                 # test_scenarios: every scenario without parameters, both first-header models
        for name, *flags in rows:
            if "args" in flags:
                continue
            if "xfail" in flags:
                status["%s/%s/xfail-flag" % (suite, name)] = "fail"     # the test asserts no scenario is an expected failure on the lite core
            for mode in MODES:
                one("%s/%s@%s" % (suite, name, mode), [name], mode)
    for name, grid, modes in lite_runs(src, kind, san):
        for a in grid:
            for mode in modes:
                one("%s/%s(%s)@%s" % (suite, name, ",".join(str(x) for x in a), mode), [name] + [str(x) for x in a], mode)


def stage_lite(spec, mdir):
    """Scratch copies for a lite mutant: lite/ (target lite:), tests/lite/ (litemodel:), tests/bench/ (bench:). Returns (stage dict, applied)."""
    stage, applied = {}, []
    if spec is None:
        return stage, applied
    t = spec["target"]
    if t.startswith("lite:"):
        dst = os.path.join(mdir, "lite")
        shutil.copytree(os.path.join(ROOT, "lite"), dst)
        applied.append((t[5:], apply_text(os.path.join(dst, t[5:]), spec["old"], spec["new"], spec["nth"])))
        stage["lite"] = dst
    elif t.startswith("litemodel:"):
        dst = os.path.join(mdir, "tl")
        shutil.copytree(os.path.join(TESTS, "lite"), dst, ignore=shutil.ignore_patterns("__pycache__"))
        applied.append((t[10:], apply_text(os.path.join(dst, t[10:]), spec["old"], spec["new"], spec["nth"])))
        stage["tl"] = dst
    elif t.startswith("bench:"):
        dst, ap = stage_bench(spec, mdir)
        applied.extend(ap)
        stage["bench"] = dst
    return stage, applied


def build_suite_lite(d, st, san, spec, stage, applied):
    name, toml, src, adapt, ldf, cflags, kind = st
    extra = (list(support.sanitizer_flags(CC)) if san else []) + list(cflags)
    if san and not support.sanitizer_flags(CC):
        raise BuildFailed("no sanitizer support")
    saved = (ls.LITE, ls.LITE_TESTS, ls.BENCH, ls.generate_into)
    os.makedirs(d, exist_ok=True)
    try:
        if "lite" in stage:
            ls.LITE = stage["lite"]
        if "tl" in stage:
            ls.LITE_TESTS = stage["tl"]
        if "bench" in stage:
            ls.BENCH = stage["bench"]
        if spec is not None and spec["target"].startswith("litegen:"):
            fname = spec["target"][8:]

            def gi(ldf_, cfg, out):
                r = support.generate_into(ldf_, cfg, out)
                line = apply_text(os.path.join(out, fname), spec["old"], spec["new"], spec["nth"], must=False)
                if line is not None:
                    applied.append((fname + "@" + name, line))
                return r
            ls.generate_into = gi
        return ls.build_bench(CC, d, toml, src, extra, ldf=ldf, adapt=adapt)
    except AssertionError as exc:
        raise BuildFailed(str(exc))
    finally:
        ls.LITE, ls.LITE_TESTS, ls.BENCH, ls.generate_into = saved


def evaluate_lite(spec, work, san=False, suites=None, keep=False):
    t0 = time.time()
    deadline = t0 + MUTANT_DEADLINE
    tag = (spec["id"] if spec else "baseline") + ("_san" if san else "")
    mdir = os.path.join(work, "m_" + tag)
    shutil.rmtree(mdir, ignore_errors=True)
    os.makedirs(mdir)
    res = {"status": {}, "detail": {}, "objects": {}, "applied": [], "build": "ok", "reason": "", "skipped": []}
    try:
        stage, applied = stage_lite(spec, mdir)
        res["applied"] = applied
        for st in LITE_SUITES:
            name = st[0]
            if suites is not None and name not in suites:
                continue
            if san and name not in LITE_SAN_SUITES:
                continue
            before = len(applied)
            sdir = os.path.join(mdir, name)
            try:
                exe = build_suite_lite(sdir, st, san, spec, stage, applied)
            except BuildFailed as exc:
                res["build"] = "failed"
                res["reason"] = "%s: %s" % (name, str(exc).replace("\n", " ")[:300])
                return res
            res["objects"][name] = objects_digest(sdir)
            if spec is not None and spec["target"].startswith("litegen:") and len(applied) == before:
                res["skipped"].append(name)       # the edit does not occur in this suite's tables: identical to the baseline, not re-run
                continue
            run_scenarios_lite(exe, name, st[2], st[6], san, deadline, res["status"], res["detail"])
    except MutationError as exc:
        res["build"] = "inapplicable"
        res["reason"] = str(exc)
        return res
    finally:
        res["secs"] = round(time.time() - t0, 1)
        if not keep:
            shutil.rmtree(mdir, ignore_errors=True)
    return res


def evaluate_judged(spec, work, baseline, san=False):
    """evaluate() restricted to the suites in which the mutation can have an effect, then compare with the baseline."""
    suites = None
    if spec is not None and spec["target"].startswith("gen:"):
        suites = [n for n in SUITE_NAMES if n != "stock"]
    res = evaluate(spec, work, san=san, suites=suites)
    return res


def verdict_from(res, baseline_status, baseline_objects):
    if res["build"] == "failed":
        return "DISCARDED", [], res["reason"]
    if res["build"] == "inapplicable":
        return "DISCARDED", [], "inapplicable: " + res["reason"]
    killers = []
    for key, st in sorted(res["status"].items()):
        if baseline_status.get(key) != st:
            killers.append(key)
    if killers:
        return "KILLED", killers, ""
    # no behavioural difference: identical objects mean equivalent by construction
    same = True
    for suite, objs in res["objects"].items():
        if objs != baseline_objects.get(suite):
            same = False
    if same:
        return "EQUIV_OBJ", [], ""
    return "SURVIVED", [], ""


# ---------------------------------------------------------------------------------------------------------------------------
def load_baseline(work, san=False):
    path = os.path.join(work, "baseline%s.json" % ("_san" if san else ""))
    if os.path.exists(path):
        return json.loads(read(path))
    res = evaluate(None, work, san=san)
    if res["build"] != "ok":
        raise SystemExit("baseline does not build: %s" % res["reason"])
    doc = {"status": res["status"], "objects": res["objects"], "secs": res["secs"]}
    write(path, json.dumps(doc, indent=1, sort_keys=True))
    return doc


def catalogue(args):
    fams = args.family
    if TARGET == "lite":
        import mutants_lite
        hand = mutants_lite.all_hand()
        specs = [m for m in hand if fams in ("all", m.fam)]
        out = []
        for m in specs:
            d = m.spec()
            d["desc"] = m.desc
            d["hint"] = m.hint
            out.append(d)
        if fams in ("all", "LR") and args.random:
            out.extend(random_mutants_lite(args.random, args.seed))
        if args.ids:
            want = set(args.ids.split(","))
            out = [d for d in out if d["id"] in want]
        return out
    hand = mutants.all_hand()
    specs = [m for m in hand if fams in ("all", m.fam)]
    out = []
    for m in specs:
        d = m.spec()
        d["desc"] = m.desc
        d["hint"] = m.hint
        out.append(d)
    if fams in ("all", "r") and args.random:
        out.extend(random_mutants(args.random, args.seed))
    if args.ids:
        want = set(args.ids.split(","))
        out = [d for d in out if d["id"] in want]
    return out


# ---- seeded mechanical mutants (family r) ------------------------------------------------------------------------------
RANDOM_FILES = ["lowlevel/lin.c", "coreapi/lin_common_proto.c", "coreapi/lin_common_api.c", "coreapi/lin_lin21_proto.c"]
OPS = [("<=", "<"), ("<", "<="), (">=", ">"), (">", ">="), ("==", "!="), ("!=", "=="), ("&&", "||"), ("||", "&&"),
       (" + ", " - "), (" - ", " + "), ("|=", "="), ("&=", "|=")]
CONST_RE = re.compile(r"\b(0x[0-9A-Fa-f]+|[0-9]+)U\b")


def strip_comments_mask(text):
    """Boolean mask: True for characters that are code (not in comments, string/char literals, or preprocessor lines)."""
    mask = [True] * len(text)
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                mask[k] = False
            i = j
        elif text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                mask[k] = False
            i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            for k in range(i, min(n, j + 1)):
                mask[k] = False
            i = j + 1
        else:
            i += 1
    # preprocessor lines (and their continuations)
    pos = 0
    cont = False
    for line in text.split("\n"):
        end = pos + len(line)
        if cont or line.lstrip().startswith("#"):
            for k in range(pos, min(end + 1, n)):
                mask[k] = False
            cont = line.rstrip().endswith("\\")
        pos = end + 1
    return mask


def random_sites(core_dir, files=None):
    sites = []
    for rel in (files or RANDOM_FILES):
        text = read(os.path.join(core_dir, rel))
        mask = strip_comments_mask(text)
        for old, new in OPS:
            for m in re.finditer(re.escape(old), text):
                if not all(mask[m.start():m.end()]):
                    continue
                if old in ("<", ">") and (text[m.end():m.end() + 1] in ("=", "<", ">") or text[m.start() - 1:m.start()] in ("<", ">", "-")):
                    continue
                if old in (" - ",) and "->" in text[m.start():m.end() + 1]:
                    continue
                sites.append((rel, m.start(), old, new))
        for m in CONST_RE.finditer(text):
            if not all(mask[m.start():m.end()]):
                continue
            v = m.group(1)
            val = int(v, 16) if v.lower().startswith("0x") else int(v)
            if val in (0, 1):
                newv = str(1 - val)
            elif val < 255:
                newv = str(val - 1)
            else:
                newv = str(val - 1)
            sites.append((rel, m.start(), m.group(0), newv + "U"))
    return sites


def random_mutants(n, seed):
    tmp = tempfile.mkdtemp(prefix="lin-d2-sites-")
    try:
        core = support.core_copy(os.path.join(tmp, "core"))
        sites = random_sites(core)
        rnd = random.Random(seed)
        picks = rnd.sample(range(len(sites)), min(n, len(sites)))
        out = []
        for k, si in enumerate(sorted(picks)):
            rel, pos, old, new = sites[si]
            text = read(os.path.join(core, rel))
            # nth occurrence index of this exact text up to pos
            nth = text.count(old, 0, pos) + 1
            # context to make the line readable in the report
            ls = text.rfind("\n", 0, pos) + 1
            le = text.find("\n", pos)
            ctx = text[ls:le].strip()
            out.append({"id": "R%03d" % (k + 1), "fam": "r", "target": "core:" + rel, "old": old, "new": new, "nth": nth, "suites": None,
                        "desc": "seed %d: '%s' -> '%s' in: %s" % (seed, old.strip(), new.strip(), ctx[:90]), "hint": ""})
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def random_mutants_lite(n, seed):
    """Family LR: the same mechanical operators over the lite core (lite/src/lite_core.c), seeded; ids LR001.."""
    rel = "src/lite_core.c"
    sites = random_sites(os.path.join(ROOT, "lite"), [rel])
    rnd = random.Random(seed)
    picks = rnd.sample(range(len(sites)), min(n, len(sites)))
    text = read(os.path.join(ROOT, "lite", rel))
    out = []
    for k, si in enumerate(sorted(picks)):
        _, pos, old, new = sites[si]
        nth = text.count(old, 0, pos) + 1
        ls_ = text.rfind("\n", 0, pos) + 1
        le = text.find("\n", pos)
        out.append({"id": "LR%03d" % (k + 1), "fam": "LR", "target": "lite:" + rel, "old": old, "new": new, "nth": nth, "suites": None,
                    "desc": "seed %d: '%s' -> '%s' in: %s" % (seed, old.strip(), new.strip(), text[ls_:le].strip()[:90]), "hint": "",
                    "line": text.count("\n", 0, pos) + 1})
    return out


# ---- locating a mutation in the upstream file -------------------------------------------------------------------------------
def upstream_line(spec):
    """Line of the mutation in the unpatched upstream file for core mutants (None for a hunk added by a patch)."""
    if not spec["target"].startswith("core:"):
        return None
    path = os.path.join(support.CORE, spec["target"][5:])
    text = read(path)
    idx = find_nth(text, spec["old"], spec["nth"])
    if idx < 0:
        return None
    return text.count("\n", 0, idx) + 1


# ---- worker -----------------------------------------------------------------------------------------------------------------
def _worker(job):
    spec, work, san = job
    t0 = time.time()
    try:
        res = evaluate_judged(spec, work, None, san=san)
    except Exception as exc:  # noqa: BLE001  (the harness must survive any one mutant)
        res = {"build": "failed", "reason": "harness exception: %r" % exc, "status": {}, "detail": {}, "objects": {}, "applied": [], "secs": 0}
    res["id"] = spec["id"]
    res["wall"] = round(time.time() - t0, 1)
    return res


def spec_hash(spec):
    return hashlib.sha1(json.dumps({k: spec[k] for k in ("target", "old", "new", "nth")}, sort_keys=True).encode()).hexdigest()[:12]


def read_log(path):
    done = {}
    if os.path.exists(path):
        for line in read(path).splitlines():
            if line.strip():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                done[d["id"]] = d
    return done


def append_log(path, doc):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, sort_keys=True) + "\n")


def cmd_run(args):
    work = args.work
    os.makedirs(work, exist_ok=True)
    base = load_baseline(work)
    specs = catalogue(args)
    logp = os.path.join(work, "results.jsonl")
    done = read_log(logp)
    todo = [s for s in specs if args.redo or s["id"] not in done or done[s["id"]].get("hash") != spec_hash(s)]
    print("%d mutants selected, %d already logged, %d to run, %d jobs" % (len(specs), len(specs) - len(todo), len(todo), args.jobs))
    t0 = time.time()
    if todo:
        ctx = multiprocessing.get_context("fork")
        with ctx.Pool(processes=args.jobs, maxtasksperchild=1) as pool:
            for res in pool.imap_unordered(_worker, [(s, work, False) for s in todo]):
                spec = next(s for s in todo if s["id"] == res["id"])
                verdict, killers, why = verdict_from(res, base["status"], base["objects"])
                doc = {"id": spec["id"], "fam": spec["fam"], "target": spec["target"], "desc": spec["desc"], "hint": spec["hint"], "hash": spec_hash(spec),
                       "verdict": verdict, "killers": killers, "why": why, "applied": res.get("applied", []), "secs": res.get("wall"),
                       "first_fail": {k: res["detail"].get(k, "") for k in killers[:4]}, "upstream_line": upstream_line(spec), "san": False,
                       "old": spec["old"], "new": spec["new"], "nth": spec["nth"]}
                append_log(logp, doc)
                print("%-5s %-9s %-44s %s %s" % (spec["id"], verdict, ",".join(killers[:2])[:44], why[:80], "%.0fs" % res.get("wall", 0)))
                sys.stdout.flush()
    print("first pass wall time %.0f s" % (time.time() - t0))
    if not args.no_san:
        cmd_san(args)


def cmd_san(args):
    work = args.work
    logp = os.path.join(work, "results.jsonl")
    done = read_log(logp)
    base = load_baseline(work, san=True)
    allspecs = {s["id"]: s for s in catalogue(argparse.Namespace(family="all", random=args.random, seed=args.seed, ids=None))}
    todo = [allspecs[i] for i, d in done.items() if d["verdict"] == "SURVIVED" and not d.get("san_done") and i in allspecs]
    print("sanitizer pass for %d survivors" % len(todo))
    if not todo:
        return
    t0 = time.time()
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(processes=args.jobs, maxtasksperchild=1) as pool:
        for res in pool.imap_unordered(_worker, [(s, work, True) for s in todo]):
            verdict, killers, why = verdict_from(res, base["status"], base["objects"])
            d = done[res["id"]]
            d["san_done"] = True
            d["san_verdict"] = verdict
            d["san_killers"] = killers
            d["san_first_fail"] = {k: res["detail"].get(k, "") for k in killers[:3]}
            if verdict == "KILLED":
                d["verdict"] = "KILLED"
                d["san"] = True
                d["killers"] = killers
                d["first_fail"] = d["san_first_fail"]
            print("%-5s san:%-9s %s" % (res["id"], verdict, ",".join(killers[:2])))
    write(logp, "".join(json.dumps(d, sort_keys=True) + "\n" for d in done.values()))
    print("sanitizer pass wall time %.0f s" % (time.time() - t0))


# ---- check / baseline / one / report ----------------------------------------------------------------------------------------
def cmd_check_lite(args):
    tmp = os.path.join(args.work, "check")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    bad = 0
    gens = []
    for st in LITE_SUITES:
        g = os.path.join(tmp, "gen_" + st[0])
        cfg = write_tmp(os.path.join(tmp, st[0] + ".toml"), ls.lite_config(st[1]))
        support.generate_into(st[4] or support.BUS_LDF, cfg, g)
        gens.append(g)
    for spec in catalogue(args):
        t = spec["target"]
        if t.startswith("lite:"):
            texts = [read(os.path.join(ROOT, "lite", t[5:]))]
        elif t.startswith("litegen:"):
            texts = [read(os.path.join(g, t[8:])) for g in gens]
        elif t.startswith("litemodel:"):
            texts = [read(os.path.join(TESTS, "lite", t[10:]))]
        else:
            texts = [read(os.path.join(TESTS, "bench", t[6:]))]
        counts = [x.count(spec["old"]) for x in texts]
        if not any(c >= spec["nth"] for c in counts):
            bad += 1
            print("BAD %s %s occurrences=%s nth=%d" % (spec["id"], t, counts, spec["nth"]))
        elif spec["nth"] == 1 and any(c > 1 for c in counts) and not t.startswith("litegen:"):
            print("note %s: pattern occurs %s times; the first occurrence is mutated" % (spec["id"], counts))
    print("checked %d; %d problem(s)" % (len(catalogue(args)), bad))
    return 1 if bad else 0


def write_tmp(path, text):
    write(path, text)
    return path


def cmd_check(args):
    if TARGET == "lite":
        return cmd_check_lite(args)
    tmp = tempfile.mkdtemp(prefix="lin-d2-check-")
    bad = 0
    try:
        core = support.core_copy(os.path.join(tmp, "core"))
        stock = support.core_copy(os.path.join(tmp, "stock"), patches=False)
        gens = {}
        for name, toml, src, patches, filt in SUITES[:3]:
            g = os.path.join(tmp, "gen_" + name)
            support.generate_into(support.BUS_LDF, toml, g)
            gens[name] = g
        for spec in catalogue(args):
            text_by = []
            t = spec["target"]
            if t.startswith("core:"):
                text_by = [read(os.path.join(core, t[5:]))]
            elif t.startswith("gen:"):
                text_by = [read(os.path.join(g, t[4:])) for g in gens.values()]
            else:
                text_by = [read(os.path.join(TESTS, "bench", t[6:]))]
            counts = [x.count(spec["old"]) for x in text_by]
            ok = any(c >= spec["nth"] for c in counts)
            if not ok:
                bad += 1
                print("BAD %s %s occurrences=%s nth=%d" % (spec["id"], t, counts, spec["nth"]))
            elif spec["nth"] == 1 and any(c > 1 for c in counts):
                print("note %s: pattern occurs %s times; the first occurrence is mutated" % (spec["id"], counts))
        print("checked; %d problem(s)" % bad)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


def cmd_baseline(args):
    os.makedirs(args.work, exist_ok=True)
    for san in (False, True):
        path = os.path.join(args.work, "baseline%s.json" % ("_san" if san else ""))
        if os.path.exists(path):
            os.remove(path)
        doc = load_baseline(args.work, san=san)
        st = doc["status"]
        npass = sum(1 for v in st.values() if v == "pass")
        fails = sorted(k for k, v in st.items() if v != "pass")
        print("%s baseline: %d runs, %d pass, non-passing (expected xfail): %s, %.0f s" % ("sanitized" if san else "plain", len(st), npass, fails, doc["secs"]))
    # determinism of the object files (needed for the EQUIV_OBJ test)
    a = evaluate(None, args.work, suites=["pair"], keep=False)
    b = load_baseline(args.work)
    print("object files reproducible:", a["objects"]["pair"] == b["objects"]["pair"])


def cmd_one(args):
    os.makedirs(args.work, exist_ok=True)
    base = load_baseline(args.work)
    specs = catalogue(args)
    for s in specs:
        res = evaluate_judged(s, args.work, base)
        verdict, killers, why = verdict_from(res, base["status"], base["objects"])
        print(s["id"], verdict, why)
        print("  applied:", res.get("applied"))
        for k in killers:
            print("  %s: %s -> %s %s" % (k, base["status"].get(k), res["status"].get(k), res["detail"].get(k, "")))
        print("  secs", res.get("secs"))


def fmt_where(d):
    ap = d.get("applied") or []
    up = d.get("upstream_line")
    if ap:
        f, line = ap[0]
        s = "%s:%s" % (f, line)
        if up and d["target"].startswith("core:") and up != line:
            s += " (upstream %s)" % up
        return s
    return d["target"]


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


def cmd_report(args):
    logp = os.path.join(args.work, "results.jsonl")
    done = read_log(logp)
    fams = [("a", "core (hand-chosen)"), ("b", "generated tables"), ("c", "driver model vbus"), ("r", "core (seeded mechanical)")]
    if TARGET == "lite":
        import mutants_lite
        fams = list(mutants_lite.FAMILIES)
    rows = []
    tot = {"gen": 0, "disc": 0, "eq": 0, "kill": 0, "surv": 0, "secs": 0.0}
    for f, name in fams:
        ds = [d for d in done.values() if d["fam"] == f]
        if not ds:
            continue
        disc = sum(1 for d in ds if d["verdict"] == "DISCARDED")
        eq = sum(1 for d in ds if d["verdict"] == "EQUIV_OBJ")
        kill = sum(1 for d in ds if d["verdict"] == "KILLED")
        surv = sum(1 for d in ds if d["verdict"] == "SURVIVED")
        san = sum(1 for d in ds if d["verdict"] == "KILLED" and d.get("san"))
        counted = kill + surv
        rate = "%.0f%%" % (100.0 * kill / counted) if counted else "n/a"
        secs = sum(d.get("secs") or 0 for d in ds)
        rows.append((name, len(ds), disc, eq, kill, "%d" % san, surv, rate, "%.0f" % secs))
        tot["gen"] += len(ds)
        tot["disc"] += disc
        tot["eq"] += eq
        tot["kill"] += kill
        tot["surv"] += surv
        tot["secs"] += secs
    print(table(rows, ["family", "generated", "discarded", "equiv (identical objects)", "killed", "(of which only by sanitizers)", "survived", "kill rate (killed / (killed + survived))", "mutant CPU s"]))
    print()
    print("total: %d generated, %d discarded, %d identical-object equivalents, %d killed, %d survived" % (tot["gen"], tot["disc"], tot["eq"], tot["kill"], tot["surv"]))
    print()
    surv = sorted((d for d in done.values() if d["verdict"] == "SURVIVED"), key=lambda d: d["id"])
    cov = None
    if getattr(args, "cov", None) and os.path.exists(args.cov):
        cov = json.loads(read(args.cov))

    def reached(d):
        """'run' / 'never run' for a core mutant: does the bench execute the mutated line (the first code line at or after it)?"""
        if cov is None or not d.get("applied") or not d["target"].startswith("core:"):
            return ""
        f, line = d["applied"][0]
        c = cov.get(f)
        if c is None:
            return "n/a"
        for ln in range(line, line + 4):
            if ln in c["executed"]:
                return "run"
            if ln in c["unexecuted"]:
                return "never run"
        return "not code"

    rows = [(d["id"], fmt_where(d), d["desc"], d.get("hint", ""), reached(d)) for d in surv]
    print("Survivors:")
    print(table(rows, ["id", "where", "change", "prediction", "bench executes the line"]))
    print()
    disc = sorted((d for d in done.values() if d["verdict"] == "DISCARDED"), key=lambda d: d["id"])
    print("Discarded:")
    print(table([(d["id"], d["desc"][:80], d["why"][:110]) for d in disc], ["id", "change", "why"]))
    print()
    eqs = sorted((d for d in done.values() if d["verdict"] == "EQUIV_OBJ"), key=lambda d: d["id"])
    print("Identical objects:")
    print(table([(d["id"], fmt_where(d), d["desc"][:90]) for d in eqs], ["id", "where", "change"]))
    print()
    kills = sorted((d for d in done.values() if d["verdict"] == "KILLED"), key=lambda d: d["id"])
    print("Killed:")
    print(table([(d["id"], fmt_where(d), d["desc"][:70], (d["killers"][0] if d["killers"] else "") + (" (+%d)" % (len(d["killers"]) - 1) if len(d["killers"]) > 1 else "") + (" [san]" if d.get("san") else "")) for d in kills], ["id", "where", "change", "first scenario that failed"]))
    # which scenarios kill, and which never do
    base = load_baseline(args.work)
    count = {}
    for d in kills:
        for k in d["killers"]:
            count[k] = count.get(k, 0) + 1
    names = sorted(set(re.sub(r"\(.*\)", "", k).split("@")[0] for k in base["status"]))
    print()
    print("Kill matrix by scenario (number of mutants it kills; a scenario at 0 kills nothing the others do not):")
    per = {}
    for k, c in count.items():
        n = re.sub(r"\(.*\)", "", k).split("@")[0]
        per[n] = per.get(n, 0) + c
    print(table([(n, per.get(n, 0)) for n in names], ["scenario", "kills"]))
    unique = {}
    for d in kills:
        ks = set(re.sub(r"\(.*\)", "", k).split("@")[0] for k in d["killers"])
        if len(ks) == 1:
            unique[next(iter(ks))] = unique.get(next(iter(ks)), 0) + 1
    print()
    print("Mutants killed by exactly one scenario:", ", ".join("%s: %d" % (k, v) for k, v in sorted(unique.items())))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "baseline", "run", "san", "report", "one"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--family", default="all", choices=["all", "a", "b", "c", "r", "LA", "LB", "LC", "LD", "LE", "LF", "LG", "LH", "LI", "LR"])
    ap.add_argument("--target", default="open", choices=["open", "lite"])
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2 - 1))
    ap.add_argument("--seed", type=int, default=20261017)
    ap.add_argument("--random", type=int, default=0, help="number of seeded mechanical core mutants (family r)")
    ap.add_argument("--ids", default=None)
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "lin-d2-work"))
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--no-san", action="store_true")
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--cov", default=None, help="reach.json from reach.py: marks survivors whose line the bench never executes")
    args = ap.parse_args(argv)
    global TARGET
    TARGET = args.target
    if args.cmd == "one" and args.rest:
        args.ids = args.rest[0]
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "baseline":
        return cmd_baseline(args)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "san":
        return cmd_san(args)
    if args.cmd == "one":
        return cmd_one(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
