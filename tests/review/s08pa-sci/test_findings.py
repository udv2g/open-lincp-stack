# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the review of the S08PA SCI port (defects RV-S08-01 to -04 and -07; the other rows, about the build tooling and records, have no
reproducer here). Each test states what the contract, the profile, a documented rule or the port's
own design says and fails while the defect is present; the tests named `control` must pass.

    python3 -I -m unittest discover -s tests/review/s08pa-sci -p test_findings.py -v      (one: ... -k RV_S08_01)

Scratch copies and builds go under build/review-s08pa-*/ of this checkout; the real tree is never edited."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (HERE, COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import contract_sweep as sweep  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-s08pa-findings")
SIM = os.path.join(ROOT, "tests", "ports", "s08pa-sci", "sim")
SRC = os.path.join(ROOT, "ports", "s08pa-sci", "src")


def cc():
    return sweep.cc()


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def build_repro(d, hz=8000000, sci=1):
    exe = os.path.join(d, "s08_repro_%d_%d" % (hz, sci))
    if os.path.exists(exe):
        return exe
    incs = [os.path.join(ROOT, i) for i in ("ports/s08pa-sci/include", "ports/common/engine/include", "ports/common/engine/src", "lite/include")]
    incs += [SIM, os.path.join(ROOT, "tests", "ports", "s08pa-sci", "c")]
    srcs = [os.path.join(SRC, n) for n in sweep.UNITS] + [os.path.join(SIM, "s08_host.c"), os.path.join(SIM, "s08pa_model.c"), os.path.join(HERE, "c", "s08_repro.c")]
    r = subprocess.run([cc(), "-std=c99", "-g", "-Wall", "-Wno-unused-function", "-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=%dUL" % hz, "-DLINP_S08PA_SCI=%d" % sci] +
                       ["-I" + i for i in incs] + srcs + ["-o", exe], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError("s08_repro.c does not build: " + r.stderr[:3000])
    return exe


@unittest.skipUnless(cc(), "no C compiler")
class _Repro(unittest.TestCase):
    _td = None

    @classmethod
    def setUpClass(cls):
        os.makedirs(WORK, exist_ok=True)
        cls._td = tempfile.mkdtemp(dir=WORK)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._td, True)

    def case(self, name, hz=8000000, sci=1):
        r = subprocess.run([build_repro(self._td, hz, sci), name], capture_output=True, text=True)
        return r.returncode, r.stdout.strip()


class RV_S08_01(_Repro):
    """The node's own wake-up pulse (LINP_OP_WAKEUP, mode WK) ends only on an echo of exactly 0x80 (linp_engine.c, the WK branch of on_byte). On this SCI the
    frame window is open in WK (LBKDE 0, LINP_HAS_BREAK_WINDOW), so no break is detected there either: when a break or another node's pulse overlaps the
    pulse, the port stays in WK and answers no header again, and the tick keeps reporting activity, so the core's idle timeout never takes it out."""

    def test_control_clean_pulse_then_header(self):
        rc, out = self.case("control_clean_pulse_then_header")
        self.assertEqual(rc, 0, out)

    def test_the_port_listens_again(self):
        for hz in (8000000, 20000000):
            for sci in (0, 1):
                for name in ("pulse_meets_break_next_header", "pulse_meets_break_next_header_option_a1", "pulse_meets_pulse_next_header", "deaf_through_traffic"):
                    with self.subTest(name=name, hz=hz, sci=sci):
                        rc, out = self.case(name, hz, sci)
                        self.assertEqual(rc, 0, out)


class RV_S08_02(_Repro):
    """LP-8.9 (profile revision 16): a node that sends a wake-up pulse while the commander sends a break still receives that break and processes the header;
    the allowance of LP-8.5 for the first header after a wake-up does not apply. On this port the header is not processed."""

    def test_the_header_that_meets_the_pulse_is_processed(self):
        rc, out = self.case("pulse_meets_break_header")
        self.assertEqual(rc, 0, out)


def sweep_rows(rule, what_prefix):
    rows = []
    for r, what, check, edits, code in sweep.MUTANTS:
        if r == rule and what.startswith(what_prefix):
            os.makedirs(WORK, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                sweep.copy_tree(d)
                for rel, old, new in edits:
                    sweep.edit(d, rel, old, new)
                rows.append((what, sweep.first_problem(check(sweep.portspec.Port(sweep.PORT, root=d)), code)))
    return rows


class RV_S08_03(unittest.TestCase):
    """Contract L3: the port's interrupt routines touch no register. check_port's L3 looks for LINP_RD/LINP_WR/LINP_SCI_*, volatile and member access only,
    so an interrupt routine of this port that reaches a register through the layer's own LINP_S08_RD/LINP_S08_WR, or by the part header's name (MTIM0_SC,
    the form every target build of this port uses), passes."""

    def test_each_mutant_is_caught(self):
        rows = [r for r in sweep_rows("L3", "the tick routine ") if "control" not in r[0]]
        self.assertEqual(len(rows), 3)
        for what, hit in rows:
            with self.subTest(what):
                self.assertTrue(hit, "L3 passes: " + what)


class RV_S08_04(unittest.TestCase):
    """Contract L1: the shared sources name no part and reach no register by address. The part-name pattern is anchored at a word start (\\bS08PA, \\bMTIM0?_),
    so a port's macro (LINP_S08PA_CRYSTAL) or a part name inside a name passes; the address pattern is 0x0NNNU only, so the S08PA's SCI addresses (0x3080U up;
    MC9S08PA16 Reference Manual, Rev. 3, 15.3, as the table of ports/s08pa-sci/DESIGN.md section 2 gives them) pass."""

    def test_each_mutant_is_caught(self):
        rows = [r for r in sweep_rows("L1", "") if "control" not in r[0]]
        self.assertEqual(len(rows), 3)
        for what, hit in rows:
            with self.subTest(what):
                self.assertTrue(hit, "L1 passes: " + what)


def fake_part(d, masks):
    """a scratch derivative.h that imitates the form of the toolchain's device header: the registers as plain bytes, and the bits of SCIx_S2 and MTIM0_SC in
    the form <register>_<bit>_MASK"""
    sweep.fake_derivative(d, ["SCI0", "SCI1", "MTIM0", "SCG"])
    with open(os.path.join(d, "derivative.h"), "a") as fh:
        for n, v in masks.items():
            fh.write("#define %s 0x%02XU\n" % (n, v))


# the bit masks of the MC9S08PA16 Reference Manual, Rev. 3: SCIx_S2 15.3.6, SCIx_S1 15.3.5, MTIM0_SC 13.6 (the table of ports/s08pa-sci/DESIGN.md section 2
# gives all but RXINV, TOF and TOIE)
RIGHT = {"SCI1_S2_LBKDE_MASK": 0x02, "SCI1_S2_LBKDIF_MASK": 0x80, "SCI1_S2_RXEDGIF_MASK": 0x40, "SCI1_S2_BRK13_MASK": 0x04, "SCI1_S2_RXINV_MASK": 0x10,
         "SCI1_S1_RDRF_MASK": 0x20, "SCI1_S1_OR_MASK": 0x08, "SCI1_S1_FE_MASK": 0x02, "MTIM0_SC_TOF_MASK": 0x80, "MTIM0_SC_TOIE_MASK": 0x40}


@unittest.skipUnless(cc(), "no C compiler")
class RV_S08_07(unittest.TestCase):
    """The port's own table is "what a target build checks the part's header against" (linp_hal.h), and the rule it follows is that the two agree wherever both exist. The target build takes every address
    from the header, but every bit (LBKDE, LBKDIF, RXEDGIF, BRK13, RXINV, RDRF, OR, FE, TOF, TOIE, the clock-gate bits) from the port's own table, and
    nothing compares them with the header's bit masks, which are preprocessor constants the HC08 compiler can compare. (This assumes the toolchain's header
    names its bits in the <register>_<bit>_MASK form; if it names none, the row closes with a line in INTEGRATION.md saying so.)"""

    def build(self, masks):
        os.makedirs(WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            fake_part(d, masks)
            return sweep.compile_unit("linp_data_s08pa.c", ["LINP_BUS_HZ=8000000UL"], extra_inc=[d])

    def test_control_the_right_bits_build(self):
        rc, err = self.build(RIGHT)
        self.assertEqual(rc, 0, err)

    def test_a_header_whose_bit_differs_stops_the_build(self):
        for bit in ("SCI1_S2_LBKDE_MASK", "SCI1_S1_FE_MASK", "MTIM0_SC_TOF_MASK"):
            with self.subTest(bit):
                masks = dict(RIGHT)
                masks[bit] = (masks[bit] << 1) & 0xFF or 0x01
                rc, err = self.build(masks)
                self.assertNotEqual(rc, 0, "a part header whose %s is 0x%02X builds" % (bit, masks[bit]))


if __name__ == "__main__":
    unittest.main()
