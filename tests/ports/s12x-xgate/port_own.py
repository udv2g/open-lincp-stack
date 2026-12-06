# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The S12X port's own scenarios (tests/ports/s12x-xgate/c/port_bench.c) on the host models: the seam vectors, the register-level facts, the error counters, the
bring-up failures a host model can show, the hand-off under latency and hold-off, races at every test point, the dynamic single-writer check."""
import concurrent.futures
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import portbuild  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, run, sanitizer_flags  # noqa: E402

SRC = os.path.join(HERE, "c", "port_bench.c")
FIXTURES = support.FIXTURES
MODES = ("lost", "processed")
# Pulse lengths in us. Around 495 to 520 (9.5 to 10 bit times) the UART reports a pulse as a byte 0x00 WITH a framing error (the stop bit is sampled dominant) and just above it
# as a break: the node must wake on either (RV-F-27 asked for 500).
WAKE_LENGTHS = (100, 149, 150, 151, 200, 230, 234, 235, 240, 249, 250, 260, 400, 480, 495, 500, 510, 520, 521, 600, 5000, 6000)


@unittest.skipUnless(compilers(), "no C compiler found")
class PortOwnScenarios(unittest.TestCase):
    sanitize = False
    extra = ()
    toml = os.path.join(FIXTURES, "bench_pair.toml")          # LI0 on SCI2, LI1 on SCI1

    def build(self, d, port_defines=()):
        cc = compilers()[0]
        flags = (sanitizer_flags(cc) if self.sanitize else []) + list(self.extra)
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return portbuild.build(cc, d, self.toml, SRC, flags, port_defines=port_defines)

    def env(self, mode):
        return dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=mode)

    def test_scenarios(self):
        with TempDir() as d:
            exe = self.build(d)
            rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
            self.assertGreater(len(rows), 15)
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
class PortOwnScenariosSanitized(PortOwnScenarios):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class PortOwnScenariosSci01(PortOwnScenarios):
    """the same scenarios with LI0 on SCI0 and LI1 on SCI1 (the scenarios name their interfaces by HW0 and HW1, never by an SCI number)"""
    toml = os.path.join(HERE, "fixtures", "pair_sci01.toml")
    test_wake_pulses_seen_by_a_uart = None


# The idle window from the last transition (T:idle_window_from_transition, LP-8.3, LP-11.9; ISO 17987-6 PT-CT 64 and 65): the kinds of last event, the configured idle times and the
# phases of the 500 us tick the port is run at. 4000 and 9999 ms are the two accepted configurations that draw the generator's margin warning (0 and 0.5 ms of margin).
IDLE_KINDS = ("a complete frame", "a wake-up pulse of 5 bit times, then recessive", "the same pulse, then a bus held dominant for 10 s", "a break and sync, then recessive",
              "a break and sync, then dominant", "a frame cut off after its third data byte, then recessive", "the same, then dominant", "a power-up, then a wake-up pulse after 100 ms")
IDLE_PHASES_US = (0, 125, 250, 375)
IDLE_L_MAX_US = 12000        # a loose bound on L: the latest the node's own idle count can restart after the last transition. With patch 0008 the core's header and response
                             # timeouts no longer restart the count: L is at most 0.65 ms and the node sleeps at most 1.0 ms after the configured time; a sleep later than the configured time plus this is a regression
# At 9999 ms (0.5 ms of margin to 10 s) the strict upper bound of PT-CT 64 fails where the port's L is above the margin: two (kind, tick phase) combinations of a bus held dominant
# (the break is reported 10 bit times after the dominant level starts) sleep at 10.000 s after the last transition: the port's result to report (LP-8.3: "a configuration whose margin
# is smaller than the port's L fails this test"). Every other combination passes the strict window.
IDLE_OVER_10S = {9999: {(2, 0), (4, 250)}}


@unittest.skipUnless(compilers(), "no C compiler found")
class PortIdleWindowFromTransition(unittest.TestCase):
    """T:idle_window_from_transition: the node sleeps strictly inside 4 s < t < 10 s measured from the last bus transition, for each kind of last event of the conformance test, at each
    configured value and at several phases of the tick, and the port states how late it can be (`L`) in the same run. The models' UART reports a break at 10 bit times and a byte at
    9.5 bit times (`E` = 0 for every kind here: the origin of a held dominant level is its start, which is before the break is reported)."""

    def run_kind(self, exe, idle_ms, kind, phase):
        r = run([exe, "idle_window_from_transition", str(kind), str(phase)], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER="lost"))
        out = r.stdout + r.stderr
        m = re.search(r"asleep (\d+) us after the last transition", out)
        return r.returncode, out, (int(m.group(1)) if m else None)

    def check_config(self, idle_ms, toml):
        cc = compilers()[0]
        with TempDir() as d:
            exe = portbuild.build(cc, d, toml, SRC, ["-DIDLE_MS=%d" % idle_ms])
            jobs = [(k, ph) for k in range(len(IDLE_KINDS)) for ph in IDLE_PHASES_US]
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda j: (j, self.run_kind(exe, idle_ms, *j)), jobs))
        worst = 0
        for (kind, phase), (rc, out, t_us) in results:
            with self.subTest(idle_ms=idle_ms, kind=IDLE_KINDS[kind], phase_us=phase):
                self.assertIsNotNone(t_us, out)
                self.assertGreaterEqual(t_us, idle_ms * 1000, "asleep before the configured time\n" + out)
                self.assertLessEqual(t_us, idle_ms * 1000 + IDLE_L_MAX_US, "later than the stated L\n" + out)
                worst = max(worst, t_us - idle_ms * 1000)
                if (kind, phase) in IDLE_OVER_10S.get(idle_ms, ()):
                    self.assertEqual(rc, 1, "this combination is recorded as exceeding 10 s: it passes now, update IDLE_OVER_10S and INTEGRATION.md\n" + out)
                    self.assertIn("t < 10000000000ULL", out)
                    self.assertNotIn("t > 4000000000ULL", out)
                else:
                    self.assertEqual(rc, 0, out)
        return worst

    def test_5000_ms(self):
        self.check_config(5000, os.path.join(FIXTURES, "bench_pair.toml"))

    def test_4000_ms_has_no_margin_at_the_lower_end(self):
        """every kind sleeps after 4 s from the last transition: the port is never early (E = 0), so the closed lower end of the generator's rule is safe"""
        self.check_config(4000, os.path.join(FIXTURES, "bench_pair_idle4000.toml"))

    def test_9999_ms_fails_where_the_margin_is_below_the_port_s_L(self):
        """9999 ms leaves 0.5 ms to 10 s: two combinations of a held dominant bus and a tick phase sleep at 10.000 s after the last transition (L up to 0.65 ms, plus the tick phase); the rest pass"""
        self.check_config(9999, os.path.join(FIXTURES, "bench_pair_idle9999.toml"))


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBaudDivisor(unittest.TestCase):
    """T:baud_divisor_tolerance (LP-2.1): the divisor the port computes from the bus clock, and the 0.5 % (commander) and 1.5 % (responder) limits"""

    def init_results(self, hz):
        with TempDir() as d:
            cc = compilers()[0]
            exe = portbuild.build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), SRC, port_defines=["LINP_BUS_HZ=%sUL" % hz])
            r = run([exe, "init_results"])
            m = re.search(r"LI0=(-?\d+) LI1=(-?\d+) sbr0=(\d+) sbr1=(\d+)", r.stdout)
            self.assertIsNotNone(m, r.stdout + r.stderr)
            return int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))

    def test_the_two_bus_clocks_of_the_boards(self):
        self.assertEqual(self.init_results(48000000), (0, 0, 156, 156))   # 48 MHz: 156, 19230.8 bit/s, +0.16 %
        self.assertEqual(self.init_results(24000000), (0, 0, 78, 78))     # the older boards and the S12G: 78, the same rate

    def test_a_clock_that_misses_by_more_than_half_a_percent_is_refused_for_a_commander_only(self):
        # 20.1216 MHz: divisor 66, 19054.5 bit/s, -0.76 %: outside a commander's 0.5 %, inside a responder's 1.5 %
        r0, r1, sbr0, sbr1 = self.init_results(20121600)
        self.assertNotEqual(r0, 0)
        self.assertEqual(r1, 0)
        self.assertEqual(sbr1, 66)
        self.assertEqual(sbr0, 0)                                          # the refused commander's SCI was never programmed

    def test_a_clock_that_misses_by_more_than_a_percent_and_a_half_is_refused_for_both(self):
        # 9.984 MHz: divisor 33, 18909 bit/s, -1.52 %
        r0, r1, _, _ = self.init_results(9984000)
        self.assertNotEqual(r0, 0)
        self.assertNotEqual(r1, 0)


if __name__ == "__main__":
    unittest.main()
