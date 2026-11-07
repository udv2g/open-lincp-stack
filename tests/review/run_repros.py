#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Run every reproducer (tests/review/repro_*.py) and print one row per defect.

    python3 -I tests/review/run_repros.py [--strict] [--jobs N] [--selftest] [ID ...]

A reproducer exits 1 while its defect is present, 0 when it is fixed, and 2 or 3 when it cannot run here (a tool or an input it needs is missing; it says which).
Rows read PRESENT, FIXED, SKIP or ERROR:

    exit 0                                  FIXED
    exit 1                                  PRESENT, unless the process died of an uncaught Python exception (a traceback on stderr): that is ERROR
    exit 2 or 3                             SKIP
    any other exit status, or a time-out    ERROR

An ERROR is never counted as PRESENT, and a SKIP is neither fixed nor present. This runner exits 0 unless --strict is given and a defect is present (then 1), or a
reproducer ended in ERROR (then 2). The reproducers are not collected by `unittest discover -s tests` and are not part of tools/ci/run_all.sh. They run N at a
time (default 3: the port's mutation reproducers take one to two minutes each); the rows keep the order of the ids. `--selftest` checks the classification above
with throw-away reproducers and runs nothing else.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TIMEOUT = 900

_TRACEBACK = "Traceback (most recent call last):"
_LAST_LINE = re.compile(r"^[\w.]+(Error|Exception|Interrupt|Exit|Warning)\b")


def crashed(stderr):
    """True when stderr ends with the traceback of an uncaught Python exception. Python then exits with status 1, the status of a present defect."""
    lines = [ln for ln in stderr.splitlines() if ln.strip()]
    return bool(lines) and _TRACEBACK in stderr and bool(_LAST_LINE.match(lines[-1]))


def classify(returncode, stderr=""):
    if returncode == 0:
        return "FIXED"
    if returncode == 1:
        return "ERROR" if crashed(stderr) else "PRESENT"
    if returncode in (2, 3):
        return "SKIP"
    return "ERROR"


def note_of(r, status):
    lines = (r.stdout + r.stderr).strip().splitlines()
    if status == "ERROR" and r.stderr.strip():            # the exception line, not the last line of the evidence
        lines = r.stderr.strip().splitlines()
    return (lines[-1] if lines else "")[:110]


def run_one(f):
    did = re.sub(r"^repro_|\.py$", "", os.path.basename(f))
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-I", f], cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT)
        status = classify(r.returncode, r.stderr)
        note = note_of(r, status)
        if status == "ERROR" and r.returncode not in (0, 1):
            note = ("exit status %d: " % r.returncode) + note
    except subprocess.TimeoutExpired:
        status, note = "ERROR", "timed out after %d s" % TIMEOUT
    return (did, status, time.time() - t0, note)


def selftest():
    cases = [("exit0", "import sys; sys.exit(0)", "FIXED"), ("exit1", "import sys; print('seen'); sys.exit(1)", "PRESENT"),
             ("exit2", "import sys; sys.exit(2)", "SKIP"), ("exit3", "import sys; sys.exit(3)", "SKIP"),
             ("crash", "open('/no/such/file')", "ERROR"), ("exit4", "import sys; sys.exit(4)", "ERROR"),
             ("evidence", "import sys; print('Traceback (most recent call last): seen in the tool under test'); sys.exit(1)", "PRESENT")]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="run_repros-selftest-") as d:
        for name, code, want in cases:
            p = os.path.join(d, "repro_%s.py" % name)
            with open(p, "w") as fh:
                fh.write(code + "\n")
            got = run_one(p)[1]
            print("%-9s %-8s %s" % (name, got, "ok" if got == want else "WANTED " + want))
            bad += got != want
    return 1 if bad else 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    strict = "--strict" in argv
    jobs = 3
    if "--jobs" in argv:
        jobs = int(argv[argv.index("--jobs") + 1])
    want = [a for a in argv if not a.startswith("--") and not a.isdigit()]
    files = [f for f in sorted(glob.glob(os.path.join(HERE, "repro_*.py")))
             if not want or re.sub(r"^repro_|\.py$", "", os.path.basename(f)) in want]
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        rows = list(pool.map(run_one, files))
    w = max([len(r[0]) for r in rows] + [2])
    print("%-*s  %-8s %6s  %s" % (w, "ID", "STATUS", "SEC", "LAST LINE OF OUTPUT"))
    for did, status, sec, note in rows:
        print("%-*s  %-8s %6.1f  %s" % (w, did, status, sec, note))
    n = lambda s: sum(1 for r in rows if r[1] == s)
    print("\n%d reproducers: %d defects present, %d fixed, %d skipped, %d error" % (len(rows), n("PRESENT"), n("FIXED"), n("SKIP"), n("ERROR")))
    if n("ERROR"):
        return 2
    return 1 if strict and n("PRESENT") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
