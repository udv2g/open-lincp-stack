# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The S12 SCI port's lite build (ports/s12-sci/lite/, ports/s12-sci/LITE.md) on the host: the lite bench's programs (tests/test_lite_bench.py's, the same
virtual bus) built with lite_support.build_bench(driver=...), in which every interface of the lite core whose hardware instance is an SCI of the build runs on the
port (the shared engine in direct-call form, one compile of the shared lite adapter per SCI, the build's seam layer, its interrupt routines) over the S12 SCI register
model of tests/ports/s12-sci/sim/ for an MC9S12G96 at 24 MHz, and every other interface on the bench's seam driver model.

  LiteCommanderOnThePort      bench_pair.c (adapted for the lite core): its commander LI0 on the port (on SCI2 as the bench's fixture has it, and on SCI0 and SCI1 as
                              the EVSE side has them), its responder LI1 on the model; every scenario, both first-header settings, engine interrupt latencies 0, 25 and
                              100 us; and the parameter sweeps of tests/test_lite_bench.py at latency 0
  LiteTwoCommandersOnThePort  bench_dualcmd.c: both commanders on the port, each on its own bus (SCI2 and SCI0 as the fixture has them; SCI0 and SCI1 as the EVSE side
                              has them): both interfaces scheduling at once, faults on one bus or different faults on each, one interface asleep
  ...TimTick                  the same with the register model's TIM channel as the tick (the port's tick routine), instead of the bench's timer
  ...Sanitized                the same with the sanitizers
The scenarios that say nothing about a commander on a port are NOT_ON_A_PORT, each with its reason. The hybrid driver also checks the shared tick of every run:
each interface on the port gets its activity events, and the core's timeout service runs once per tick, after them (c/lite_secc_hybrid.c)."""
import os
import re
import unittest

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
import lite_support
from support import FIXTURES, TempDir, compilers, run, sanitizer_flags, write
from lite.adapt import adapt_pair

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = support.ROOT
P = lambda *a: os.path.join(ROOT, "ports", *a)  # noqa: E731
T = lambda *a: os.path.join(support.HERE, *a)  # noqa: E731
LITE_SRC = P("s12-sci", "lite", "src")
# the open core's driver header name, which the register model's host header includes for lin_state_t (tests/ports/common/c/lite/lin_driver.h: the lite bench's)
COMPAT = T("ports", "common", "c", "lite")

SEAM = ("init", "deinit", "header", "send", "receive", "ignore", "abort", "idle", "sleep", "wake_pulse", "rx_count")
STRICT = ["-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement",
          "-Wundef", "-Wcast-qual", "-Wpointer-arith", "-Wwrite-strings", "-O1"]
TEST = ["-std=c99", "-Wall", "-Wextra", "-O1"]
LATENCIES = (("isr 0 us", {"LINP_SIM_XG_LAT_NS": "0", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 25 us", {"LINP_SIM_XG_LAT_NS": "25000", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 100 us", {"LINP_SIM_XG_LAT_NS": "100000", "LINP_SIM_CPU_LAT_NS": "0"}))
FIRST_HEADER_MODES = ("lost", "processed")

# scenarios of the lite bench that say nothing about a commander on this port, with the reason (the classes of reason of the other port suites' NOT_ON_A_PORT)
NOT_ON_A_PORT = {
    "status_and_events_from_the_model": "asserts LIN_BAUDRATE_ADJUSTED, an event of an auto-baud driver; the profile has no auto-baud (LP-2.1) and the port raises none "
                                        "(as the open-core build's suite lists it)",
    "failed_init_safe": "its init fails because the model has no bus attached to the commander's hardware instance; a port's SCI initialises whether or not a bus is "
                        "attached, so the scenario's init succeeds. The port's own refusal (an SCI the build does not have) runs the same scenario in "
                        "LiteFailedInitOnThePort",
    "refused_header_not_activity": "needs the commander's port to refuse a header (the model refuses one while the bus is held dominant); the engine does not refuse a "
                                   "header on a dominant line, it sends the break and its read-back judges it. The core's handling of a refused header is shown by "
                                   "the bench's model and tests/lite/core_unit.c; the port's refusals (an SCI it does not have, an interface not initialised) by "
                                   "LiteFailedInitOnThePort and the seam-link check",
}
# scenarios that pin the node's exact time (run at the models' default latency only), as tests/ports/common/lite_dc.py has them; model_header_timing, which pins the
# commander's header to the model's timing: on the port each byte of the commander's own header is written from the previous byte's interrupt, so with every
# interrupt late by L the header ends 2 L later (50 us at 25 us), well inside LIN's 40 % header allowance; and rx_data_bytes_are_events, whose node is the responder
# on the model while the port's commander publishes the frame: it pins the gap between the last data byte and the checksum, which the port also writes from the
# previous byte's interrupt
EXACT_TIME = ("session", "break_lost", "schedule_switch_at_slot_start", "wake_by_break", "commander_header_from_sleep", "independent_buses", "fault_on_bus0_only",
              "sleep_one_interface", "different_faults_on_each_bus", "model_header_timing", "rx_data_bytes_are_events")
# scenarios run at 0 and 25 us only: partial_timeout_upper_bound's bound is counted from the break with the model's header; the commander's header on the port ends
# 2 L late (above), and the lite core counts the partial timeout from the response (spec/lite-core.md section 5), so at L = 100 us on EVERY interrupt the error
# comes about 200 us after that bound. At 25 us it is inside it.
NOT_AT_100US = ("partial_timeout_upper_bound",)
# scenarios with an environment of their own: idle_window_cut_response has a second publisher of the frame (the bench's scripted frame) answer 4 bit times after
# the PID, which the port's commander must match to collide with it as the model's does (208332 ns); without it the port answers at once and the two publishers'
# bytes interleave. (two_publishers_arbitration needs none here: its two publishers are the model's responder and the scripted frame, not the port.)
SCENARIO_ENV = {
    "idle_window_cut_response": {"LINP_SIM_CPU_LAT_NS": "208332"},
}
# an interface on the port with more events of its own than this must also have had the tick's activity event (check_run)
ACTIVE_EVENTS = 0
# scenarios that pin the times of the standard's 13-bit break (the header's length, the break's end): with a longer break (LINP_BREAK_BITS 14) each is one bit
# later by construction, so the classes with the break option leave them out; the classes with the default run them
BREAK13_EXACT = {
    "model_header_timing": "pins the header at 1770 us from the break's start (a 13-bit break); a 14-bit break makes it 1822 us",
    "wake_by_break": "pins the wake-up at the end of a 13-bit break and its delimiter",
    "commander_header_from_sleep": "pins the wake-up at the break's start plus 14 bit times (a 13-bit break and its delimiter)",
}
# and two whose margin is the 13-bit header's: with the break option they run at the latencies that leave the longer header inside it (the first n of LATENCIES).
# partial_timeout_upper_bound counts the response's start from a 34-bit header; at 25 us the port's header ends 50 us late, which a 13-bit break leaves inside the
# bound and a 14-bit one (52 us more) does not. sch_tick_return_value_full_cycle ticks every 2 ms: a 13-bit header with every interrupt 100 us late ends at
# 1970 us, a 14-bit one at 2022 us, after the next tick has started another header
BREAK13_MARGIN = {"partial_timeout_upper_bound": 1, "sch_tick_return_value_full_cycle": 2}

# the parameter sweeps of tests/test_lite_bench.py (scenario: grid, first-header modes)
SWEEPS = {
    "no_start_timeout_never_early": ([(p, sp) for p in range(0, 500, 50) for sp in (4, 12, 21)] + [(499, 21), (1, 21), (250, 21)], FIRST_HEADER_MODES[:1]),
    "wake_pulse_thresholds": ([(n,) for n in (100, 149, 150, 151, 200, 249, 250, 260, 5000, 6000)], FIRST_HEADER_MODES),
    "flag_implies_data": ([(p, o) for p in (2000, 2100, 2250) for o in range(0, 2000, 250)], FIRST_HEADER_MODES[:1]),
    "sch_start_latency": ([(0,), (1,), (2,)], FIRST_HEADER_MODES),
    "responder_idle_sleep_window": ([(0,), (250,), (499,)], FIRST_HEADER_MODES[:1]),
    "timeout_phase": ([(p, sp) for p in range(0, 500, 50) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)], FIRST_HEADER_MODES[:1]),
    "driver_config_untouched": ([(0,)], FIRST_HEADER_MODES),
    "idle_window_complete": ([(p,) for p in (0, 100, 250, 400, 499)], FIRST_HEADER_MODES[:1]),
    "idle_window_cut_header": ([(p,) for p in (0, 100, 250, 400, 499)], FIRST_HEADER_MODES[:1]),
    "idle_window_cut_response": ([(p,) for p in (0, 100, 250, 400, 499)], FIRST_HEADER_MODES[:1]),
}


def rename(prefix, names):
    return ["-D%s=%s" % (n, n.replace("lite_", prefix, 1)) for n in names]


def port_defines(scis, extra=()):
    """the lite build's configuration for the host: an MC9S12G96 at 24 MHz, the SCIs of `scis` enabled"""
    return (["-DLINP_TARGET_HOST=1", "-DLINP_PART_G96=1", "-DLINP_BUS_HZ=24000000UL"] +
            ["-DLINP_SCI%d_ENABLED=%d" % (s, 1 if s in scis else 0) for s in (0, 1, 2)] + list(extra))


def port_sources():
    """the lite build's own sources, as its manifest lists them"""
    return [os.path.join(LITE_SRC, n) for n in ("linp_engine_s12l.c", "linp_data_s12l.c", "linp_adapt_lite_s12l.c", "linp_hal_s12l.c",
                                                 "linp_isr_s12l.c")]


# folders put first on the port's include path (the lite mutation runner's scratch copy of a shared header); empty in the suite
EXTRA_PORT_INCS = []


def port_incs():
    return list(EXTRA_PORT_INCS) + [P("s12-sci", "lite", "include"), P("s12-sci", "include"), P("common", "engine", "include"), P("common", "hal"), P("common", "engine", "src")]


def driver(scis, bench_tick=True, extra=()):
    """the hybrid driver of c/lite_secc_hybrid.c: the port's sources under its configuration (held to the port flags), the S12 SCI register model, the bench's seam
    driver model for the other interfaces, and the dispatch"""
    port_names = ["lite_port_%s" % s for s in SEAM] + ["lite_cs_enter", "lite_cs_leave"]
    seam = rename("dc_", port_names) + ["-Dlite_event=dc_lite_event"]
    model = rename("uart_", port_names) + ["-Dvb_ext_set_tick_hook=hyb_uart_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_uart_set_reset_hook"]
    sim = ["-Dvb_ext_set_tick_hook=hyb_sim_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_sim_set_reset_hook"]
    cfg = port_defines(scis, extra) + (["-DLINP_LITE_TICK_START()=((void)0)"] if bench_tick else [])
    hyb = ["-DHYB_BENCH_TICK=%d" % (1 if bench_tick else 0)]
    # the tick's order check of the hybrid: the adapter's timeout service and the tick routine's call of the adapter's tick go through it
    per_file = {"linp_adapt_lite_s12l.c": seam + ["-Dlite_timeout_tick=hyb_timeout_tick"], "linp_isr_s12l.c": ["-Dlinp_adapt_lite_tick=hyb_s12l_tick"]}
    srcs = []
    for s in port_sources():
        # the adapter is the only file that defines the seam and calls lite_event
        srcs.append((s, STRICT + cfg + per_file.get(os.path.basename(s), [])))
    srcs += [
        (T("ports", "s12-sci", "sim", "sim.c"), TEST + cfg + sim),
        (T("lite", "lite_uart.c"), TEST + model),
        (os.path.join(HERE, "c", "lite_secc_hybrid.c"), TEST + cfg + hyb),
    ]
    return {"sources": srcs, "incs": port_incs() + [T("ports", "s12-sci", "sim"), COMPAT]}


def fixture(d, base, hw):
    """a copy of a bench fixture with each interface's hardware instance replaced (hw: {interface: SCI})"""
    with open(os.path.join(FIXTURES, base), encoding="utf-8") as fh:
        text = fh.read()
    for ifc, sci in hw.items():
        text, n = re.subn(r"(\[interface\.%s\][^\[]*?hardware\s*=\s*)\d+" % ifc, r"\g<1>%d" % sci, text, flags=re.S)
        assert n == 1, (base, ifc)
    return write(d, "fixture_%s" % base, text)


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteCommanderOnThePort(unittest.TestCase):
    """bench_pair.c: the commander LI0 on the port, the responder LI1 on the model"""
    base = "bench_pair.toml"
    source = "bench_pair.c"
    adapt = staticmethod(adapt_pair)
    sanitize = False
    bench_tick = True
    layouts = (("LI0 on SCI2 (the fixture)", {"LI0": 2, "LI1": 1}, (2,)),
               ("LI0 on SCI0", {"LI0": 0, "LI1": 1}, (0,)),
               ("LI0 on SCI1", {"LI0": 1, "LI1": 2}, (1,)))
    port_ifcs = 1                     # interfaces that must have run on the port in most scenarios
    sweeps = True
    latencies = LATENCIES
    break_bits = 13                   # the build's LINP_BREAK_BITS (13: the default, not named); the bus delivers breaks of this length (VB_BREAK_BITS)
    cr1_after_init = 0                # SCICR1 bits the application sets after each accepted init (the hybrid's HYB_CR1_AFTER_INIT); check_run checks they stay
    counters = None                   # the build's LINP_COUNTERS when not the port's default (1)

    def exe(self, d, hw, scis):
        cc = compilers()[0]
        extra = sanitizer_flags(cc) if self.sanitize else []
        if self.sanitize and not extra:
            self.skipTest("no sanitizers")
        toml = fixture(d, self.base, hw)
        port_extra = ["-DLINP_BREAK_BITS=%d" % self.break_bits] if self.break_bits != 13 else []
        if self.counters is not None:
            port_extra.append("-DLINP_COUNTERS=%d" % self.counters)
        return lite_support.build_bench(cc, d, toml, self.source, extra, adapt=self.adapt, driver=driver(scis, self.bench_tick, port_extra))

    def env(self, **kw):
        e = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", **kw)
        if self.break_bits != 13:
            e["VB_BREAK_BITS"] = str(self.break_bits)
        if self.cr1_after_init:
            e["HYB_CR1_AFTER_INIT"] = "0x%02X" % self.cr1_after_init
        return e

    def check_run(self, r, what):
        self.assertEqual(r.returncode, 0, "%s\n%s%s" % (what, r.stdout[-3000:], r.stderr[-2000:]))
        self.assertNotIn("runtime error", r.stderr)
        m = re.search(r"hybrid port: ifc0 sci (-?\d+) events (\d+), ifc1 sci (-?\d+) events (\d+), activity (\d+) (\d+)", r.stdout)
        self.assertTrue(m, r.stdout[-500:])
        for ifc, (k, a) in enumerate(((2, 5), (4, 6))):
            # the shared tick gives each interface on the port its activity events (LP-11.9): one that saw more than a few events of its own saw bytes
            if int(m.group(k)) - int(m.group(a)) > ACTIVE_EVENTS:
                self.assertGreater(int(m.group(a)), 0, "%s: interface %d on SCI %s had %s events and no activity event from the tick" % (what, ifc, m.group(k - 1), m.group(k)))
        # the break option (LINP_BREAK_BITS): every break an SCI on the port sent has the build's length, and no byte went out as a 9-bit frame
        for sci, b13, b14, other, nine in re.findall(r"hybrid sci (\d+): breaks 13 (\d+) 14 (\d+) other (\d+), 9-bit bytes (\d+)", r.stdout):
            wrong = int(b14 if self.break_bits == 13 else b13) + int(other)
            self.assertEqual(wrong, 0, "%s: SCI %s sent breaks of another length than %d bits (13: %s, 14: %s, other: %s)" % (what, sci, self.break_bits, b13, b14, other))
            self.assertEqual(int(nine), 0, "%s: SCI %s sent %s bytes as 9-bit frames" % (what, sci, nine))
            self.breaks_seen = getattr(self, "breaks_seen", 0) + int(b13 if self.break_bits == 13 else b14)
        # the application's SCICR1 bits set after init stay through every header and response (M may be set at the end, when a scenario stops between a break
        # and its sync byte: the 9-bit count above covers M)
        if self.cr1_after_init:
            for sci, cr1 in re.findall(r"hybrid sci (\d+): breaks .*?, cr1 ([0-9A-F]{2})", r.stdout):
                self.assertEqual(int(cr1, 16) & self.cr1_after_init, self.cr1_after_init,
                                 "%s: SCI %s ended with SCICR1 %s: the application's bits %02X lost" % (what, sci, cr1, self.cr1_after_init))
        return sum(1 for k in (2, 4) if int(m.group(k)) > 0)

    def each_layout(self, body):
        """body(label, exe) for each layout, in its own subtest and scratch directory (a failure ends that layout only)"""
        for label, hw, scis in self.layouts:
            with self.subTest(layout=label):
                with TempDir() as d:
                    body(label, self.exe(d, hw, scis))

    def test_scenarios(self):
        self.each_layout(self.scenarios_of)

    def scenarios_of(self, layout, exe):
        rows = [line.split() for line in run([exe, "list"]).stdout.splitlines() if line.strip() and not line.startswith("hybrid ")]
        self.assertGreater(len(rows), 3)
        env = self.env()
        self.breaks_seen = 0
        ran = busy = 0
        for name, *flags in rows:
            if "args" in flags or name in NOT_ON_A_PORT or (self.break_bits != 13 and name in BREAK13_EXACT):
                continue
            lats = self.latencies[:1] if (name in EXACT_TIME or name in SCENARIO_ENV) else (self.latencies[:2] if name in NOT_AT_100US else self.latencies)
            if self.break_bits != 13 and name in BREAK13_MARGIN:
                lats = lats[:BREAK13_MARGIN[name]]
            for label, lat in lats:
                lat = dict(lat, **SCENARIO_ENV.get(name, {}))
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(layout=layout, scenario=name, latency=label, first_header=mode):
                        r = run([exe, name], env=dict(env, VB_FIRST_HEADER=mode, **lat))
                        ran += 1
                        if self.check_run(r, "%s, %s (%s, first header %s)" % (layout, name, label, mode)) >= self.port_ifcs:
                            busy += 1
        self.assertGreater(ran, 0)
        self.assertGreater(busy, ran * 0.8, "%s: the port served its interfaces in too few scenarios: %d of %d" % (layout, busy, ran))
        self.assertGreater(self.breaks_seen, 0, "%s: no break of %d bits was sent by the port" % (layout, self.break_bits))

    def test_sweeps(self):
        if not self.sweeps:
            self.skipTest("no sweeps for this bench")
        self.each_layout(self.sweeps_of)

    def sweeps_of(self, layout, exe):
        listed = {line.split()[0] for line in run([exe, "list"]).stdout.splitlines() if line.strip() and not line.startswith("hybrid ")}
        for name, (grid, modes) in sorted(SWEEPS.items()):
            if name not in listed or (self.break_bits != 13 and name in BREAK13_EXACT):
                continue
            env = self.env(**dict(LATENCIES[0][1], **SCENARIO_ENV.get(name, {})))
            for params in grid:
                for mode in modes:
                    with self.subTest(layout=layout, scenario=name, params=params, first_header=mode):
                        r = run([exe, name] + [str(p) for p in params], env=dict(env, VB_FIRST_HEADER=mode))
                        self.check_run(r, "%s, %s %s (first header %s)" % (layout, name, params, mode))


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteFailedInitOnThePort(unittest.TestCase):
    """bench_pair.c's failed_init_safe with the commander LI0 on SCI3, which the port does not have: the port's lite_port_init refuses it (no copy of the adapter
    serves it), every later operation on LI0 is refused as an interface no init bound, and LI1 (on the port's SCI1, which the build enables) is unaffected (LP-11.10)"""

    def test_failed_init_safe(self):
        with TempDir() as d:
            cc = compilers()[0]
            toml = fixture(d, "bench_pair.toml", {"LI0": 3, "LI1": 1})
            drv = driver((0, 1, 2))
            drv["sources"] = [(s, fl + (["-DHYB_EXTRA_PORT_HW=3U"] if s.endswith("lite_secc_hybrid.c") else [])) for s, fl in drv["sources"]]
            exe = lite_support.build_bench(cc, d, toml, "bench_pair.c", [], adapt=adapt_pair, driver=drv)
            for mode in FIRST_HEADER_MODES:
                with self.subTest(first_header=mode):
                    r = run([exe, "failed_init_safe"], env=dict(os.environ, VB_FIRST_HEADER=mode))
                    self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
                    self.assertIn("hybrid port: ifc0 sci -1 events 0", r.stdout)       # the port refused LI0's init, and no event came for it


class LiteCommanderOnThePortSanitized(LiteCommanderOnThePort):
    sanitize = True
    sweeps = False


class LiteCommanderOnThePortTimTick(LiteCommanderOnThePort):
    bench_tick = False
    layouts = LiteCommanderOnThePort.layouts[1:2]
    latencies = LATENCIES[:1]


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteTwoCommandersOnThePort(LiteCommanderOnThePort):
    """bench_dualcmd.c: both commanders on the port, each on its own bus"""
    base = "bench_dualcmd.toml"
    source = "bench_dualcmd.c"
    adapt = None
    layouts = (("LI0 on SCI2, LI1 on SCI0 (the fixture)", {"LI0": 2, "LI1": 0}, (0, 2)),
               ("LI0 on SCI0, LI1 on SCI1 (the EVSE side)", {"LI0": 0, "LI1": 1}, (0, 1)),
               ("LI0 on SCI1, LI1 on SCI0", {"LI0": 1, "LI1": 0}, (0, 1)))
    port_ifcs = 2
    sweeps = False


class LiteTwoCommandersOnThePortSanitized(LiteTwoCommandersOnThePort):
    sanitize = True


class LiteTwoCommandersOnThePortTimTick(LiteTwoCommandersOnThePort):
    bench_tick = False
    layouts = LiteTwoCommandersOnThePort.layouts[1:2]
    latencies = LATENCIES[:1]


class LiteCommanderOnThePortBreak14(LiteCommanderOnThePort):
    """the break option LINP_BREAK_BITS 14 (BRK13 and the 9-bit frame for the break only: ports/common/hal/linp_sci_v5.h): every scenario and sweep on the bus with
    14-bit breaks; every break the port's SCI sends is 14 bits and no byte goes out as a 9-bit frame (check_run). The application sets SCICR1.LOOPS after init
    (as the G96 bench image does for its loop-mode SCI2): the break and every byte read-modify-write SCICR1, so check_run finds the bit still set after every
    scenario. The register model keeps the bit and does not run loop mode, so the bus is as without it."""
    break_bits = 14
    cr1_after_init = 0x80
    layouts = LiteCommanderOnThePort.layouts[:2]


class LiteTwoCommandersOnThePortBreak14(LiteTwoCommandersOnThePort):
    """both commanders with 14-bit breaks, SCI0 and SCI2 as the G96 bench image has them, and SCI0 and SCI1; SCICR1.LOOPS set after init, as above"""
    break_bits = 14
    cr1_after_init = 0x80
    layouts = LiteTwoCommandersOnThePort.layouts[:2]


class LiteTwoCommandersOnThePortBreak14TimTick(LiteTwoCommandersOnThePortBreak14):
    bench_tick = False
    layouts = LiteTwoCommandersOnThePort.layouts[:1]
    latencies = LATENCIES[:1]


class LiteTwoCommandersOnThePortBreak14Counters2(LiteTwoCommandersOnThePortBreak14):
    """the G96 soak image's configuration: SCI0 and SCI2, 14-bit breaks, SCICR1.LOOPS set after init, and the engine's full counter block (LINP_COUNTERS 2:
    the bit-error count, events dropped, bytes with no frame and the longest handler run, timed with the free-running TCNT), on the port's own TIM tick"""
    counters = 2
    bench_tick = False
    layouts = LiteTwoCommandersOnThePort.layouts[:1]
    latencies = LATENCIES[:1]


if __name__ == "__main__":
    unittest.main()


# the register names the target branch of lite/include/linp_hal.h reads from derivative.h
STAND_IN = ["SCI0BDH", "SCI1BDH", "SCI2BDH", "TCNT", "TIOS", "TIE", "TFLG1", "OCPD"] + ["TC%d" % n for n in range(8)]
BASES_MAIN = """#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_hal.h"
%s
int main(void)
{
    int bad = 0;
#if LINP_SCI0_ENABLED
    bad |= (LINP_SCI_BASE_OF_INSTANCE(0U) != (linp_u16)(unsigned long)&si_SCI0BDH) << 0;
#endif
#if LINP_SCI1_ENABLED
    bad |= (LINP_SCI_BASE_OF_INSTANCE(1U) != (linp_u16)(unsigned long)&si_SCI1BDH) << 1;
#endif
#if LINP_SCI2_ENABLED
    bad |= (LINP_SCI_BASE_OF_INSTANCE(2U) != (linp_u16)(unsigned long)&si_SCI2BDH) << 2;
#endif
    return bad;
}
"""


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteTargetBases(unittest.TestCase):
    """The target branch of lite/include/linp_hal.h (LINP_TARGET_HOST not defined), compiled on the host against a stand-in derivative.h whose register names are
    variables: for each set of enabled SCIs, LINP_SCI_BASE_OF_INSTANCE(n) is the address of the header's SCInBDH. The shared adapter takes the SCI number at run
    time, so the target build's link map cannot show which number gets which base (LITE.md section 5); the host suite runs the other branch."""

    def test_each_sci_gets_its_own_base(self):
        with TempDir() as d:
            write(d, "derivative.h", "".join("extern volatile unsigned char si_%s;\n#define %s si_%s\n" % (n, n, n) for n in STAND_IN))
            write(d, "bases.c", BASES_MAIN % "".join("volatile unsigned char si_%s;\n" % n for n in STAND_IN))
            incs = ["-I" + x for x in [d] + port_incs()[:4]]
            for scis in ((0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 1, 2)):
                with self.subTest(scis=scis):
                    exe = os.path.join(d, "bases_%s" % "".join(map(str, scis)))
                    r = run([compilers()[0]] + TEST + [x for x in port_defines(scis) if x != "-DLINP_TARGET_HOST=1"] + incs + [os.path.join(d, "bases.c"), "-o", exe])
                    self.assertEqual(r.returncode, 0, r.stderr[-800:])
                    self.assertEqual(run([exe]).returncode, 0, "the bases of SCIs %s are not their SCInBDH (bit n set: SCIn)" % (scis,))

    def test_a_disabled_sci_is_not_named(self):
        """the macro names the SCInBDH of the enabled SCIs only (a disabled SCI's register in the code shows in the link map: the G96 bench image's SCI0 + SCI2
        build named SCI1BDH)"""
        with TempDir() as d:
            write(d, "derivative.h", "".join("extern volatile unsigned char si_%s;\n#define %s si_%s\n" % (n, n, n) for n in STAND_IN))
            write(d, "names.c", '#include "linp_s12l_config.h"\n#include "linp_config.h"\n#include "linp_hal.h"\nBASES: LINP_SCI_BASE_OF_INSTANCE(x)\n')
            incs = ["-I" + x for x in [d] + port_incs()[:4]]
            for scis in ((0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 1, 2)):
                with self.subTest(scis=scis):
                    r = run([compilers()[0], "-E", "-P"] + [x for x in port_defines(scis) if x != "-DLINP_TARGET_HOST=1"] + incs + [os.path.join(d, "names.c")])
                    self.assertEqual(r.returncode, 0, r.stderr[-800:])
                    line = [x for x in r.stdout.splitlines() if x.startswith("BASES:")][0]
                    self.assertEqual(sorted(set(int(n) for n in re.findall(r"si_SCI(\d)BDH", line))), list(scis), line)


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteBusClockNamed(unittest.TestCase):
    """The lite build gives no default bus clock (docs/PORT-CONTRACT.md K4): its engine unit, preprocessed as the port check does (the vendored tree, the portspec's
    defines), stops with a message that names LINP_BUS_HZ when the build does not define it, and has the defined value when it does; and the port check's clock rules
    (K1 to K5) pass with no warning: [clock] default "none" and the baud tolerance stated."""

    @staticmethod
    def port():
        import sys
        common = T("ports", "common")
        if common not in sys.path:
            sys.path.insert(0, common)
        import portspec
        return portspec.Port("s12-sci", root=ROOT, spec=os.path.join(HERE, "portspec-lite.toml"))

    def test_a_build_without_the_bus_clock_stops(self):
        try:
            got = self.port().macros("linp_engine_s12l.c", undef=["LINP_BUS_HZ"]).get("LINP_BUS_HZ")
        except RuntimeError as exc:
            self.assertIn("LINP_BUS_HZ", str(exc), "the build stops, but its message does not name LINP_BUS_HZ")
            return
        self.fail("the lite build compiles without LINP_BUS_HZ: it gives a default bus clock (%s)" % got)

    def test_control_a_build_with_the_bus_clock_has_its_value(self):
        self.assertEqual(self.port().macros("linp_engine_s12l.c").get("LINP_BUS_HZ"), "24000000UL")

    def test_the_ticks_count_follows_the_bus_clock(self):
        """the tick's TCNT counts per 500 us are the bus clock / 2000 (TCNT at the bus clock), unless the build names them: a 16 MHz build keeps no 24 MHz tick"""
        import portspec
        port = self.port()
        for hz, want in (("24000000UL", 12000), ("16000000UL", 8000)):
            m = port.macros("linp_hal_s12l.c", extra=["LINP_BUS_HZ=%s" % hz], undef=["LINP_BUS_HZ"])
            text = portspec.resolve(m, "LINP_TCNT_PER_TICK")
            self.assertEqual(eval(re.sub(r"\(linp_u16\)|(?<=\d)UL?", "", text)), want, "%s: %s" % (hz, text))
        m = port.macros("linp_hal_s12l.c", extra=["LINP_BUS_HZ=16000000UL", "LINP_TCNT_PER_TICK=4000U"], undef=["LINP_BUS_HZ"])
        self.assertEqual(portspec.resolve(m, "LINP_TCNT_PER_TICK"), "4000U")

    def test_a_bus_clock_without_a_whole_tick_count_stops(self):
        with self.assertRaises(RuntimeError) as cm:
            self.port().macros("linp_hal_s12l.c", extra=["LINP_BUS_HZ=16000001UL"], undef=["LINP_BUS_HZ"])
        self.assertIn("LINP_TCNT_PER_TICK", str(cm.exception))

    def test_the_clock_rules_pass_without_a_warning(self):
        import clock
        self.assertEqual(clock.check(self.port()), [])


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteTickTimerUnit(unittest.TestCase):
    """The lite build's tick timer (lite/src/linp_hal_s12l.c) against a TIM register model of its own (c/lite_tick_unit.c): the first compare one period ahead,
    a start while the tick runs leaves its phase alone, an acknowledge from the compare's own last value that clears only its own flag, and the catch-up by
    whole periods after an interrupt held off for more than a period (LITE.md section 4). The bench runs cannot show these: their latencies stay under a period,
    the application's other channels have no pending flag there, and no scenario times the first tick or re-inits while the tick runs."""

    def test_tick_timer(self):
        from support import BUS_LDF, generate_into
        with TempDir() as d:
            gen = os.path.join(d, "gen")
            generate_into(BUS_LDF, write(d, "lite.toml", lite_support.lite_config(os.path.join(FIXTURES, "bench_pair.toml"))), gen)
            incs = ["-I" + x for x in [os.path.join(lite_support.LITE_TESTS, "compat"), os.path.join(lite_support.LITE, "include"), gen] + port_incs() +
                    [T("ports", "s12-sci", "sim"), COMPAT]]
            exe = os.path.join(d, "tick_unit")
            r = run([compilers()[0]] + STRICT + ["-Werror"] + port_defines((0, 1)) + incs + [os.path.join(LITE_SRC, "linp_hal_s12l.c"), "-c", "-o",
                                                                                           os.path.join(d, "hal.o")])
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            r = run([compilers()[0]] + TEST + port_defines((0, 1)) + incs + [os.path.join(HERE, "c", "lite_tick_unit.c"), os.path.join(d, "hal.o"), "-o", exe])
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            r = run([exe])
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-500:])


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteWakePulseMaskedBreak14(unittest.TestCase):
    """With LINP_BREAK_BITS 14 the wake-up pulse's byte is LINP_SCI_SEQ_PUT: four writes, SCICR1 read-modified-written with the alternate registers hidden.
    It runs from the main loop (l_ifc_wake_up), so the shared adapter masks interrupts around the WAKEUP op in a 14-bit build (ports/common/engine/src/
    linp_adapt_lite.c): a header from the tick's interrupt between SCICR1's read and write would leave AMAP set, and the main loop's value would land on
    SCIACR2 (break and bit-error detect off). c/lite_wake_race.c runs the engine, data and adapter over a register model of one SCI that injects that header
    whenever SCICR1 is read with AMAP 0 and interrupts not masked; in the 13-bit build the pulse is one write of the data register and never reads SCICR1."""

    def build(self, d, break_bits):
        from support import BUS_LDF, generate_into
        gen = os.path.join(d, "gen")
        generate_into(BUS_LDF, write(d, "lite.toml", lite_support.lite_config(os.path.join(FIXTURES, "bench_pair.toml"))), gen)
        incs = ["-I" + x for x in [gen] + port_incs() + [os.path.join(lite_support.LITE, "include"), T("ports", "s12-sci", "sim"), COMPAT,
                                                         os.path.join(lite_support.LITE_TESTS, "compat")]]
        defs = port_defines((0,), ["-DLINP_BREAK_BITS=%d" % break_bits, "-DLINP_LITE_TICK_START()=((void)0)"])
        srcs = [os.path.join(HERE, "c", "lite_wake_race.c")] + [os.path.join(LITE_SRC, n) for n in ("linp_engine_s12l.c", "linp_data_s12l.c", "linp_adapt_lite_s12l.c")]
        exe = os.path.join(d, "wake_race_%d" % break_bits)
        r = run([compilers()[0], "-std=c99", "-Wall", "-Wextra", "-O1"] + defs + incs + srcs + ["-o", exe])
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        return exe

    def test_the_pulse_is_masked_in_a_14_bit_build(self):
        with TempDir() as d:
            r = run([self.build(d, 14)])
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1000:])
            self.assertIn("could not come (masked)", r.stdout)

    def test_the_13_bit_build_has_no_such_window(self):
        with TempDir() as d:
            r = run([self.build(d, 13)])
            self.assertEqual(r.returncode, 2, r.stdout[-2000:])
            self.assertIn("did not read SCICR1", r.stdout)
