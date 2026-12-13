# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the review of port contract version 1 and its checks (defects RV-PK1-01 to RV-PK1-04). Each test states what the contract asks and fails
while the defect is present.

    python3 -I -m unittest discover -s tests/review/port-contract-v1 -p test_findings.py -v      (one: ... -k RV_PK1_01)

Scratch copies go under build/review-pk1-findings/ of this checkout; the real tree is never edited."""
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
WORK = os.path.join(ROOT, "build", "review-pk1-findings")


def scratch():
    os.makedirs(WORK, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=WORK)


def failures(problems):
    return [p for p in problems if not p.startswith("warning:")]


class RV_PK1_01(unittest.TestCase):
    """contract version 1, opening paragraph: a rule new in version 1 is a warning only "for that port, named in the rule's row"; K5 names s12x-xgate, s12-sci
    (both builds) and lpc55-flexcomm, and K4 says "a port written against version 1 gives none". The clock check keeps no list of the ports written before
    version 1, so any port, the S08PA or a new one, passes K5 with tolerance "not stated" (a warning) and passes K4 with a default clock of its own"""

    def test_a_port_not_named_in_k5_fails_with_no_tolerance_statement(self):
        import port_check_mutants as pcm
        import clock
        with scratch() as d:
            pcm.copy_tree(d)
            self.assertEqual(clock.check(pcm.port_of(d, "s08pa-sci")), [], "control")
            pcm.edit(d, "ports/s08pa-sci/MANIFEST.toml", 'tolerance = "DESIGN.md section 3.1"', 'tolerance = "not stated"')
            problems = clock.check(pcm.port_of(d, "s08pa-sci"))
            self.assertTrue(any(p.startswith("K5") for p in failures(problems)), "only warnings: %s" % problems)

    def test_a_port_not_named_in_k4_fails_with_a_default_clock(self):
        import port_check_mutants as pcm
        import clock
        with scratch() as d:
            pcm.copy_tree(d)
            pcm.edit(d, "ports/s08pa-sci/include/linp_s08pa_config.h",
                     '#ifndef LINP_BUS_HZ\n#error "LINP_BUS_HZ: define the bus clock in Hz',
                     '#ifndef LINP_BUS_HZ\n#define LINP_BUS_HZ 16000000UL\n#endif\n#if 0\n#error "LINP_BUS_HZ: define the bus clock in Hz')
            pcm.edit(d, "ports/s08pa-sci/MANIFEST.toml", 'default   = "none"', 'default   = "16000000UL"')
            problems = clock.check(pcm.port_of(d, "s08pa-sci"))
            self.assertTrue(any(p.startswith("K4") for p in failures(problems)), "a port outside K4's list keeps a default clock: %s" % problems)


class RV_PK1_02(unittest.TestCase):
    """contract K4: "A port written against version 1 gives none" (no default for the clock constant: a build without it stops). PORTING.md sends a new
    port to ports/template/, whose hardware layer still defines its clock unconditionally (TPORT_CLOCK_HZ 48000000UL), the silent default K4 rules out"""

    def test_the_template_gives_no_default_clock(self):
        with open(os.path.join(ROOT, "ports", "template", "tport_hal.h"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("TPORT_CLOCK_HZ", text, "the template names its clock TPORT_CLOCK_HZ")
        m = re.search(r"^\s*#\s*define\s+TPORT_CLOCK_HZ\s+\(?\s*\d.*$", text, re.M)
        self.assertIsNone(m, "the template defines %r: a new port copied from it has a default clock (expected: #ifndef TPORT_CLOCK_HZ / #error)"
                          % (m.group(0).strip() if m else ""))


class RV_PK1_03(unittest.TestCase):
    """contract K6 calls a crystal or ceramic resonator "the answer" where the internal clock cannot hold the tolerance. For the S08PA that choice is open:
    sync-field re-synchronisation of a responder is the other candidate, and the contract does not name it, so K6 reads as a decision that has not been made"""

    def test_k6_does_not_present_a_crystal_as_the_only_answer(self):
        with open(os.path.join(ROOT, "docs", "PORT-CONTRACT.md"), encoding="utf-8") as fh:
            row = next((l for l in fh if l.startswith("| K6 |")), "")
        self.assertTrue(row, "K6 row")
        self.assertTrue(re.search(r"synchroni[sz]", row, re.I) or "is the answer" not in row,
                        "K6 calls a crystal or resonator the answer and names no other: %s" % row[:200])


class RV_PK1_04(unittest.TestCase):
    """contract M6: a hand-kept vector list "is checked against [[isr]]". For a list that is not .json the check compares only the set of routine names, so
    a Markdown vector table that gives two routines each other's vectors passes; the row does not say that the pairing is checked for a .json list only"""

    def test_a_swapped_pair_in_the_markdown_vector_table_is_caught_or_declared(self):
        import port_check_mutants as pcm
        import manifest
        with open(os.path.join(ROOT, "docs", "PORT-CONTRACT.md"), encoding="utf-8") as fh:
            row = next((l for l in fh if l.startswith("| M6 |")), "")
        declared = re.search(r"pair(ing)?s? (is|are) (checked|compared) (only )?for a `?\.json`? list|not checked by a tool", row)
        with scratch() as d:
            pcm.copy_tree(d)
            p = os.path.join(d, "ports", "s12x-xgate", "INTEGRATION.md")
            with open(p, encoding="utf-8") as fh:
                t = fh.read()
            t = t.replace("| 0xD6 | `LINP_isr_sci0` |", "| 0xD6 | `LINP_isr_SWAP` |").replace("| 0xD4 | `LINP_isr_sci1` |", "| 0xD4 | `LINP_isr_sci0` |")
            t = t.replace("`LINP_isr_SWAP`", "`LINP_isr_sci1`")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(t)
            problems = manifest.check(pcm.port_of(d, "s12x-xgate"))
        self.assertTrue(any(x.startswith("M6") for x in problems) or declared,
                        "SCI0 and SCI1 swapped in the vector table: the check passes and M6 does not say the pairing is unchecked")


if __name__ == "__main__":
    unittest.main()
