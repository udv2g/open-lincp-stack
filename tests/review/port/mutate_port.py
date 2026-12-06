#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Mutation testing of the S12X port's host tests (can the port's own tests fail?).

A mutant is one textual replacement in a THROW-AWAY COPY of ports/s12x-xgate/ (the engine linp_engine.c, the CPU side linp_cpu.c, the seam
linp_seam.c, linp_data.c, and the headers in include/); the repository is never modified. It is judged by the repository's own tests for the
port, not by anything of ours:

  * the build functions of tests/ports/s12x-xgate/portbuild.py (build(), the real one: only its PORT variable is redirected to the copy for the
    duration of one build, the way tests/review/d2/mutate.py redirects core_copy/generate_into), once per test class of port_tests.py and
    port_own.py (the builds differ in configuration, bench program and defines), and the 4 builds of PortBaudDivisor;
  * every scenario of every bench program, one process per scenario, with the first-header setting both ways (VB_FIRST_HEADER=lost|processed),
    the latency settings the tests use (LATENCIES), the sweeps with the tests' own parameter grids (wake_pulse_thresholds, flag_implies_data,
    sch_start_latency, responder_idle_sleep_window, timeout_phase with and without latency), the port's own scenarios of c/port_bench.c, the
    wake-up pulse lengths of port_own.py, the ownership checker's expected exit status 3, and the first-header-value check;
  * the static tests of port_checks.py: the single-writer rule, the XGATE subset, the engine as strict C90 (gcc and clang, with and without
    the trace), what the engine object refers to, no read-only data.

Verdicts (compared with the unmutated build, which must pass every job: `baseline`):

    KILLED    some job that the repository's tests run fails (a scenario, a sweep point, a hang, a crash, a build error of a test class, ...)
              how = scenario:<label> | static:<test> | gate:<message> (a warning in our files under the tests' strict flags: the build gate)
    SURVIVED  every job passes (the repository's tests cannot see the change)
    DISCARDED the mutant does not compile (a compile error, not a warning), or the text does not apply
    EQUIV_OBJ every object file of the port is byte-identical to the unmutated build (the change is compiled out: equivalent by construction)

Survivors get a second pass with the tests' sanitizer flags (ASan+UBSan: the Sanitized classes), flagged 'san'. Survivors are then run against
the scenarios of tests/review/port/ (review scenarios: kill_port.c and the SCI2 configuration), to show that a scenario exists that kills them.

    python3 -I tests/review/port/mutate_port.py check                    every catalogue entry applies exactly once
    python3 -I tests/review/port/mutate_port.py baseline --work DIR      the unmutated port passes every job (and how long that takes)
    python3 -I tests/review/port/mutate_port.py run [--family E|C|P|H|R] [--jobs N] [--random N --seed S] [--ids ID,ID] --work DIR
    python3 -I tests/review/port/mutate_port.py san --work DIR           second pass for the survivors
    python3 -I tests/review/port/mutate_port.py review --work DIR        the survivors against the review scenarios
    python3 -I tests/review/port/mutate_port.py report [--md] --work DIR
    python3 -I tests/review/port/mutate_port.py one ID --work DIR        one mutant, verbose, every job (no stop at the first failure)
"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import multiprocessing
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
TESTS = os.path.join(ROOT, "tests")
PORTT = os.path.join(TESTS, "ports", "s12x-xgate")
PORT = os.path.join(ROOT, "ports", "s12x-xgate")
COMMON = os.path.join(ROOT, "ports", "common")          # the shared engine and the S12SCIV5 sequences, beside the port (ports/common/engine, ports/common/hal)


def port_path(portdir, rel):
    """`rel` as a mutant names it (src/<name> or include/<name> of the XGATE port's build) in a port directory with the shared engine beside it"""
    own = os.path.join(portdir, rel)
    if os.path.exists(own):
        return own
    sub, name = rel.split("/", 1)
    common = os.path.join(os.path.dirname(portdir), "common")
    for cand in [os.path.join(common, "engine", sub, name)] + ([os.path.join(common, "hal", name)] if sub == "include" else []):
        if os.path.exists(cand):
            return cand
    return own


for _p in (HERE, PORTT, TESTS, os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import support  # noqa: E402  (tests/support.py)
import portbuild  # noqa: E402  (tests/ports/s12x-xgate/portbuild.py: build())
import port_tests as pt  # noqa: E402  (LATENCIES, SCENARIO_ENV, EXACT_TIME, NOT_ON_A_PORT, FIRST_HEADER_MODES)
import port_own as po  # noqa: E402  (WAKE_LENGTHS)
import port_checks as pc  # noqa: E402  (the static tests)
import check_single_writer as csw  # noqa: E402
import check_xgate_subset as cxs  # noqa: E402
import mutants  # noqa: E402
import check_hal_constants as chc  # noqa: E402  (review static check: hardware constants against the reference manual)
import check_publish_order as cpo  # noqa: E402  (review static check: publication order of the rings)
import check_glue_wiring as cgw  # noqa: E402  (review static check: the S12X-only glue that no host test compiles)

CC = support.compilers()[0] if support.compilers() else "cc"
SCEN_TIMEOUT = 90          # seconds per scenario process (a hang is a kill)
MUTANT_DEADLINE = 900      # seconds for everything about one mutant
FIX = support.FIXTURES
MODES = tuple(pt.FIRST_HEADER_MODES)
OWN_SRC = os.path.join(PORTT, "c", "port_bench.c")
KILL_SRC = os.path.join(HERE, "kill_port.c")
SCI2_TOML = os.path.join(HERE, "fixtures", "pair_sci2.toml")
SCI2_CMD_TOML = os.path.join(HERE, "fixtures", "dualcmd_sci2.toml")
SCI2_RESP_TOML = os.path.join(HERE, "fixtures", "dualresp_sci2.toml")


class MutationError(Exception):
    pass


class BuildFailed(Exception):
    def __init__(self, msg, gate=False):
        Exception.__init__(self, msg)
        self.gate = gate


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


def stage_port(spec, dest):
    """A scratch copy of ports/s12x-xgate/ (include, src) and of ports/common/ beside it, under dest/ports/, with the mutation applied; returns (port dir, line)."""
    portdir = os.path.join(dest, "ports", "s12x-xgate")
    shutil.copytree(PORT, portdir, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(COMMON, os.path.join(dest, "ports", "common"), ignore=shutil.ignore_patterns("__pycache__", "*.md"))
    line = None
    if spec is not None:
        line = apply_text(port_path(portdir, spec["target"]), spec["old"], spec["new"], spec["nth"])
    return portdir, line


def port_digest(portdir):
    out = {}
    common = os.path.join(os.path.dirname(portdir), "common")
    for key, d in (("src", os.path.join(portdir, "src")), ("include", os.path.join(portdir, "include")), ("src", os.path.join(common, "engine", "src")),
                   ("include", os.path.join(common, "engine", "include")), ("include", os.path.join(common, "hal"))):
        for name in sorted(os.listdir(d)):
            with open(os.path.join(d, name), "rb") as fh:
                out[key + "/" + name] = hashlib.sha1(fh.read()).hexdigest()
    return out


# ---- suites: one build each (the test classes of port_tests.py / port_own.py) ----------------------------------------------------
class Suite(object):
    def __init__(self, name, toml, src, plan, ldf=None, defines=(), cflags=(), port_defines=(), covers=""):
        self.name = name
        self.toml = toml
        self.src = src
        self.plan = plan
        self.ldf = ldf
        self.defines = tuple(defines)
        self.cflags = list(cflags)
        self.port_defines = tuple(port_defines)
        self.covers = covers


P = lambda n: os.path.join(FIX, n)  # noqa: E731
SUITES = [
    Suite("own", P("bench_pair.toml"), OWN_SRC, "own", covers="PortOwnScenarios"),
    Suite("pair", P("bench_pair.toml"), "bench_pair.c", "bench:scen,lat,sweep,fhsw", covers="PortBenchPair"),
    Suite("dualcmd", P("bench_dualcmd.toml"), "bench_dualcmd.c", "bench:scen,lat,sweep,fhsw", covers="PortBenchDualCommander"),
    Suite("dualresp", P("bench_dualresp.toml"), "bench_dualresp.c", "bench:scen,lat,sweep,fhsw", covers="PortBenchDualResponder"),
    Suite("last", P("bench_last.toml"), "bench_last.c", "bench:scen,lat,sweep,fhsw", ldf=P("bus_last.ldf"), covers="PortBenchLast"),
    Suite("live", P("bench_pair.toml"), "bench_pair.c", "bench:scen,sweep", cflags=["-DLIN_STUB_LIVE_ASSERT=1"], covers="PortBenchPairLiveAsserts"),
    Suite("notrace", P("bench_pair.toml"), "bench_pair.c", "bench:scen", defines=("LINP_XG_TRACE=0",), covers="PortBenchNoEngineTrace"),
    Suite("idle4000", P("bench_pair_idle4000.toml"), "bench_pair.c", "bench:idle", cflags=["-DIDLE_MS=4000"], covers="PortBenchIdle4000"),
    Suite("idle9999", P("bench_pair_idle9999.toml"), "bench_pair.c", "bench:idle", cflags=["-DIDLE_MS=9999"], covers="PortBenchIdle9999"),
]
BAUD_HZ = (48000000, 24000000, 20121600, 9984000)         # PortBaudDivisor: 4 builds of port_bench.c, `init_results`
# Review suites (not in the repository's tests): the repository's own bench programs against configurations that use SCI2, and our own scenarios.
REVIEW_SUITES = [
    Suite("r_sci2_pair", SCI2_TOML, "bench_pair.c", "bench:scen,lat,sweep", covers="review: bench_pair on SCI2 (commander) + SCI1 (responder)"),
    Suite("r_sci2_cmd", SCI2_CMD_TOML, "bench_dualcmd.c", "bench:scen", covers="review: bench_dualcmd on SCI2 + SCI1"),
    Suite("r_sci2_resp", SCI2_RESP_TOML, "bench_dualresp.c", "bench:scen", covers="review: bench_dualresp on SCI2 + SCI0"),
    Suite("r_wake", P("bench_pair.toml"), OWN_SRC, "wake", covers="review: the repository's wake_pulse_uart at the lengths its list leaves out (9.5 to 10 bit times)"),
    Suite("r_kill", P("bench_pair.toml"), KILL_SRC, "kill", covers="review: kill_port.c on SCI0 + SCI1"),
    Suite("r_kill2", SCI2_TOML, KILL_SRC, "kill", covers="review: kill_port.c on SCI2 + SCI1"),
]
SUITE_BY_NAME = dict((s.name, s) for s in SUITES + REVIEW_SUITES)


def bench_text(src):
    path = src if os.path.isabs(src) else os.path.join(portbuild.BENCH, src)
    return read(path)


def list_rows(exe, env=None):
    r = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=60, env=env or dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    if r.returncode != 0:
        raise BuildFailed("'%s list' failed: %s" % (os.path.basename(exe), (r.stdout + r.stderr)[:200]))
    return [l.split() for l in r.stdout.splitlines() if l.strip()]


def job(label, args, mode, extra_env=None, kind="ok"):
    env = {"VB_FIRST_HEADER": mode}
    env.update(extra_env or {})
    return {"label": label, "args": list(args), "env": env, "kind": kind}


def plan_jobs(suite, exe):
    """The jobs the repository's tests run for this suite (same selection rules as the test methods)."""
    rows = list_rows(exe)
    plan, _, flags = suite.plan.partition(":")
    flags = set(flags.split(",")) if flags else set()
    jobs = []
    if plan == "own":
        for name, *fl in rows:
            if "args" in fl:
                continue
            for mode in MODES:
                jobs.append(job("%s/%s@%s" % (suite.name, name, mode), [name], mode, kind="ok"))
        for n in po.WAKE_LENGTHS:
            for mode in MODES:
                jobs.append(job("%s/wake_pulse_uart(%d)@%s" % (suite.name, n, mode), ["wake_pulse_uart", str(n)], mode, kind="rc0"))
        jobs.append(job("%s/ownership_checker_trips@lost" % suite.name, ["ownership_checker_trips"], "lost", kind="own3"))
        return jobs
    if plan == "wake":
        for n in range(480, 531, 5):
            for mode in MODES:
                jobs.append(job("%s/wake_pulse_uart(%d)@%s" % (suite.name, n, mode), ["wake_pulse_uart", str(n)], mode, kind="rc0"))
        return jobs
    if plan == "kill":
        for name, *fl in rows:
            if "args" in fl:
                continue
            for mode in MODES:
                jobs.append(job("%s/%s@%s" % (suite.name, name, mode), [name], mode, kind="xfail" if "xfail" in fl else "ok"))
        return jobs
    # plan == bench
    text = bench_text(suite.src)

    def has(name):
        return name in text

    if "scen" in flags:
        for name, *fl in rows:
            if "args" in fl or name in pt.NOT_ON_A_PORT:
                continue
            for mode in MODES:
                jobs.append(job("%s/%s@%s" % (suite.name, name, mode), [name], mode, pt.SCENARIO_ENV.get(name), "xfail" if "xfail" in fl else "ok"))
    if "lat" in flags:
        for label, lat in pt.LATENCIES:
            for name, *fl in rows:
                if ("args" in fl) or (name in pt.NOT_ON_A_PORT) or (name in pt.EXACT_TIME) or ("two_publishers" in name):
                    continue
                env = dict(pt.SCENARIO_ENV.get(name, {}))
                env.update(lat)
                jobs.append(job("%s/%s@lost[%s]" % (suite.name, name, label.split(",")[0]), [name], "lost", env, "xfail" if "xfail" in fl else "ok"))
    if "sweep" in flags or "idle" in flags:
        def sweep(scen, grid, modes=("lost",), extra_env=None, tag=""):
            if not has(scen):
                return
            for params in grid:
                for mode in modes:
                    jobs.append(job("%s/%s(%s)@%s%s" % (suite.name, scen, ",".join(str(p) for p in params), mode, tag), [scen] + [str(p) for p in params], mode, extra_env, "rc0"))

        if "idle" in flags:
            sweep("responder_idle_sleep_window", [(0,), (250,), (499,)])
        else:
            sweep("wake_pulse_thresholds", [(n,) for n in (100, 149, 150, 151, 200)], MODES)
            sweep("flag_implies_data", [(p, o) for p in (2000, 2100, 2250) for o in range(0, 2000, 250)], MODES[:1])
            sweep("sch_start_latency", [(0,), (1,), (2,)], MODES)
            sweep("responder_idle_sleep_window", [(0,), (250,), (499,)])
            sweep("timeout_phase", [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)])
            if "lat" in flags:
                for label, lat in pt.LATENCIES:
                    sweep("timeout_phase", [(p, sp) for p in range(0, 500, 50) for sp in (0, 4, 8)], extra_env=lat, tag="[%s]" % label.split(",")[0])
    if "fhsw" in flags:
        first = rows[0][0]
        jobs.append(job("%s/first_header_switch_value_is_checked" % suite.name, [first], "sometimes", None, "rc2"))
    return jobs


def judge(j, rc, out, err):
    kind = j["kind"]
    both = out + err
    if kind == "xfail":
        return rc != 0
    if kind == "own3":
        return rc == 3 and "single writer: the CPU side wrote activity of SCI0" in out
    if kind == "rc2":
        return rc == 2
    if kind == "ok":
        return rc == 0 and ("runtime error" not in both) and ("SIM VIOLATION" not in both)
    return rc == 0


def first_line(out, err):
    for line in (out + "\n" + err).splitlines():
        if line.startswith("FAIL") or "runtime error" in line or "SIM VIOLATION" in line or "ERROR: AddressSanitizer" in line or "failed" in line:
            return line.strip()[:200]
    for line in (out + "\n" + err).splitlines():
        if line.strip():
            return line.strip()[:200]
    return ""


def run_jobs(exe, jobs, nthreads, stop_at_first, deadline, status):
    """Run the jobs of one build; status[label] = (ok, detail). Returns the label of the first failure seen (None if all pass)."""
    base_env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    stop = threading.Event()
    first = []
    lock = threading.Lock()

    def one(j):
        if stop.is_set():
            return
        left = deadline - time.time()
        if left <= 0:
            with lock:
                status[j["label"]] = (False, "mutant deadline")
                first.append(j["label"])
            stop.set()
            return
        env = dict(base_env)
        env.update(j["env"])
        try:
            r = subprocess.run([exe] + j["args"], capture_output=True, text=True, timeout=min(SCEN_TIMEOUT, max(5, left)), env=env)
            ok = judge(j, r.returncode, r.stdout, r.stderr)
            detail = "" if ok else (first_line(r.stdout, r.stderr) or ("rc=%d" % r.returncode))
        except subprocess.TimeoutExpired:
            ok, detail = False, "hang (timeout)"
        with lock:
            status[j["label"]] = (ok, detail)
            if not ok:
                first.append(j["label"])
        if not ok and stop_at_first:
            stop.set()

    with concurrent.futures.ThreadPoolExecutor(max_workers=nthreads) as pool:
        list(pool.map(one, jobs))
    return first[0] if first else None


# ---- the static tests of port_checks.py, run on a copy ----------------------------------------------------------------------------
def run_static(portdir):
    """Run the static tests of tests/ports/s12x-xgate/port_checks.py against the copy; returns the list of failing test ids."""
    pc.PORT = portdir
    csw.PORT = portdir
    cxs.PORT = portdir
    csw.check.__defaults__ = (portdir,)
    csw.parse_fields.__defaults__ = (portdir,)
    suite = unittest.TestSuite()
    suite.addTest(pc.PortSingleWriter("test_the_port_passes"))
    suite.addTest(pc.PortXgateSubset("test_the_engine_stays_in_the_subset"))
    for n in ("test_engine_is_strict_c90", "test_engine_without_its_trace_is_strict_c90", "test_engine_refers_to_nothing_but_its_blocks", "test_engine_has_no_read_only_data"):
        suite.addTest(pc.PortEngineStrictC(n))
    r = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    out = []
    for t, tb_text in r.failures + r.errors:
        msg = [l for l in tb_text.strip().splitlines() if l.strip()]
        out.append("%s: %s" % (t.id().split(".")[-1], (msg[-1] if msg else "")[:160]))
    return out


# ---- build one suite on a copy ------------------------------------------------------------------------------------------------------
def build_suite(d, suite, portdir, san):
    extra = (support.sanitizer_flags(CC) if san else []) + list(suite.cflags)
    if san and not support.sanitizer_flags(CC):
        raise BuildFailed("no sanitizer support")
    os.makedirs(d, exist_ok=True)
    saved = portbuild.PORT
    portbuild.PORT = portdir
    try:
        return portbuild.build(CC, d, suite.toml, suite.src, extra, ldf=suite.ldf, defines=suite.defines, port_defines=suite.port_defines)
    except AssertionError as exc:
        msg = str(exc)
        raise BuildFailed(msg[:600], gate=msg.startswith("warnings in our files"))
    finally:
        portbuild.PORT = saved


def baud_failures(d, portdir, san=False):
    """PortBaudDivisor on a copy (4 builds of port_bench.c with LINP_BUS_HZ): returns the list of failed expectations."""
    want = {48000000: (0, 0, 156, 156), 24000000: (0, 0, 78, 78)}
    bad = []
    for hz in BAUD_HZ:
        sd = os.path.join(d, "baud%d" % hz)
        os.makedirs(sd)
        saved = portbuild.PORT
        portbuild.PORT = portdir
        try:
            exe = portbuild.build(CC, sd, os.path.join(FIX, "bench_pair.toml"), OWN_SRC, [], port_defines=["LINP_BUS_HZ=%dUL" % hz])
        except AssertionError as exc:
            msg = str(exc)
            raise BuildFailed(msg[:600], gate=msg.startswith("warnings in our files"))
        finally:
            portbuild.PORT = saved
        r = subprocess.run([exe, "init_results"], capture_output=True, text=True, timeout=SCEN_TIMEOUT)
        m = re.search(r"LI0=(-?\d+) LI1=(-?\d+) sbr0=(\d+) sbr1=(\d+)", r.stdout)
        if not m:
            bad.append("baud %d: no result" % hz)
            continue
        got = tuple(int(x) for x in m.groups())
        r0, r1, sbr0, sbr1 = got
        if hz in want and got != want[hz]:
            bad.append("baud %d: %r != %r" % (hz, got, want[hz]))
        if hz == 20121600 and not (r0 != 0 and r1 == 0 and sbr1 == 66 and sbr0 == 0):
            bad.append("baud %d: %r (commander refused, responder 66)" % (hz, got))
        if hz == 9984000 and not (r0 != 0 and r1 != 0):
            bad.append("baud %d: %r (both refused)" % (hz, got))
    return bad


# ---- evaluate one mutant ---------------------------------------------------------------------------------------------------------
SAN_SUITES = ("own", "pair", "dualcmd", "dualresp")        # the Sanitized classes of port_tests.py / port_own.py


def evaluate(spec, work, san=False, suite_names=None, review=False, stop_at_first=True, nthreads=3, want_static=True):
    """Build and run the suites for one mutant (spec None: the unmutated build). Returns a result dict.
    how: 'static' (a static test rejects it), 'gate' (a warning in our files under the tests' strict flags), 'scenario' (a job fails); a mutant that is
    rejected by a static test still runs the scenarios (scen_killer says whether they see it too)."""
    t0 = time.time()
    deadline = t0 + MUTANT_DEADLINE
    tag = (spec["id"] if spec else "baseline") + ("_san" if san else "") + ("_rev" if review else "")
    mdir = os.path.join(work, "m_" + tag)
    shutil.rmtree(mdir, ignore_errors=True)
    os.makedirs(mdir)
    res = {"build": "ok", "reason": "", "killer": None, "how": None, "scen_killer": None, "static": [], "status": {}, "njobs": 0, "applied": None, "secs": 0,
           "digest": None, "per_suite": {}}
    try:
        portdir, line = stage_port(spec, os.path.join(mdir, "port"))
        res["applied"] = line
        res["digest"] = port_digest(portdir)
        suites = REVIEW_SUITES if review else SUITES
        if review:
            probs = ["%s: %s" % (m.__name__, q) for m in (chc, cpo, cgw) for q in m.check(portdir)]
            res["review_static"] = probs
            if probs:
                res["scen_killer"] = "review static check %s" % probs[0]
                res["how"] = "scenario"
                res["killer"] = res["scen_killer"]
        if san and not suite_names:
            suite_names = SAN_SUITES
        if suite_names:
            suites = [s for s in suites if s.name in suite_names]
        if want_static and not san and not review:
            res["static"] = run_static(portdir)
            if res["static"]:
                res["how"] = "static"
                res["killer"] = res["static"][0]
        for suite in suites:
            if res["scen_killer"] and stop_at_first:
                break
            sd = os.path.join(mdir, suite.name)
            try:
                exe = build_suite(sd, suite, portdir, san)
            except BuildFailed as exc:
                if exc.gate:
                    res["build"] = "gate"
                    res["reason"] = "%s: %s" % (suite.name, str(exc).replace("\n", " ")[:300])
                    if res["how"] is None:
                        res["how"] = "gate"
                        res["killer"] = res["reason"]
                else:
                    res["build"] = "failed"
                    res["reason"] = "%s: %s" % (suite.name, str(exc).replace("\n", " ")[:300])
                return res
            jobs = plan_jobs(suite, exe)
            res["njobs"] += len(jobs)
            st = {}
            first = run_jobs(exe, jobs, nthreads, stop_at_first, deadline, st)
            res["status"].update(st)
            res["per_suite"][suite.name] = len(jobs)
            if first is not None and not res["scen_killer"]:
                res["scen_killer"] = "%s: %s" % (first, st[first][1])
                if res["how"] is None:
                    res["how"] = "scenario"
                    res["killer"] = res["scen_killer"]
        if not review and not san and not suite_names:
            try:
                bad = baud_failures(mdir, portdir)
            except BuildFailed as exc:
                bad = ["baud build: " + str(exc)[:200]]
            if bad and res["how"] is None:
                res["how"] = "scenario"
                res["killer"] = "baud: " + bad[0]
                res["scen_killer"] = res["killer"]
            res["baud"] = bad
    except MutationError as exc:
        res["build"] = "inapplicable"
        res["reason"] = str(exc)
    finally:
        res["secs"] = round(time.time() - t0, 1)
        shutil.rmtree(mdir, ignore_errors=True)
    return res


def verdict_of(res, baseline):
    if res["build"] == "inapplicable":
        return "DISCARDED", "inapplicable: " + res["reason"]
    if res["build"] == "failed":
        return "DISCARDED", res["reason"]
    if res["how"] in ("scenario", "static", "gate"):
        return "KILLED", ""
    if res["digest"] == baseline["digest"]:
        return "EQUIV_OBJ", ""
    return "SURVIVED", ""


# ---- baseline -----------------------------------------------------------------------------------------------------------------------
def load_baseline(work, san=False, force=False):
    path = os.path.join(work, "baseline%s.json" % ("_san" if san else ""))
    if os.path.exists(path) and not force:
        return json.loads(read(path))
    res = evaluate(None, work, san=san, stop_at_first=False, nthreads=6)
    bad = [k for k, (ok, _) in res["status"].items() if not ok]
    if res["build"] != "ok" or bad or res["static"] or res.get("baud"):
        raise SystemExit("baseline is not green: build=%s %s failing=%s static=%s baud=%s" % (res["build"], res["reason"], bad[:5], res["static"], res.get("baud")))
    doc = {"njobs": res["njobs"], "secs": res["secs"], "digest": res["digest"], "per_suite": res["per_suite"]}
    write(path, json.dumps(doc, indent=1, sort_keys=True))
    return doc


# ---- catalogue ---------------------------------------------------------------------------------------------------------------------------
RANDOM_FILES = ["src/linp_engine.c", "src/linp_cpu.c", "src/linp_seam.c", "include/linp_proto.h"]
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


def random_sites():
    sites = []
    for rel in RANDOM_FILES:
        text = read(port_path(PORT, rel))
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
            newv = str(1 - val) if val in (0, 1) else str(val - 1)
            sites.append((rel, m.start(), m.group(0), newv + "U"))
    return sites


def random_mutants(n, seed):
    sites = random_sites()
    rnd = random.Random(seed)
    picks = rnd.sample(range(len(sites)), min(n, len(sites)))
    out = []
    for k, si in enumerate(sorted(picks)):
        rel, pos, old, new = sites[si]
        text = read(port_path(PORT, rel))
        nth = text.count(old, 0, pos) + 1
        ls = text.rfind("\n", 0, pos) + 1
        le = text.find("\n", pos)
        ctx = text[ls:le].strip()
        out.append({"id": "R%03d" % (k + 1), "fam": "R", "target": rel, "old": old, "new": new, "nth": nth, "count": text.count(old),
                    "desc": "seed %d: '%s' -> '%s' in %s: %s" % (seed, old.strip(), new.strip(), rel.split("/")[-1], ctx[:90]), "hint": ""})
    return out


def catalogue(args):
    fam = args.family
    out = []
    for m in mutants.ALL:
        if fam in ("all", m.fam):
            d = m.spec()
            d["desc"] = m.desc
            d["hint"] = m.hint
            out.append(d)
    if fam in ("all", "R") and args.random:
        out.extend(random_mutants(args.random, args.seed))
    if args.ids:
        want = set(args.ids.split(","))
        out = [d for d in out if d["id"] in want]
    return out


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


# ---- worker / commands ---------------------------------------------------------------------------------------------------------------
def _worker(job_):
    spec, work, san, review, nthreads = job_
    t0 = time.time()
    try:
        res = evaluate(spec, work, san=san, review=review, nthreads=nthreads)
    except Exception as exc:  # noqa: BLE001  (the harness must survive any one mutant)
        res = {"build": "failed", "reason": "harness exception: %r" % exc, "killer": None, "how": None, "static": [], "status": {}, "njobs": 0, "applied": None, "secs": 0, "digest": None}
    res["id"] = spec["id"]
    res["wall"] = round(time.time() - t0, 1)
    return res


def cmd_run(args):
    work = args.work
    os.makedirs(work, exist_ok=True)
    base = load_baseline(work)
    specs = catalogue(args)
    logp = os.path.join(work, "results.jsonl")
    done = read_log(logp)
    todo = [s for s in specs if args.redo or s["id"] not in done or done[s["id"]].get("hash") != spec_hash(s)]
    print("%d mutants selected, %d already logged, %d to run, %d jobs x %d threads" % (len(specs), len(specs) - len(todo), len(todo), args.jobs, args.threads))
    t0 = time.time()
    if todo:
        ctx = multiprocessing.get_context("fork")
        with ctx.Pool(processes=args.jobs, maxtasksperchild=1) as pool:
            for res in pool.imap_unordered(_worker, [(s, work, False, False, args.threads) for s in todo]):
                spec = next(s for s in todo if s["id"] == res["id"])
                verdict, why = verdict_of(res, base)
                doc = {"id": spec["id"], "fam": spec["fam"], "target": spec["target"], "desc": spec["desc"], "hint": spec["hint"], "hash": spec_hash(spec),
                       "verdict": verdict, "how": res.get("how"), "killer": res.get("killer"), "scen_killer": res.get("scen_killer"), "static": res.get("static"), "why": why,
                       "line": res.get("applied"), "secs": res.get("wall"), "san": False, "old": spec["old"], "new": spec["new"], "nth": spec["nth"]}
                append_log(logp, doc)
                print("%-5s %-9s %-8s %-70s %s %.0fs" % (spec["id"], verdict, res.get("how") or "", (res.get("killer") or why)[:70], "", res.get("wall", 0)))
                sys.stdout.flush()
    print("first pass wall time %.0f s" % (time.time() - t0))
    if not args.no_san:
        cmd_san(args)


def _all_specs(args):
    return dict((s["id"], s) for s in catalogue(argparse.Namespace(family="all", random=args.random, seed=args.seed, ids=None)))


def cmd_san(args):
    work = args.work
    logp = os.path.join(work, "results.jsonl")
    done = read_log(logp)
    allspecs = _all_specs(args)
    todo = [allspecs[i] for i, d in done.items() if d["verdict"] == "SURVIVED" and not d.get("san_done") and i in allspecs]
    print("sanitizer pass for %d survivors" % len(todo))
    if not todo:
        return
    t0 = time.time()
    base = load_baseline(work, san=False)
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(processes=args.jobs, maxtasksperchild=1) as pool:
        for res in pool.imap_unordered(_worker, [(s, work, True, False, args.threads) for s in todo]):
            verdict, why = verdict_of(res, base)
            d = done[res["id"]]
            d["san_done"] = True
            d["san_verdict"] = verdict
            d["san_killer"] = res.get("killer")
            if verdict == "KILLED":
                d["verdict"] = "KILLED"
                d["san"] = True
                d["how"] = "san:" + (res.get("how") or "")
                d["killer"] = res.get("killer")
            print("%-5s san:%-9s %s" % (res["id"], verdict, (res.get("killer") or "")[:100]))
    write(logp, "".join(json.dumps(d, sort_keys=True) + "\n" for d in done.values()))
    print("sanitizer pass wall time %.0f s" % (time.time() - t0))


def cmd_review(args):
    """The survivors (and, with --all, every mutant) against the review scenarios of this directory."""
    work = args.work
    logp = os.path.join(work, "results.jsonl")
    done = read_log(logp)
    allspecs = _all_specs(args)
    if args.ids:
        want = set(args.ids.split(","))
        todo = [allspecs[i] for i in want if i in allspecs]
    else:
        todo = [allspecs[i] for i, d in done.items() if d["verdict"] == "SURVIVED" and i in allspecs]
    print("review scenarios for %d mutants" % len(todo))
    t0 = time.time()
    # the review scenarios must pass on the unmutated port (the baseline of the review suites)
    bpath = os.path.join(work, "baseline_review.json")
    if not os.path.exists(bpath) or args.redo:
        r = evaluate(None, work, review=True, stop_at_first=False, nthreads=6)
        bad = [k for k, (ok, _) in r["status"].items() if not ok]
        if r["build"] != "ok" or bad:
            raise SystemExit("review baseline is not green: %s %s %s" % (r["build"], r["reason"], bad[:6]))
        write(bpath, json.dumps({"njobs": r["njobs"], "secs": r["secs"], "digest": r["digest"], "per_suite": r["per_suite"]}, indent=1))
        print("review baseline green: %d jobs, %.0f s" % (r["njobs"], r["secs"]))
    base = json.loads(read(bpath))
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(processes=args.jobs, maxtasksperchild=1) as pool:
        for res in pool.imap_unordered(_worker, [(s, work, False, True, args.threads) for s in todo]):
            verdict, why = verdict_of(res, base)
            d = done.get(res["id"])
            if d is not None:
                d["review_verdict"] = verdict
                d["review_killer"] = res.get("killer")
            print("%-5s review:%-9s %s" % (res["id"], verdict, (res.get("killer") or why)[:110]))
    write(logp, "".join(json.dumps(d, sort_keys=True) + "\n" for d in done.values()))
    print("review pass wall time %.0f s" % (time.time() - t0))


def cmd_check(args):
    bad = 0
    texts = {}
    for spec in catalogue(args):
        t = spec["target"]
        if t not in texts:
            texts[t] = read(port_path(PORT, t))
        n = texts[t].count(spec["old"])
        want = spec.get("count", 1)
        if n != want or spec["nth"] > n:
            bad += 1
            print("BAD %s %s occurrences=%d expected=%d nth=%d: %r" % (spec["id"], t, n, want, spec["nth"], spec["old"][:60]))
        if spec["old"] == spec["new"]:
            bad += 1
            print("BAD %s: old == new" % spec["id"])
    ids = [s["id"] for s in catalogue(args)]
    if len(ids) != len(set(ids)):
        bad += 1
        print("BAD duplicate ids")
    print("checked %d mutants; %d problem(s)" % (len(ids), bad))
    return 1 if bad else 0


def cmd_baseline(args):
    os.makedirs(args.work, exist_ok=True)
    for san in (False, True):
        path = os.path.join(args.work, "baseline%s.json" % ("_san" if san else ""))
        if os.path.exists(path):
            os.remove(path)
        t0 = time.time()
        if san:
            r = evaluate(None, args.work, san=True, suite_names=("own", "pair", "dualcmd", "dualresp"), stop_at_first=False, nthreads=args.threads)
            bad = [k for k, (ok, _) in r["status"].items() if not ok]
            print("sanitized baseline: %d jobs, %d failing %s, %.0f s" % (r["njobs"], len(bad), bad[:5], time.time() - t0))
            continue
        doc = load_baseline(args.work, san=False, force=True)
        print("plain baseline: %d jobs in %d suites (%s), every job passes, static tests pass, %.0f s wall (6 threads)" % (doc["njobs"], len(doc["per_suite"]), ", ".join("%s %d" % kv for kv in sorted(doc["per_suite"].items())), time.time() - t0))
    a = evaluate(None, args.work, suite_names=("pair",), want_static=False)
    b = load_baseline(args.work)
    print("port sources unchanged in the copy:", a["digest"] == b["digest"])


def cmd_one(args):
    os.makedirs(args.work, exist_ok=True)
    base = load_baseline(args.work)
    for s in catalogue(args):
        res = evaluate(s, args.work, stop_at_first=False, nthreads=args.threads)
        verdict, why = verdict_of(res, base)
        print(s["id"], verdict, why, "(%s)" % s["desc"])
        print("  applied at line:", res.get("applied"), " static:", res.get("static"), " build:", res["build"], res["reason"])
        fails = [(k, v[1]) for k, v in sorted(res["status"].items()) if not v[0]]
        print("  %d jobs, %d failing" % (res["njobs"], len(fails)))
        for k, v in fails[:25]:
            print("   FAIL %s: %s" % (k, v))
        print("  secs", res.get("secs"))


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
    return "\n".join(out)


def result_text(d):
    v = d["verdict"]
    if v == "KILLED":
        how = d.get("how") or ""
        k = (d.get("killer") or "")
        if how.startswith("san:"):
            return "KILLED by sanitizer build: %s" % k[:90]
        if how == "static":
            extra = ""
            return "KILLED by static check %s" % k.split(":")[0]
        if how == "gate":
            return "KILLED by the build gate (warning in our files)"
        return "KILLED by scenario %s" % k.split(":")[0]
    if v == "SURVIVED":
        r = d.get("review_verdict")
        if r == "KILLED":
            return "SURVIVED (review scenario kills it: %s)" % (d.get("review_killer") or "").split(":")[0]
        return "SURVIVED"
    if v == "DISCARDED":
        return "DISCARDED (%s)" % (d.get("why") or "")[:60]
    return v


def cmd_report(args):
    logp = os.path.join(args.work, "results.jsonl")
    done = read_log(logp)
    fams = [("P", "protocol functions (linp_proto.h) and seam (linp_seam.c)"), ("E", "byte engine (linp_engine.c)"), ("C", "CPU side (linp_cpu.c)"),
            ("H", "headers: configuration, hardware layer, shared blocks"), ("R", "seeded mechanical")]
    rows = []
    for f, name in fams:
        ds = [d for d in done.values() if d["fam"] == f]
        if not ds:
            continue
        kill = [d for d in ds if d["verdict"] == "KILLED"]
        ks = sum(1 for d in kill if d.get("how") == "static")
        kg = sum(1 for d in kill if d.get("how") == "gate")
        kz = sum(1 for d in kill if d.get("san"))
        kk = len(kill) - ks - kg - kz
        eq = sum(1 for d in ds if d["verdict"] == "EQUIV_OBJ")
        disc = sum(1 for d in ds if d["verdict"] == "DISCARDED")
        surv = sum(1 for d in ds if d["verdict"] == "SURVIVED")
        counted = len(kill) + surv
        rows.append((name, len(ds), disc, eq, kk, ks, kg, kz, surv, "%.0f%%" % (100.0 * len(kill) / counted) if counted else "n/a"))
    print(table(rows, ["family", "mutants", "discarded", "identical objects", "killed by a scenario", "killed by a static check", "killed by the build gate", "killed only by sanitizers", "survived", "kill rate"]))
    print()
    print("| id | where | change | prediction | result |")
    print("|---|---|---|---|---|")
    for d in sorted(done.values(), key=lambda d: (d["fam"], d["id"])):
        print("| %s | %s:%s | %s | %s | %s |" % (d["id"], d["target"].split("/")[-1], d.get("line") or "?", d["desc"].replace("|", "\\|"), (d.get("hint") or "").replace("|", "\\|"), result_text(d)))
    print()
    tot = len(done)
    c = {}
    for d in done.values():
        c[d["verdict"]] = c.get(d["verdict"], 0) + 1
    print("total %d: %s" % (tot, ", ".join("%s %d" % kv for kv in sorted(c.items()))))
    print("wall seconds per mutant: median %.0f, max %.0f" % (sorted(d.get("secs") or 0 for d in done.values())[len(done) // 2] if done else 0, max([d.get("secs") or 0 for d in done.values()] or [0])))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "baseline", "run", "san", "review", "report", "one"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--family", default="all", choices=["all", "P", "E", "C", "H", "R"])
    ap.add_argument("--jobs", type=int, default=6, help="mutants in parallel (processes)")
    ap.add_argument("--threads", type=int, default=3, help="scenario processes in parallel inside one mutant")
    ap.add_argument("--seed", type=int, default=20261020)
    ap.add_argument("--random", type=int, default=0, help="number of seeded mechanical mutants (family R)")
    ap.add_argument("--ids", default=None)
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "lin-f3-work"))
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--no-san", action="store_true")
    ap.add_argument("--md", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "one" and args.rest:
        args.ids = args.rest[0]
    return {"check": cmd_check, "baseline": cmd_baseline, "run": cmd_run, "san": cmd_san, "review": cmd_review, "report": cmd_report, "one": cmd_one}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
