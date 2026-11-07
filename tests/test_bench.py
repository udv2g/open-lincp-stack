# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host bench (Phase 4, track A): generated configuration + the vendored upstream core and lowlevel/lin.c (with the patches/
applied in a build copy) over a virtual LIN bus (tests/bench/vbus.c). Each scenario of each bench program runs in its own process."""
import glob
import os
import re
import unittest

import support
from support import STUBS, TempDir, compilers, core_copy, generate_into, patch_macros, read, run, sanitizer_flags, write
import bench_scenario

HERE = support.HERE
BENCH = os.path.join(HERE, "bench")
FIXTURES = support.FIXTURES
LDF = support.BUS_LDF
# The bench's switch "first header after a wake-up break: processed | lost" (default lost). Every scenario runs under both
# settings; the wake scenarios must pass either way and must not assert which one a real stack does.
FIRST_HEADER_MODES = ("lost", "processed")


def core_sources(core):
    return (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) +
            sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
            sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) +
            [os.path.join(core, "lowlevel", "lin.c")])        # the real low-level layer, over our driver model


def build(cc, d, config_toml, bench_c, extra=(), patches=True, ldf=None, mutate=None):
    """Build one bench. patches=True: the vendored core with patches/*.patch applied in a copy (the normal case, and what the
    configuration's core.patches says); patches=False: the stock core and a configuration without core.patches (the control);
    patches=["0001", ..]: only those patches, claimed exactly (a core without the last patch). mutate: a function called with the build copy of the core
    after the patches are applied (a control that removes part of a patch, BenchHalfPatch0008)."""
    core = core_copy(os.path.join(d, "core"), patches=patches)
    if mutate is not None:
        mutate(core)
    includes = [os.path.join(core, sub) for sub in ("include", "coreapi", "transport")]
    gen = os.path.join(d, "gen")
    macros = patch_macros()
    if isinstance(patches, (list, tuple)):
        # a core with only the patches whose number prefixes are listed (["0001", "0002"]): the configuration claims exactly those
        chosen = [os.path.basename(p) for p in support.patch_files() if os.path.basename(p)[:4] in patches]
        names = [re.sub(r"^\d+-", "", fn)[: -len(".patch")] for fn in chosen]
        config_toml = write(d, "partial.toml", re.sub(r"(?m)^patches\s*=.*$", "patches = [%s]" % ", ".join('"%s"' % n for n in names), read(config_toml)))
        macros = ["-DLIN_CORE_PATCH_%s=1" % n.upper().replace("-", "_") for n in names]
    elif not patches:
        text = re.sub(r"(?m)^patches\s*=.*\n", "", read(config_toml))
        config_toml = write(d, "stock.toml", text)
    generate_into(ldf or LDF, config_toml, gen)
    write(gen, "bench_expect.h", bench_scenario.bench_expect())
    with open(os.path.join(gen, "frames.json"), encoding="utf-8") as fh:
        write(gen, "bench_layout.h", bench_scenario.bench_layout(fh.read()))
    exe = os.path.join(d, "bench")
    flags = ["-std=c99", "-Wall", "-Wextra", "-O1"] + (macros if patches else []) + list(extra)
    incs = ["-I" + p for p in [gen, STUBS, BENCH] + includes]
    objs = []
    for src in core_sources(core) + [os.path.join(BENCH, "vbus.c"), os.path.join(BENCH, bench_c), os.path.join(gen, "lin_cfg.c")]:
        obj = os.path.join(d, os.path.basename(src) + ".o")
        r = run([cc] + flags + incs + ["-c", src, "-o", obj])
        if r.returncode != 0:
            raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:3000]))
        ours = [l for l in r.stderr.splitlines() if ("warning" in l) and (BENCH in l or gen in l)]
        if ours:
            raise AssertionError("warnings in our files:\n" + "\n".join(ours))
        objs.append(obj)
    r = run([cc] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:3000])
    return exe


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPair(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")
    source = "bench_pair.c"
    sanitize = False
    ldf = None                                    # None: tests/fixtures/bus.ldf
    cflags = []                                   # extra compiler flags (the live-assert classes set -DLIN_STUB_LIVE_ASSERT=1)

    def run_all(self):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + self.cflags
        if self.sanitize and not sanitizer_flags(cc):
            self.skipTest("no sanitizers")
        with TempDir() as d:
            exe = build(cc, d, self.toml, self.source, extra, ldf=self.ldf)
            r = run([exe, "list"])
            rows = [line.split() for line in r.stdout.splitlines() if line.strip()]
            self.assertTrue(rows)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for name, *flags in rows:
                if "args" in flags:
                    continue                      # parameterised: run by the sweep tests
                for mode in FIRST_HEADER_MODES:
                    with self.subTest(scenario=name, first_header=mode):
                        r = run([exe, name], env=dict(env, VB_FIRST_HEADER=mode))
                        if "xfail" in flags:
                            # a spec requirement the open core is known not to meet (gap in spec/lincp-profile.md section 13):
                            # strict expected failure, so fixing the core (or switching to track B) is noticed
                            self.assertNotEqual(r.returncode, 0, "%s now passes: remove its xfail flag\n%s" % (name, r.stdout))
                            self.assertNotIn("runtime error", r.stderr)
                            continue
                        self.assertEqual(r.returncode, 0, "%s (first header %s)\n%s%s" % (name, mode, r.stdout, r.stderr))
                        self.assertNotIn("runtime error", r.stderr)

    def sweep(self, scenario, grid, modes=("lost",)):
        self.sweep_all((scenario,), grid, modes)

    def sweep_all(self, scenarios, grid, modes=("lost",)):
        cc = compilers()[0]
        extra = (sanitizer_flags(cc) if self.sanitize else []) + self.cflags
        with TempDir() as d:
            exe = build(cc, d, self.toml, self.source, extra, ldf=self.ldf)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for scenario in scenarios:
                for params in grid:
                    for mode in modes:
                        with self.subTest(scenario=scenario, params=params, first_header=mode):
                            r = run([exe, scenario] + [str(p) for p in params], env=dict(env, VB_FIRST_HEADER=mode))
                            self.assertEqual(r.returncode, 0, "%s %s (first header %s)\n%s%s" % (scenario, params, mode, r.stdout, r.stderr))
                            self.assertNotIn("runtime error", r.stderr)

    def test_wake_pulse_thresholds(self):
        """T:wake_pulse_thresholds (LP-8.5): 250 us to 5 ms wakes a sleeping node, below 150 us does not on the bench's model; the
        150..250 us band and a pulse longer than 5 ms are reported, not asserted"""
        if "wake_pulse_thresholds" not in read(os.path.join(BENCH, self.source)):
            self.skipTest("not in this bench")
        self.sweep("wake_pulse_thresholds", [(n,) for n in (100, 149, 150, 151, 200, 249, 250, 260, 5000, 6000)], FIRST_HEADER_MODES)

    def has_scenario(self, name):
        if name not in read(os.path.join(BENCH, self.source)):
            self.skipTest("not in this bench")

    def test_flag_implies_data(self):
        """T:flag_implies_data (LP-6.1, G-10, patch 0002): at every phase of the schedule tick the commander's frame flag implies its data"""
        self.has_scenario("flag_implies_data")
        self.sweep("flag_implies_data", [(p, o) for p in (2000, 2100, 2250) for o in range(0, 2000, 250)], FIRST_HEADER_MODES[:1])

    def test_sch_start_latency(self):
        """T:sch_start_latency (LP-3.3, G-11, patch 0005): after the NULL schedule, after go-to-sleep, after a re-init"""
        self.has_scenario("sch_start_latency")
        self.sweep("sch_start_latency", [(0,), (1,), (2,)], FIRST_HEADER_MODES)

    def test_responder_idle_sleep_window(self):
        """T:responder_idle_sleep_window (LP-8.3, V-19, revision 7): from the last transition of the model's bus, strictly 4 s < t < 10 s; 5000 ms
        here; 4000 and 9999 ms (the two accepted configurations that carry the generator's margin warning) in the variants below; three timer phases"""
        self.has_scenario("responder_idle_sleep_window")
        self.sweep("responder_idle_sleep_window", [(0,), (250,), (499,)])

    def test_idle_window_after_cut_frame(self):
        """T:idle_window_after_cut_frame (LP-8.3, V-19, LP-11.9, G-20, RV-B-14, patch 0008): a header cut off after its sync byte and a frame cut off after its third data byte, a complete
        frame as the control, at five phases of the 500 us timer: strictly inside 4 s < t < 10 s from the last byte the node received (the node's last event is that byte for all three frames,
        RV-B-15), and from the node's last event never before the configured time and at most one tick late; here at the configured time of the variant (5000, 4000 or 9999 ms)"""
        self.has_scenario("idle_window_cut_header")
        self.sweep_all(("idle_window_complete", "idle_window_cut_header", "idle_window_cut_response"), [(p,) for p in (0, 100, 250, 400, 499)])

    def test_first_header_switch_value_is_checked(self):
        """a mistyped VB_FIRST_HEADER must not silently run the default"""
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, self.toml, self.source, (sanitizer_flags(cc) if self.sanitize else []) + self.cflags, ldf=self.ldf)
            name = run([exe, "list"]).stdout.split()[0]
            r = run([exe, name], env=dict(os.environ, VB_FIRST_HEADER="sometimes"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("VB_FIRST_HEADER must be 'processed' or 'lost'", r.stdout)

    def test_scenarios(self):
        self.run_all()

    def test_commander_no_idle_sleep_passes_with_patch_0001(self):
        """T:commander_no_idle_sleep (LP-8.4, gap G-9): with patches/0001 applied it is an ordinary passing scenario"""
        if "commander_no_idle_sleep" not in read(os.path.join(BENCH, self.source)):
            self.skipTest("not in this bench")
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, self.toml, self.source, (sanitizer_flags(cc) if self.sanitize else []) + self.cflags, ldf=self.ldf)
            rows = {l.split()[0]: l.split()[1:] for l in run([exe, "list"]).stdout.splitlines() if l.strip()}
            self.assertNotIn("xfail", rows["commander_no_idle_sleep"])
            r = run([exe, "commander_no_idle_sleep"], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchStockCoreControl(unittest.TestCase):
    """Negative control for patches/: on the stock core the scenarios a patch closes still fail, so each patch is load-bearing."""

    def test_commander_no_idle_sleep_fails_without_patch_0001(self):
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", patches=False)
            rows = {l.split()[0]: l.split()[1:] for l in run([exe, "list"]).stdout.splitlines() if l.strip()}
            self.assertIn("xfail", rows["commander_no_idle_sleep"])          # flagged as an expected failure on a stock core
            r = run([exe, "commander_no_idle_sleep"])
            self.assertNotEqual(r.returncode, 0, "the stock core now keeps a parked commander awake: drop patches/0001\n" + r.stdout)

    def test_commander_header_from_sleep_needs_no_patch(self):
        """T:commander_header_from_sleep (LP-11.6) is a requirement on the port, not on the core: it holds on the stock core too"""
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", patches=False)
            for mode in FIRST_HEADER_MODES:
                r = run([exe, "commander_header_from_sleep"], env=dict(os.environ, VB_FIRST_HEADER=mode))
                self.assertEqual(r.returncode, 0, "first header %s\n%s" % (mode, r.stdout))


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPairSanitized(BenchPair):
    sanitize = True

    def test_timeout_phase_sweep(self):
        self.sweep("timeout_phase", [(p, sp) for p in (0, 100, 250, 499) for sp in (0, 4, 8)])


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPairPhases(BenchPair):
    """T:timeout_phase_sweep (LP-11.4a): a nominal response is received at every phase of the timer tick."""

    def test_scenarios(self):
        pass

    def test_timeout_phase_sweep(self):
        self.sweep("timeout_phase", [(p, sp) for p in range(0, 500, 25) for sp in (0, 4, 8)] + [(499, 8), (1, 8), (250, 8)])


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualCommander(BenchPair):
    toml = os.path.join(FIXTURES, "bench_dualcmd.toml")
    source = "bench_dualcmd.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualCommanderSanitized(BenchDualCommander):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualResponder(BenchPair):
    toml = os.path.join(FIXTURES, "bench_dualresp.toml")
    source = "bench_dualresp.c"


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualResponderSanitized(BenchDualResponder):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPairLiveAsserts(BenchPair):
    """RV-D1-12: the bench with DEV_ASSERT live (a failed assertion aborts): no assertion of the core fires in any scenario."""
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]

    def test_first_header_switch_value_is_checked(self):
        pass


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualCommanderLiveAsserts(BenchDualCommander):
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchDualResponderLiveAsserts(BenchDualResponder):
    cflags = ["-DLIN_STUB_LIVE_ASSERT=1"]


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPairIdle4000(BenchPair):
    """the idle window at the bottom of LP-8.3 (a configuration with idle_timeout_ms = 4000): only the window scenario"""
    toml = os.path.join(FIXTURES, "bench_pair_idle4000.toml")
    cflags = ["-DIDLE_MS=4000"]

    def test_scenarios(self):
        pass

    test_flag_implies_data = test_sch_start_latency = test_first_header_switch_value_is_checked = test_wake_pulse_thresholds = None
    test_commander_no_idle_sleep_passes_with_patch_0001 = None


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchPairIdle9999(BenchPairIdle4000):
    """and at the top of it (idle_timeout_ms = 9999)"""
    toml = os.path.join(FIXTURES, "bench_pair_idle9999.toml")
    cflags = ["-DIDLE_MS=9999"]


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchLast(BenchPair):
    """RV-D2-09: the commander's subscribed frame is the last one in the frame buffer"""
    toml = os.path.join(FIXTURES, "bench_last.toml")
    source = "bench_last.c"
    ldf = os.path.join(FIXTURES, "bus_last.ldf")


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchLastSanitized(BenchLast):
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchReviewStockControl(unittest.TestCase):
    """Negative control for patches 0002, 0004, 0005 and 0006: on a core without them the scenarios that need them fail, so each patch is load-bearing"""

    def test_review_scenarios_need_their_patches(self):
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", sanitizer_flags(cc), patches=False)
            rows = {l.split()[0]: l.split()[1:] for l in run([exe, "list"]).stdout.splitlines() if l.strip()}
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            needs = ("commander_sleeps_any_schedule", "own_wake_up_restarts_idle", "foreign_id_event_ignored", "failed_init_safe",
                     "commander_silent_bus_no_activity", "commander_header_is_activity", "commander_foreign_traffic_is_activity",
                     "commander_wake_pulse_is_activity", "commander_timeout_is_not_activity",
                     "init_clears_commander_activity_flag", "responder_activity_is_not_commander_activity")      # the last seven: patch 0006 (RV-D1-08, RV-D2-15, RV-D2-16)
            for name in needs:
                with self.subTest(scenario=name):
                    self.assertIn("xfail", rows[name])
                    r = run([exe, name], env=env)
                    self.assertNotEqual(r.returncode, 0, "%s passes on the stock core: the patch is not load-bearing\n%s" % (name, r.stdout))
            for name, params in (("flag_implies_data", (2000, 0)), ("sch_start_latency", (0,)), ("sch_start_latency", (1,)), ("sch_start_latency", (2,))):
                with self.subTest(scenario=name, params=params):
                    r = run([exe, name] + [str(p) for p in params], env=env)
                    self.assertNotEqual(r.returncode, 0, "%s %s passes on the stock core: the patch is not load-bearing\n%s" % (name, params, r.stdout))


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchWithoutPatch0006(unittest.TestCase):
    """RV-D1-08: on a core with patches 0001 to 0005 but not 0006, the seven bus-activity scenarios fail (and are flagged xfail), so the patch is load-bearing by itself.
    What this control shows for `init_clears_commander_activity_flag` (RV-D2-15) is only that it depends on patch 0006: without the patch the bit is set at every tick,
    so the scenario fails whether or not the flag exists. That `l_ifc_init` clears the flag is pinned by a mutation of that line (tests/review/repro_RV-D2-15.py)."""

    def test_bus_activity_scenarios_need_patch_0006(self):
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", sanitizer_flags(cc), patches=["0001", "0002", "0003", "0004", "0005"])
            rows = {l.split()[0]: l.split()[1:] for l in run([exe, "list"]).stdout.splitlines() if l.strip()}
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for name in ("commander_silent_bus_no_activity", "commander_header_is_activity", "commander_foreign_traffic_is_activity",
                         "commander_wake_pulse_is_activity", "commander_timeout_is_not_activity", "init_clears_commander_activity_flag",
                         "responder_activity_is_not_commander_activity"):
                with self.subTest(scenario=name):
                    self.assertIn("xfail", rows[name])
                    r = run([exe, name], env=env)
                    self.assertNotEqual(r.returncode, 0, "%s passes without patch 0006: the patch is not load-bearing\n%s" % (name, r.stdout))
            # what the other patches closed stays closed on this core
            for name in ("commander_sleeps_any_schedule", "foreign_id_event_ignored", "status_word_bits"):
                with self.subTest(scenario=name):
                    self.assertNotIn("xfail", rows[name])
                    self.assertEqual(run([exe, name], env=env).returncode, 0)


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchCommanderStatusTrace(unittest.TestCase):
    """Patch 0006 (RV-D1-08) changes the commander's bus-activity bit and nothing else of its status word: the word after every tick of a mixed run,
    on a core with patches 0001 to 0005 and on one with 0001 to 0006, is the same with bit 4 masked out. Without 0006 bit 4 is set at every tick, also in silence."""

    BUS_ACTIVITY = 0x0010

    def trace(self, patches):
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", patches=patches)
            out = {}
            for mode in FIRST_HEADER_MODES:
                r = run([exe, "commander_status_trace"], env=dict(os.environ, VB_FIRST_HEADER=mode))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                out[mode] = [(m.group(1), int(m.group(2), 16)) for m in
                             (re.match(r"W (\d+) (0x[0-9A-F]{4})$", line) for line in r.stdout.splitlines()) if m]
                self.assertGreater(len(out[mode]), 300)
            return out

    def test_only_bit_4_differs_and_it_is_set_only_with_activity(self):
        stock, patched = self.trace(["0001", "0002", "0003", "0004", "0005"]), self.trace(True)
        for mode in FIRST_HEADER_MODES:
            with self.subTest(first_header=mode):
                self.assertEqual([(n, w & ~self.BUS_ACTIVITY) for n, w in stock[mode]],
                                 [(n, w & ~self.BUS_ACTIVITY) for n, w in patched[mode]])
                self.assertTrue(all(w & self.BUS_ACTIVITY for _, w in stock[mode]), "a core without patch 0006 sets bit 4 at every tick")
                active = sum(1 for _, w in patched[mode] if w & self.BUS_ACTIVITY)
                self.assertGreater(active, 0)                                   # frames were on the bus
                self.assertLess(active, len(patched[mode]) // 2)                # and silence was not reported as activity
                # the first 40 ms of the run (NULL schedule, nothing sent; 2 ms per tick): no activity at all
                self.assertTrue(all(not (w & self.BUS_ACTIVITY) for _, w in patched[mode][:15]))



PATCHES_TO_0007 = ["0001", "0002", "0003", "0004", "0005", "0006", "0007"]
IDLE_VARIANTS = (("bench_pair.toml", 5000), ("bench_pair_idle4000.toml", 4000), ("bench_pair_idle9999.toml", 9999))
NEEDS_0008 = ("idle_window_cut_header", "idle_window_cut_response", "idle_timeout_event_is_not_activity", "idle_count_runs_out_while_waiting")
SINGLE_RUN = ("idle_timeout_event_is_not_activity", "idle_count_runs_out_while_waiting")     # no phase parameter


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchWithoutPatch0008(unittest.TestCase):
    """RV-B-14, patch 0008: on a core with patches 0001 to 0007 but not 0008, and on the stock core, the scenarios that check the responder's idle window after a header or a response cut
    off, and the one that checks that a timeout report is not activity, fail (and are flagged xfail), at 4000, 5000 and 9999 ms; the control (a complete frame) passes. At 9999 ms the cut
    frames fail the standard's own upper end, strictly less than 10 s (ISO 17987-6 PT-CT 64.4 to 64.7), which is the defect."""

    def check_variant(self, toml, idle, patches):
        cc = compilers()[0]
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, toml), "bench_pair.c", ["-DIDLE_MS=%d" % idle], patches=patches)
            rows = {l.split()[0]: l.split()[1:] for l in run([exe, "list"]).stdout.splitlines() if l.strip()}
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            for name in NEEDS_0008:
                self.assertIn("xfail", rows[name])
            self.assertNotIn("xfail", rows["idle_window_complete"])
            for phase in ("0", "250"):
                with self.subTest(idle_ms=idle, scenario="idle_window_complete", phase=phase):
                    r = run([exe, "idle_window_complete", phase], env=env)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                for name in ("idle_window_cut_header", "idle_window_cut_response"):
                    with self.subTest(idle_ms=idle, scenario=name, phase=phase):
                        r = run([exe, name, phase], env=env)
                        self.assertNotEqual(r.returncode, 0, "%s passes without patch 0008: the patch is not load-bearing\n%s" % (name, r.stdout))
                        self.assertIn("(origin + t) - t_event) <= limit_ns", r.stdout)       # the core's own pause: later than one tick after its last event
                        if idle == 9999:
                            self.assertIn("t < 10000000000ULL", r.stdout)                    # and outside the standard's upper end
            with self.subTest(idle_ms=idle, scenario="idle_timeout_event_is_not_activity"):
                r = run([exe, "idle_timeout_event_is_not_activity"], env=env)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertIn("a response-timeout report restarted the idle count", r.stdout)
            with self.subTest(idle_ms=idle, scenario="idle_count_runs_out_while_waiting"):
                r = run([exe, "idle_count_runs_out_while_waiting"], env=env)
                self.assertNotEqual(r.returncode, 0, r.stdout)

    def test_core_with_patches_0001_to_0007(self):
        for toml, idle in IDLE_VARIANTS:
            self.check_variant(toml, idle, PATCHES_TO_0007)

    def test_stock_core(self):
        for toml, idle in IDLE_VARIANTS[::2]:                  # 5000 and 9999 ms
            self.check_variant(toml, idle, False)


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchHalfPatch0008(unittest.TestCase):
    """Patch 0008 has two parts and each is load-bearing: (i) the count runs in every awake state, (ii) a response-timeout report does not restart it. A patched core with one part
    removed (the build copy's lowlevel/lin.c edited here) fails the scenarios that check that part: without (i) the cut header, the cut response and the run-out scenario fail, the timeout-report scenario
    passes; without (ii) the timeout-report scenario and the cut response fail, the cut header and the run-out scenario pass (a header cut off raises no timeout report); a count that is not held at 0
    but wraps (the `> 0` test removed) fails the run-out scenario only."""

    WITHOUT_RUNNING = ("        prot_state_ptr->idle_timeout_cnt--;\n    }\n    switch (linState.currentNodeState)", "        (void)prot_state_ptr;\n    }\n    switch (linState.currentNodeState)")
    WITHOUT_HOLD = ("        (prot_state_ptr->idle_timeout_cnt > 0U))\n    {\n        prot_state_ptr->idle_timeout_cnt--;", "        ((bool)1U))\n    {\n        prot_state_ptr->idle_timeout_cnt--;")
    WITHOUT_SKIP = ("    if ((LIN_NO_EVENT != linCurrentState->currentEventId) || (linCurrentState->timeoutCounterFlag != (bool)1U))\n", "    if ((bool)1U)\n")

    @staticmethod
    def edit(core, old, new):
        path = os.path.join(core, "lowlevel", "lin.c")
        text = read(path)
        assert text.count(old) == 1, "the control's anchor is not in the patched lin.c"
        write(os.path.dirname(path), "lin.c", text.replace(old, new))

    def outcomes(self, mutation, idle=(("bench_pair.toml", 5000),)):
        cc = compilers()[0]
        out = {}
        for toml, ms in idle:
            with TempDir() as d:
                exe = build(cc, d, os.path.join(FIXTURES, toml), "bench_pair.c", ["-DIDLE_MS=%d" % ms], mutate=lambda core: self.edit(core, *mutation))
                env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
                for name in NEEDS_0008:
                    runs = [()] if name in SINGLE_RUN else [("0",), ("250",)]
                    out[(ms, name)] = [run([exe, name] + list(a), env=env).returncode == 0 for a in runs]
        return out

    def test_the_running_half_is_needed(self):
        out = self.outcomes(self.WITHOUT_RUNNING, IDLE_VARIANTS)
        for (ms, name), passed in out.items():
            with self.subTest(idle_ms=ms, scenario=name):
                self.assertEqual(all(passed), name == "idle_timeout_event_is_not_activity", out)

    def test_the_reload_half_is_needed(self):
        out = self.outcomes(self.WITHOUT_SKIP, IDLE_VARIANTS)
        for (ms, name), passed in out.items():
            with self.subTest(idle_ms=ms, scenario=name):
                self.assertEqual(all(passed), name in ("idle_window_cut_header", "idle_count_runs_out_while_waiting"), out)

    def test_holding_the_count_at_zero_is_needed(self):
        out = self.outcomes(self.WITHOUT_HOLD)
        for (ms, name), passed in out.items():
            with self.subTest(idle_ms=ms, scenario=name):
                self.assertEqual(all(passed), name != "idle_count_runs_out_while_waiting", out)


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchResponderTrace(unittest.TestCase):
    """Patch 0008 changes when a responder's idle count runs and what reloads it, and nothing else: the responder's node state, status word and number of driver events and the commander's
    word, at every timer tick of a mixed run with a header and a frame cut off, are the same on a core with 0001 to 0007 and on the patched core; the idle count (the last column) is never
    above the unpatched one (it also runs while the core waits and a response timeout does not reload it), equal before the first cut and lower after it."""

    def trace(self, patches):
        cc = compilers()[0]
        out = {}
        with TempDir() as d:
            exe = build(cc, d, os.path.join(FIXTURES, "bench_pair.toml"), "bench_pair.c", patches=patches)
            for mode in FIRST_HEADER_MODES:
                r = run([exe, "responder_idle_trace"], env=dict(os.environ, VB_FIRST_HEADER=mode))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                rows = [line.split() for line in r.stdout.splitlines() if line.startswith("R ")]
                self.assertGreater(len(rows), 800)
                out[mode] = [(row[1:6], int(row[7])) for row in rows]
                out[mode + "-phases"] = [line for line in r.stdout.splitlines() if line.startswith("# phase")]
        return out

    IDLE = "2"                                                                  # LIN_NODE_STATE_IDLE

    def test_only_the_idle_count_differs(self):
        without, patched = self.trace(PATCHES_TO_0007), self.trace(True)
        for mode in FIRST_HEADER_MODES:
            w, p = without[mode], patched[mode]
            with self.subTest(first_header=mode):
                self.assertEqual(len(without[mode + "-phases"]), 4)
                self.assertEqual([a for a, _ in w], [a for a, _ in p])                # state, status word, event count, commander's word: the same at every tick
                self.assertTrue(all(pc <= wc for (_, wc), (_, pc) in zip(w, p)))      # the count also runs in the waiting states and a timeout does not reload it
                # lines per phase at 500 us: normal 120 ms, header cut 130 ms, response cut 130 ms, null 60 ms
                def idle_diffs(lo, hi):
                    return [wc - pc for (a, wc), (_, pc) in zip(w[lo:hi], p[lo:hi]) if a[1] == self.IDLE]
                self.assertEqual(set(idle_diffs(0, 240)), {0})                        # complete frames only: back in IDLE the two counts are the same
                self.assertTrue(any(d > 0 for d in idle_diffs(240, 500)), "a header cut off leaves the patched count lower")
                self.assertTrue(any(d > 0 for d in idle_diffs(500, 760)), "so does a response cut off")


if __name__ == "__main__":
    unittest.main()
