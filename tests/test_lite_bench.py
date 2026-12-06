# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The host bench against the lin-cp-lite core (spec/lite-core.md section 8): the same virtual bus (tests/bench/vbus.c), a second driver model that speaks the seam
(tests/lite/lite_uart.c), the open core's bench programs (bench_pair.c adapted by tests/lite/adapt.py, the dual-commander, dual-responder and last-frame programs
as they are). The scenarios that are strict expected failures on the open core (response_error, the patches' behaviours) are ordinary passing requirements here."""
import os
import unittest

import support
from support import FIXTURES, TempDir, compilers, run, sanitizer_flags
import lite_support
from lite.adapt import adapt_pair, adapt_last, adapt_pair_two_carriers, carrier_scenarios, CARRIERS_LDF

FIRST_HEADER_MODES = ("lost", "processed")


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchPair(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")
    source = "bench_pair.c"
    adapt = staticmethod(adapt_pair)
    ldf = None
    sanitize = False
    cflags = []

    def exe(self, d):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + list(self.cflags)
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return lite_support.build_bench(cc, d, self.toml, self.source, extra, ldf=self.ldf, adapt=self.adapt)

    def run_all(self):
        with TempDir() as d:
            exe = self.exe(d)
            rows = [line.split() for line in run([exe, "list"]).stdout.splitlines() if line.strip()]
            self.assertTrue(rows)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for name, *flags in rows:
                if "args" in flags:
                    continue
                self.assertNotIn("xfail", flags, "%s is an expected failure on the lite core: it must be a requirement" % name)
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        r = run([exe, name], env=dict(env, VB_FIRST_HEADER=mode))
                        self.assertEqual(r.returncode, 0, "%s (first header %s)\n%s%s" % (name, mode, r.stdout, r.stderr))
                        self.assertNotIn("runtime error", r.stderr)

    def sweep(self, scenario, grid, modes=("lost",)):
        with TempDir() as d:
            exe = self.exe(d)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for params in grid:
                for mode in modes:
                    with self.subTest(scenario=scenario, params=params, first_header=mode):
                        r = run([exe, scenario] + [str(p) for p in params], env=dict(env, VB_FIRST_HEADER=mode))
                        self.assertEqual(r.returncode, 0, "%s %s (first header %s)\n%s%s" % (scenario, params, mode, r.stdout, r.stderr))

    def has_scenario(self, name):
        with open(os.path.join(support.HERE, "bench", self.source), encoding="utf-8") as fh:
            if name not in fh.read():
                self.skipTest("not in this bench")

    def test_scenarios(self):
        self.run_all()

    def test_driver_config_untouched(self):
        self.has_scenario("driver_config_untouched")
        self.sweep("driver_config_untouched", [(0,)], FIRST_HEADER_MODES)

    def test_no_start_timeout_never_early(self):
        if self.source != "bench_pair.c":
            self.skipTest("a scenario of the lite version of bench_pair.c")
        self.sweep("no_start_timeout_never_early", [(p, sp) for p in range(0, 500, 20) for sp in (4, 12, 21)] + [(499, 21), (1, 21), (250, 21)], FIRST_HEADER_MODES[:1])

    def test_wake_pulse_thresholds(self):
        self.has_scenario("wake_pulse_thresholds")
        self.sweep("wake_pulse_thresholds", [(n,) for n in (100, 149, 150, 151, 200, 249, 250, 260, 5000, 6000)], FIRST_HEADER_MODES)

    def test_flag_implies_data(self):
        self.has_scenario("flag_implies_data")
        self.sweep("flag_implies_data", [(p, o) for p in (2000, 2100, 2250) for o in range(0, 2000, 250)], FIRST_HEADER_MODES[:1])

    def test_sch_start_latency(self):
        self.has_scenario("sch_start_latency")
        self.sweep("sch_start_latency", [(0,), (1,), (2,)], FIRST_HEADER_MODES)

    def test_responder_idle_sleep_window(self):
        self.has_scenario("responder_idle_sleep_window")
        self.sweep("responder_idle_sleep_window", [(0,), (250,), (499,)])

    def test_timeout_phase_sweep(self):
        self.has_scenario("timeout_phase")
        self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)])

    def test_idle_window_after_cut_frame(self):
        """T:idle_window_after_cut_frame (LP-8.3, G-20) on the lite core, which meets it as specified (lite-core.md section 5): the same three frames as the open core's bench"""
        self.has_scenario("idle_window_cut_header")
        for name in ("idle_window_complete", "idle_window_cut_header", "idle_window_cut_response"):
            self.sweep(name, [(p,) for p in (0, 100, 250, 400, 499)])


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchPairSanitized(LiteBenchPair):
    sanitize = True

    def test_timeout_phase_sweep(self):
        self.has_scenario("timeout_phase")
        self.sweep("timeout_phase", [(p, sp) for p in (0, 100, 250, 499) for sp in (0, 4, 8)])


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchDualCommander(LiteBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"
    adapt = None


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchDualCommanderSanitized(LiteBenchDualCommander):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchDualResponder(LiteBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"
    adapt = None


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchDualResponderSanitized(LiteBenchDualResponder):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchPairIdle4000(LiteBenchPair):
    toml = os.path.join(FIXTURES, "bench_pair_idle4000.toml")
    cflags = ["-DIDLE_MS=4000"]

    def test_scenarios(self):
        pass

    test_flag_implies_data = test_sch_start_latency = test_wake_pulse_thresholds = test_timeout_phase_sweep = test_driver_config_untouched = test_no_start_timeout_never_early = None


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchPairIdle9999(LiteBenchPairIdle4000):
    toml = os.path.join(FIXTURES, "bench_pair_idle9999.toml")
    cflags = ["-DIDLE_MS=9999"]


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchPairTwoCarriers(LiteBenchPair):
    """bench_pair.c on fixtures/bus2carriers.ldf, a responder with two response_error carriers (LP-7.2, RV-LC-32): only the scenario of
    lite_carriers_scenarios.inc runs here (the pair's other scenarios expect the one-carrier frame layout of bus.ldf)"""
    ldf = CARRIERS_LDF
    adapt = staticmethod(adapt_pair_two_carriers)

    def test_scenarios(self):
        names = carrier_scenarios()
        self.assertTrue(names)
        for name in names:
            self.sweep(name, [()], FIRST_HEADER_MODES)

    test_driver_config_untouched = test_no_start_timeout_never_early = test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = None
    test_responder_idle_sleep_window = test_timeout_phase_sweep = test_idle_window_after_cut_frame = None


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBenchLast(LiteBenchPair):
    toml = os.path.join(FIXTURES, "bench_last.toml")
    source = "bench_last.c"
    ldf = os.path.join(FIXTURES, "bus_last.ldf")
    adapt = staticmethod(adapt_last)

    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_responder_idle_sleep_window = test_timeout_phase_sweep = None


if __name__ == "__main__":
    unittest.main()
