# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the grade-steps review's findings (RV-MCR-NN; RV-MCR-02 needs files that are not published and has no reproducer here). Each test fails while its finding is present.

    GRADE_TREE=<another checkout of the repository> python3 -I -m unittest discover -s tests/review/grade-steps -p test_findings.py -k RV_MCR_NN

GRADE_TREE defaults to this checkout. A test skips, with its reason, when the tree lacks what it checks (for example an older revision).
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.abspath(os.environ.get("GRADE_TREE", os.path.join(HERE, "..", "..", "..")))
G96_RUNNER = os.path.join(TREE, "tests/ports/s12-sci/sci_lite_mutants.py")
S08_TOML = os.path.join(TREE, "tests/ports/s08pa-sci/mutants.toml")


def g96_runner():
    spec = importlib.util.spec_from_file_location("sci_lite_mutants", G96_RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)               # puts the suite's folders on sys.path, in the runner's order
    return mod


@unittest.skipUnless(os.path.isfile(G96_RUNNER), "the tree has no S12 SCI lite mutation runner")
class RV_MCR_01(unittest.TestCase):
    """The lite build names its bus clock (no default), but the tick's TCNT count keeps a default that is right only for TCNT at 24 MHz: a
    build that names another bus clock builds, with a 500 us tick that is not 500 us. Expected: the build stops, or the count follows, when LINP_BUS_HZ is
    not 24 MHz and LINP_TCNT_PER_TICK is not named."""

    def test_a_build_at_16_mhz_does_not_keep_the_24_mhz_tick(self):
        g96_runner()
        import portspec
        port = portspec.Port("s12-sci", root=TREE, spec=os.path.join(TREE, "tests/ports/s12-sci/portspec-lite.toml"))
        try:
            m = port.macros("linp_hal_s12l.c", extra=["LINP_BUS_HZ=16000000UL"], undef=["LINP_BUS_HZ"])
        except RuntimeError as exc:
            self.assertIn("LINP_TCNT_PER_TICK", str(exc))
            return
        self.assertEqual(m.get("LINP_BUS_HZ"), "16000000UL")
        self.assertNotEqual(portspec.resolve(m, "LINP_TCNT_PER_TICK").replace("(", "").replace(")", ""), "12000U",
                            "LINP_BUS_HZ 16 MHz builds with 12000 TCNT counts a tick (750 us with TCNT at the bus clock)")


@unittest.skipUnless(os.path.isfile(G96_RUNNER), "the tree has no S12 SCI lite mutation runner")
class RV_MCR_03(unittest.TestCase):
    """The lite suite does not see three seam behaviours of the shared adapter: lite_port_ignore's result (R24: 0 on success, lite_seam.h), init's refusal of
    a rate other than 19200 bit/s (H07, contract S6), and LITE_ID_NONE as the id of the events that name no frame (R26, R27: lite_seam.h). H07, R26 and R27 are
    discarded by the catalogue's run for a warning only (an unused parameter; `&&` within `||`); built without it (g96_discard_variants.toml) they survive.
    Each fails the suite's own rules test once the gap is closed. R12 (also discarded for a warning only) is a control: built without the warning (R12v) the
    suite already kills it."""

    def rules_on(self, mid):
        run = g96_runner()
        cat = {m["id"]: m for m in run.load()["mutant"]}
        with open(os.path.join(HERE, "g96_discard_variants.toml"), "rb") as fh:
            cat.update({m["id"]: m for m in tomllib.load(fh)["mutant"]})
        os.makedirs(run.WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=run.WORK) as d:
            src = run.scratch(d)
            if mid != "control":
                run.apply(src, cat[mid])
            return run.run_tests(src, [("rules", "test_rules")])[0]

    def test_control_passes(self):
        self.assertFalse(self.rules_on("control")[2])

    def test_ignore_result_R24(self):
        self.assertTrue(self.rules_on("R24")[2], "the rules test passes with lite_port_ignore's result inverted")

    def test_event_ids_R26(self):
        self.assertTrue(self.rules_on("R26v")[2], "the rules test passes with BREAK_OK and SYNC_OK given the engine's id")

    def test_event_ids_R27(self):
        self.assertTrue(self.rules_on("R27v")[2], "the rules test passes with SYNC_OK and PID_ERROR given the engine's id")

    def test_control_R12_is_already_killed(self):
        self.assertTrue(self.rules_on("R12v")[2], "the rules test passes with init's interface and SCI refusals joined by &&")

    def test_init_rate_H07(self):
        self.assertTrue(self.rules_on("H07v")[2], "the rules test passes with init accepting any rate")


@unittest.skipUnless(os.path.isfile(S08_TOML), "the tree has no S08PA mutation catalogue")
class RV_MCR_04(unittest.TestCase):
    """The S08PA catalogue names port cases that do not exist (renamed): every `port case NAME` it names (caught_by, triage) is a case of c/port_tests.c."""

    def test_named_cases_exist(self):
        with open(os.path.join(TREE, "tests/ports/s08pa-sci/c/port_tests.c"), encoding="utf-8") as fh:
            cases = set(re.findall(r'\{ "([a-z0-9_]+)", t_', fh.read()))
        with open(S08_TOML, "rb") as fh:
            cat = tomllib.load(fh)["mutant"]
        missing = set()
        for m in cat:
            named = m.get("caught_by", [])
            text = " ".join(named if isinstance(named, list) else [named]) + " " + m.get("triage", "")
            for n in re.findall(r"port cases? ([a-z0-9_*]+)", text):
                if not any(re.fullmatch(n.replace("*", ".*"), c) for c in cases):
                    missing.add("%s: %s" % (m["id"], n))
        self.assertEqual(sorted(missing), [], "named cases that c/port_tests.c does not have")


if __name__ == "__main__":
    unittest.main()
