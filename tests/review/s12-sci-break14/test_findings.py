# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the review of the S12 SCI break-length option (LINP_BREAK_BITS 14) and the lite build's tick and SCI-base changes. Each test fails while its
finding is present; each control passes.

    python3 -I -m unittest discover -s tests/review/s12-sci-break14 -p test_findings.py -v

RV_HRR_02 runs three hand mutants of break14_mutants.py, K05, K11 and the control K07 (about ten minutes); the rest take seconds.
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tests", "ports", "common"))

import _bootstrap  # noqa: E402,F401
import support  # noqa: E402
import lite_support  # noqa: E402
from support import FIXTURES, TempDir, compilers, run  # noqa: E402

P = lambda *a: os.path.join(ROOT, "ports", *a)  # noqa: E731
T = lambda *a: os.path.join(ROOT, "tests", *a)  # noqa: E731
LITE_SRC = P("s12-sci", "lite", "src")


def lite_defines(break_bits):
    return ["-DLINP_TARGET_HOST=1", "-DLINP_PART_G96=1", "-DLINP_BUS_HZ=24000000UL", "-DLINP_SCI0_ENABLED=1", "-DLINP_SCI1_ENABLED=0", "-DLINP_SCI2_ENABLED=0",
            "-DLINP_BREAK_BITS=%d" % break_bits, "-DLINP_LITE_TICK_START()=((void)0)"]


def lite_incs(gen):
    return ["-I" + x for x in [gen, P("s12-sci", "lite", "include"), P("s12-sci", "include"), P("common", "engine", "include"), P("common", "hal"),
                               P("common", "engine", "src"), os.path.join(ROOT, "lite", "include"), T("ports", "s12-sci", "sim"),
                               T("ports", "common", "c", "lite"), T("lite", "compat"), T("bench"), T("lite")]]


def build_wake_race(d, break_bits):
    from support import generate_into, write
    cfg = write(d, "lite.toml", lite_support.lite_config(os.path.join(FIXTURES, "bench_pair.toml")))
    gen = os.path.join(d, "gen")
    generate_into(support.BUS_LDF, cfg, gen)
    exe = os.path.join(d, "wake_race_%d" % break_bits)
    srcs = [os.path.join(HERE, "c", "wake_race.c")] + [os.path.join(LITE_SRC, n) for n in ("linp_engine_s12l.c", "linp_data_s12l.c", "linp_adapt_lite_s12l.c")]
    r = run([compilers()[0], "-std=c99", "-Wall", "-Wextra", "-O1"] + lite_defines(break_bits) + lite_incs(gen) + srcs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError(r.stderr[-3000:])
    return exe


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_HRR_01(unittest.TestCase):
    """With LINP_BREAK_BITS 14 the wake-up pulse's byte (four register writes, SCICR1 read-modified-written with AMAP 0) runs from the main loop with
    interrupts enabled: an interrupt at the node's one level that sends a header on the same SCI between the read and the write of SCICR1 makes the
    main loop's write land on SCIACR2, which switches the break and bit-error detectors off until the next init."""

    def test_wake_pulse_sequence_safe_against_an_interrupt(self):
        with TempDir() as d:
            r = run([build_wake_race(d, 14)])
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1000:])

    def test_control_the_13_bit_build_has_no_such_window(self):
        """the default build's pulse is one write of the data register: the model never sees SCICR1 read with AMAP 0 (exit 2, 'not a 14-bit build')"""
        with TempDir() as d:
            r = run([build_wake_race(d, 13)])
            self.assertEqual(r.returncode, 2, r.stdout[-2000:])
            self.assertIn("did not read SCICR1", r.stdout)


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_HRR_02(unittest.TestCase):
    """The 14-bit sequences are reached by no mutant of the lite catalogue, and two hand mutants survive every break-14 class: the break or the byte write
    writing SCICR1 whole (K05, K11) instead of read-modify-write, which loses the loop bits an application sets after init (linp_sci_v5.h says they stay)."""

    def judge(self, mid):
        out = os.path.join(ROOT, "build", "break14-mutants", "verdict-%s.json" % mid)
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "break14_mutants.py"), "--jobs", "1", "--out", out, mid], cwd=ROOT,
                           capture_output=True, text=True, timeout=7200)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1000:])
        return r.stdout

    def test_break_keeps_cr1_bits(self):
        self.assertIn("K05 KILLED", self.judge("K05"))

    def test_put_keeps_cr1_bits(self):
        self.assertIn("K11 KILLED", self.judge("K11"))

    def test_control_m_not_cleared_is_killed(self):
        self.assertIn("K07 KILLED", self.judge("K07"))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


def sentences(text):
    import re
    return [s.strip() for s in re.split(r"(?<=[.!?|])\s+", text.replace("\n", " ")) if s.strip()]


class RV_HRR_04(unittest.TestCase):
    """Contract TB1: a port states its longest LIN-interrupt pass AND its tick pass against one byte time, measured, bounded, or "not measured". The S08PA port
    states the LIN pass as not measured (INTEGRATION.md sections 5 and 6, DESIGN.md section 5) and says nothing of the MTIM0 routine's pass."""

    def test_the_tick_pass_is_stated(self):
        docs = read("ports", "s08pa-sci", "INTEGRATION.md") + read("ports", "s08pa-sci", "DESIGN.md")
        hits = [s for s in sentences(docs) if "pass" in s and ("tick" in s or "MTIM0" in s) and ("NOT RUN" in s or "not measured" in s or "µs" in s or " us" in s)]
        self.assertTrue(hits, "no sentence states the tick routine's pass (measured, bounded or not measured)")

    def test_control_the_lin_pass_is_stated(self):
        self.assertIn("the port's longest pass", read("ports", "s08pa-sci", "INTEGRATION.md"))


class RV_HRR_05(unittest.TestCase):
    """The S08PA DESIGN.md keeps a status line and a contract version of its own that the port has left behind: "Status: host-simulated." (the README, the one
    status statement, says builds and host-simulated, each with a record) and "port contract version 0" (README and INTEGRATION: version 1)."""

    def test_design_status_line_follows_the_readme(self):
        self.assertNotIn("**Status: host-simulated.**", read("ports", "s08pa-sci", "DESIGN.md"))

    def test_design_names_contract_version_1(self):
        self.assertNotIn("port contract version 0", read("ports", "s08pa-sci", "DESIGN.md"))

    def test_control_the_readme_says_builds(self):
        self.assertIn("**Status: builds**", read("ports", "s08pa-sci", "README.md"))


if __name__ == "__main__":
    unittest.main()
