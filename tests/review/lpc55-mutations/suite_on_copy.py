#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Run the LPC55 FLEXCOMM port's host suites (tests/ports/lpc55-flexcomm/fc_port_own.py and fc_port_tests.py, every class) against a COPY of the port and of its models.

    python3 -I tests/review/lpc55-mutations/suite_on_copy.py PORT_COPY SIM_COPY [--failfast] [--only=fc_port_own.FcOwnScenariosSoftwareTimedBreak ...]

Only fc_build.PORT and fc_build.SIM are redirected (every build of those two modules goes through fc_build.build(), which reads them at call time); the test code is the suite's own.
Exit 0: every test passed (skips allowed). Exit 1: a test failed or errored; the first line of stdout names it. Nothing in the repository is changed."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FC = os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm")
sys.path.insert(0, FC)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fc_build  # noqa: E402

MODULES = ("fc_port_own", "fc_port_tests")


def main(argv):
    port, sim = os.path.abspath(argv[1]), os.path.abspath(argv[2])
    failfast = "--failfast" in argv
    fc_build.PORT = port
    fc_build.SIM = sim
    only = [a.split("=", 1)[1] for a in argv if a.startswith("--only=")]       # --only=module.Class: that class alone
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in MODULES:
        mod = __import__(name)
        if only:
            for o in only:
                mname, cname = o.split(".", 1)
                if mname == name:
                    suite.addTests(loader.loadTestsFromTestCase(getattr(mod, cname)))
        else:
            suite.addTests(loader.loadTestsFromModule(mod))
    with open(os.devnull, "w") as devnull:
        result = unittest.TextTestRunner(stream=devnull, failfast=failfast, verbosity=0).run(suite)
    bad = result.failures + result.errors
    if bad:
        test, text = bad[0]
        last = [l for l in text.strip().splitlines() if l.strip()][-1:]
        print("FAILED %s: %s" % (test.id(), last[0][:300] if last else ""))
    print("ran %d, failures %d, errors %d, skipped %d" % (result.testsRun, len(result.failures), len(result.errors), len(result.skipped)))
    for test, why in result.skipped:
        print("SKIP %s: %s" % (test.id(), why))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
