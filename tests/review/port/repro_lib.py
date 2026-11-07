# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Helper of the reproducers tests/review/port/repro_RV-F3-<n>.py (test gaps of the S12X port's host tests, found by mutation testing).

survives(ids): apply the mutant(s) of tests/review/port/mutants.py to a throw-away copy of ports/s12x-xgate/ and run the repository's own tests for the
port (every job of mutate_port.py: the bench scenarios of every test class of tests/ports/s12x-xgate/port_tests.py and port_own.py, both first-header
settings, the latency settings, the sweeps, the port's own scenarios, the static checks of port_checks.py, the baud-divisor builds). A mutant SURVIVES when
every job passes: the repository's tests cannot see the change. Several ids are applied one after the other, each judged on its own (the reproducer
exits 1 while ANY of them survives).

Exit statuses of the reproducers: 1 = a test gap is present (a mutant survives), 0 = every mutant is killed by the repository's tests, 2 = the harness
could not run (the UNMUTATED port does not build or does not pass: never a kill).
"""
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import mutate_port as mp  # noqa: E402
import mutants  # noqa: E402


class HarnessError(Exception):
    pass


# a seeded mechanical mutant of mutate_port.py (family R) written out, so that the reproducer does not depend on the seed's site list
EXTRA = {
    "R008": {"id": "R008", "fam": "R", "target": "src/linp_cpu.c", "old": "(int16_t)(uint16_t)(replay_tick - c->arm_tick)", "new": "(int16_t)(uint16_t)(replay_tick + c->arm_tick)", "nth": 1, "count": 1,
             "desc": "a replayed tick is compared with the arming tick by sum instead of difference (seed 20261020, '-' -> '+')"},
}


def _specs():
    out = {}
    for m in mutants.ALL:
        d = m.spec()
        d["desc"] = m.desc
        out[m.id] = d
    out.update(EXTRA)
    return out


def unmutated_ok(work):
    """The unmutated port builds in every test configuration and passes a sample of every suite: otherwise a 'kill' would be meaningless."""
    r = mp.evaluate(None, work, stop_at_first=False, nthreads=6, want_static=True)
    if r["build"] != "ok":
        raise HarnessError("the unmutated port does not build: %s" % r["reason"])
    bad = [k for k, (ok, _) in r["status"].items() if not ok]
    if bad or r["static"] or r.get("baud"):
        raise HarnessError("the unmutated port fails its own tests: %s %s %s" % (bad[:3], r["static"][:2], r.get("baud")))
    return r


def survives(mid, work=None):
    """(survived, text) for one mutant of the catalogue against the repository's tests."""
    spec = _specs()[mid]
    own = work is None
    work = work or tempfile.mkdtemp(prefix="lin-f3-repro-")
    try:
        base = mp.evaluate(None, work, suite_names=("own", "pair"), stop_at_first=True, nthreads=6, want_static=False)
        if base["build"] != "ok" or base["how"] is not None:
            raise HarnessError("the unmutated port does not build or fails: %s %s" % (base["reason"], base["killer"]))
        r = mp.evaluate(spec, work, stop_at_first=True, nthreads=6)
        if r["build"] == "inapplicable":
            raise HarnessError("mutant %s does not apply: %s" % (mid, r["reason"]))
        if r["build"] == "failed":
            raise HarnessError("mutant %s does not build: %s" % (mid, r["reason"]))
        if r["how"] is not None:
            return False, "killed by the repository's tests (%s): %s" % (r["how"], (r["killer"] or "")[:160])
        return True, "all %d jobs of the repository's tests for the port pass, and the static checks pass" % r["njobs"]
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)


def report_gap(ids, claim, kill=None):
    """Print the verdict per mutant and return the exit status (1 while any survives, 0 once all are killed, 2 on a harness error).
    kill: (suite name, label prefix) of the review scenario that kills the mutant (tests/review/port/kill_port.py shows it), for the output."""
    print(claim)
    status = 0
    try:
        for mid in ids:
            survived, text = survives(mid)
            spec = _specs()[mid]
            print("mutant %s (%s): %s" % (mid, spec["desc"], "SURVIVES the repository's tests" if survived else "is killed by the repository's tests"))
            print("    " + text)
            status = 1 if survived else status
    except HarnessError as exc:
        print("ERROR (harness, not a kill): %s" % exc)
        return 2
    if status:
        print("RESULT: test gap present%s" % ((" (tests/review/port/kill_port.py shows a scenario that kills it: %s; add such a scenario to the port's tests and this script exits 0)" % kill) if kill else ""))
    else:
        print("RESULT: closed")
    return status
