# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The CPU-engine S12 port's own scenarios (tests/ports/s12-sci/c/port_bench_sci.c) on the host models, for each part and for the build that raises the LIN level: the seam vectors, the
register-level facts, the part table typed from the manuals, the error counters, the interrupt module, the tick timer, the hold-off of an RTI pass, the critical section, the baud divisor
of each part's clock, wake-up pulses and break length with the UART's own timing."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import sci_build  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, run, sanitizer_flags  # noqa: E402

SRC = os.path.join(HERE, "c", "port_bench_sci.c")
FIXTURES = support.FIXTURES
MODES = ("lost", "processed")
# Pulse lengths in us. Around 495 to 520 (9.5 to 10 bit times) the UART reports a pulse as a byte 0x00 WITH a framing error (the stop bit is sampled dominant) and just above it
# as a break: the node must wake on either.
WAKE_LENGTHS = (100, 149, 150, 151, 200, 230, 234, 235, 240, 249, 250, 260, 400, 480, 495, 500, 510, 520, 521, 600, 5000, 6000)
RAISED = ("LINP_SCI_IRQ_LEVEL=2", "LINP_TICK_IRQ_LEVEL=2")


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenarios(unittest.TestCase):
    part = "XET256"
    sanitize = False
    extra = ()
    port_defines = ()
    toml = os.path.join(FIXTURES, "bench_pair.toml")          # LI0 on SCI2, LI1 on SCI1

    def build(self, d, port_defines=()):
        cc = compilers()[0]
        flags = (sanitizer_flags(cc) if self.sanitize else []) + list(self.extra)
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return sci_build.build(cc, d, self.toml, SRC, flags, port_defines=list(self.port_defines) + list(port_defines), part=self.part)

    def env(self, mode):
        return dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=mode)

    def test_scenarios(self):
        with TempDir() as d:
            exe = self.build(d)
            rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
            self.assertGreater(len(rows), 30)
            for name, *flags in rows:
                if "args" in flags:
                    continue
                for mode in MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        r = run([exe, name], env=self.env(mode))
                        self.assertEqual(r.returncode, 0, "%s (%s)\n%s%s" % (name, mode, r.stdout, r.stderr))
                        self.assertNotIn("runtime error", r.stderr)
                        self.assertNotIn("SIM VIOLATION", r.stdout)

    def test_wake_pulses_seen_by_a_uart(self):
        """T:wake_pulse_thresholds for a UART-based port: 250 us to 5 ms wakes, under 150 us does not, the node is idle again and frames flow after any pulse"""
        with TempDir() as d:
            exe = self.build(d)
            for n in WAKE_LENGTHS:
                for mode in MODES:
                    with self.subTest(length_us=n, first_header=mode):
                        r = run([exe, "wake_pulse_uart", str(n)], env=self.env(mode))
                        self.assertEqual(r.returncode, 0, "%d us (%s)\n%s%s" % (n, mode, r.stdout, r.stderr))

    def test_ownership_checker_trips(self):
        """the models' dynamic single-writer check stops a run in which the CPU side writes a field of the engine (status 3)"""
        with TempDir() as d:
            exe = self.build(d)
            r = run([exe, "ownership_checker_trips"], env=self.env("lost"))
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn("single writer: the CPU side wrote activity of SCI0", r.stdout)


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosSanitized(SciOwnScenarios):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosRaised(SciOwnScenarios):
    """the LIN interrupts at level 2 above the RTI's 1: the same scenarios, the hold-off and tick scenarios with the other expectations"""
    port_defines = RAISED
    test_wake_pulses_seen_by_a_uart = None


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosG96(SciOwnScenarios):
    part = "G96"


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosG96Sanitized(SciOwnScenariosG96):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosG96SmallRings(SciOwnScenariosG96):
    """the S12G96's configuration that fits in its RAM (INTEGRATION.md section 5): command ring 2, event ring 4"""
    port_defines = ("LINP_CMD_DEPTH=2U", "LINP_EVT_DEPTH=4U")


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosSci01(SciOwnScenarios):
    """LI0 on SCI0 and LI1 on SCI1 (the scenarios name their interfaces by HW0 and HW1, never by an SCI number)"""
    toml = os.path.join(HERE, "fixtures", "pair_sci01.toml")
    test_wake_pulses_seen_by_a_uart = None


@unittest.skipUnless(compilers(), "no C compiler found")
class SciOwnScenariosSci01G96(SciOwnScenarios):
    """the S12G96 numbering: the first interface on SCI0 (base 0x00C8), the second interface on SCI1"""
    part = "G96"
    toml = os.path.join(HERE, "fixtures", "pair_sci01.toml")
    test_wake_pulses_seen_by_a_uart = None


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBaudDivisor(unittest.TestCase):
    """T:baud_divisor_tolerance (LP-2.1): the divisor the port computes from each part's bus clock, and the 0.5 % (commander) and 1.5 % (responder) limits"""

    def init_results(self, part, hz):
        with TempDir() as d:
            cc = compilers()[0]
            exe = sci_build.build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), SRC, port_defines=["LINP_BUS_HZ=%sUL" % hz], part=part)
            r = run([exe, "init_results"])
            m = re.search(r"LI0=(-?\d+) LI1=(-?\d+) sbr0=(\d+) sbr1=(\d+)", r.stdout)
            self.assertIsNotNone(m, r.stdout + r.stderr)
            return int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))

    def test_the_bus_clock_of_each_board(self):
        self.assertEqual(self.init_results("XET256", 48000000), (0, 0, 156, 156))   # 48 MHz: 156, 19230.8 bit/s, +0.16 %
        self.assertEqual(self.init_results("XET256", 24000000), (0, 0, 78, 78))     # the older boards
        self.assertEqual(self.init_results("G96", 24000000), (0, 0, 78, 78))        # the S12G96: 78, the same rate

    def test_a_clock_that_misses_by_more_than_half_a_percent_is_refused_for_a_commander_only(self):
        # 20.1216 MHz: divisor 66, 19054.5 bit/s, -0.76 %: outside a commander's 0.5 %, inside a responder's 1.5 %
        for part in ("XET256", "G96"):
            r0, r1, sbr0, sbr1 = self.init_results(part, 20121600)
            self.assertNotEqual(r0, 0, part)
            self.assertEqual(r1, 0, part)
            self.assertEqual(sbr1, 66, part)
            self.assertEqual(sbr0, 0, part)                                         # the refused commander's SCI was never programmed

    def test_a_clock_that_misses_by_more_than_a_percent_and_a_half_is_refused_for_both(self):
        # 9.984 MHz: divisor 33, 18909 bit/s, -1.52 %
        for part in ("XET256", "G96"):
            r0, r1, _, _ = self.init_results(part, 9984000)
            self.assertNotEqual(r0, 0, part)
            self.assertNotEqual(r1, 0, part)


if __name__ == "__main__":
    unittest.main()
