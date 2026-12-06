# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the second review of the shared port code (defect RV-PC2-03; RV-PC2-01, -02 and -04 need files that are not published and have no
reproducer here) and the replacement reproducer of
RV-PC-08. Each RV_PC2 test states what the contract or the design asks and fails while the defect is present.

    python3 -I -m unittest discover -s tests/review/ports-common-2 -p test_findings.py -v      (one: ... -k RV_PC2_03)

Scratch copies go under
build/review-pc2-findings/ of this checkout; the real tree is never edited."""
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
WORK = os.path.join(ROOT, "build", "review-pc2-findings")

class RV_PC2_03(unittest.TestCase):
    """contract M8 for a lite port: an [external] include is allowed "only under an #if"; the check counts a header's include guard as that #if, so an
    unconditional include of an external file in a shipped header passes: here the S08PA's host register model (linp_host_s08pa.h, declared external "included only
    under LINP_TARGET_HOST; never part of a firmware build"), which a target build would then need"""

    def test_an_external_include_under_only_the_guard_is_caught(self):
        import port_check_mutants as pcm
        import manifest
        os.makedirs(WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            pcm.copy_tree(d)
            self.assertEqual(manifest.check(pcm.port_of(d, "s08pa-sci")), [], "control")
            pcm.edit(d, "ports/s08pa-sci/include/linp_hal.h", "#define LINP_HAL_H\n", '#define LINP_HAL_H\n#include "linp_host_s08pa.h"\n')
            problems = manifest.check(pcm.port_of(d, "s08pa-sci"))
            self.assertTrue(any(p.startswith("M8") and "linp_host_s08pa.h" in p for p in problems), problems)


@unittest.skipUnless(shutil.which("cc") or shutil.which("gcc") or shutil.which("clang"), "no C compiler")
class Check_RV_PC_08(unittest.TestCase):
    """replaces tests/review/ports-common RV_PC_08, whose mutant (the LPC55 portspec's declaration removed) no longer makes an undeclared port: the LPC55
    manifest is schema 2. A schema-1 copy of the LPC55 port with no declaration in its manifest or portspec must fail I2; the test fails while I2 accepts
    it"""

    def test_a_schema1_port_without_a_declared_model_fails_i2(self):
        import portspec
        import irq_model
        os.makedirs(WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            for sub in (("ports",), ("tests", "ports"), ("tests", "stubs"), ("lite", "include")):
                s = os.path.join(ROOT, *sub)
                if os.path.isdir(s):
                    shutil.copytree(s, os.path.join(d, *sub), ignore=shutil.ignore_patterns("__pycache__"))
            man = os.path.join(d, "ports", "lpc55-flexcomm", "MANIFEST.toml")
            with open(man) as fh:
                t = fh.read()
            t = re.sub(r"(?m)^schema = 2$", "schema = 1", t)
            t = re.sub(r'(?m)^interrupt_model = "[A-Z_]+"\n', "", t)
            with open(man, "w") as fh:
                fh.write(t)
            ps = os.path.join(d, "tests", "ports", "lpc55-flexcomm", "portspec.toml")
            with open(ps) as fh:
                t = fh.read()
            with open(ps, "w") as fh:
                fh.write(re.sub(r'(?m)^interrupt_model_declared = "[A-Z_]+"\n', "", t))
            problems = irq_model.check(portspec.Port("lpc55-flexcomm", root=d))
            self.assertTrue(any(p.startswith("I2") for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
