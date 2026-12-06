# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the line-by-line review of the public tree's changes since the previous public version. Each test fails while its finding is present; each
control passes. Standard library only; nothing is built and the repository is never edited.

    python3 -I -m unittest discover -s tests/review/export-delta -p test_findings.py -v
"""
import hashlib
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
RESULTS = os.path.join(ROOT, "tests", "results")
# the public tree: everything but the vendored core, the working copy's tool folders and build output
SKIP_TOP = {"upstream", "internal", ".claude", ".git", "build"}
TEXT_EXT = {".c", ".h", ".inc", ".py", ".toml", ".md", ".sh", ".ld", ".ldf", ".txt", ".json", ".yml"}


def public_text_files():
    for top in sorted(os.listdir(ROOT)):
        if top in SKIP_TOP:
            continue
        p = os.path.join(ROOT, top)
        if os.path.isfile(p):
            if os.path.splitext(top)[1] in TEXT_EXT:
                yield top
            continue
        for d, dirs, files in os.walk(p):
            dirs[:] = sorted(x for x in dirs if x not in ("__pycache__",))
            for f in sorted(files):
                if os.path.splitext(f)[1] in TEXT_EXT:
                    rel = os.path.relpath(os.path.join(d, f), ROOT)
                    if rel.startswith(os.path.join("tests", "review", "export-delta")):
                        continue
                    yield rel


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as fh:
        return fh.read()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# a ruling of the project's working process, by its number (the letters are split so that this file does not match itself)
RULING_ID = re.compile(r"(?<![A-Za-z0-9-])" + "R" + r"U-\d+\b")


class RV_XD_01(unittest.TestCase):
    """Public comments and docstrings cite a ruling of the project's working process by its internal number (for example the part-header rule), which a
    reader of the public tree cannot look up. The rule itself is public (docs/PORT-CONTRACT.md and the ports' DESIGN.md say it); the number is not."""

    def test_no_ruling_number_in_public_text(self):
        hits = ["%s:%d" % (rel, n) for rel in public_text_files() for n, line in enumerate(read(rel).splitlines(), 1) if RULING_ID.search(line)]
        self.assertEqual(hits, [], "ruling numbers in public text:\n" + "\n".join(hits))

    def test_control_the_pattern_finds_one(self):
        self.assertTrue(RULING_ID.search("the part header (its linp_hal.h, " + "R" + "U-58)"))
        self.assertIsNone(RULING_ID.search("RV-HRR-02 and LP-RU-1"))


# "anyone with the published tree can check them with `sha256sum -c sources.sha256` from its root"
CHECK_CLAIM = re.compile(r"(?is)published\s+tree\s+can\s+check.{0,80}?sha256sum\s+-c\s+sources\.sha256")


def sources_mismatch(record_dir):
    """the lines of a record's sources.sha256 that the public tree does not reproduce: (path, 'missing' | 'differs')"""
    out = []
    for line in read(os.path.join(os.path.relpath(record_dir, ROOT), "sources.sha256")).splitlines():
        m = re.match(r"([0-9a-f]{64})  (\S.*)$", line)
        if not m:
            continue
        p = os.path.join(ROOT, m.group(2))
        if not os.path.isfile(p):
            out.append((m.group(2), "missing"))
        elif sha256(p) != m.group(1):
            out.append((m.group(2), "differs"))
    return out


def records_with_sources():
    recs = []
    for port in sorted(os.listdir(RESULTS)):
        pdir = os.path.join(RESULTS, port)
        if not os.path.isdir(pdir):
            continue
        for run in sorted(os.listdir(pdir)):
            d = os.path.join(pdir, run)
            if os.path.isfile(os.path.join(d, "RECORD.md")) and os.path.isfile(os.path.join(d, "sources.sha256")):
                recs.append(d)
    return recs


def claiming_records():
    return [d for d in records_with_sources() if CHECK_CLAIM.search(read(os.path.relpath(os.path.join(d, "RECORD.md"), ROOT)))]


class RV_XD_02(unittest.TestCase):
    """Build records say that anyone with the published tree can check their sources.sha256 with `sha256sum -c` from its root. In a public tree that is
    exported after later changes the check fails: files the build used have changed since, or have moved (the shared engine left ports/s12x-xgate/). The claim
    holds only for the tree of the build's own revision, which the public history does not contain."""

    def test_every_claimed_check_holds_in_this_tree(self):
        bad = {}
        for d in claiming_records():
            mm = sources_mismatch(d)
            if mm:
                bad[os.path.relpath(d, ROOT)] = "%d files (%s)" % (len(mm), ", ".join("%s %s" % x for x in mm[:3]) + (", ..." if len(mm) > 3 else ""))
        self.assertEqual(bad, {}, "records whose sha256sum -c claim fails in this tree:\n" + "\n".join("%s: %s" % kv for kv in sorted(bad.items())))

    def test_control_the_claim_is_found(self):
        self.assertTrue(CHECK_CLAIM.search("anyone with the published tree can check them with\n  `sha256sum -c sources.sha256` from its root"))
        # Since the 2026-12-04 lite build's record took the narrowed form of the other build records, no record makes the claim; the control is that the
        # scan reads the records that have a sources.sha256, and finds the claim in one of them when it is put back.
        recs = records_with_sources()
        self.assertTrue(recs, "no record has a sources.sha256 (the test would pass for the wrong reason)")
        narrowed = re.compile(r"(?s)The list identifies the files as they were\s+at that build; files changed since then fail `sha256sum -c sources\.sha256`, run from the repository root, in a later tree\.")
        back = [d for d in recs if narrowed.search(read(os.path.relpath(os.path.join(d, "RECORD.md"), ROOT)))]
        self.assertTrue(back, "no record has the narrowed sentence to put the claim back into")
        text = narrowed.sub("anyone with the published tree can check them with\n  `sha256sum -c sources.sha256` from its root.", read(os.path.relpath(os.path.join(back[0], "RECORD.md"), ROOT)))
        self.assertTrue(CHECK_CLAIM.search(text))


def find_source(name):
    """the one file of that name under ports/ (the mutant catalogues name a source by its base name)"""
    hits = []
    for d, dirs, files in os.walk(os.path.join(ROOT, "ports")):
        if name in files:
            hits.append(os.path.join(d, name))
    return hits[0] if len(hits) == 1 else None


class RV_XD_03(unittest.TestCase):
    """tests/review/grade-steps/g96_discard_variants.toml anchors R29v by line number (`line = 397`), and the shared lite adapter has moved since: the line
    no longer holds the text the edit expects, so the variant cannot be applied to the published tree."""

    def test_every_line_anchor_holds(self):
        import tomllib
        with open(os.path.join(ROOT, "tests", "review", "grade-steps", "g96_discard_variants.toml"), "rb") as fh:
            cat = tomllib.load(fh)
        bad = []
        for m in cat.get("mutant", []):
            for e in m.get("edit", []):
                if "line" not in e:
                    continue
                src = find_source(e["file"])
                lines = read(os.path.relpath(src, ROOT)).split("\n") if src else []
                if not src or e["line"] > len(lines) or lines[e["line"] - 1] != e["old"]:
                    bad.append("%s: %s line %d" % (m["id"], e["file"], e["line"]))
        self.assertEqual(bad, [], "line anchors that do not hold:\n" + "\n".join(bad))

    def test_control_the_adapter_is_found(self):
        self.assertIsNotNone(find_source("linp_adapt_lite.c"))


# a review record or plan cited by its document name (of the form EXAMPLE-REVIEW-2026-11 or EXAMPLE-REVIEW-PLAN)
RECORD_NAME = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-REVIEW(?:-PLAN|-\d{4}-\d{2})\b")


class RV_XD_04(unittest.TestCase):
    """Public files cite review records and plans by name that are not in the public tree, so a reader cannot follow the citation (a check for
    file names that is told the extension does not see a name written without it)."""

    def test_every_cited_record_is_in_the_tree(self):
        names = set()
        for rel in public_text_files():
            names.add(os.path.splitext(os.path.basename(rel))[0])
        missing = {}
        for rel in public_text_files():
            for n, line in enumerate(read(rel).splitlines(), 1):
                for m in RECORD_NAME.finditer(line):
                    if m.group(0) not in names:
                        missing.setdefault(m.group(0), []).append("%s:%d" % (rel, n))
        self.assertEqual(missing, {}, "cited records not in the public tree:\n" +
                         "\n".join("%s (%d places, first %s)" % (k, len(v), v[0]) for k, v in sorted(missing.items())))

    def test_control_the_pattern(self):
        self.assertTrue(RECORD_NAME.search("the review record EXAMPLE-REVIEW-2026-11, section 5"))
        self.assertTrue(RECORD_NAME.search("EXAMPLE-REVIEW-PLAN section 2"))
        self.assertIsNone(RECORD_NAME.search("RV-LC-01 and docs/reviews/DEFECTS.md"))


# wording that points a public reader at the maintainers' private tree, tools or rules
# (the words are joined from pieces so that this file does not carry them as text)
_IN, _UN = "inter" + "nal", "unpub" + "lished"
PRIVATE_WORDS = re.compile(r"(?i)\b" + _IN + r" (?:tree|tests?|records?|history|commit|suites?|evidence)\b|\b" + _UN + r" (?:tree|one)\b|"
                           + "STANDING" + "-RULES" + r"|\bops/" + r"verdicts\b|\bcam" + r"paign(?:'s)? (?:plan|rules)\b|\bthe " + _IN + " and public suites\\b")


class RV_XD_05(unittest.TestCase):
    """New public text refers to the maintainers' private tree, records, rules, plans and result folders, which a reader of the public tree cannot
    see."""

    def test_no_private_process_wording(self):
        hits = ["%s:%d" % (rel, n) for rel in public_text_files() for n, line in enumerate(read(rel).splitlines(), 1) if PRIVATE_WORDS.search(line)]
        self.assertEqual(hits, [], "private process wording in public text:\n" + "\n".join(hits))

    def test_control_the_pattern(self):
        self.assertTrue(PRIVATE_WORDS.search("are reproduced with the " + _IN + " tree"))
        self.assertIsNone(PRIVATE_WORDS.search("the internal pull-up of the RxD pin"))


if __name__ == "__main__":
    unittest.main()
