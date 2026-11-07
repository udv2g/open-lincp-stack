#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Cross-check of mutate_port.py against the repository's real test runner: run tests/test_port_s12x_xgate.py itself (the unittest wrapper, about 150 s) against a
throw-away copy of the port that carries one mutant of tests/review/port/mutants.py.

    python3 -I tests/review/port/real_suite.py none|ID [--work DIR]

Only the variables that name the port directory (portbuild.PORT, port_checks.PORT, check_single_writer.PORT and its defaults, check_xgate_subset.PORT) are
pointed at the copy; no test is changed. Prints the unittest summary and the first failing tests; exit status 0 when every test passes (the mutant SURVIVES the
real suite), 1 when the suite fails (the mutant is KILLED), 2 when the harness could not run. Used to check that what mutate_port.py calls a survivor survives the
repository's own runner and what it calls a kill fails it.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (HERE, os.path.join(ROOT, "tests", "ports", "s12x-xgate"), os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mutate_port as mp  # noqa: E402
import mutants  # noqa: E402
import portbuild  # noqa: E402
import port_checks as pc  # noqa: E402
import check_single_writer as csw  # noqa: E402
import check_xgate_subset as cxs  # noqa: E402


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    mid = argv[0]
    work = argv[argv.index("--work") + 1] if "--work" in argv else tempfile.mkdtemp(prefix="lin-f3-real-")
    specs = dict((m.id, m.spec()) for m in mutants.ALL)
    for d in mp.random_mutants(12, 20261020):
        specs[d["id"]] = d
    try:
        if mid != "none" and mid not in specs:
            print("unknown mutant", mid)
            return 2
        portdir, line = mp.stage_port(None if mid == "none" else specs[mid], os.path.join(work, "port"))
        portbuild.PORT = portdir
        pc.PORT = portdir
        csw.PORT = portdir
        cxs.PORT = portdir
        csw.check.__defaults__ = (portdir,)
        csw.parse_fields.__defaults__ = (portdir,)
        import test_port_s12x_xgate as wrapper
        suite = unittest.defaultTestLoader.loadTestsFromModule(wrapper)
        print("mutant %s (applied at line %s) against the real runner: %d test cases" % (mid, line, suite.countTestCases()))
        result = unittest.TextTestRunner(verbosity=1, stream=sys.stdout).run(suite)
        bad = [t.id() for t, _ in result.failures + result.errors]
        print("RESULT: %s (%d run, %d failures, %d errors, %d skipped)%s" % ("the real suite PASSES: the mutant survives" if result.wasSuccessful() else "the real suite FAILS: the mutant is killed",
                                                                          result.testsRun, len(result.failures), len(result.errors), len(result.skipped), (" first: " + ", ".join(bad[:3])) if bad else ""))
        return 0 if result.wasSuccessful() else 1
    finally:
        if "--work" not in argv:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
