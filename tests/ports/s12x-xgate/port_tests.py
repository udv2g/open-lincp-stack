# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the S12X port (ports/s12x-xgate/): the bench's scenarios (tests/bench/) run against the port's real engine over the register-level
models of the S12 SCI, PIT and XGATE (tests/ports/s12x-xgate/sim/); sweeps; the port's own scenarios (tests/ports/s12x-xgate/c/port_bench.c); the
checks of the XGATE C subset and of the single-writer rule; sanitizer builds. Run from tests/test_port_s12x_xgate.py."""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))     # tests/

import portbuild  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, read, run, sanitizer_flags  # noqa: E402

FIXTURES = support.FIXTURES
PORT_FIXTURES = os.path.join(HERE, "fixtures")
FIRST_HEADER_MODES = ("lost", "processed")

# Scenarios that cannot be shown on a port, with the reason for each.
NOT_ON_A_PORT = {
    "status_and_events_from_the_model": "asserts LIN_BAUDRATE_ADJUSTED, an event of an auto-baud driver; the profile has no auto-baud (LP-2.1) and the port raises none",
    "rx_data_bytes_are_events": "counts the model's per-byte driver events (vb_events_t.idle_bytes); a port's engine reports bus activity once per tick that saw a byte, and its own sim counts none of them there (LP-11.9 is met by the port, shown by tests/review/d2/idle_cut.c and the idle-window scenarios)",
}
# Scenarios that assert exact times of the bus model (a frame's first break at the schedule's instant, an event at the instant a break ended). They hold
# at zero latency; with a port's real latency (XGATE thread start, CPU interrupt) the break starts and the event arrives a few microseconds later.
EXACT_TIME = ("session", "break_lost", "schedule_switch_at_slot_start", "wake_by_break", "commander_header_from_sleep",
              "independent_buses", "fault_on_bus0_only", "sleep_one_interface")      # the dual-commander bench asserts every frame's break at the schedule's instant
# Scenarios with an environment of their own (the response delay the bench's scripted responder uses: 4 bit times = 208332 ns).
SCENARIO_ENV = {
    "two_publishers_arbitration": {"LINP_SIM_CPU_LAT_NS": "208332"},   # the model's scripted node answers 4 bit times after the PID; the port's answer is its hand-off delay
}
# Realistic latencies of the XGATE build (XGATE thread start; the CPU leg held off by an interrupt of its own level, the RTI measured at up to 193 us).
LATENCIES = (("xg 25 us, cpu 250 us", {"LINP_SIM_XG_LAT_NS": "25000", "LINP_SIM_CPU_LAT_NS": "250000"}),
             ("xg 0, cpu 150 us", {"LINP_SIM_XG_LAT_NS": "0", "LINP_SIM_CPU_LAT_NS": "150000"}))


def list_scenarios(exe):
    rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
    assert rows
    return rows


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchPair(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")
    source = "bench_pair.c"
    sanitize = False
    ldf = None
    cflags = []
    defines = ()
    full = True            # run every scenario; False: only the sweeps of the subclass

    def exe(self, d):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + self.cflags
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return portbuild.build(cc, d, self.toml, self.source, extra, ldf=self.ldf, defines=self.defines)

    def env(self, **kw):
        e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
        e.update(kw)
        return e

    def check_run(self, name, flags, mode, extra_env=None):
        env = self.env(VB_FIRST_HEADER=mode)
        env.update(SCENARIO_ENV.get(name, {}))
        env.update(extra_env or {})
        r = run([self.last_exe, name], env=env)
        out = r.stdout + r.stderr
        self.assertNotIn("runtime error", out)
        self.assertNotIn("SIM VIOLATION", out)
        if "xfail" in flags:
            self.assertNotEqual(r.returncode, 0, "%s now passes: remove its xfail flag\n%s" % (name, out))
        else:
            self.assertEqual(r.returncode, 0, "%s (first header %s)\n%s" % (name, mode, out))

    def test_scenarios(self):
        """every scenario of the bench, both first-header settings, no latency: the port meets the bench's contract (docs/BENCH.md items 1 to 8)"""
        if not self.full:
            self.skipTest("sweeps only")
        with TempDir() as d:
            self.last_exe = self.exe(d)
            for name, *flags in list_scenarios(self.last_exe):
                if "args" in flags:
                    continue
                if name in NOT_ON_A_PORT:
                    continue
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        self.check_run(name, flags, mode)

    def test_scenarios_with_realistic_latency(self):
        """the same scenarios with the XGATE thread and the CPU leg late by what the hardware costs: only the scenarios that assert the bus model's exact times differ"""
        if not self.full:
            self.skipTest("sweeps only")
        with TempDir() as d:
            self.last_exe = self.exe(d)
            for label, lat in LATENCIES:
                for name, *flags in list_scenarios(self.last_exe):
                    if ("args" in flags) or (name in NOT_ON_A_PORT) or (name in EXACT_TIME) or ("two_publishers" in name):
                        continue
                    with self.subTest(latency=label, scenario=name):
                        self.check_run(name, flags, "lost", lat)

    def sweep(self, scenario, grid, modes=("lost",), extra_env=None):
        with TempDir() as d:
            exe = self.exe(d)
            for params in grid:
                for mode in modes:
                    with self.subTest(scenario=scenario, params=params, first_header=mode):
                        env = self.env(VB_FIRST_HEADER=mode)
                        env.update(extra_env or {})
                        r = run([exe, scenario] + [str(p) for p in params], env=env)
                        self.assertEqual(r.returncode, 0, "%s %s (first header %s)\n%s%s" % (scenario, params, mode, r.stdout, r.stderr))

    def has_scenario(self, name):
        if name not in read(os.path.join(portbuild.BENCH, self.source)):
            self.skipTest("not in this bench")

    def test_wake_pulse_thresholds(self):
        """T:wake_pulse_thresholds on the port, the part the bench's model and a UART agree on: a pulse under 150 us does not wake a sleeping node and the bus works after it.
        The bench also asserts that a node that woke did so AT the pulse's rising edge: a UART reports a pulse as a byte (or a break) after its stop bit, up to 10 bit times
        after the pulse began, so for pulses that wake it the check cannot hold; port_bench.c's wake_pulse_uart covers 100 us to 6 ms with the UART's own timing."""
        self.has_scenario("wake_pulse_thresholds")
        self.sweep("wake_pulse_thresholds", [(n,) for n in (100, 149, 150, 151, 200)], FIRST_HEADER_MODES)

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
        """T:timeout_phase_sweep (LP-11.4a): no timeout at any phase of the 500 us tick, response gaps of 0, 4 and 8 bit times, 63 parameter sets"""
        self.has_scenario("timeout_phase")
        self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)])

    def test_timeout_phase_sweep_with_latency(self):
        """the same sweep with realistic latencies: a late XGATE thread or CPU leg must not turn a nominal response into a timeout at any tick phase"""
        self.has_scenario("timeout_phase")
        for label, lat in LATENCIES:
            self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 50) for sp in (0, 4, 8)], extra_env=lat)

    def test_first_header_switch_value_is_checked(self):
        with TempDir() as d:
            exe = self.exe(d)
            name = run([exe, "list"]).stdout.split()[0]
            r = run([exe, name], env=self.env(VB_FIRST_HEADER="sometimes"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchPairSanitized(PortBenchPair):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchPairLiveAsserts(PortBenchPair):
    """the core's DEV_ASSERT live over the port: no assertion fires in any scenario"""
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]
    test_first_header_switch_value_is_checked = None
    test_scenarios_with_realistic_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchDualCommander(PortBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchDualCommanderSanitized(PortBenchDualCommander):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchDualResponder(PortBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchDualResponderSanitized(PortBenchDualResponder):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchLast(PortBenchPair):
    toml = os.path.join(FIXTURES, "bench_last.toml")
    source = "bench_last.c"
    ldf = os.path.join(FIXTURES, "bus_last.ldf")


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchPairSci01(PortBenchPair):
    """the pair bench on the numbering the port's tests started with, LI0 on SCI0 and LI1 on SCI1: the bench fixtures of the other classes put the commander on SCI2 (the interface
    of both firmware products), so this class is what keeps SCI0 as a commander covered next to the dual-commander class; the sweeps run once, on the SCI2 pair"""
    toml = os.path.join(PORT_FIXTURES, "pair_sci01.toml")
    test_first_header_switch_value_is_checked = None
    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_timeout_phase_sweep = test_timeout_phase_sweep_with_latency = None
    test_responder_idle_sleep_window = None


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchPairSci01Sanitized(PortBenchPairSci01):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchNoEngineTrace(PortBenchPair):
    """the engine built without its trace ring (LINP_XG_TRACE=0, the size fallback of INTEGRATION.md): the bench's contract holds all the same"""
    defines = ("LINP_XG_TRACE=0",)
    test_first_header_switch_value_is_checked = None
    test_scenarios_with_realistic_latency = None
    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_timeout_phase_sweep = test_timeout_phase_sweep_with_latency = None
    test_responder_idle_sleep_window = None


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchIdle4000(PortBenchPair):
    """the idle window at the bottom of LP-8.3 on the port"""
    toml = os.path.join(FIXTURES, "bench_pair_idle4000.toml")
    cflags = ["-DIDLE_MS=4000"]
    full = False
    test_first_header_switch_value_is_checked = None
    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_timeout_phase_sweep = test_timeout_phase_sweep_with_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class PortBenchIdle9999(PortBenchIdle4000):
    toml = os.path.join(FIXTURES, "bench_pair_idle9999.toml")
    cflags = ["-DIDLE_MS=9999"]


if __name__ == "__main__":
    unittest.main()
