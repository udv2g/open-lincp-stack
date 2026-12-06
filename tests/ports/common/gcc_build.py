# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The lite adapter (ports/common/engine/src/linp_adapt_lite.c) built by GNU gcc, whose -Wconversion is stricter than clang's on a conditional expression
returned as an 8-bit type. Where `cc` is clang (macOS) the suite's other builds cannot see a warning that gcc gives; this test builds, with a GNU gcc, the four
lite benches that include the adapter: the S12 SCI engine with one lite interface (lite_dc.py) and with two (lite_two.py), the S12 SCI lite build with one and two
commanders (tests/ports/s12-sci/sci_lite_tests.py) and the S08PA responder (tests/ports/s08pa-sci/s08_port_tests.py). Each uses that suite's own flags
(-Wconversion and -Werror on the port's sources) through lite_support.build_bench, which fails on any warning in our files. The benches are built, not run.

The compiler is LINTOOLS_GCC if set, else the first of gcc-15, gcc-14, gcc-13 on PATH, else `gcc` when it is GNU gcc (not Apple's clang); with none, SKIP."""
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(os.path.dirname(HERE))
for _p in (os.path.join(TESTS, "ports", "s12-sci"), os.path.join(TESTS, "ports", "s08pa-sci")):
    if _p not in sys.path:
        sys.path.append(_p)

import lite_support  # noqa: E402
from support import FIXTURES, TempDir, run  # noqa: E402
from lite.adapt import adapt_pair  # noqa: E402
import lite_dc  # noqa: E402
import lite_two  # noqa: E402


def gnu_gcc():
    """the path of a GNU gcc, or None"""
    named = os.environ.get("LINTOOLS_GCC")
    if named:
        return shutil.which(named) or named
    for name in ("gcc-15", "gcc-14", "gcc-13", "gcc"):
        path = shutil.which(name)
        if path:
            r = run([path, "--version"])
            if r.returncode == 0 and "clang" not in (r.stdout + r.stderr).lower():
                return path
    return None


GCC = gnu_gcc()


@unittest.skipUnless(GCC, "no GNU gcc (set LINTOOLS_GCC, or put gcc-15 on PATH)")
class LiteAdapterUnderGnuGcc(unittest.TestCase):
    def build(self, toml, source, adapt, driver):
        with TempDir() as d:
            lite_support.build_bench(GCC, d, toml, source, [], adapt=adapt, driver=driver)

    def test_engine_one_interface(self):
        self.build(os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", adapt_pair, lite_dc.driver())

    def test_engine_two_interfaces(self):
        self.build(os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", adapt_pair, lite_two.driver())

    def test_s12_sci_lite_one_commander(self):
        import sci_lite_tests
        with TempDir() as d:
            toml = sci_lite_tests.fixture(d, "bench_pair.toml", {"LI0": 2, "LI1": 1})
            lite_support.build_bench(GCC, d, toml, "bench_pair.c", [], adapt=adapt_pair, driver=sci_lite_tests.driver((2,), True, []))

    def test_s12_sci_lite_two_commanders(self):
        import sci_lite_tests
        with TempDir() as d:
            toml = sci_lite_tests.fixture(d, "bench_dualcmd.toml", {"LI0": 2, "LI1": 0})
            lite_support.build_bench(GCC, d, toml, "bench_dualcmd.c", [], adapt=None, driver=sci_lite_tests.driver((0, 2), True, []))

    def test_s08pa_responder(self):
        import s08_port_tests
        self.build(os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", adapt_pair, s08_port_tests.driver())


if __name__ == "__main__":
    unittest.main()
