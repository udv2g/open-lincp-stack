# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The lite core's responder on the shared byte engine (ports/common/DESIGN.md sections 7 and 10.4): the lite bench (tests/test_lite_bench.py's programs, the
same virtual bus) built with lite_support.build_bench(driver=...), in which the responder interface LI1 runs on the engine in direct-call, responder-only form
with its lite adapter (ports/common/engine/src/linp_adapt_lite.c) over the S12 SCI register model of tests/ports/s12-sci/sim/ (SCI1 of an MC9S12XET256 model,
LINP_HAS_BIT_ERROR 1), and the commander LI0 on the bench's seam driver model. Every scenario, both first-header settings, at engine interrupt latencies of 0,
25 and 100 us. The lite bench's own run (tests/test_lite_bench.py) and the differential run (tests/test_lite_diff.py) are unchanged by this."""
import os
import re
import unittest

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
import lite_support
from support import FIXTURES, TempDir, compilers, run, sanitizer_flags
from lite.adapt import adapt_pair

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = support.ROOT
P = lambda *a: os.path.join(ROOT, "ports", *a)  # noqa: E731
T = lambda *a: os.path.join(support.HERE, *a)  # noqa: E731
LITE_C = os.path.join(HERE, "c", "lite")

SEAM = ("init", "deinit", "header", "send", "receive", "ignore", "abort", "idle", "sleep", "wake_pulse", "rx_count")
DC = ["-DLINP_TARGET_HOST=1", "-DLINP_ENGINE_ON_XGATE=0", "-DLINP_PART_XET256=1", "-DLINP_BUS_HZ=48000000UL", "-DLINP_SCI0_ENABLED=0", "-DLINP_SCI2_ENABLED=0", "-DLINP_DIRECT_CALL=1",
      "-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_TRACE_DEPTH=0U"]
STRICT = ["-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement",
          "-Wundef", "-Wcast-qual", "-Wpointer-arith", "-Wwrite-strings", "-O1"]
TEST = ["-std=c99", "-Wall", "-Wextra", "-O1"]
LATENCIES = (("isr 0 us", {"LINP_SIM_XG_LAT_NS": "0", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 25 us", {"LINP_SIM_XG_LAT_NS": "25000", "LINP_SIM_CPU_LAT_NS": "0"}),
             ("isr 100 us", {"LINP_SIM_XG_LAT_NS": "100000", "LINP_SIM_CPU_LAT_NS": "0"}))
FIRST_HEADER_MODES = ("lost", "processed")
# scenarios of the lite bench that say nothing about a responder on a port, with the reason (the same classes of reason as the port suites' NOT_ON_A_PORT)
NOT_ON_A_PORT = {
    "rx_data_bytes_are_events": "counts the model's per-byte driver events (vb_events_t.idle_bytes); a port's engine reports bus activity once per tick that saw a byte (the "
                                "adapter's activity event), as the S12 SCI and LPC55 suites list it",
    "sleep_and_wake": "the responder's wake-up pulse is one byte 0x80 on the bus (8 dominant bit times, as the S12 SCI port sends it), and the commander here is the bench's "
                      "seam driver model, which wakes on a pulse or a break but does not decode a byte while asleep; the engine's own pulse and wake-up are "
                      "scenarios of c/dc_engine.c (sleep_and_wake)",
    "refused_wake_pulse_stays_asleep": "the bench mutes the node so that the seam model refuses its wake-up pulse; a port's engine takes the pulse in sleep and "
                                       "cannot see the mute, so the refused operation the scenario tests (seam rule 2) never happens on a port; the lite bench "
                                       "runs it on the seam model",
    "partial_timeout_from_response_start": "the scenario sets the bench responder's response space, which only the seam model honours: a port answers in its "
                                           "own time; the lite bench runs it on the seam model",
}
# as tests/ports/s12-sci/sci_port_tests.py: scenarios with an environment of their own (the bench's scripted responder answers 4 bit times late, which the port's answer
# must match), and scenarios that pin the node's exact time (run at the models' default latency only)
SCENARIO_ENV = {
    "two_publishers_arbitration": {"LINP_SIM_CPU_LAT_NS": "208332"},
}
EXACT_TIME = ("session", "break_lost", "schedule_switch_at_slot_start", "wake_by_break", "commander_header_from_sleep", "independent_buses", "fault_on_bus0_only",
              "sleep_one_interface", "model_header_timing", "responder_activity_bit_header_only")


def rename(prefix, names):
    return ["-D%s=%s" % (n, n.replace("lite_", prefix, 1)) for n in names]


def driver():
    """the hybrid driver of c/lite/lite_hybrid.c: the engine, the adapter and the shared blocks under the S12 SCI port's configuration (held to the port flags), the
    S12 SCI register model, the bench's seam driver model for the other interfaces, and the dispatch"""
    port_names = ["lite_port_%s" % s for s in SEAM] + ["lite_cs_enter", "lite_cs_leave"]
    adapter = rename("dc_", port_names) + ["-Dlite_event=dc_lite_event"]
    model = rename("uart_", port_names) + ["-Dvb_ext_set_tick_hook=hyb_uart_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_uart_set_reset_hook"]
    sim = ["-Dvb_ext_set_tick_hook=hyb_sim_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_sim_set_reset_hook"]
    return {
        "sources": [
            (P("s12-sci", "src", "linp_engine_s12sci.c"), STRICT + DC),
            (os.path.join(LITE_C, "linp_adapt_lite_s12sci.c"), STRICT + DC + adapter),
            (os.path.join(LITE_C, "linp_data_s12sci.c"), STRICT + DC),
            (T("ports", "s12-sci", "sim", "sim.c"), TEST + DC + sim),
            (T("lite", "lite_uart.c"), TEST + model),
            (os.path.join(LITE_C, "lite_hybrid.c"), TEST + DC),
        ],
        "incs": [LITE_C, P("s12-sci", "include"), P("common", "engine", "include"), P("common", "hal"), P("common", "engine", "src"), T("ports", "s12-sci", "sim")],
    }


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteResponderOnTheEngine(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")          # LI0 (commander) on instance 2: the model; LI1 (responder) on instance 1: the engine
    source = "bench_pair.c"
    adapt = staticmethod(adapt_pair)
    sanitize = False

    def exe(self, d):
        cc = compilers()[0]
        extra = sanitizer_flags(cc) if self.sanitize else []
        if self.sanitize and not extra:
            self.skipTest("no sanitizers")
        return lite_support.build_bench(cc, d, self.toml, self.source, extra, adapt=self.adapt, driver=driver())

    def test_scenarios(self):
        with TempDir() as d:
            exe = self.exe(d)
            rows = [line.split() for line in run([exe, "list"]).stdout.splitlines() if line.strip() and not line.startswith("hybrid engine:")]
            self.assertGreater(len(rows), 20)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            ran = 0
            busy = 0
            for name, *flags in rows:
                if "args" in flags:
                    continue
                if name in NOT_ON_A_PORT:
                    continue
                for label, lat in (LATENCIES[:1] if (name in EXACT_TIME or name in SCENARIO_ENV) else LATENCIES):
                    lat = dict(lat, **SCENARIO_ENV.get(name, {}))
                    for mode in FIRST_HEADER_MODES:
                        with self.subTest(scenario=name, latency=label, first_header=mode):
                            r = run([exe, name], env=dict(env, VB_FIRST_HEADER=mode, **lat))
                            self.assertEqual(r.returncode, 0, "%s (%s, first header %s)\n%s%s" % (name, label, mode, r.stdout[-3000:], r.stderr[-2000:]))
                            self.assertNotIn("runtime error", r.stderr)
                            ran += 1
                            m = re.search(r"hybrid engine: (\d+) interrupts, (\d+) events", r.stdout)
                            self.assertTrue(m, r.stdout[-500:])
                            if int(m.group(2)) > 0:
                                busy += 1
            self.assertGreater(ran, 60)
            self.assertGreater(busy, ran * 0.8, "the responder ran on the engine in too few scenarios: %d of %d" % (busy, ran))


class LiteResponderOnTheEngineSanitized(LiteResponderOnTheEngine):
    sanitize = True


if __name__ == "__main__":
    unittest.main()
