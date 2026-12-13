# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the second line-by-line review of the public tree's changes: what a run's own record and logs show against what the pages that cite them
say. Each test fails while its finding is present; each control passes. Standard library only; nothing is built and the repository is never edited.

The dated correction lines of the records number that review's findings as XE-nn. The tests are numbered on their own: RV_XE_01 reproduces XE-06 (the
record index), RV_XE_02 XE-01 (the cycle count), RV_XE_03 XE-02 (the runs on a part), RV_XE_04 XE-03 (the lab's names) and RV_XE_05 XE-04 (the comment).

    python3 -I -m unittest discover -s tests/review/export-delta -p 'test_*.py' -v
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
RESULTS = os.path.join(ROOT, "tests", "results")
G96_SOAK = os.path.join("s12-sci", "2026-12-11-mc9s12g96-commander-soak")

# the pages that say what ran on a part; the index of the records is one of them
STATUS_PAGES = ("README.md", "ports/README.md", "docs/HARDWARE-MATRIX.md", "tests/results/README.md")
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def record_runs():
    """(port, run folder) for every record folder"""
    for port in sorted(os.listdir(RESULTS)):
        p = os.path.join(RESULTS, port)
        if os.path.isdir(p):
            for run in sorted(os.listdir(p)):
                if os.path.isfile(os.path.join(p, run, "RECORD.md")):
                    yield port, run


def index_missing(text, runs):
    return ["%s/%s" % r for r in runs if "%s/%s/" % r not in text]


class RV_XE_01(unittest.TestCase):
    """The index of the records (tests/results/README.md) lists every record folder of the tree."""

    def test_every_record_is_in_the_index(self):
        missing = index_missing(read("tests", "results", "README.md"), list(record_runs()))
        self.assertEqual(missing, [], "records the index does not list:\n" + "\n".join(missing))

    def test_control_a_missing_record_is_found(self):
        self.assertEqual(index_missing("| `a/b/` | x |", [("a", "b"), ("a", "c")]), ["a/c"])


def soak_block_cycles(text):
    """the go-to-sleep commands the block counts in its last read: the column `sleeps` reads `n/n`, one number per interface"""
    lines = text.splitlines()
    head = next(line for line in lines if line.startswith("t_s ")).split()
    last = [line for line in lines if re.match(r"\d", line)][-1].split()
    return max(int(x) for x in last[head.index("sleeps")].split("/"))


def stated_cycles(text):
    # the first number word of the clause that names the cycles, so that "four (three captured) sleep-and-wake cycles" reads as four
    return [NUMBERS[w.lower()] for w in re.findall(r"(?i)\b(one|two|three|four|five|six)\b[^,;.]*?sleep-and-wake\s+cycles", text)]


class RV_XE_02(unittest.TestCase):
    """The commander soak's record states as many sleep-and-wake cycles as its own block log counts."""

    def test_the_cycle_count_is_the_logs(self):
        logged = soak_block_cycles(read("tests", "results", G96_SOAK, "soak-blocks.log"))
        stated = stated_cycles(read("tests", "results", G96_SOAK, "RECORD.md").splitlines()[3])
        self.assertEqual(stated, [logged], "the title says %s cycles, the block log counts %d" % (stated, logged))

    def test_control_the_readers(self):
        self.assertEqual(soak_block_cycles("t_s gts_ok sleeps err0\n10.0 0/0 0/0 0\n20.0 2/2 2/2 0\n"), 2)
        self.assertEqual(stated_cycles("with three sleep-and-wake cycles"), [3])
        self.assertEqual(stated_cycles("with four (three captured) sleep-and-wake cycles"), [4])


def runs_on_the_part(port, part_word):
    return [run for p, run in record_runs() if p == port and part_word in run and "host" not in run and "cw6" not in run]


class RV_XE_03(unittest.TestCase):
    """A status page that counts the S08PA port's runs on a part ('run on a part twice', 'run twice on') counts as many as there are records of such
    runs, and names each of them."""

    def test_the_count_and_the_links(self):
        runs = runs_on_the_part("s08pa-sci", "class")
        problems = []
        for page in ("README.md", "ports/README.md", "docs/HARDWARE-MATRIX.md", "ports/s08pa-sci/README.md"):
            text = read(*page.split("/"))
            text = " ".join(line for line in text.splitlines() if "s08pa" in line.lower() or page.startswith("ports/s08pa"))
            if re.search(r"(?i)\brun (?:on a part twice|twice on)\b", text) and len(runs) != 2:
                problems.append("%s says twice; %d records" % (page, len(runs)))
            for run in runs:
                if run not in text:
                    problems.append("%s does not name %s" % (page, run))
        self.assertEqual(problems, [], "\n".join(problems))

    def test_control_there_are_runs_to_count(self):
        self.assertGreaterEqual(len(runs_on_the_part("s08pa-sci", "class")), 2)


# a machine of a bench, by the name the lab gives it (split so that this file does not match itself)
BENCH_NAME = re.compile(r"\bbench " + r"B\b|\bAC" + r"AC\b")


class RV_XE_04(unittest.TestCase):
    """The records name the boards and the benches by what they are, not by the lab's names for them."""

    def test_no_lab_names_in_the_records(self):
        hits = []
        for port, run in record_runs():
            for n, line in enumerate(read("tests", "results", port, run, "RECORD.md").splitlines(), 1):
                if BENCH_NAME.search(line):
                    hits.append("tests/results/%s/%s/RECORD.md:%d" % (port, run, n))
        self.assertEqual(hits, [], "lab names:\n" + "\n".join(hits))

    def test_control_the_pattern(self):
        self.assertTrue(BENCH_NAME.search("on bench " + "B's board"))
        self.assertIsNone(BENCH_NAME.search("a bench image on a bench bus"))


class RV_XE_05(unittest.TestCase):
    """The LPC55 HAL's comment on the tick catch-up does not say the periods skipped past the bound are all counted as merged ticks."""

    CLAIM = "the periods it skipped are merged ticks " + "as well"

    def test_the_comment(self):
        text = " ".join(read("ports", "lpc55-flexcomm", "src", "linp_hal_flexcomm.c").split())
        self.assertNotIn(self.CLAIM, text)

    def test_control_the_file_is_the_hal(self):
        self.assertIn("linp_hal_tick_ack", read("ports", "lpc55-flexcomm", "src", "linp_hal_flexcomm.c"))


if __name__ == "__main__":
    unittest.main()
