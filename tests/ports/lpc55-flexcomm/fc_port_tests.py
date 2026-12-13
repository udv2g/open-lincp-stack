# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/): the bench's scenarios (tests/bench/) run against the byte engine and CPU side of ports/common/engine/ called from the port's
interrupt routines, over the register-level models of the Flexcomm USART with its FIFOs, the CTIMER, the NVIC, SYSCON and IOCON (tests/ports/lpc55-flexcomm/sim/); each reading of the
manual that the part settles (DESIGN.md section 11) in the build made for it; sweeps; sanitizer builds. HOST-SIMULATED: nothing here is the part. The port's own scenarios are in fc_port_own.py
(c/port_bench_fc.c), the static checks in fc_port_checks.py."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))     # tests/

import fc_build  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, read, run, sanitizer_flags  # noqa: E402

FIXTURES = support.FIXTURES
PORT_FIXTURES = os.path.join(HERE, "fixtures")
FIRST_HEADER_MODES = ("lost", "processed")

# Scenarios that cannot be shown on a port, with the reason (the same as the other ports': a UART driver has no auto-baud).
NOT_ON_A_PORT = {
    "status_and_events_from_the_model": "asserts LIN_BAUDRATE_ADJUSTED, an event of an auto-baud driver; the profile has no auto-baud (LP-2.1) and the port raises none",
    "rx_data_bytes_are_events": "counts the model's per-byte driver events (vb_events_t.idle_bytes); a port's engine reports bus activity once per tick that saw a byte (LP-11.9 is met by the port, shown by the idle-window scenarios)",
}
# Scenarios that assert exact times of the bus model (a frame's first break at the schedule's instant, an event at the instant a break ended). They hold at zero latency; with an interrupt's
# real latency the break starts and the event arrives a few microseconds later.
EXACT_TIME = ("session", "break_lost", "schedule_switch_at_slot_start", "wake_by_break", "commander_header_from_sleep",
              "independent_buses", "fault_on_bus0_only", "sleep_one_interface")
# Scenarios with an environment of their own. two_publishers_arbitration: the response delay the bench's scripted responder uses is 4 bit times (208332 ns), which the port's answer must match,
# and it does by the interrupt latency. break_lost and commander_header_from_sleep: the bus loses a node's own break, and the model cannot know at 11 bit times that it will (the loss is
# decided when the bus delivers the break, at its end), so its early report of the node's own break is switched off for them: the report comes with the delivery, which a lost break never gets.
SCENARIO_ENV = {
    "two_publishers_arbitration": {"LINP_SIM_CPU_LAT_NS": "208332"},
    "break_lost": {"LINP_SIM_OWN_BREAK_EARLY": "0"},
    "commander_header_from_sleep": {"LINP_SIM_OWN_BREAK_EARLY": "0"},
}
# Interrupt latencies to run under: an interrupt delayed by what runs ahead of it at the same priority. 25 us is half a bit time, 100 us two bit times: the second is past the one bit time that
# a character waits behind a break's delimiter (it found the defect that the HAL's held bytes cure: DESIGN.md 5.2).
LATENCIES = (("isr 25 us", {"LINP_SIM_XG_LAT_NS": "25000", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 100 us", {"LINP_SIM_XG_LAT_NS": "100000", "LINP_SIM_CPU_LAT_NS": "0"}))
# Scenarios that depend on the break length being the BUS's parameter (the model's break of a node is as long as the bus's break bits). In a build where the node's break is not that (the
# software-timed break holds the line for 13.5 bit times; a TXBRKEN that holds the line until cleared is cleared at the backstop, 14), "a break of 20 bit times goes through" and "9 and 10 bit
# times are not breaks" have no meaning for the node's own break.
BREAK_LENGTH_IS_THE_HALS = {
    "break_length_parameter": "the node's own break is 13.5 bit times (software-timed) or 14 (the backstop) whatever the bus's break length parameter says",
}


def list_scenarios(exe):
    rows = [l.split() for l in run([exe, "list"]).stdout.splitlines() if l.strip()]
    assert rows
    return rows


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchPair(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")
    source = "bench_pair.c"
    sanitize = False
    ldf = None
    cflags = []
    defines = ()
    port_defines = ()
    env_extra = {}         # LINP_SIM_* switches of the models for every run of the class
    skip = {}              # scenario -> why it does not apply to this configuration
    full = True            # run every scenario; False: only the sweeps of the subclass

    def exe(self, d):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + self.cflags
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        return fc_build.build(cc, d, self.toml, self.source, extra, ldf=self.ldf, defines=self.defines, port_defines=self.port_defines)

    def env(self, **kw):
        e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
        e.update(self.env_extra)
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

    def applies(self, name):
        return (name not in NOT_ON_A_PORT) and (name not in self.skip)

    def test_scenarios(self):
        """every scenario of the bench, both first-header settings, no latency: the port meets the bench's contract (docs/BENCH.md items 1 to 8)"""
        if not self.full:
            self.skipTest("sweeps only")
        with TempDir() as d:
            self.last_exe = self.exe(d)
            for name, *flags in list_scenarios(self.last_exe):
                if "args" in flags or not self.applies(name):
                    continue
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        self.check_run(name, flags, mode)

    def test_scenarios_with_realistic_latency(self):
        """the same scenarios with every interrupt late by what an interrupt of the same priority can cost: only the scenarios that assert the bus model's exact times differ"""
        if not self.full:
            self.skipTest("sweeps only")
        with TempDir() as d:
            self.last_exe = self.exe(d)
            for label, lat in LATENCIES:
                for name, *flags in list_scenarios(self.last_exe):
                    if ("args" in flags) or not self.applies(name) or (name in EXACT_TIME) or ("two_publishers" in name):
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
        if name not in read(os.path.join(fc_build.BENCH, self.source)):
            self.skipTest("not in this bench")

    def test_wake_pulse_thresholds(self):
        """T:wake_pulse_thresholds on the port, the part the bench's model and a UART agree on: a pulse under 150 us does not wake a sleeping node and the bus works after it. (The bench also
        asserts that a node that woke did so AT the pulse's rising edge, which a UART cannot do; c/port_bench_fc.c's wake_pulse_uart covers 100 us to 6 ms with the UART's own timing.)"""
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

    def test_idle_window_after_cut_frame(self):
        """T:idle_window_after_cut_frame (LP-8.3, LP-11.9, patch 0008) on the port: after a complete frame, a header cut after its sync byte and a frame cut after its third data byte, the
        responder sleeps strictly inside 4 s < t < 10 s of the end of the last byte it received, and from its last event (the tick's activity report) never early and at most one tick
        late. The parameter is the bench's timer phase; the port's tick is its own CTIMER, started at init, so the phase moves nothing here and three values are enough."""
        for scenario in ("idle_window_complete", "idle_window_cut_header", "idle_window_cut_response"):
            self.has_scenario(scenario)
            self.sweep(scenario, [(0,), (250,), (499,)])

    def test_timeout_phase_sweep(self):
        """T:timeout_phase_sweep (LP-11.4a): no timeout at any phase of the 500 us tick, response gaps of 0, 4 and 8 bit times, 63 parameter sets"""
        self.has_scenario("timeout_phase")
        self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)])

    def test_timeout_phase_sweep_with_latency(self):
        """the same sweep with realistic interrupt latencies: a late tick or Flexcomm interrupt must not turn a nominal response into a timeout at any tick phase"""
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
    """a class that keeps the scenarios and drops the sweeps and the switch check (they run once, on the pair of the default build)"""
    cls.test_first_header_switch_value_is_checked = None
    cls.test_wake_pulse_thresholds = cls.test_flag_implies_data = cls.test_sch_start_latency = cls.test_timeout_phase_sweep = cls.test_timeout_phase_sweep_with_latency = None
    cls.test_responder_idle_sleep_window = cls.test_idle_window_after_cut_frame = None
    return cls


# ---- the default build: LIN-mode break (TXBRKEN and a dummy character), the part's readings as the manual's LIN section words them ----
@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchPairSanitized(FcBenchPair):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchPairLiveAsserts(FcBenchPair):
    """the core's DEV_ASSERT live over the port: no assertion fires in any scenario"""
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]
    test_first_header_switch_value_is_checked = None
    test_scenarios_with_realistic_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchDualCommander(FcBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchDualCommanderSanitized(FcBenchDualCommander):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchDualResponder(FcBenchPair):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchDualResponderSanitized(FcBenchDualResponder):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchLast(FcBenchPair):
    toml = os.path.join(FIXTURES, "bench_last.toml")
    source = "bench_last.c"
    ldf = os.path.join(FIXTURES, "bus_last.ldf")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairSlots01(FcBenchPair):
    """LI0 on slot 0 (Flexcomm 5) and LI1 on slot 1 (Flexcomm 2), next to the slot 2 and slot 1 pair of the other classes"""
    toml = os.path.join(PORT_FIXTURES, "pair_slot01.toml")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairNoEngineTrace(FcBenchPair):
    """the engine without its trace ring (LINP_XG_TRACE=0): the bench's contract holds all the same"""
    defines = ("LINP_XG_TRACE=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchIdle4000(FcBenchPair):
    """the idle window at the bottom of LP-8.3 on the port"""
    toml = os.path.join(FIXTURES, "bench_pair_idle4000.toml")
    cflags = ["-DIDLE_MS=4000"]
    full = False
    test_first_header_switch_value_is_checked = None
    test_wake_pulse_thresholds = test_flag_implies_data = test_sch_start_latency = test_timeout_phase_sweep = test_timeout_phase_sweep_with_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
class FcBenchIdle9999(FcBenchIdle4000):
    toml = os.path.join(FIXTURES, "bench_pair_idle9999.toml")
    cflags = ["-DIDLE_MS=9999"]


# ---- the open points of the manual (DESIGN.md section 11): each reading in the build made for it ----
@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairTxbrkNotSelfClearing(FcBenchPair):
    """O-2, the LIN-mode reading in which TXBRKEN does not clear itself when the break character starts: a character that reaches the transmitter before the HAL clears it would be a second break.
    The HAL keeps the engine's bytes until it has released TXBRKEN, so the interrupt that does so may be late by more than the delimiter's bit time: the latencies are the point of this class."""
    env_extra = {"LINP_SIM_TXBRK_SELFCLEAR": "0"}
    test_scenarios_with_realistic_latency = FcBenchPair.test_scenarios_with_realistic_latency


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairTxbrkContinuous(FcBenchPair):
    """O-2, the reading in which TXBRKEN holds the line dominant until it is cleared (RM 41.3.5.1.3), in the build made for the other reading: every break is released at the backstop (14 bit times)
    and counted; the dummy character the part kept behind it is emptied, so nothing stray goes out before the sync byte"""
    env_extra = {"LINP_SIM_TXBRK_READING": "1"}
    skip = BREAK_LENGTH_IS_THE_HALS
    test_scenarios_with_realistic_latency = FcBenchPair.test_scenarios_with_realistic_latency


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairSoftwareTimedBreak(FcBenchPair):
    """the software-timed break (LINP_FC_BREAK_MODE=1: the transmitter gated, TXBRKEN for 13.5 bit times, the delimiter, the gate released) on a part whose TXBRKEN holds the line until cleared"""
    port_defines = ("LINP_FC_BREAK_MODE=1",)
    env_extra = {"LINP_SIM_TXBRK_READING": "1"}
    skip = BREAK_LENGTH_IS_THE_HALS
    test_scenarios_with_realistic_latency = FcBenchPair.test_scenarios_with_realistic_latency


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairSoftwareTimedBreakSanitized(FcBenchPairSoftwareTimedBreak):
    sanitize = True
    test_scenarios_with_realistic_latency = None


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairNoBreakCharacter(FcBenchPair):
    """O-1, the reading the default build is not made for: LIN mode pushes no character for a break; the build made for that (LINP_FC_BREAK_CHAR=0, the discard and the wait for the flag left out) on the model of it"""
    port_defines = ("LINP_FC_BREAK_CHAR=0",)
    env_extra = {"LINP_SIM_BREAK_CHAR": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairBreakFlagThreeBitsAfterTheCharacter(FcBenchPair):
    """O-1: the break's character enters the receive FIFO before its flag; the model pushes it at 10.5 bit times (the part: by 10.25) and the flag at 11. A foreign break whose flag comes 3 bit times after its character
    (the default is half a bit time): the HAL's bounded wait for the flag (LINP_FC_BREAK_WAIT_BITS, 4) still finds it"""
    env_extra = {"LINP_SIM_BREAK_FLAG_DELAY_X10": "30"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairBreakCharacterDiscardWithNone(FcBenchPair):
    """the discard enabled (the default) on a part that pushes no character: it finds nothing to discard and takes nothing else"""
    port_defines = ("LINP_FC_BREAK_CHAR=1",)
    env_extra = {"LINP_SIM_BREAK_CHAR": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairBreakChangeBetweenReads(FcBenchPair):
    """the break detector as a change between two reads (STAT.DELTARXBRK set, RXBRK already back to 0): the reading of a part whose break flag is never seen as a level"""
    env_extra = {"LINP_SIM_BREAK_FLAG_MODE": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairReceiveLevelOnTheEdge(FcBenchPair):
    """O-3: the receive-level interrupt comes only when the level increases to the trigger, not while the FIFO stays above it"""
    env_extra = {"LINP_SIM_RXLVL_EDGE": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairStatRace(FcBenchPair):
    """every break the software reports ends between its read of STAT and its write of the clear: the end's flag is wiped, and the end is seen only as the level"""
    env_extra = {"LINP_SIM_STAT_RACE": "1"}
    test_scenarios_with_realistic_latency = FcBenchPair.test_scenarios_with_realistic_latency


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairClkunlockNotEnforced(FcBenchPair):
    """O-5: the clock registers take a write whatever CLKUNLOCK holds (the models' default is the reading observed on a part, no published record: a write is lost while CLKUNLOCK is 1)"""
    env_extra = {"LINP_SIM_CLKUNLOCK": "0"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairClkunlockManualReading(FcBenchPair):
    """O-5, the manual's reading (CLKUNLOCK 1 updates the clock configuration, a write is lost while it is 0) in the build made for it (LINP_FC_CLKUNLOCK=1: raised around the writes, put back as found)"""
    port_defines = ("LINP_FC_CLKUNLOCK=1",)
    env_extra = {"LINP_SIM_CLKUNLOCK": "1"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairDelimiterOfTwoBits(FcBenchPair):
    """the transmitter leaves two recessive bit times after a break it sent where the default leaves one (the delimiter of LIN is 1 to 4 bit times)"""
    env_extra = {"LINP_SIM_BREAK_DELIM_BITS": "2"}


# ---- the build's other choices: function clock, tick timer, slot mapping ----
MAIN48 = ("LINP_FC_CLKSEL=0", "LINP_FC_HZ=48000000UL", "LINP_CTIMER_HZ=48000000UL")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairMainClock48(FcBenchPair):
    """the Flexcomm function clock and the CTIMER from a 48 MHz main clock: the divisor 156 and a counter prescaled to 24 MHz"""
    port_defines = MAIN48
    env_extra = {"LINP_SIM_MAIN_HZ": "48000000"}


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairTickOnCtimer0(FcBenchPair):
    port_defines = ("LINP_TICK_CTIMER=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairTickOnCtimer4(FcBenchPair):
    port_defines = ("LINP_TICK_CTIMER=4",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairOnFlexcomm7(FcBenchPair):
    """the highest module and the lowest on the pair's slots (slot 2 on Flexcomm 7, slot 1 on Flexcomm 0), so the NVIC's second word of priorities and the gate bit 18 are used"""
    port_defines = ("LINP_SLOT2_FLEXCOMM=7", "LINP_SLOT1_FLEXCOMM=0")


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairPriority0(FcBenchPair):
    """the most urgent NVIC priority and the least, for the core's contexts (every context runs at the one level the build names)"""
    port_defines = ("LINP_NVIC_PRIO=0",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchPairPriority7(FcBenchPair):
    port_defines = ("LINP_NVIC_PRIO=7",)


@unittest.skipUnless(compilers(), "no C compiler found")
@_quick
class FcBenchDualCommanderSlotsOnFlexcomm7(FcBenchDualCommander):
    port_defines = ("LINP_SLOT0_FLEXCOMM=7", "LINP_SLOT1_FLEXCOMM=6", "LINP_SLOT2_FLEXCOMM=0")


if __name__ == "__main__":
    unittest.main()
