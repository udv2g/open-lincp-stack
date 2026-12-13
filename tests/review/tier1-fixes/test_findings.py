# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The review of the Tier 1 fixes: one test per finding row RV-T1R-01 to -04. Each fails while its defect is present (row -05 concerns a reproducer kept with the review records).
python3 -I -m unittest discover -s tests/review/tier1-fixes -p test_findings.py        (a few minutes)"""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


def script(name, *args, cwd=ROOT):
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, name)] + list(args), cwd=cwd, capture_output=True, text=True)


class RV_T1R_01(unittest.TestCase):
    def test_the_skipped_periods_are_counted_as_the_comment_says(self):
        """linp_hal_tick_ack's comment: past the bound "the periods it skipped are merged ticks as well"; the engine's 16-bit lateness count sees 1 of 6"""
        r = script("repro_tick.py", "HEAD")
        self.assertIn("fix scenarios pass", r.stdout, r.stdout + r.stderr)
        line = [l for l in r.stdout.splitlines() if l.startswith("tr01_")]
        self.assertTrue(line and line[0].rstrip().endswith("PASS"), "RV-T1R-01 PRESENT:\n" + r.stdout)


class RV_T1R_02(unittest.TestCase):
    def test_the_exact_last_event_check_still_holds_for_a_node_that_reports_each_byte(self):
        """bench_pair.c idle_window_after (c): the lenient form is for a node that reports activity once per tick (a port's ring build); the lite core's seam
        driver model reports each byte at its end and meets the exact check (repro_idle_window.py TREE lite --exact passes), so it must still be held to it"""
        with open(os.path.join(ROOT, "tests", "bench", "bench_pair.c"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("if (!vb_is_external(HW1))", text, "RV-T1R-02 PRESENT: every external node, the lite core's seam model included, gets the lenient check")


class RV_T1R_03(unittest.TestCase):
    def test_a_lone_foreign_break_costs_the_commander_no_slot(self):
        """RV-LC-37's title: another node's break with no sync and no PID; the row's reproducer drops only the sync"""
        r = script("repro_lone_break.py")
        self.assertEqual(r.returncode, 0, "RV-T1R-03 PRESENT (RV-LC-37's titled case):\n" + r.stdout + r.stderr[-2000:])


class RV_T1R_04(unittest.TestCase):
    def test_the_break_character_count_is_bounded_above(self):
        """the LPC55 seeded survivor R15 (brk_char decremented): the suite's only check is brk_char >= 20, which the wrapped counter passes"""
        with open(os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm", "c", "port_bench_fc.c"), encoding="utf-8") as fh:
            text = fh.read()
        upper = re.search(r"brk_char\s*<=", text)
        self.assertIsNotNone(upper, "RV-T1R-04 PRESENT: no check bounds brk_char from above; repro_brk_char_count.py shows R15 passing the suite's check")



if __name__ == "__main__":
    unittest.main()
