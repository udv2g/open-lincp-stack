# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The LPC55 FLEXCOMM port's own scenarios (tests/ports/lpc55-flexcomm/c/port_bench_fc.c) on the host models, for each reading of the manual the build can be made for: the seam vectors, the part
table and the registers typed from the manual, the clocks, the interrupts, the FIFO against hold-offs, the order of a break and its bytes, the echo watchdog, a line held dominant, the break out in
its two forms, the STAT race, the baud divisor from the function clock, wake-up pulses with the UART's own timing. HOST-SIMULATED."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import fc_build  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, run, sanitizer_flags  # noqa: E402

SRC = os.path.join(HERE, "c", "port_bench_fc.c")
FIXTURES = support.FIXTURES
MODES = ("lost", "processed")
# The scenarios whose own text says which environment they need (the bus loses a break and the model cannot know it at 11 bit times: see fc_port_tests.SCENARIO_ENV).
SCENARIO_ENV = {}
# Pulse lengths in us. Around 495 to 520 (9.5 to 10 bit times) the receiver reports a pulse as a byte 0x00 WITH a framing error (the stop bit is sampled dominant); from 11 bit times (573 us) as
# a break in LIN mode: the node must wake on either.
WAKE_LENGTHS = (100, 149, 150, 151, 200, 230, 234, 235, 240, 249, 250, 260, 400, 480, 495, 500, 510, 520, 521, 560, 572, 573, 600, 5000, 6000)
# What the break order scenario is told: hold-offs in us after the start of a break. The first byte after the break is complete 24 bit times (1250 us) in.
BREAK_ORDER_HOLD_US = (0, 100, 300, 500, 700, 800, 1000, 1100, 1200, 1250, 1300, 1500, 2000, 4000, 8000)
# Scenarios that depend on the bus's break length being what the node's own break is (fc_port_tests.BREAK_LENGTH_IS_THE_HALS): not meaningful where the HAL's break is 13.5 or 14 bit times.
OWN_BREAK_IS_THE_HALS = {"break_length_fc": "the node's own break is not the bus's parameter in this build"}
STAT_RACE_NEEDS_READING_0 = {"a_break_that_ends_between_the_read_and_the_clear_is_recovered":
                             "the injection ends a break the software has just reported; where TXBRKEN holds the line the break cannot end before the software releases it"}


@unittest.skipUnless(compilers(), "no C compiler found")
class FcOwnScenarios(unittest.TestCase):
    sanitize = False
    extra = ()
    port_defines = ()
    env_extra = {}
    skip = {}
    toml = os.path.join(FIXTURES, "bench_pair.toml")          # LI0 on slot 2 (Flexcomm 3), LI1 on slot 1 (Flexcomm 2)

    def build(self, d, port_defines=()):
        cc = compilers()[0]
        flags = (sanitizer_flags(cc) if self.sanitize else []) + list(self.extra)
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return fc_build.build(cc, d, self.toml, SRC, flags, port_defines=list(self.port_defines) + list(port_defines))

    def env(self, mode, **kw):
        e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=mode)
        e.update(self.env_extra)
        e.update(kw)
        return e

    def test_scenarios(self):
        with TempDir() as d:
            exe = self.build(d)
            rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
            self.assertGreater(len(rows), 45)
            for name, *flags in rows:
                if "args" in flags or name in self.skip:
                    continue
                for mode in MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        r = run([exe, name], env=self.env(mode, **SCENARIO_ENV.get(name, {})))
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

    def test_the_break_order_budget(self):
        """a break and the bytes behind it, as the engine meets them when the interrupt is held off: whole up to 24 bit times after the start of the break, counted (brk_late) and the header lost beyond"""
        with TempDir() as d:
            exe = self.build(d)
            for hold in BREAK_ORDER_HOLD_US:
                with self.subTest(hold_us=hold):
                    r = run([exe, "the_break_order_budget", str(hold)], env=self.env("lost"))
                    self.assertEqual(r.returncode, 0, "%d us\n%s%s" % (hold, r.stdout, r.stderr))

    def test_the_break_order_threshold_is_where_the_arithmetic_puts_it(self):
        """the line between 'seen' and 'lost' is the first byte's end, 24 bit times (1250 us), to the microsecond the scenario's loop can show: 1200 us is seen, 1250 us is lost"""
        with TempDir() as d:
            exe = self.build(d)
            seen = run([exe, "the_break_order_budget", "1200"], env=self.env("lost")).stdout
            lost = run([exe, "the_break_order_budget", "1250"], env=self.env("lost")).stdout
            self.assertIn("header seen, brk_late 0", seen)
            self.assertIn("header lost, brk_late 1", lost)

    def test_ownership_checker_trips(self):
        """the models' dynamic single-writer check stops a run in which the CPU side writes a field of the engine (status 3)"""
        with TempDir() as d:
            exe = self.build(d)
            r = run([exe, "ownership_checker_trips"], env=self.env("lost"))
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn("single writer: the CPU side wrote activity of slot 0", r.stdout)


@unittest.skipUnless(compilers(), "no C compiler found")
class FcOwnScenariosSanitized(FcOwnScenarios):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class FcOwnScenariosSlots01(FcOwnScenarios):
    """LI0 on slot 0 and LI1 on slot 1 (the scenarios name their interfaces by HW0 and HW1, never by a module number)"""
    toml = os.path.join(HERE, "fixtures", "pair_slot01.toml")
    test_wake_pulses_seen_by_a_uart = None
    test_the_break_order_budget = None
    test_the_break_order_threshold_is_where_the_arithmetic_puts_it = None


def _quick(cls):
    cls.test_wake_pulses_seen_by_a_uart = None
    cls.test_the_break_order_budget = None
    cls.test_the_break_order_threshold_is_where_the_arithmetic_puts_it = None
    cls.test_ownership_checker_trips = None
    return cls


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosTxbrkNotSelfClearing(FcOwnScenarios):
    env_extra = {"LINP_SIM_TXBRK_SELFCLEAR": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosTxbrkContinuous(FcOwnScenarios):
    env_extra = {"LINP_SIM_TXBRK_READING": "1"}
    skip = dict(OWN_BREAK_IS_THE_HALS, **STAT_RACE_NEEDS_READING_0)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosSoftwareTimedBreak(FcOwnScenarios):
    port_defines = ("LINP_FC_BREAK_MODE=1",)
    env_extra = {"LINP_SIM_TXBRK_READING": "1"}
    skip = dict(OWN_BREAK_IS_THE_HALS, **STAT_RACE_NEEDS_READING_0)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosSoftwareTimedBreakSanitized(FcOwnScenariosSoftwareTimedBreak):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosNoBreakCharacter(FcOwnScenarios):
    port_defines = ("LINP_FC_BREAK_CHAR=0",)
    env_extra = {"LINP_SIM_BREAK_CHAR": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosBreakFlagThreeBitsAfterTheCharacter(FcOwnScenarios):
    env_extra = {"LINP_SIM_BREAK_FLAG_DELAY_X10": "30"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosBreakCharacterDiscardWithNone(FcOwnScenarios):
    port_defines = ("LINP_FC_BREAK_CHAR=1",)
    env_extra = {"LINP_SIM_BREAK_CHAR": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosBreakChangeBetweenReads(FcOwnScenarios):
    env_extra = {"LINP_SIM_BREAK_FLAG_MODE": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosReceiveLevelOnTheEdge(FcOwnScenarios):
    env_extra = {"LINP_SIM_RXLVL_EDGE": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosClkunlockNotEnforced(FcOwnScenarios):
    env_extra = {"LINP_SIM_CLKUNLOCK": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosClkunlockManualReading(FcOwnScenarios):
    port_defines = ("LINP_FC_CLKUNLOCK=1",)
    env_extra = {"LINP_SIM_CLKUNLOCK": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosMainClock48(FcOwnScenarios):
    port_defines = ("LINP_FC_CLKSEL=0", "LINP_FC_HZ=48000000UL", "LINP_CTIMER_HZ=48000000UL")
    env_extra = {"LINP_SIM_MAIN_HZ": "48000000"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosTickOnCtimer0(FcOwnScenarios):
    port_defines = ("LINP_TICK_CTIMER=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosTickOnCtimer4(FcOwnScenarios):
    port_defines = ("LINP_TICK_CTIMER=4",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosOnFlexcomm7(FcOwnScenarios):
    port_defines = ("LINP_SLOT2_FLEXCOMM=7", "LINP_SLOT1_FLEXCOMM=0")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosPriority0(FcOwnScenarios):
    port_defines = ("LINP_NVIC_PRIO=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcOwnScenariosPriority7(FcOwnScenarios):
    port_defines = ("LINP_NVIC_PRIO=7",)


# ---- the combinations the build is NOT made for: counted, never a hang, never silent ----
MISMATCHES = (
    ("software-timed break on a part whose LIN-mode TXBRKEN sends the break", ("LINP_FC_BREAK_MODE=1",), {"LINP_SIM_TXBRK_READING": "0"}),
    ("a break character the build does not discard", ("LINP_FC_BREAK_CHAR=0",), {"LINP_SIM_BREAK_CHAR": "1"}),
    ("a break whose flag comes 8 bit times after its character, longer than the HAL waits", (), {"LINP_SIM_BREAK_FLAG_DELAY_X10": "80"}),
    ("a break the receiver flags only after 16 bit times (RM 41.3.5.1.4), no fall-back built", (), {"LINP_SIM_BREAK_THRESHOLD_BITS": "16"}),
    ("a break the receiver flags only after 16 bit times, software-timed break", ("LINP_FC_BREAK_MODE=1",), {"LINP_SIM_BREAK_THRESHOLD_BITS": "16", "LINP_SIM_TXBRK_READING": "1"}),
    ("a divider that never settles and a clock write that needs CLKUNLOCK", (), {"LINP_SIM_CLKUNLOCK": "1"}),
    ("a build that raises CLKUNLOCK on the part that freezes the clocks with it (the reading observed on a part)", ("LINP_FC_CLKUNLOCK=1",), {"LINP_SIM_CLKUNLOCK": "2"}),
)


@unittest.skipUnless(compilers(), "no C compiler found")
class FcMismatchedReadings(unittest.TestCase):
    """the readings of the manual's open points are the part's, and the build is made for one: for the others the run must end (no hang), the models refuse nothing, the break is never held beyond
    its backstop, and the link either works or what failed is counted (a_reading_the_build_is_not_made_for_is_counted_and_never_hangs)"""

    def test_each_mismatch_ends_counted(self):
        for label, pdefs, env in MISMATCHES:
            with self.subTest(mismatch=label), TempDir() as d:
                cc = compilers()[0]
                exe = fc_build.build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), SRC, [], port_defines=list(pdefs))
                for mode in MODES:
                    r = run([exe, "a_reading_the_build_is_not_made_for_is_counted_and_never_hangs"], env=dict(os.environ, VB_FIRST_HEADER=mode, **env), timeout=300)
                    self.assertEqual(r.returncode, 0, "%s (%s)\n%s%s" % (label, mode, r.stdout, r.stderr))
                    self.assertNotIn("SIM VIOLATION", r.stdout)

    def test_the_break_threshold_of_16_is_not_handled_and_is_seen_as_counted_errors(self):
        """O-1: if LIN mode flags a break only at 16 bit times, the port as built finds no break in a 13-bit one: every header fails and the framing errors say so. The fall-back of DESIGN.md 5.3
        (LINMODE = 0, the break as a zero byte with a framing error) is described there and is NOT built: this test pins what the build does in that reading (DESIGN.md section 13 settles O-1 for the break the commander sends: it is flagged at about 11 bit times)"""
        with TempDir() as d:
            cc = compilers()[0]
            exe = fc_build.build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), SRC, [])
            r = run([exe, "a_reading_the_build_is_not_made_for_is_counted_and_never_hangs"], env=dict(os.environ, VB_FIRST_HEADER="lost", LINP_SIM_BREAK_THRESHOLD_BITS="16"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            m = re.search(r"responder frames (\d+), counted errors (\d+)", r.stdout)
            self.assertIsNotNone(m, r.stdout)
            self.assertEqual(int(m.group(1)), 0, r.stdout)          # no frame reaches the responder
            self.assertGreater(int(m.group(2)), 20, r.stdout)       # and the failures are counted


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBaudDivisor(unittest.TestCase):
    """T:baud_divisor_tolerance (LP-2.1): the divisor the port computes from the Flexcomm function clock (BRGVAL = sbr - 1, 16 clocks per bit), and the 0.5 % (commander) and 1.5 % (responder) limits"""

    def init_results(self, fc_hz, clksel=None, main_hz=None):
        pdefs = ["LINP_FC_HZ=%sUL" % fc_hz]
        if clksel is not None:
            pdefs.append("LINP_FC_CLKSEL=%d" % clksel)
        env = dict(os.environ)
        if main_hz:
            env["LINP_SIM_MAIN_HZ"] = str(main_hz)
        with TempDir() as d:
            cc = compilers()[0]
            exe = fc_build.build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), SRC, port_defines=pdefs)
            r = run([exe, "init_results"], env=env)
            m = re.search(r"LI0=(-?\d+) LI1=(-?\d+) sbr0=(\d+) sbr1=(\d+)", r.stdout)
            self.assertIsNotNone(m, r.stdout + r.stderr)
            return int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))

    def test_the_function_clocks_of_each_choice(self):
        self.assertEqual(self.init_results(12000000), (0, 0, 39, 39))                        # the 12 MHz FRO: 39, 19230.8 bit/s, +0.16 %
        self.assertEqual(self.init_results(48000000, clksel=0, main_hz=48000000), (0, 0, 156, 156))     # 48 MHz, the part's limit for a function clock
        self.assertEqual(self.init_results(24000000, clksel=0, main_hz=24000000), (0, 0, 78, 78))

    def test_a_clock_that_misses_by_more_than_half_a_percent_is_refused_for_a_commander_only(self):
        # 10.0608 MHz (16 clocks per bit): divisor 33, 19054.5 bit/s, -0.76 %: outside a commander's 0.5 %, inside a responder's 1.5 %
        r0, r1, sbr0, sbr1 = self.init_results(10060800)
        self.assertNotEqual(r0, 0)
        self.assertEqual(r1, 0)
        self.assertEqual(sbr1, 33)
        self.assertEqual(sbr0, 1)                                                            # the refused commander's Flexcomm was never programmed: BRGVAL is at its reset value, 0

    def test_a_clock_that_misses_by_more_than_a_percent_and_a_half_is_refused_for_both(self):
        # 9.984 MHz: divisor 33, 18909 bit/s, -1.52 %
        r0, r1, _, _ = self.init_results(9984000)
        self.assertNotEqual(r0, 0)
        self.assertNotEqual(r1, 0)


if __name__ == "__main__":
    unittest.main()
