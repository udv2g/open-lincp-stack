# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the review of the S12 SCI port's lite build (ports/s12-sci/lite/, two lite-core commanders on an MC9S12G96): defects RV-G96-01 to -03, -07, -08 and -09
(the -07 and -08 rows on the build with the shared lite adapter for two interfaces). The rows about the build tooling and the build records have no reproducer here. Each test states what the contract or the suite's own rule says and fails while
the defect is present; the tests named `control` must pass.

    python3 -I -m unittest discover -s tests/review/s12-sci-lite -p test_findings.py -v      (one: ... -k RV_G96_01)

Scratch copies and builds go under build/review-s12-sci-lite/ of this checkout; the real tree is never edited."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _p in (HERE, os.path.join(ROOT, "tests", "ports", "s12-sci"), os.path.join(ROOT, "tests", "ports", "common"), os.path.join(ROOT, "tests"),
           os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import contract_mutants as cm  # noqa: E402
import sci_lite_tests as T  # noqa: E402
import lite_support  # noqa: E402
from support import TempDir, compilers, run  # noqa: E402
from lite.adapt import adapt_pair  # noqa: E402

LAT0 = T.LATENCIES[0][1]
_EXES = {}


def pair_exes(d):
    """the suite's own bench_pair build for each of its three layouts (the commander LI0 on the port): {layout: exe}"""
    if d not in _EXES:
        cc = compilers()[0]
        out = {}
        for label, hw, scis in T.LiteCommanderOnThePort.layouts:
            sub = os.path.join(d, "l%d" % len(out))
            os.makedirs(sub)
            toml = T.fixture(sub, "bench_pair.toml", hw)
            out[label] = lite_support.build_bench(cc, sub, toml, "bench_pair.c", [], adapt=adapt_pair, driver=T.driver(scis, True))
        _EXES[d] = out
    return _EXES[d]


def runs(exe, name, lat, args=()):
    """(return code, output) of one scenario in both first-header settings"""
    out = []
    for mode in T.FIRST_HEADER_MODES:
        r = run([exe, name] + list(args), env=dict(os.environ, VB_FIRST_HEADER=mode, ASAN_OPTIONS="detect_leaks=0", **lat))
        out.append((r.returncode, r.stdout[-1500:] + r.stderr[-800:]))
    return out


class _Bench(unittest.TestCase):
    tmp = None

    @classmethod
    def setUpClass(cls):
        if not compilers():
            raise unittest.SkipTest("no C compiler found")
        cls.tmp = TempDir()
        cls.dir = cls.tmp.__enter__()

    @classmethod
    def tearDownClass(cls):
        if cls.tmp is not None:
            cls.tmp.__exit__(None, None, None)


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_G96_01(unittest.TestCase):
    """docs/PORT-CONTRACT.md S3 ("the vendored tree links with the core ...") and M8 (every file of the port's include/ and src/ is named): the lite build's
    portspec lists `sources` and `incs`, so the seam-link check compiled the repository's files and never the manifest's tree; no other check read the lite
    manifest's file list against the build. A manifest that left out the seam layer, or the header its sources include, passed every check of check_port. On the
    build with the shared adapter (no seam layer) the same holes are its wrapper, its configuration header and the shared adapter's own source."""

    def test_control_the_lite_build_passes(self):
        os.makedirs(cm.WORK, exist_ok=True)
        import tempfile
        with tempfile.TemporaryDirectory(dir=cm.WORK) as d:
            cm.copy_tree(d)
            self.assertEqual(cm.everything(cm.lite(d)), [])

    def test_a_manifest_without_the_adapters_wrapper_fails(self):
        problems = cm.run_mutant([(cm.MAN, '"linp_adapt_lite_s12l.c", "linp_data_s12l.c"', '"linp_data_s12l.c"')], cm.everything)
        self.assertTrue(problems, "a manifest without linp_adapt_lite_s12l.c (the lite core's whole seam) passes manifest, layering, irq-model, counters, seam-link and portspec")

    def test_a_manifest_without_the_configuration_header_fails(self):
        try:
            problems = cm.run_mutant([(cm.MAN, '"linp_hal.h", "linp_s12l_config.h"]', '"linp_hal.h"]')], cm.everything)
        except RuntimeError as exc:                       # the counters check cannot compile the tree; check_port reports that as the check's failure
            problems = [str(exc)[:200]]
        self.assertTrue(problems, "a manifest without linp_s12l_config.h (included by every source of the build) passes every check")

    def test_a_manifest_without_the_shared_adapter_fails(self):
        problems = cm.run_mutant([(cm.MAN, '"linp_adapt_lite.c", "linp_data.c", "linp_engine.c"]', '"linp_data.c", "linp_engine.c"]')], cm.everything)
        self.assertTrue(problems, "a manifest without ports/common/engine/src/linp_adapt_lite.c (the wrapper includes it) passes every check")


class RV_G96_02(_Bench):
    """the suite's rule (sci_lite_tests.py): NOT_ON_A_PORT holds the scenarios that say nothing about a commander on this port, each with its reason. Its reason for
    rx_data_bytes_are_events (a port's engine reports activity once per tick, not per byte) does not apply here: the node it counts is LI1, the responder on the
    bench's model, and LI0 on the port publishes the frame. The scenario passes on the port at 0 us on all three layouts; at 25 and 100 us it fails only on the
    gap between the last data byte and the checksum (each byte the port sends is written from the previous byte's interrupt), which is the suite's EXACT_TIME class."""

    def test_control_the_other_three_fail_on_the_port_as_their_reasons_say(self):
        exes = pair_exes(self.dir)
        for label, exe in exes.items():
            for name in ("status_and_events_from_the_model", "failed_init_safe", "refused_header_not_activity"):
                with self.subTest(layout=label, scenario=name):
                    self.assertTrue(all(rc != 0 for rc, _ in runs(exe, name, LAT0)), "%s passes on the port: its NOT_ON_A_PORT reason would not hold" % name)

    def test_rx_data_bytes_are_events_is_not_a_not_on_a_port_scenario(self):
        exes = pair_exes(self.dir)
        passes = {label: all(rc == 0 for rc, _ in runs(exe, "rx_data_bytes_are_events", LAT0)) for label, exe in exes.items()}
        if all(passes.values()):
            self.assertNotIn("rx_data_bytes_are_events", T.NOT_ON_A_PORT,
                             "rx_data_bytes_are_events passes on the port at 0 us on every layout (%s); it belongs in EXACT_TIME, not NOT_ON_A_PORT" % ", ".join(passes))


class RV_G96_03(_Bench):
    """the suite's rule (sci_lite_tests.py): SCENARIO_ENV gives two_publishers_arbitration a CPU latency of 4 bit times because "without it the port answers at once
    and the two publishers' bytes interleave". In bench_pair the frame's publishers are LI1 (the model) and the bench's scripted responder; the port's LI0 only sends
    the header. The scenario passes on every layout at 0, 25 and 100 us without the environment, and the environment limits it to one latency."""

    def test_control_idle_window_cut_response_needs_its_environment(self):
        exes = pair_exes(self.dir)
        for label, exe in exes.items():
            with self.subTest(layout=label):
                self.assertTrue(all(rc != 0 for rc, _ in runs(exe, "idle_window_cut_response", LAT0, ["250"])))
                self.assertTrue(all(rc == 0 for rc, _ in runs(exe, "idle_window_cut_response", dict(LAT0, **T.SCENARIO_ENV["idle_window_cut_response"]), ["250"])))

    def test_two_publishers_arbitration_needs_no_environment(self):
        exes = pair_exes(self.dir)
        passes = all(rc == 0 for exe in exes.values() for _, lat in T.LATENCIES for rc, _ in runs(exe, "two_publishers_arbitration", lat))
        if passes:
            self.assertNotIn("two_publishers_arbitration", T.SCENARIO_ENV,
                             "two_publishers_arbitration passes at 0, 25 and 100 us on every layout without SCENARIO_ENV; the pin and its reason do not hold")


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_G96_07(unittest.TestCase):
    """the state the two interfaces share at run time is the adapter's binding table and its tick: linp_adapt_lite_tick() gives each bound interface's activity
    event, then the core's timeout service once (LITE.md section 3; spec/lite-core.md section 5 orders them). Expected: an adapter that drops interface 1's
    activity event, or runs the timeout service first, fails a class of the suite. Against the earlier seam layer both survived every two- and one-commander
    class; the hybrid driver's tick check kills them, and does so against the shared adapter (seam_mutants.py, the adapter copied beside its wrapper)."""

    def kills(self, name):
        import seam_mutants as sm
        import tempfile
        edits = [m for m in sm.MUTANTS if m[0] == name][0][2]
        os.makedirs(sm.WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=sm.WORK) as d:
            src = sm.scratch_src(d)
            sm.mutate(src, edits)
            saved = list(sm.METHODS)
            sm.METHODS[:] = ["test_scenarios", "test_sweeps"]
            try:
                res = sm.run_classes(src, sm.ALL)
            finally:
                sm.METHODS[:] = saved
        return [c for c, (_, bad) in res.items() if bad]

    def test_control_a_misrouted_event_is_killed(self):
        self.assertTrue(self.kills("events_under_ifc0"))

    def test_the_second_interfaces_activity_is_seen(self):
        self.assertTrue(self.kills("ifc1_tick_missing"), "a tick without interface 1's activity event passes every class")

    def test_activity_before_the_timeout_service_is_seen(self):
        self.assertTrue(self.kills("timeout_before_activity"), "a tick that runs the timeout service before the activity events passes every class")


# the register names the lite build's target branch of ports/s12-sci/lite/include/linp_hal.h reads from the project's derivative.h (names only; the stand-in gives each a variable)
STANDIN_NAMES = ["SCI0BDH", "SCI1BDH", "SCI2BDH", "TCNT", "TIOS", "TIE", "TFLG1", "OCPD"] + ["TC%d" % n for n in range(8)]
BASES_C = r"""
#include "linp_s12l_config.h"
#include "linp_config.h"
#include "linp_hal.h"
#include <stdio.h>
SB_DEFINE
int main(void)
{
    int bad = 0;
    unsigned s;
    linp_u16 want[3];
    int on[3];
    want[0] = (linp_u16)(unsigned long)&sb_SCI0BDH;
    want[1] = (linp_u16)(unsigned long)&sb_SCI1BDH;
    want[2] = (linp_u16)(unsigned long)&sb_SCI2BDH;
    on[0] = LINP_SCI0_ENABLED;
    on[1] = LINP_SCI1_ENABLED;
    on[2] = LINP_SCI2_ENABLED;
    for (s = 0U; s < 3U; s++)
    {
        if (on[s] && ((linp_u16)LINP_SCI_BASE_OF_INSTANCE((linp_u8)s) != want[s]))
        {
            printf("SCI%u: the base is not the header's SCI%uBDH\n", s, s);
            bad = 1;
        }
    }
    return bad;
}
"""
SCI_SETS = [(1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)]


def target_bases(root, d):
    """the lite build's target branch of ports/s12-sci/lite/include/linp_hal.h (of the tree at root) compiled on the host against a stand-in derivative.h (each register name a
    variable); for each SCI set, whether LINP_SCI_BASE_OF_INSTANCE(n) is the address of the header's SCInBDH: [(set, return code, output)]"""
    cc = compilers()[0]
    with open(os.path.join(d, "derivative.h"), "w") as fh:
        fh.write("".join("extern volatile unsigned char sb_%s;\n#define %s sb_%s\n" % (n, n, n) for n in STANDIN_NAMES))
    with open(os.path.join(d, "bases.c"), "w") as fh:
        fh.write(BASES_C.replace("SB_DEFINE", "".join("volatile unsigned char sb_%s;\n" % n for n in STANDIN_NAMES)))
    incs = ["-I" + d] + ["-I" + os.path.join(root, *p.split("/")) for p in ("ports/s12-sci/lite/include", "ports/s12-sci/include", "ports/common/engine/include",
                                                                           "ports/common/hal")]
    out = []
    for i, (a, b, c) in enumerate(SCI_SETS):
        exe = os.path.join(d, "bases%d" % i)
        r = run([cc, "-w", "-DLINP_PART_G96=1", "-DLINP_BUS_HZ=24000000UL", "-DLINP_SCI0_ENABLED=%d" % a, "-DLINP_SCI1_ENABLED=%d" % b,
                 "-DLINP_SCI2_ENABLED=%d" % c] + incs + [os.path.join(d, "bases.c"), "-o", exe])
        if r.returncode != 0:
            out.append(((a, b, c), r.returncode, r.stderr[-600:]))
            continue
        r = run([exe])
        out.append(((a, b, c), r.returncode, r.stdout))
    return out


SWAP = ("ports/s12-sci/lite/include/linp_hal.h",
        "#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 0U) ? (linp_u16)&SCI0BDH : (linp_u16)&SCI1BDH)",
        "#define LINP_SCI_BASE_OF_INSTANCE(s) (((s) == 0U) ? (linp_u16)&SCI1BDH : (linp_u16)&SCI0BDH)")


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_G96_08(unittest.TestCase):
    """The part-header rule (docs/PORT-CONTRACT.md section 2.3) and ports/s12-sci/LITE.md section 5: a target build takes each SCI's base from the part header (&SCInBDH), and the link-map check stands in for the compile-time
    comparison the compiler cannot make. With the per-SCI copies of the adapter each copy's init took one constant base, so the map showed which SCI each copy
    reached (linp_s12l_sci<n>_port_init USES _SCInBD). With the shared adapter for two interfaces the SCI number is a run-time value: lite_port_init uses every
    enabled SCI's base (the map: USES _SCI1BD _SCI0BD), so the map no longer says which number selects which base, and the host suite compiles the other branch
    (LINP_TARGET_HOST). Expected: a target branch that gives SCI0 the base of SCI1 fails a check of the tree; actual: it passes every check but the suite (and
    the suite cannot see it). A host compile of the target branch against a stand-in header (the controls) shows it at once."""

    def test_control_the_target_bases_are_the_headers(self):
        os.makedirs(cm.WORK, exist_ok=True)
        import tempfile
        with tempfile.TemporaryDirectory(dir=cm.WORK) as d:
            for sel, rc, out in target_bases(ROOT, d):
                with self.subTest(scis=sel):
                    self.assertEqual(rc, 0, out)

    def test_control_the_stand_in_compile_sees_a_swap(self):
        os.makedirs(cm.WORK, exist_ok=True)
        import tempfile
        with tempfile.TemporaryDirectory(dir=cm.WORK) as d:
            cm.copy_tree(d)
            cm.edit(d, *SWAP)
            sub = os.path.join(d, "standin")
            os.makedirs(sub)
            res = dict((sel, rc) for sel, rc, _ in target_bases(d, sub))
            self.assertNotEqual(res[(1, 1, 0)], 0, "the swapped SCI0/SCI1 bases pass the stand-in compile")

    def test_a_swapped_target_base_fails_a_check(self):
        problems = cm.run_mutant([SWAP], cm.everything)
        self.assertTrue(problems, "a target branch that gives SCI0 the base of SCI1 (and SCI1 that of SCI0) passes manifest, layering, irq-model, counters, "
                                  "seam-link and portspec; the map check sees lite_port_init use both bases either way")


def shared_rules_kill(edits):
    """whether the shared adapter's own rules test (tests/ports/common/lite_two.py LiteTwoInterfacesRules, c/lite/lite_two_rules.c) fails on a copy of the adapter
    edited by `edits` [(old, new)], found first on its include path"""
    import io
    import tempfile
    import lite_two
    import seam_mutants as sm
    os.makedirs(sm.WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=sm.WORK) as d:
        with open(sm.ADAPTER_SRC, encoding="utf-8") as fh:
            text = fh.read()
        for old, new in edits:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        with open(os.path.join(d, sm.A), "w", encoding="utf-8") as fh:
            fh.write(text)
        real = lite_two.driver

        def first(*a, **k):
            r = dict(real(*a, **k))
            r["incs"] = [d] + list(r["incs"])
            return r
        lite_two.driver = first
        try:
            res = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(unittest.TestSuite([lite_two.LiteTwoInterfacesRules("test_rules")]))
        finally:
            lite_two.driver = real
    return bool(res.failures or res.errors)


@unittest.skipUnless(compilers(), "no C compiler found")
class RV_G96_09(unittest.TestCase):
    """LITE.md section 3 (and the shared adapter's own comment): lite_port_init refuses an SCI bound to the other interface, and an interface already bound to
    another SCI. The lite build's suite runs commanders whose inits never break either rule, so no class of it sees the refusals (seam_mutants.py:
    second_bind_allowed, rebind_to_another_sci and deinit_keeps_binding survive the two-commander classes); the adapter's own rules test
    (tests/ports/common/c/lite/lite_two_rules.c) kills the first and the third. Expected: an adapter that lets a bound interface take another SCI fails a test;
    actual: it passes both (the rules test re-inits interface 0 only on the SCI interface 1 holds, which the other rule refuses first). The old SCI's engine is
    then left running with no interface (its events dropped)."""

    REBIND = [(" ||\n        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)) || ((linp_lite_bound[ifc] != 0U) && (linp_lite_bound[ifc] != (linp_u8)(hw + 1U))))",
               " ||\n        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)))")]

    def test_control_the_rules_test_sees_a_second_bind(self):
        self.assertFalse(shared_rules_kill([]), "the rules test fails on the adapter as it is")
        self.assertTrue(shared_rules_kill([("        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)) || ", "        ")]))

    def test_an_interface_bound_to_another_sci_is_refused_by_a_test(self):
        self.assertTrue(shared_rules_kill(self.REBIND) or RV_G96_07.kills(self, "rebind_to_another_sci"),
                        "an adapter that lets interface 0, bound to SCI2, take SCI1 at its next init passes the rules test and every lite class")


if __name__ == "__main__":
    unittest.main()
