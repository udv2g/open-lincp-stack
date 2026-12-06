# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducer of the G96 lite checklist review's public finding (RV-GCR-03; RV-GCR-01 and -02 concern files that are not published and have no reproducer here).
The test fails while its finding is present.

    REVIEW_TREE=<a checkout> python3 -I -m unittest discover -s tests/review/g96-checklist -p test_findings.py

REVIEW_TREE defaults to this checkout.
"""
import ast
import glob
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.abspath(os.environ.get("REVIEW_TREE", os.path.join(HERE, "..", "..", "..")))


def status_gaps(path):
    """STATUS_GAPS of tests/test_results_records.py, read without importing the module"""
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "STATUS_GAPS" for t in node.targets):
            return ast.literal_eval(node.value)
    return None


class RV_GCR_03(unittest.TestCase):
    """The s12-sci entry of STATUS_GAPS gives as its reason that a build record of the G96 lite build is planned, while that record is published."""

    def test_the_gap_reason_matches_the_records(self):
        path = os.path.join(TREE, "tests", "test_results_records.py")
        if not os.path.isfile(path):
            self.skipTest("the tree has no tests/test_results_records.py")
        gaps = status_gaps(path)
        if not gaps or "s12-sci" not in gaps:
            self.skipTest("s12-sci is not a listed gap in this tree")
        records = glob.glob(os.path.join(TREE, "tests", "results", "s12-sci", "*-mc9s12g96-cw52-lite", "RECORD.md"))
        if not records:
            self.skipTest("no lite build record in this tree: the reason still holds")
        self.assertNotIn("is planned", gaps["s12-sci"],
                         "the reason says the lite build record is planned, but %s exists" % os.path.relpath(records[0], TREE))


if __name__ == "__main__":
    unittest.main()
