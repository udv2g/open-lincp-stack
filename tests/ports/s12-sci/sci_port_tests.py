# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the CPU-engine S12 port (ports/s12-sci/): the bench's scenarios (tests/bench/) run against the byte engine and CPU side of ports/common/engine/ called from the
port's CPU interrupts, over the register-level models of the S12SCIV5, the interrupt module and the tick timer of EACH PART the port builds for (the MC9S12XET256 and the MC9S12G96:
tests/ports/s12-sci/sim/); sweeps; sanitizer builds. The port's own scenarios are in sci_port_own.py (c/port_bench_sci.c), the static checks in sci_port_checks.py."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))     # tests/

import sci_build  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, read, run, sanitizer_flags  # noqa: E402

FIXTURES = support.FIXTURES
PORT_FIXTURES = os.path.join(HERE, "fixtures")
FIRST_HEADER_MODES = ("lost", "processed")

# Scenarios that cannot be shown on a port, with the reason (the same as the XGATE port's: a UART driver has no auto-baud).
NOT_ON_A_PORT = {
    "status_and_events_from_the_model": "asserts LIN_BAUDRATE_ADJUSTED, an event of an auto-baud driver; the profile has no auto-baud (LP-2.1) and the port raises none",
    "rx_data_bytes_are_events": "counts the model's per-byte driver events (vb_events_t.idle_bytes); a port's engine reports bus activity once per tick that saw a byte, and its own sim counts none of them there (LP-11.9 is met by the port, shown by tests/review/d2/idle_cut.c and the idle-window scenarios)",
}
# Scenarios that assert exact times of the bus model (a frame's first break at the schedule's instant, an event at the instant a break ended). They hold at zero latency; with an
# interrupt's real latency the break starts and the event arrives a few microseconds later.
EXACT_TIME = ("session", "break_lost", "schedule_switch_at_slot_start", "wake_by_break", "commander_header_from_sleep",
              "independent_buses", "fault_on_bus0_only", "sleep_one_interface")
# Scenarios with an environment of their own (the response delay the bench's scripted responder uses: 4 bit times = 208332 ns, which the port's answer must match).
SCENARIO_ENV = {
    "two_publishers_arbitration": {"LINP_SIM_CPU_LAT_NS": "208332"},
}
# Realistic interrupt latencies of the CPU engine: the SCI interrupt entry delayed by what runs ahead of it (the RTI pass at the same level, measured at up to 193 us on
# the S12XET256, applied here to EVERY interrupt, which is worse than the hardware: one RTI pass delays one interrupt in a thousand).
LATENCIES = (("isr 25 us", {"LINP_SIM_XG_LAT_NS": "25000", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 100 us", {"LINP_SIM_XG_LAT_NS": "100000", "LINP_SIM_CPU_LAT_NS": "0"}))


# scenarios that pin the times of the standard's 13-bit break (bench_pair.c: the wake-up at the break's start plus 14 bit times, a 13-bit break and its delimiter):
# with a longer break (LINP_BREAK_BITS 14) each is one bit later by construction, so the classes with the break option leave them out
BREAK13_EXACT = {
    "wake_by_break": "pins the wake-up at the end of a 13-bit break and its delimiter",
    "commander_header_from_sleep": "pins the wake-up at the break's start plus 14 bit times (a 13-bit break and its delimiter)",
}


def list_scenarios(exe):
    rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip() and not l.startswith("sim sci ")]
    assert rows
    return rows


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPair(unittest.TestCase):
    part = "XET256"
    toml = os.path.join(FIXTURES, "bench_pair.toml")
    source = "bench_pair.c"
    sanitize = False
    ldf = None
    cflags = []
    defines = ()
    port_defines = ()
    full = True            # run every scenario; False: only the sweeps of the subclass
    break_bits = 13        # the build's LINP_BREAK_BITS (13: the default, not named); the bus delivers breaks of this length (VB_BREAK_BITS)

    def exe(self, d):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + self.cflags
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        pdefs = tuple(self.port_defines) + (("LINP_BREAK_BITS=%d" % self.break_bits,) if self.break_bits != 13 else ())
        return sci_build.build(cc, d, self.toml, self.source, extra, ldf=self.ldf, defines=self.defines, port_defines=pdefs, part=self.part)

    def env(self, **kw):
        e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", LINP_SIM_BREAK_REPORT="1")
        if self.break_bits != 13:
            e["VB_BREAK_BITS"] = str(self.break_bits)
        e.update(kw)
        return e

    def check_breaks(self, out, what):
        """the break option: every break an SCI of the port sent has the build's length, and no byte went out as a 9-bit frame (the register model's exit report)"""
        for sci, b13, b14, other, nine in re.findall(r"sim sci (\d+): breaks 13 (\d+) 14 (\d+) other (\d+), 9-bit bytes (\d+)", out):
            wrong = int(b14 if self.break_bits == 13 else b13) + int(other)
            self.assertEqual(wrong, 0, "%s: SCI %s sent breaks of another length than %d bits (13: %s, 14: %s, other: %s)" % (what, sci, self.break_bits, b13, b14, other))
            self.assertEqual(int(nine), 0, "%s: SCI %s sent %s bytes as 9-bit frames" % (what, sci, nine))

    def check_run(self, name, flags, mode, extra_env=None):
        env = self.env(VB_FIRST_HEADER=mode)
        env.update(SCENARIO_ENV.get(name, {}))
        env.update(extra_env or {})
        r = run([self.last_exe, name], env=env)
        out = r.stdout + r.stderr
        self.assertNotIn("runtime error", out)
        self.assertNotIn("SIM VIOLATION", out)
        self.check_breaks(out, name)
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
                if name in NOT_ON_A_PORT or (self.break_bits != 13 and name in BREAK13_EXACT):
                    continue
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        self.check_run(name, flags, mode)

    def test_scenarios_with_realistic_latency(self):
        """the same scenarios with every interrupt late by what an interrupt of the same level costs: only the scenarios that assert the bus model's exact times differ"""
        if not self.full:
            self.skipTest("sweeps only")
        with TempDir() as d:
            self.last_exe = self.exe(d)
            for label, lat in LATENCIES:
                for name, *flags in list_scenarios(self.last_exe):
                    if ("args" in flags) or (name in NOT_ON_A_PORT) or (name in EXACT_TIME) or ("two_publishers" in name) or (self.break_bits != 13 and name in BREAK13_EXACT):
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
                        self.check_breaks(r.stdout, "%s %s" % (scenario, params))

    def has_scenario(self, name):
        if name not in read(os.path.join(sci_build.BENCH, self.source)):
            self.skipTest("not in this bench")

    def test_wake_pulse_thresholds(self):
        """T:wake_pulse_thresholds on the port, the part the bench's model and a UART agree on: a pulse under 150 us does not wake a sleeping node and the bus works after it.
        (The bench also asserts that a node that woke did so AT the pulse's rising edge: a UART reports a pulse as a byte or a break after its stop bit, so for pulses that wake it
        the check cannot hold; c/port_bench_sci.c's wake_pulse_uart covers 100 us to 6 ms with the UART's own timing.)"""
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
        """the same sweep with realistic interrupt latencies: a late tick or SCI interrupt must not turn a nominal response into a timeout at any tick phase"""
        self.has_scenario("timeout_phase")
        for label, lat in LATENCIES:
            self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 50) for sp in (0, 4, 8)], extra_env=lat)

    def test_first_header_switch_value_is_checked(self):
        with TempDir() as d:
            exe = self.exe(d)
            name = run([exe, "list"]).stdout.split()[0]
            r = run([exe, name], env=self.env(VB_FIRST_HEADER="sometimes"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


def _quick(cls):
    """a class that keeps the scenarios and drops the sweeps and the switch check (they run once, on the pair of its part)"""
    cls.test_first_header_switch_value_is_checked = None
    cls.test_wake_pulse_thresholds = cls.test_flag_implies_data = cls.test_sch_start_latency = cls.test_timeout_phase_sweep = cls.test_timeout_phase_sweep_with_latency = None
    cls.test_responder_idle_sleep_window = None
    return cls


# ---- the S12XET256 (the XGATE out of the loop) ----
@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairXet256Sanitized(SciBenchPair):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairXet256LiveAsserts(SciBenchPair):
    """the core's DEV_ASSERT live over the port: no assertion fires in any scenario"""
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]
    test_first_header_switch_value_is_checked = None
    test_scenarios_with_realistic_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualCommanderXet256(SciBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualCommanderXet256Sanitized(SciBenchDualCommanderXet256):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualResponderXet256(SciBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualResponderXet256Sanitized(SciBenchDualResponderXet256):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchLastXet256(SciBenchPair):
    toml = os.path.join(FIXTURES, "bench_last.toml")
    source = "bench_last.c"
    ldf = os.path.join(FIXTURES, "bus_last.ldf")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchPairSci01Xet256(SciBenchPair):
    """LI0 on SCI0 and LI1 on SCI1: SCI0 as a commander (an application's second LIN channel), next to the SCI2 pair of the other classes"""
    toml = os.path.join(PORT_FIXTURES, "pair_sci01.toml")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchNoEngineTraceXet256(SciBenchPair):
    """the engine without its trace ring (LINP_XG_TRACE=0): the bench's contract holds all the same"""
    defines = ("LINP_XG_TRACE=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchIdle4000Xet256(SciBenchPair):
    """the idle window at the bottom of LP-8.3 on the port"""
    toml = os.path.join(FIXTURES, "bench_pair_idle4000.toml")
    cflags = ["-DIDLE_MS=4000"]
    full = False
    test_first_header_switch_value_is_checked = None
    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_timeout_phase_sweep = test_timeout_phase_sweep_with_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchIdle9999Xet256(SciBenchIdle4000Xet256):
    toml = os.path.join(FIXTURES, "bench_pair_idle9999.toml")
    cflags = ["-DIDLE_MS=9999"]


# ---- the S12XET256 with the LIN interrupts above the RTI's level (the doorbell build) ----
RAISED = ("LINP_SCI_IRQ_LEVEL=2", "LINP_TICK_IRQ_LEVEL=2")


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairXet256Raised(SciBenchPair):
    """the LIN interrupts at level 2, the RTI's at 1: the engine runs in them, the core's callbacks and the tick service in the doorbell"""
    port_defines = RAISED
    test_timeout_phase_sweep_with_latency = None

    def check_run(self, name, flags, mode, extra_env=None):
        if name == "two_publishers_arbitration":
            extra_env = dict(extra_env or {}, LINP_SIM_CPU_LAT_NS="104166")      # the engine's interrupt and the doorbell each take the latency: half of it each makes the answer 4 bit times late
            SCENARIO_ENV_SAVE = SCENARIO_ENV.pop(name)
            try:
                return super().check_run(name, flags, mode, extra_env)
            finally:
                SCENARIO_ENV[name] = SCENARIO_ENV_SAVE
        return super().check_run(name, flags, mode, extra_env)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchDualCommanderXet256Raised(SciBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"
    port_defines = RAISED


# ---- the S12G96 (a commander on SCI0, 24 MHz, TIM channel 0 for the tick) ----
@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairG96(SciBenchPair):
    part = "G96"


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairG96Sanitized(SciBenchPairG96):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualCommanderG96(SciBenchPairG96):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"
    part = "G96"


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchDualResponderG96(SciBenchPairG96):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchPairSci01G96(SciBenchPairG96):
    """LI0 on SCI0 (base 0x00C8) and LI1 on SCI1"""
    toml = os.path.join(PORT_FIXTURES, "pair_sci01.toml")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchNoEngineTraceG96(SciBenchPairG96):
    defines = ("LINP_XG_TRACE=0",)


# the rings that make the S12G96 build fit (INTEGRATION.md section 5): a CPU build empties the command ring before cmd_post returns (depth 2 holds the one command), and the event ring holds
# what one interrupt posts between two hand-offs (depth 4 holds three)
SMALL_RINGS = ("LINP_CMD_DEPTH=2U", "LINP_EVT_DEPTH=4U")


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairG96SmallRings(SciBenchPairG96):
    port_defines = SMALL_RINGS


@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchDualCommanderG96SmallRings(SciBenchDualCommanderG96):
    port_defines = SMALL_RINGS


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchPairG96SmallRingsNoTrace(SciBenchPairG96):
    """the smallest configuration: small rings and no trace rings at all (LINP_TRACE_DEPTH=0)"""
    port_defines = SMALL_RINGS + ("LINP_TRACE_DEPTH=0U",)


# ---- the break option (LINP_BREAK_BITS 14: BRK13 and the 9-bit frame for the break only, ports/common/hal/linp_sci_v5.h), on the bus with 14-bit breaks ----
@unittest.skipUnless(compilers(), "no C compiler found")
class SciBenchPairG96Break14(SciBenchPairG96):
    break_bits = 14


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchDualCommanderG96Break14(SciBenchDualCommanderG96):
    break_bits = 14


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class SciBenchPairXet256Break14(SciBenchPair):
    break_bits = 14


if __name__ == "__main__":
    unittest.main()

