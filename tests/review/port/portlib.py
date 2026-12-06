# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Shared helpers of the reproducers for the S12X/XGATE port (tests/review/port/repro_RV-F-*.py).

Nothing here writes into the repository: every build goes into a scratch directory that is removed afterwards. The C scenarios of this directory
(port_f.c) are built exactly the way tests/ports/s12x-xgate/portbuild.py builds the port's own scenarios: the unmodified bench core and generated
tables, the port's real engine, CPU side and seam, over the register-level models of tests/ports/s12x-xgate/sim/.

Exit statuses of a reproducer: 1 = the defect is present (what was seen is printed), 0 = fixed, 2 = the harness could not run here.
"""
import os
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True       # the reproducers import modules of tests/ and must not leave bytecode there

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")
PORT_TESTS = os.path.join(ROOT, "tests", "ports", "s12x-xgate")
sys.path.insert(0, PORT_TESTS)
sys.path.insert(0, os.path.join(ROOT, "tests"))

PRESENT = 1
FIXED = 0
CANNOT = 2


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


COMMON_INC = os.path.join(ROOT, "ports", "common", "engine", "include")
COMMON_HAL = os.path.join(ROOT, "ports", "common", "hal")


def port_file(*parts):
    """a file of the XGATE port's build: the port's own, else the shared engine's (ports/common/engine/<include|src>) or ports/common/hal"""
    own = os.path.join(PORT, *parts)
    if os.path.exists(own) or len(parts) != 2:
        return own
    for cand in (os.path.join(ROOT, "ports", "common", "engine", *parts), os.path.join(COMMON_HAL, parts[1])):
        if os.path.exists(cand):
            return cand
    return own


def build_scenarios(workdir, cfile="port_f.c", toml="bench_pair.toml", defines=(), extra=()):
    """Build a C program of this directory against the port; returns the executable. Raises on a build failure (the caller maps it to exit 2)."""
    import portbuild  # noqa: E402  (tests/ports/s12x-xgate)
    import support  # noqa: E402
    ccs = support.compilers()
    if not ccs:
        raise RuntimeError("no C compiler found")
    return portbuild.build(ccs[0], workdir, os.path.join(support.FIXTURES, toml), os.path.join(HERE, cfile), list(extra), port_defines=list(defines), defines=list(defines))


def run_scenario(exe, name, *args, env=None):
    e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    e.update(env or {})
    r = subprocess.run([exe, name] + [str(a) for a in args], capture_output=True, text=True, env=e)
    return r.returncode, (r.stdout + r.stderr)


def with_build(fn, **kw):
    """Run fn(exe) with the scenarios built in a temporary directory."""
    try:
        with tempfile.TemporaryDirectory() as d:
            exe = build_scenarios(d, **kw)
            return fn(exe)
    except (AssertionError, RuntimeError, OSError) as e:
        print("cannot build the scenarios here: %s" % str(e)[:1500])
        return CANNOT
