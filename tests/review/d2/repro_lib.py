# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Helper of the reproducers tests/review/repro_RV-D2-NN.py (test gaps found by mutation testing).

survives(ids): apply the mutant(s) of tests/review/d2/mutants.py to a throw-away build and run the repository's own bench scenarios
(every non-parameterised scenario of bench_pair, bench_dualcmd and bench_dualresp under both first-header modes, and the stock-core
control, exactly as tests/test_bench.py does; the parameter sweeps are left out to stay inside a minute, and none of them can
matter for these mutants). Returns (survived, report). A mutant survives when every scenario that must pass passes and every strict
expected failure still fails: the existing suite cannot see the change.
"""
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (HERE, os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402
import mutate  # noqa: E402
import mutants  # noqa: E402

MODES = tuple(getattr(tb, "FIRST_HEADER_MODES", ("lost",)))


def _run(job):
    exe, name, mode = job[:3]
    args = list(job[3]) if len(job) > 3 else []
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=mode)
    try:
        r = subprocess.run([exe, name] + args, capture_output=True, text=True, timeout=120, env=env)
        return job, r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return job, -9, "timeout"


def survives(ids, quiet=False):
    specs = {m.id: m.spec() for m in mutants.all_hand()}
    work = tempfile.mkdtemp(prefix="lin-d2-repro-")
    cc = support.compilers()[0]
    killers = []
    lines = []
    try:
        benchdir = None
        applied = []
        for mid in ids:
            spec = specs[mid]
            if spec["target"].startswith("bench:"):
                benchdir, ap = mutate.stage_bench(spec, os.path.join(work, "vb_" + mid))
                applied += ap
        jobs = []
        info = {}
        for sname, toml, src, patches, filt in mutate.SUITES:
            d = os.path.join(work, sname)
            os.makedirs(d)
            exe = None
            # the mutations are applied one after the other to the same build
            from contextlib import ExitStack
            with ExitStack() as st:
                for mid in ids:
                    spec = specs[mid]
                    if spec["target"].startswith("gen:") and sname == "stock":
                        continue
                    st.enter_context(_Chain(spec, benchdir if spec["target"].startswith("bench:") else None))
                try:
                    exe = tb.build(cc, d, toml, src, list(mutate.SUITE_EXTRA.get(sname, [])), patches=patches, ldf=mutate.SUITE_LDF.get(sname))
                except AssertionError as exc:
                    failed = str(exc)[:300]
            if exe is None:
                # a build error is a kill only if the unmutated build is fine; a harness that cannot build anything must not report 'closed'
                try:
                    tb.build(cc, d + "_ctl", toml, src, list(mutate.SUITE_EXTRA.get(sname, [])), patches=patches, ldf=mutate.SUITE_LDF.get(sname))
                except AssertionError as exc:
                    raise RuntimeError("harness: the unmutated %s build fails too: %s" % (sname, str(exc)[:300]))
                return False, "mutant does not build: %s" % failed
            rows = [l.split() for l in subprocess.run([exe, "list"], capture_output=True, text=True).stdout.splitlines() if l.strip()]
            for name, *flags in rows:
                if filt is not None and name not in filt:
                    continue
                if "args" in flags:
                    if name == "responder_idle_sleep_window":          # the window scenario needs its parameter (a timer phase): three, like the repository's test
                        for ph in ("0", "250", "499"):
                            jobs.append((exe, name, "lost", (ph,)))
                            info[(exe, name, "lost", (ph,))] = (sname, "xfail" in flags)
                    continue
                for mode in MODES:
                    jobs.append((exe, name, mode))
                    info[(exe, name, mode)] = (sname, "xfail" in flags)
        with ThreadPoolExecutor(max_workers=6) as pool:
            for job, rc, out in pool.map(_run, jobs):
                sname, xfail = info[job]
                bad = (rc == 0) if xfail else (rc != 0)
                lines.append("%-9s %-34s %-9s %s" % (sname, job[1], job[2], ("xfail passes" if xfail else "fails") if bad else "ok"))
                if bad:
                    killers.append("%s/%s@%s: %s" % (sname, job[1], job[2], out.strip().splitlines()[0] if out.strip() else ""))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return (not killers), ("\n".join(killers) if killers else "all %d scenario runs behave exactly as on the unmutated build" % len(lines))


class _Chain(object):
    """Redirect for one mutation that composes with others (each one wraps the previous hook)."""

    def __init__(self, spec, benchdir):
        self.spec = spec
        self.benchdir = benchdir

    def __enter__(self):
        self.saved = (tb.core_copy, tb.generate_into, tb.BENCH)
        prev_core, prev_gen = tb.core_copy, tb.generate_into
        spec = self.spec
        if spec["target"].startswith("core:"):
            rel = spec["target"][5:]

            def core_copy(dest, patches=True):
                prev_core(dest, patches=patches)
                mutate.apply_text(os.path.join(dest, rel), spec["old"], spec["new"], spec["nth"], must=patches)
                return dest
            tb.core_copy = core_copy
        if spec["target"].startswith("gen:"):
            name = spec["target"][4:]

            def generate_into(ldf, cfg, out):
                r = prev_gen(ldf, cfg, out)
                mutate.apply_text(os.path.join(out, name), spec["old"], spec["new"], spec["nth"], must=False)
                return r
            tb.generate_into = generate_into
        if self.benchdir:
            tb.BENCH = self.benchdir
        return self

    def __exit__(self, *exc):
        tb.core_copy, tb.generate_into, tb.BENCH = self.saved


def report_gap(ids, claim):
    """Print the verdict per mutant and return the exit status: 1 while any of the mutants survives the existing bench, 0 once all are killed."""
    print(claim)
    status = 0
    for mid in ids:
        survived, text = survives([mid])
        spec = {m.id: m for m in mutants.all_hand()}[mid]
        print("mutant %s (%s): %s" % (mid, spec.desc, "SURVIVES the repository's bench" if survived else "is killed by the repository's bench"))
        print("    " + text.replace("\n", "\n    "))
        status = 1 if survived else status
    if status:
        print("RESULT: test gap present (tests/review/d2/kill.py shows a scenario that kills it; add such a scenario to tests/bench/ and this script exits 0)")
    else:
        print("RESULT: closed")
    return status


def run_kill_scenario(cfg, scenario):
    """Build tests/review/d2/kill_d2.c against configuration cfg (1 pair, 3 dualresp) and run one scenario: (returncode, output)."""
    import kill
    work = tempfile.mkdtemp(prefix="lin-d2-repro-")
    try:
        exe = kill.build(cfg, work, None)
        r = subprocess.run([exe, scenario], capture_output=True, text=True, timeout=300, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        return r.returncode, r.stdout + r.stderr
    finally:
        shutil.rmtree(work, ignore_errors=True)
