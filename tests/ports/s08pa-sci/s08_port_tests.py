# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the S08PA SCI port (ports/s08pa-sci/) on the register-level model of the MC9S08PA16 (tests/ports/s08pa-sci/sim/):

* the lite bench (tests/test_lite_bench.py's programs, the same virtual bus) built with lite_support.build_bench(driver=...), in which the responder interface LI1
  runs on the port (the shared engine in direct-call responder-only form, its lite adapter, the port's hardware layer and interrupt routines) over the model's
  SCI1 and MTIM0, and the commander LI0 on the bench's seam driver model: every scenario, both first-header settings, at the port's interrupt latencies of 0, 25
  and 100 us, plain and sanitized, with the model's rule checks at zero (c/s08_hybrid.c);
* the port's own cases on the model's bit-level line, with no bench in between (c/port_tests.c): the register set-up, the break window, the read-back in
  software, the cut-frame policy under both readings of A1, the wake-up thresholds, the tick, the clock gates, the engine block's size, in the seven builds of VARIANTS
  (8, 16 and 20 MHz, the bench build with counters, and three reference-clock settings)."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(os.path.dirname(HERE))
for _p in (TESTS, os.path.join(TESTS, "ports", "common")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import support  # noqa: E402
import lite_support  # noqa: E402
from support import FIXTURES, TempDir, compilers, run, sanitizer_flags  # noqa: E402
from lite.adapt import adapt_pair  # noqa: E402
import lite_dc  # noqa: E402  (tests/ports/common/lite_dc.py: the scenario lists and latencies of the lite bench on a port)

ROOT = support.ROOT
PORT = os.path.join(ROOT, "ports", "s08pa-sci")
SIM = os.path.join(HERE, "sim")
C = os.path.join(HERE, "c")
P = lambda *a: os.path.join(ROOT, "ports", *a)  # noqa: E731

BUS_HZ = 8000000
DC = ["-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=%dUL" % BUS_HZ]
STRICT = lite_dc.STRICT
TEST = lite_dc.TEST
INCS = [P("s08pa-sci", "include"), P("common", "engine", "include"), P("common", "engine", "src"), SIM]
PORT_SOURCES = ["linp_engine_s08pa.c", "linp_adapt_lite_s08pa.c", "linp_data_s08pa.c", "linp_hal_s08pa.c", "linp_isr_s08pa.c"]

# the scenarios of the lite bench that say nothing about a responder on this port, with the reason: the same as the shared engine's on the S12 SCI model
NOT_ON_A_PORT = dict(lite_dc.NOT_ON_A_PORT)
# scenarios that run with the bench's first-header switch at "lost" only, with the reason: the part decides that header, not the switch
FIRST_HEADER_LOST_ONLY = {
    "model_first_header_switch": "on this SCI a break that wakes the node arrives as a character 0x00 with FE (LBKDE is off in sleep); the engine wakes and turns the "
                                 "detector on while the low is still on the line, and with the conservative reading of A1 (ports/s08pa-sci/DESIGN.md section 10) "
                                 "that header is lost, which LP-8.5 allows; the scenario checks the bench's switch, which cannot make the part process it",
}
SCENARIO_ENV = dict(lite_dc.SCENARIO_ENV)
EXACT_TIME = tuple(lite_dc.EXACT_TIME)
RULES = ("tx_ignored", "lost_fe", "bad", "gated", "toie_tof", "other_irq", "unmodelled")


def driver(defines=()):
    """the hybrid driver of c/s08_hybrid.c: the port's five sources under its configuration (held to the strict flags), the model, the host CPU, the bench's seam
    driver model for the other interfaces, and the dispatch"""
    port_names = ["lite_port_%s" % s for s in lite_dc.SEAM] + ["lite_cs_enter", "lite_cs_leave"]
    adapter = lite_dc.rename("dc_", port_names) + ["-Dlite_event=dc_lite_event"]
    model = lite_dc.rename("uart_", port_names) + ["-Dvb_ext_set_tick_hook=hyb_uart_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_uart_set_reset_hook"]
    dc = DC + list(defines)
    srcs = [(P("s08pa-sci", "src", n), STRICT + dc + (adapter if n == "linp_adapt_lite_s08pa.c" else [])) for n in PORT_SOURCES]
    srcs += [(os.path.join(SIM, "s08pa_model.c"), TEST), (os.path.join(SIM, "s08_host.c"), TEST + dc),
             (os.path.join(support.HERE, "lite", "lite_uart.c"), TEST + model), (os.path.join(C, "s08_hybrid.c"), TEST + dc)]
    return {"sources": srcs, "incs": INCS}


def rule_counts(text):
    m = re.search(r"rules: (.*)$", text, re.M)
    if not m:
        return None
    return dict((k, int(v)) for k, v in re.findall(r"(\w+) (\d+)", m.group(1)))


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteResponderOnTheS08pa(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")          # LI0 (commander) on instance 2: the bench's model; LI1 (responder) on instance 1: the port on SCI1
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
            rows = [line.split() for line in run([exe, "list"]).stdout.splitlines() if line.strip() and not line.startswith(("hybrid engine:", "s08 port:"))]
            self.assertGreater(len(rows), 20)
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
            ran = 0
            busy = 0
            ticked = 0
            for name, *flags in rows:
                if "args" in flags or name in NOT_ON_A_PORT:
                    continue
                for label, lat in (lite_dc.LATENCIES[:1] if (name in EXACT_TIME or name in SCENARIO_ENV) else lite_dc.LATENCIES):
                    lat = dict(lat, **SCENARIO_ENV.get(name, {}))
                    for mode in (("lost",) if name in FIRST_HEADER_LOST_ONLY else lite_dc.FIRST_HEADER_MODES):
                        with self.subTest(scenario=name, latency=label, first_header=mode):
                            r = run([exe, name], env=dict(env, VB_FIRST_HEADER=mode, **lat))
                            self.assertEqual(r.returncode, 0, "%s (%s, first header %s)\n%s%s" % (name, label, mode, r.stdout[-3000:], r.stderr[-2000:]))
                            self.assertNotIn("runtime error", r.stderr)
                            ran += 1
                            m = re.search(r"hybrid engine: (\d+) interrupts, (\d+) events", r.stdout)
                            self.assertTrue(m, r.stdout[-500:])
                            if int(m.group(2)) > 0:
                                busy += 1
                            rules = rule_counts(r.stdout)
                            self.assertIsNotNone(rules, r.stdout[-500:])
                            for k in RULES:
                                self.assertEqual(rules.get(k), 0, "%s: the model's rule check %s is %s\n%s" % (name, k, rules.get(k), r.stdout[-800:]))
                            if re.search(r"s08 port: mtim0 [1-9]", r.stdout):
                                ticked += 1
            self.assertGreater(ran, 60)
            self.assertGreater(busy, ran * 0.8, "the responder ran on the port in too few scenarios: %d of %d" % (busy, ran))
            self.assertGreater(ticked, ran * 0.8, "MTIM0's routine drove the core's tick in too few scenarios: %d of %d" % (ticked, ran))


class LiteResponderOnTheS08paSanitized(LiteResponderOnTheS08pa):
    sanitize = True


# ---- the port's own cases on the bit-level line (c/port_tests.c) ----
# (bus clock, SCI, extra defines): the reset clock on SCI1 (the shipped build), 16 MHz, 20 MHz on SCI0, the bench build with the common counter set, and a
# PA32/PA60 on its 32.768 kHz reference out of reset and at BDIV 1 (divisor 27, +1.14 %, and 55, -0.70 %: our receiver fast and slow against the other node),
# and a reference trimmed to 32.4 kHz at BDIV 1 (16.5888 MHz, divisor 54, exact)
VARIANTS = ((8000000, 1, ()), (16000000, 1, ()), (20000000, 0, ()), (8000000, 1, ("-DLINP_COUNTERS=1",)), (8388608, 1, ()), (16777216, 1, ()),
            (16588800, 1, ()))
CASE_SOURCES = [P("s08pa-sci", "src", n) for n in PORT_SOURCES] + [os.path.join(SIM, "s08_host.c"), os.path.join(SIM, "s08pa_model.c"), os.path.join(C, "port_tests.c")]


def case_names():
    """the cases of c/port_tests.c, in table order (read from the source)"""
    return re.findall(r'^\s*\{ "([a-z0-9_]+)", t_\w+ \},$', support.read(os.path.join(C, "port_tests.c")), re.M)


CASES = case_names()


def build_cases(d, hz, sci, extra=(), san=()):
    exe = os.path.join(d, "port_tests_%d_%d%s" % (hz, sci, "".join(x.replace("-D", "_").replace("=", "") for x in extra)))
    flags = (STRICT + ["-Werror", "-g"] + list(san) + ["-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=%dUL" % hz, "-DLINP_S08PA_SCI=%d" % sci] + list(extra) +
             ["-I" + i for i in INCS + [os.path.join(ROOT, "lite", "include")]])
    r = run([compilers()[0]] + flags + CASE_SOURCES + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("port_tests.c does not build (%d Hz, SCI%d %s):\n%s" % (hz, sci, " ".join(extra), r.stderr[:4000]))
    return exe


class _PortCases(unittest.TestCase):
    sanitize = False
    _td = None
    exes = None

    @classmethod
    def setUpClass(cls):
        if not compilers():
            raise unittest.SkipTest("no C compiler found")
        san = ()
        if cls.sanitize:
            san = sanitizer_flags(compilers()[0])
            if not san:
                raise unittest.SkipTest("no sanitizers on this compiler")
        cls._td = TempDir()
        d = cls._td.__enter__()
        cls.exes = [((hz, sci, extra), build_cases(d, hz, sci, extra, san)) for hz, sci, extra in VARIANTS]

    @classmethod
    def tearDownClass(cls):
        if cls._td is not None:
            cls._td.__exit__(None, None, None)

    def run_case(self, name):
        for (hz, sci, extra), exe in self.exes:
            with self.subTest(bus_hz=hz, sci=sci, extra=" ".join(extra)):
                r = run([exe, name], timeout=300, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip(), "PASS " + name, r.stdout + r.stderr)
                self.assertNotIn("runtime error", r.stderr)


def _add_cases(cls):
    for name in CASES:
        def t(self, name=name):
            self.run_case(name)
        t.__doc__ = "port case %s (tests/ports/s08pa-sci/c/port_tests.c)" % name
        setattr(cls, "test_" + name, t)
    return cls


@_add_cases
class S08paPortCases(_PortCases):
    """The port's cases on the model's bit-level line, with the strict flags, in every variant."""


@_add_cases
class S08paPortCasesSanitized(_PortCases):
    """The same under ASan and UBSan."""
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class S08paPortHarness(unittest.TestCase):
    def test_the_case_list_is_what_the_program_runs(self):
        with TempDir() as d:
            exe = build_cases(d, BUS_HZ, 1)
            r = run([exe, "list"])
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout.split(), CASES)
            self.assertGreaterEqual(len(CASES), 20)
            r = run([exe, "no_such_case"])
            self.assertNotEqual(r.returncode, 0, "an unknown case must fail, not pass silently")


# ---- the RAM budget (DESIGN.md section 8.1): what the port's objects define in RAM ----
DESIGN_RAM_TOTAL = 317           # DESIGN.md section 8.1: the target for one responder interface, all of LIN (184 measured for the core and its tables, plus the port)
CORE_RAM_MEASURED = 184


def ram_objects(objs):
    """{symbol: kind} of every data and bss symbol, global or local, the objects define (nm)"""
    out = {}
    for o in objs:
        r = run(["nm", o])
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] in "bBdDsScC":
                name = parts[2][1:] if (parts[2].startswith("_") and sys.platform == "darwin") else parts[2]
                if re.match(r"^(ltmp\d+|L.*|\.L.*|EH_frame\d+)$", parts[2]):
                    continue                                  # an assembler's local label (a section's start; GNU gcc's unwind table on macOS), not an object
                out[name] = parts[1]
    return out


@unittest.skipUnless(compilers(), "no C compiler found")
class S08paRamBudget(unittest.TestCase):
    def test_the_port_keeps_one_block_of_22_bytes(self):
        """The port's five sources in the shipped configuration put exactly one object in RAM, the engine's block (22 bytes: direct-call, responder, one
        interface, no counters, no trace): no linp_glob, no adapter state, no statics. With the measured core that is 184 + 22 = 206 bytes, 111 under the design's 317 (the 207 of
        ../common/DESIGN.md section 4.5 is that design's projection, with a mode-flag byte this port does not have)."""
        cc = compilers()[0]
        with TempDir() as d:
            objs = []
            for n in PORT_SOURCES:
                o = os.path.join(d, n + ".o")
                r = run([cc] + STRICT + ["-Werror"] + DC + ["-I" + i for i in INCS + [os.path.join(ROOT, "lite", "include")]] + ["-c", P("s08pa-sci", "src", n), "-o", o])
                self.assertEqual(r.returncode, 0, r.stderr[:2000])
                objs.append(o)
            ram = ram_objects(objs)
            self.assertEqual(sorted(ram), ["linp_sci1"], "RAM objects of the port: %s" % ram)
            probe = os.path.join(d, "size.c")
            with open(probe, "w") as fh:
                fh.write('#include <stdio.h>\n#include "linp_s08pa_config.h"\n#include "linp_config.h"\n#include "linp_shared.h"\n'
                         'int main(void) { printf("%u\\n", (unsigned)sizeof(linp_sci1)); return 0; }\n')
            exe = os.path.join(d, "size")
            r = run([cc] + DC + ["-I" + i for i in INCS] + [probe, "-o", exe])
            self.assertEqual(r.returncode, 0, r.stderr[:2000])
            size = int(run([exe]).stdout.strip())
            self.assertEqual(size, 22)
            self.assertLessEqual(CORE_RAM_MEASURED + size, DESIGN_RAM_TOTAL)


# ---- the mutation catalogue (mutants.toml): the runs it names ----
def mutation_runner():
    import importlib.util
    spec = importlib.util.spec_from_file_location("s08pa_run_mutants", os.path.join(HERE, "run_mutants.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class S08paMutantCatalogue(unittest.TestCase):
    """Every port case the catalogue names (caught_by, triage) is a case of c/port_tests.c, every caught_by entry of family C is `port case NAME`, a survivor
    names none as catching it; and every case named as catching a mutant fails on that mutant in at least one of the four tier-1 builds."""

    def test_every_named_case_exists_and_is_well_formed(self):
        rm = mutation_runner()
        cases = set(rm.case_names(ROOT))
        self.assertEqual(sorted(cases), sorted(CASES))
        self.assertEqual(rm.named_static(rm.load()["mutant"], cases), [])

    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_every_case_named_as_catching_fails_on_its_mutant(self):
        rm = mutation_runner()
        with TempDir() as d:
            n, problems = rm.named(d, max(2, min(6, os.cpu_count() or 2)))
        self.assertEqual(problems, [])
        self.assertGreaterEqual(n, 25)


if __name__ == "__main__":
    unittest.main()
