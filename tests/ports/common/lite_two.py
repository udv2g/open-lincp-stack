# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The shared lite adapter serving the lite core's TWO interfaces (LINP_LITE_INTERFACES 2, ports/common/engine/src/linp_adapt_lite.c): the lite bench (the same
programs and virtual bus as tests/test_lite_bench.py) with both interfaces on the shared byte engine, the commander LI0 on SCI2 and the responder LI1 on SCI1 of the
S12 SCI register model (tests/ports/s12-sci/sim/), through one adapter (c/lite/lite_hybrid2.c). Every scenario the one-interface run (lite_dc.py) runs, at the
models' default latency, first header lost and processed; and the adapter's own rules: a second interface on the same SCI, an interface above 1, an operation on an
interface without an init are refused, and the one-interface build is unchanged (identity, tests/ports/common/identity.py, proves its tokens)."""
import os
import re
import unittest

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
import lite_support
from support import FIXTURES, TempDir, compilers, run
from lite.adapt import adapt_pair
import lite_dc

HERE = os.path.dirname(os.path.abspath(__file__))
P = lite_dc.P
T = lite_dc.T
LITE_C = lite_dc.LITE_C
TWO = ["-DLINP_TARGET_HOST=1", "-DLINP_ENGINE_ON_XGATE=0", "-DLINP_PART_XET256=1", "-DLINP_BUS_HZ=48000000UL", "-DLINP_SCI0_ENABLED=0", "-DLINP_SCI1_ENABLED=1",
       "-DLINP_SCI2_ENABLED=1", "-DLINP_DIRECT_CALL=1", "-DLINP_ROLE_SET=LINP_ROLES_BOTH", "-DLINP_TRACE_DEPTH=0U", "-DLINP_LITE_INTERFACES=2"]
# scenarios that need the bench's seam model at an interface: the one-interface run's list, and those whose commander must be the seam model (the commander
# here is the engine). The scenarios with an environment of their own get it as in lite_dc.py.
NOT_HERE = dict(lite_dc.NOT_ON_A_PORT)
NOT_HERE.update({
    "status_and_events_from_the_model": "counts the seam model's own driver events at the commander (LIN_BAUDRATE_ADJUSTED); the S12 SCI and LPC55 suites list it as not on a port",
    "failed_init_safe": "the bench makes the seam model refuse the commander's init; an interface on the engine is not refused for a bench fault",
    "refused_header_not_activity": "the bench makes the seam model refuse the commander's header (seam rule 2); the engine sends it, so the refusal never happens",
})


def driver():
    sim = ["-Dvb_ext_set_tick_hook=hyb_sim_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_sim_set_reset_hook"]
    port_names = ["lite_port_%s" % x for x in lite_dc.SEAM] + ["lite_cs_enter", "lite_cs_leave"]
    model = lite_dc.rename("uart_", port_names) + ["-Dvb_ext_set_tick_hook=hyb_uart_set_tick_hook", "-Dvb_ext_set_reset_hook=hyb_uart_set_reset_hook"]
    return {
        "sources": [
            (P("s12-sci", "src", "linp_engine_s12sci.c"), lite_dc.STRICT + TWO),
            (os.path.join(LITE_C, "linp_adapt_lite_s12sci.c"), lite_dc.STRICT + TWO + ["-Dlite_port_init=dc_port_init", "-Dlite_event=dc_lite_event",
                                                                                 "-Dlite_cs_enter=dc_cs_enter", "-Dlite_cs_leave=dc_cs_leave"]),
            (T("lite", "lite_uart.c"), lite_dc.TEST + model),         # its helpers the bench programs use, and its critical-section count; no interface uses it
            (os.path.join(LITE_C, "linp_data_s12sci.c"), lite_dc.STRICT + TWO),
            (T("ports", "s12-sci", "sim", "sim.c"), lite_dc.TEST + TWO + sim),
            (os.path.join(LITE_C, "lite_hybrid2.c"), lite_dc.TEST + TWO),
        ],
        "incs": [LITE_C, P("s12-sci", "include"), P("common", "engine", "include"), P("common", "hal"), P("common", "engine", "src"), T("ports", "s12-sci", "sim")],
    }


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteTwoInterfacesOnTheEngine(unittest.TestCase):
    toml = os.path.join(FIXTURES, "bench_pair.toml")

    @classmethod
    def setUpClass(cls):
        cls._td = TempDir()
        cls.d = cls._td.__enter__()
        cls.exe = lite_support.build_bench(compilers()[0], cls.d, cls.toml, "bench_pair.c", [], adapt=adapt_pair, driver=driver())

    @classmethod
    def tearDownClass(cls):
        cls._td.__exit__(None, None, None)

    def test_scenarios(self):
        rows = [line.split() for line in run([self.exe, "list"]).stdout.splitlines() if line.strip() and not line.startswith("hybrid")]
        self.assertGreater(len(rows), 20)
        ran, both, failed = 0, 0, []
        for name, *flags in rows:
            if "args" in flags or name in NOT_HERE:
                continue
            for mode in lite_dc.FIRST_HEADER_MODES:
                lat = dict({"LINP_SIM_XG_LAT_NS": "0", "LINP_SIM_CPU_LAT_NS": "0"}, **lite_dc.SCENARIO_ENV.get(name, {}))
                r = run([self.exe, name], env=dict(os.environ, VB_FIRST_HEADER=mode, **lat))
                ran += 1
                if r.returncode != 0:
                    failed.append("%s (first header %s): %s" % (name, mode, (r.stdout + r.stderr)[-400:]))
                    continue
                m = re.search(r"hybrid2: interface 0 (\d+) events, interface 1 (\d+) events", r.stdout)
                self.assertTrue(m, r.stdout[-500:])
                if int(m.group(1)) > 0 and int(m.group(2)) > 0:
                    both += 1
        self.assertEqual(failed, [], "%d of %d runs failed:\n%s" % (len(failed), ran, "\n".join(failed[:12])))
        self.assertGreater(ran, 60)
        self.assertGreater(both, ran * 0.8, "both interfaces ran on the engine in too few scenarios: %d of %d" % (both, ran))


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteTwoInterfacesRules(unittest.TestCase):
    """the adapter's binding rules, on its own C with the S12 SCI model's blocks (c/lite/lite_two_rules.c)"""

    def gen(self, d):
        from support import generate_into, write
        cfg = write(d, "lite.toml", lite_support.lite_config(os.path.join(FIXTURES, "bench_pair.toml")))
        gen = os.path.join(d, "gen")
        generate_into(support.BUS_LDF, cfg, gen)
        return gen

    def test_rules(self):
        with TempDir() as d:
            gen = self.gen(d)
            exe = os.path.join(d, "rules")
            srcs = [os.path.join(LITE_C, "lite_two_rules.c")]
            incs = ["-I" + gen] + ["-I" + p for p in driver()["incs"]] + ["-I" + os.path.join(support.ROOT, "lite", "include"), "-I" + os.path.join(support.HERE, "bench"),
                                                         "-I" + os.path.join(support.HERE, "lite"), "-I" + os.path.join(support.HERE, "lite", "compat")]
            cc = compilers()[0]
            r = run([cc, "-std=c99", "-w"] + support.sanitizer_flags(cc) + TWO + incs + srcs + ["-o", exe])   # the sanitizers see a read past the binding table
            self.assertEqual(r.returncode, 0, r.stderr[:3000])
            r = run([exe])
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1000:])
            self.assertNotIn("runtime error", r.stderr)

    def test_two_scis_take_the_two_interface_form_by_default(self):
        with TempDir() as d:
            gen = self.gen(d)
            src = os.path.join(LITE_C, "linp_adapt_lite_s12sci.c")
            r = run([compilers()[0], "-E", "-dM", "-std=c99"] + [x for x in TWO if not x.startswith("-DLINP_LITE_INTERFACES")] + ["-I" + gen] +
                    ["-I" + p for p in driver()["incs"]] + ["-I" + os.path.join(support.ROOT, "lite", "include"), "-I" + os.path.join(support.HERE, "lite", "compat"),
                                                       "-I" + os.path.join(support.HERE, "bench"), src])
            self.assertEqual(r.returncode, 0, r.stderr[:2000])
            self.assertIn("#define LINP_LITE_INTERFACES 2", r.stdout)

    def test_one_interface_build_still_refuses_a_second_sci(self):
        with TempDir() as d:
            gen = self.gen(d)
            src = os.path.join(LITE_C, "linp_adapt_lite_s12sci.c")
            r = run([compilers()[0], "-fsyntax-only", "-std=c99"] + [x for x in TWO if not x.startswith("-DLINP_LITE_INTERFACES")] + ["-DLINP_LITE_INTERFACES=1"] +
                    ["-I" + gen] + ["-I" + p for p in driver()["incs"]] + ["-I" + os.path.join(support.ROOT, "lite", "include"),
                                                                       "-I" + os.path.join(support.HERE, "lite", "compat"), "-I" + os.path.join(support.HERE, "bench"), src])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("serves one interface", r.stderr)
