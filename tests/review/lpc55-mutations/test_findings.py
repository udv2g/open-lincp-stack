# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the findings of the LPC55 FLEXCOMM mutation review (rows RV-LPCM-NN of this review).

Each finding is a behaviour of ports/lpc55-flexcomm/ that the port's host suite cannot tell from a broken one: one or more seeded mutants (mutants.py) that change it survive.
A test here applies those mutants to a copy and runs the suite's own programs on it; it FAILS while every mutant of its row still survives (the gap is present) and passes once
the suite kills each of them. Default: tier 1 (every scenario of the port's own program and of bench_pair, both first-header modes, about 10 s a mutant). With LPCM_FULL=1 the
mutants that tier 1 lets through also go through tier 2 (fc_port_own.py and fc_port_tests.py, every class, about 10 minutes a mutant), which is how the review judged them.

    python3 -I -m unittest discover -s tests/review/lpc55-mutations -p test_findings.py                 # every row
    python3 -I -m unittest discover -s tests/review/lpc55-mutations -p test_findings.py -k RV_LPCM_02    # one row

The control (the unmutated copy passes tier 1) runs first, so a harness that always fails is no reproducer. Rows RV-LPCM-07 and -08 (the fix check) are not seeded mutants: class
Readings; each skips, by reason, in a tree without the code it is about."""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_mutants as RM  # noqa: E402
import mutants as MU  # noqa: E402
from support import compilers  # noqa: E402

BY_ID = {m["id"]: m for m in MU.SEEDED}
_SITES = tempfile.mkdtemp(prefix="lpcm-sites-")
BY_ID.update({m["id"]: m for m in RM.random_mutants(_SITES)[0]})
shutil.rmtree(_SITES, ignore_errors=True)

# row -> the surviving mutants that show it (mutants.py ids), and, where the behaviour exists only in another build choice, the suite class that runs that choice (tier 2 of that class
# alone replaces tier 1). RV-LPCM-01 (the raw kill rate against the floor) is reproduced by `run_mutants.py seeded` then `run_mutants.py floor`, about an hour: not here.
ROWS = {
    "RV_LPCM_02": dict(mutants=["S01", "S06"]),                                        # receive noise: FIFORD.RXNOISE -> NF -> the engine's nf counter is never driven
    "RV_LPCM_03": dict(mutants=["S23", "S24", "S25", "S26", "S27", "S28"]),            # switching off and on again: DEINIT's register effects, INIT's clear of stale flags
    "RV_LPCM_04": dict(mutants=["S11", "S12", "S14", "S15", "S51"]),                  # the break detector's and the echo watchdog's corner cases
    "RV_LPCM_05": dict(mutants=["S20"], only=["fc_port_own.FcOwnScenariosSoftwareTimedBreak"]),   # mode 1: the delimiter the HAL times is not measured
    "RV_LPCM_06": dict(mutants=["S42", "S49", "R04", "R10", "R27", "R29"]),           # the HAL's own counters and bounds: checks loose enough to pass a wrong value
}


def survives(work, m, full, only=()):
    h = RM.helper()
    d = os.path.join(work, m["id"])
    port, sim = RM.fresh_copy(d)
    RM.apply(port, sim, m)
    os.makedirs(os.path.join(d, "tmp2"), exist_ok=True)
    if only:
        return not RM.tier2(port, sim, os.path.join(d, "tmp2"), failfast=True, only=only)[0]
    exes = {"own": RM.build(d, port, sim, "own"), "bench_pair.c": RM.build(d, port, sim, "bench_pair.c")}
    if RM.tier1(h, exes)[0]:
        return False
    if full:
        return not RM.tier2(port, sim, os.path.join(d, "tmp2"))[0]
    return True


@unittest.skipUnless(compilers(), "no C compiler found")
class Findings(unittest.TestCase):
    work = None

    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.mkdtemp(prefix="lpcm-repro-")
        h = RM.helper()
        port, sim, exes = RM.control_exes(cls.work)
        cls.control_failed = RM.tier1(h, exes)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def row(self, name):
        self.assertFalse(self.control_failed[0], "the unmutated copy fails tier 1 (%s): the harness is broken" % self.control_failed[1])
        full = os.environ.get("LPCM_FULL") == "1"
        row = ROWS[name]
        alive = [i for i in row["mutants"] if survives(self.work, BY_ID[i], full, row.get("only", ()))]
        self.assertEqual(alive, [], "%s PRESENT: the suite does not catch %s" % (name, "; ".join("%s (%s)" % (i, BY_ID[i]["name"]) for i in alive)))

    def test_control_of_the_only_class(self):
        """the class a row runs alone passes on the unmutated copy (so its row's failure is the mutant's)"""
        port, sim = RM.fresh_copy(os.path.join(self.work, "ctl_only"))
        os.makedirs(os.path.join(self.work, "ctl_only", "tmp2"), exist_ok=True)
        for name, row in ROWS.items():
            if row.get("only"):
                bad, what, out, _ = RM.tier2(port, sim, os.path.join(self.work, "ctl_only", "tmp2"), failfast=True, only=row["only"])
                self.assertFalse(bad, "%s: the unmutated copy fails %s" % (name, what))


# ---- rows that are not seeded mutants -------------------------------------------------------------------------------------------------------------
FC_C = os.path.join(RM.FC, "c")
XG_C = os.path.join(RM.ROOT, "tests", "ports", "s12x-xgate", "c")
HELD_AT_INIT = "a_line_held_dominant_at_init_is_no_break_event"
READING_2 = "    sim_config()->rxbrk_at_enable = 2U;\n"
AT_ONCE = "    CHECK((sim_fc_peek(HW1, LINP_FC_STAT) & LINP_STAT_RXBRK) != 0UL);          /* (this reading: the detector reads 'in break' at once) */\n"


class Readings(unittest.TestCase):
    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_RV_LPCM_07(self):
        """DESIGN.md 5.8 'a line held dominant at INIT is not a break event' under the reading where the receiver's break detector counts from the enable (sim_config_t.rxbrk_at_enable = 1):
        the port's own scenario run under that reading instead of reading 2. FAILS while the port reports a break there; passes once it does not, or once the part is shown not to read so
        (then the row closes by the bench, not by this test)."""
        with open(os.path.join(FC_C, "port_bench_fc.c"), encoding="utf-8") as fh:
            text = fh.read()
        if HELD_AT_INIT not in text or text.count(READING_2) != 1 or text.count(AT_ONCE) != 1:
            self.skipTest("the scenario %s (with reading 2 set in it) is not in this tree" % HELD_AT_INIT)
        work = tempfile.mkdtemp(prefix="lpcm-r1-")
        try:
            shutil.copytree(FC_C, os.path.join(work, "lpc55-flexcomm", "c"))        # the program includes ../../s12x-xgate/c/port_bench.c: the copy keeps that layout
            shutil.copytree(XG_C, os.path.join(work, "s12x-xgate", "c"))
            src = os.path.join(work, "lpc55-flexcomm", "c", "port_bench_fc_reading1.c")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(text.replace(READING_2, "    sim_config()->rxbrk_at_enable = 1U;\n").replace(AT_ONCE, ""))
            exe = RM.fc_build.build(compilers()[0], os.path.join(work, "b"), RM.FM.PAIR, src)
            h = RM.helper()
            for mode in ("lost", "processed"):
                bad, out = h.exec(exe, HELD_AT_INIT, (), mode, dict(h.scenario_env(HELD_AT_INIT)))
                self.assertFalse(bad, "RV-LPCM-07 PRESENT (%s): %s" % (mode, " | ".join(l.strip() for l in out.splitlines() if "FAIL" in l or "breaks at INIT" in l)))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_RV_LPCM_08(self):
        """every function the models' header declares says what it does (sim.h: the comment of sim_fc_last_delimiter_ns stands on another declaration's line)"""
        with open(os.path.join(RM.FC, "sim", "sim.h"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        decl = [l for l in lines if l.startswith("vb_time_t sim_fc_last_delimiter_ns(")]
        if not decl:
            self.skipTest("sim_fc_last_delimiter_ns is not in this tree")
        self.assertIn("/*", decl[0], "RV-LPCM-08 PRESENT: %s has no comment" % decl[0].strip())
        self.assertFalse([l for l in lines if l.count("/*") > 1 and "sim_ctimer_flag_reasserts" in l], "RV-LPCM-08 PRESENT: two comments on the line of sim_ctimer_flag_reasserts")


def _make(name):
    def t(self):
        self.row(name)
    t.__name__ = "test_" + name
    return t


for _n in ROWS:
    setattr(Findings, "test_" + _n, _make(_n))

if __name__ == "__main__":
    unittest.main()
