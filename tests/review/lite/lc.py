# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Helpers of the RV-L-nn reproducers (spec/lite-core.md).

A reproducer built on this module reads the spec and the sources, collects a list of findings (each a string that says what is
still wrong) and calls finish(): exit 1 with the findings while any is present, 0 when none is. A reproducer that cannot run
(a file or tool is missing) calls cannot_run(): exit 3. Standard library only; nothing is written.

Most of these defects are things the spec does not say. A reproducer for such a defect checks for the sentence that would
close it; the regular expression is deliberately loose (any wording that states the thing), and the fix text in the output says
what is expected. When the spec is fixed, the new text has to be re-read before the row is closed.
"""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def lite():
    return read("spec/lite-core.md")


def section(text, start, end=None):
    """The part of text from the heading line that starts with `start` up to the heading that starts with `end`."""
    i = text.index(start)
    j = text.index(end, i + 1) if end else len(text)
    return text[i:j]


def has(text, pat):
    return re.search(pat, text, re.I | re.S) is not None


def finish(findings, note=""):
    if note:
        print(note)
    if findings:
        for f in findings:
            print("DEFECT PRESENT: " + f)
        sys.exit(1)
    print("fixed")
    sys.exit(0)


def cannot_run(why):
    print("cannot run here: " + why)
    sys.exit(3)
