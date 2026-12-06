# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""tests/results/: the records of validation runs (format in tests/results/README.md).
  * every record directory has RECORD.md with the sections the format requires, a Verdict line, and a SHA256SUMS that matches every other file in it;
  * the XET256 soak and sleep/wake record of the XGATE port: its decoder reproduces, from the shipped captures, the figures RECORD.md quotes, and its shipped
    decode and check logs are what the commands print today (so a record cannot drift from its data);
  * every port gives one status: the status words (tested, builds, host-simulated) of its README's status paragraph, of its row in ports/README.md and of its
    row in docs/HARDWARE-MATRIX.md are the same, and each word of the README is followed by a link to a record of that port under tests/results/. A port that
    does not meet it yet is named in STATUS_GAPS with the reason; the list must be exactly the ports that fail, so a gap that closes is taken off it;
  * every status statement that says a port works on a part (**tested**, or ran on a part, a board or a named chip), in the top README's status table, in
    ports/README.md, in docs/HARDWARE-MATRIX.md or in a port's README, names a record under tests/results/ of a run on a part. This one has no list of exceptions."""
import glob
import hashlib
import os
import re
import subprocess
import sys
import unittest

import support
from support import ROOT, read

RESULTS = os.path.join(ROOT, "tests", "results")
RECORDS = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(RESULTS, "*", "*", "RECORD.md")))
XET256 = os.path.join(RESULTS, "s12x-xgate", "2026-10-20-xet256")
SECTIONS = ("## What was run", "## Target", "## Tool versions", "## Commands", "## Results", "## Images and sizes", "## Deviations and open points")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_in(directory, *cmd):
    return subprocess.run(list(cmd), cwd=directory, capture_output=True, text=True)


class RecordFormat(unittest.TestCase):
    def test_there_is_a_record(self):
        self.assertTrue(RECORDS, "tests/results/ holds no record")

    def test_every_record_has_its_sections_and_a_verdict(self):
        for d in RECORDS:
            text = read(os.path.join(d, "RECORD.md"))
            self.assertRegex(text, r"(?m)^Verdict: (PASS|FAIL)\b", d)
            for section in SECTIONS:
                self.assertIn(section, text, "%s lacks '%s'" % (d, section))

    def test_every_record_checksums_hold(self):
        for d in RECORDS:
            sums = read(os.path.join(d, "SHA256SUMS")).splitlines()
            listed = {}
            for line in sums:
                m = re.match(r"([0-9a-f]{64})  (\S+)$", line)
                self.assertTrue(m, "%s: bad SHA256SUMS line %r" % (d, line))
                listed[m.group(2)] = m.group(1)
            files = sorted(f for f in os.listdir(d) if f != "SHA256SUMS" and os.path.isfile(os.path.join(d, f)))
            self.assertEqual(sorted(listed), files, "%s: SHA256SUMS does not list exactly the other files" % d)
            for name, digest in listed.items():
                self.assertEqual(sha256(os.path.join(d, name)), digest, "%s/%s changed" % (d, name))


# ---- one status per port, linked to its records ----
PORTS_README = os.path.join(ROOT, "ports", "README.md")
MATRIX = os.path.join(ROOT, "docs", "HARDWARE-MATRIX.md")
TOP_README = os.path.join(ROOT, "README.md")
WORDS = {"tested": "tested", "builds": "builds", "built": "builds", "host-simulated": "host-simulated"}
BOLD = re.compile(r"(not yet |not |nor )?\*\*([A-Za-z-]+)\*\*")
LINK = re.compile(r"\]\(((?:\.\./)*tests/results/([^/)]+)/([^/)]+)/?(?:RECORD\.md)?)\)")
# ports whose three statements do not yet agree, or whose README claims a word without a record: the reason, and what would close it
STATUS_GAPS = {
    "common": "the shared skeleton has a README status (built, host-simulated) and a ports/README.md row but no matrix row and no record of its own; its builds are "
              "the ports' builds",
    "lpc55-flexcomm": "README: builds and host-simulated with no link to a record per word (the target build records exist under tests/results/lpc55-flexcomm/)",
    "s12x-xgate": "tested is linked to its record; builds and host-simulated have no record of their own, and docs/HARDWARE-MATRIX.md names tested only",
}


def status_words(text):
    """the status words a statement claims: bold words that name a status, not those negated (\"not yet **builds**\")"""
    out = set()
    for m in BOLD.finditer(text):
        w = WORDS.get(m.group(2).lower())
        if w and not m.group(1):
            out.add(w)
    return out


def readme_status(port):
    """the README's status paragraph: from the line that opens with **Status to the next blank line"""
    path = os.path.join(ROOT, "ports", port, "README.md")
    if not os.path.isfile(path):
        return None
    lines = read(path).splitlines()
    for i, line in enumerate(lines):
        if line.startswith("**Status"):
            para = []
            for l2 in lines[i:]:
                if not l2.strip():
                    break
                para.append(l2)
            text = " ".join(para)
            text = re.sub(r"\*\*Status:\s*([^*]+)\*\*",
                          lambda m: ", ".join("**%s**" % w.strip(" .") for w in re.split(r",\s*|\s+and\s+", m.group(1)) if w.strip(" .")), text)
            return text.replace("**Status.**", "")
    return None


def table_row(path, key):
    for line in read(path).splitlines():
        if line.startswith("|") and key in line:
            return line
    return None


def port_status_problems(port):
    """what keeps a port from giving one status linked to its records (empty: none)"""
    problems = []
    para = readme_status(port)
    if para is None:
        return ["no status paragraph in ports/%s/README.md" % port]
    words = status_words(para)
    if not words:
        problems.append("the README's status paragraph names no status word")
    row = table_row(PORTS_README, "| `%s/` |" % port)
    if row is None:
        problems.append("no row in ports/README.md")
    elif status_words(row.split("|")[3]) != words:
        problems.append("ports/README.md says %s, the README %s" % (sorted(status_words(row.split("|")[3])), sorted(words)))
    mrow = table_row(MATRIX, "`ports/%s`" % port)
    if mrow is None:
        problems.append("no row in docs/HARDWARE-MATRIX.md")
    else:
        cell = mrow.split("`ports/%s`" % port, 1)[1]
        if status_words(cell) != words:
            problems.append("docs/HARDWARE-MATRIX.md says %s, the README %s" % (sorted(status_words(cell)), sorted(words)))
    # each claimed word: a link to an existing record of this port before the next status word
    marks = [(m.start(), WORDS.get(m.group(2).lower())) for m in BOLD.finditer(para) if WORDS.get(m.group(2).lower()) and not m.group(1)]
    for k, (pos, w) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(para)
        ok = False
        for lm in LINK.finditer(para[pos:end]):
            if lm.group(2) == port and os.path.isfile(os.path.join(RESULTS, port, lm.group(3), "RECORD.md")):
                ok = True
        if not ok:
            problems.append("the README's '%s' is not followed by a link to a record under tests/results/%s/" % (w, port))
    return problems


class OneStatusPerPort(unittest.TestCase):
    def ports(self):
        return sorted(d for d in os.listdir(os.path.join(ROOT, "ports")) if readme_status(d) is not None)

    def test_every_port_gives_one_status_linked_to_a_record(self):
        failing = {}
        for port in self.ports():
            problems = port_status_problems(port)
            if problems:
                failing[port] = problems
        self.assertEqual(sorted(failing), sorted(STATUS_GAPS),
                         "ports that do not give one linked status, against the list of known gaps:\n%s" %
                         "\n".join("%s: %s" % (p, "; ".join(v)) for p, v in sorted(failing.items())))

    def test_the_check_can_fail(self):
        """the parts of the check on made-up statements"""
        self.assertEqual(status_words("**builds**, **host-simulated**; not yet **tested**"), {"builds", "host-simulated"})
        self.assertEqual(status_words("**Built**, nor **tested**"), {"builds"})
        self.assertEqual(status_words("so not yet **builds**"), set())
        self.assertTrue(LINK.search("[r](../../tests/results/s08pa-sci/2026-12-02-x/)"))
        self.assertIsNone(LINK.search("[r](../../docs/HARDWARE-MATRIX.md)"))
        self.assertIn("no status paragraph in ports/no-such-port/README.md", port_status_problems("no-such-port"))


# ---- every statement that a port works on a part names a record of a run on a part ----
# A status statement (a row of ports/README.md, a row of docs/HARDWARE-MATRIX.md, a port README's status paragraph) that says the port is **tested**, or that it
# ran on a part, a board or a named chip, must name a record under tests/results/ of a run on a part: a link or a path to the record's directory, whose RECORD.md
# exists and gives a board (not "none", not a model). The status words alone are checked above; this check has no list of exceptions.
PART_RUN = re.compile(r"(?i)\b(?:run|ran|runs|tested|works)\*{0,2}\s+on\s+(?:a|an|the)\b(?!\s+host\b)")
NEGATION = re.compile(r"(?i)\b(?:not|no|nor|never)\b")
CLAUSE_END = re.compile(r"[;:.(]")
RECORD_PATH = re.compile(r"((?:\.\./)*tests/results/|\.\.\./)([A-Za-z0-9_.-]+)(?:/([A-Za-z0-9_.-]+))?/?(?:RECORD\.md)?")
BOARD_LINE = re.compile(r"(?m)^- (?:\*\*)?Board(?: or simulator)?:(?:\*\*)?\s*(.*)$")


def part_claims(text):
    """the places where a statement says the port ran on a part: an un-negated **tested**, or "run on a/an/the ..." with no negation earlier in its clause"""
    out = []
    if "tested" in status_words(text):
        out.append("**tested**")
    for m in PART_RUN.finditer(text):
        before = text[:m.start()]
        cut = max((c.end() for c in CLAUSE_END.finditer(before)), default=0)
        if not NEGATION.search(before[cut:]):
            out.append(m.group(0))
    return out


def cited_records(text):
    """the record directories a statement names: tests/results/<port>/<run>/ (link or path), and .../<run>/ after one of them (the same port)"""
    out = []
    port = None
    for m in RECORD_PATH.finditer(text):
        if m.group(1) == ".../":
            if port is not None:
                out.append((port, m.group(2)))
        elif m.group(3):
            port = m.group(2)
            out.append((port, m.group(3)))
    return out


def is_part_record(port, run):
    path = os.path.join(RESULTS, port, run, "RECORD.md")
    if not os.path.isfile(path):
        return False
    m = BOARD_LINE.search(read(path))
    if not m:
        return False
    board = m.group(1).strip().lower()
    return not board.startswith("none") and "model" not in board.split(".")[0]


def status_statements():
    """(where, text) for every status statement: the status column of the top README's Target | Port | Status table and of ports/README.md, the port
    column of the matrix, each port README's status paragraph"""
    out = []
    in_table = False
    for line in read(TOP_README).splitlines():
        cells = line.split("|")
        if [c.strip() for c in cells[1:4]] == ["Target", "Port", "Status"]:
            in_table = True
        elif not line.startswith("|"):
            in_table = False
        elif in_table and len(cells) > 4 and not set(cells[1].strip()) <= set("-"):
            out.append(("README.md row %s" % cells[1].strip(), cells[3]))
    for line in read(PORTS_README).splitlines():
        cells = line.split("|")
        if line.startswith("| `") and len(cells) > 4:
            out.append(("ports/README.md row %s" % cells[1].strip(), cells[3]))
    for line in read(MATRIX).splitlines():
        cells = line.split("|")
        if line.startswith("|") and len(cells) > 5 and not set(cells[1].strip()) <= set("-"):
            out.append(("docs/HARDWARE-MATRIX.md row %s" % cells[1].strip(), cells[4]))
    for port in sorted(os.listdir(os.path.join(ROOT, "ports"))):
        para = readme_status(port)
        if para is not None:
            out.append(("ports/%s/README.md status" % port, para))
    return out


def part_claim_problems(text):
    claims = part_claims(text)
    if not claims:
        return []
    cited = cited_records(text)
    if any(is_part_record(p, r) for p, r in cited):
        return []
    return ["says %s but names no record of a run on a part (named: %s)" % (", ".join(repr(c) for c in claims),
                                                                              ", ".join("%s/%s" % c for c in cited) or "none")]


class PartStatementsHaveRecords(unittest.TestCase):
    def test_every_works_on_a_part_statement_names_a_part_record(self):
        statements = status_statements()
        self.assertGreater(len([w for w, _ in statements if w.startswith("ports/README.md")]), 4)
        self.assertGreater(len([w for w, _ in statements if w.startswith("docs/HARDWARE-MATRIX.md")]), 8)
        self.assertGreater(len([w for w, _ in statements if w.startswith("README.md")]), 3)
        bad = ["%s: %s" % (where, p) for where, text in statements for p in part_claim_problems(text)]
        self.assertEqual(bad, [], "\n".join(bad))

    def test_the_part_check_can_fail(self):
        """the parts of the check on made-up statements"""
        self.assertEqual(part_claims("**builds**; not yet **tested**: no run on a part has a record"), [])
        self.assertEqual(part_claims("**builds**; **not run on a part**"), [])
        self.assertEqual(len(part_claims("**builds**; run on an LPC5536 as a commander")), 1)
        self.assertEqual(len(part_claims("**Tested** on a part: an XET256")), 2)
        self.assertEqual(part_claims("**Status: built, host-simulated.** no port on a part uses them yet"), [])
        self.assertEqual(part_claims("the lite adapter run on the host against the model"), [])
        self.assertTrue(part_claim_problems("**tested** on an XET256"))
        self.assertTrue(part_claim_problems("run on a part ([record](../tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/RECORD.md))"),
                        "a build-only record does not back a run on a part")
        self.assertTrue(part_claim_problems("run on a part (`tests/results/s08pa-sci/2026-12-02-host-model/`)"), "a model is not a part")
        self.assertTrue(part_claim_problems("run on a part (`tests/results/s12x-xgate/no-such-run/`)"), "the record must exist")
        self.assertEqual(part_claim_problems("**tested** (`tests/results/s12x-xgate/2026-10-20-xet256/`)"), [])
        self.assertEqual(cited_records("`tests/results/a/x/` and `.../y/`"), [("a", "x"), ("a", "y")])


@unittest.skipUnless(os.path.isdir(XET256), "no XET256 record")
class Xet256Soak(unittest.TestCase):
    def decode(self, capture, *args):
        return run_in(XET256, sys.executable, "-I", "decode_capture.py", capture, *args)

    def test_the_soak_capture_decodes_to_the_quoted_figures(self):
        r = self.decode("soak-capture.log.gz", "--gaps", "1", "--stray")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("frames with a good checksum: 331748; BAD CHECKSUM: 0; no response: 0; bad PID parity: 0; stray bytes: 10", r.stdout)
        self.assertIn("2 x31595, 3 x31595, 4 x15798, 11 x15797, 12 x15797, 15 x31595, 16 x31595, 21 x31595, 22 x31595, 23 x31595, 24 x31595, 25 x31596", r.stdout)
        self.assertIn("largest gap between two lines of the log: 0.022 s", r.stdout)
        with open(os.path.join(XET256, "decode-soak.log"), encoding="utf-8") as fh:
            self.assertEqual(r.stdout, fh.read())

    def test_the_sleep_and_wake_capture_shows_two_cycles(self):
        r = self.decode("sleepwake-capture.log", "--gaps", "1", "--stray")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("frames with a good checksum: 6170; BAD CHECKSUM: 0; no response: 0; bad PID parity: 0; stray bytes: 1", r.stdout)
        self.assertIn("60 x2", r.stdout)                                  # two go-to-sleep frames
        self.assertIn("gap of 11.124 s after t=605.943", r.stdout)
        self.assertIn("gap of 11.165 s after t=642.922", r.stdout)
        self.assertIn("stray byte 0x80 in the line at t=617.067", r.stdout)   # the node's own wake-up pulse
        with open(os.path.join(XET256, "decode-sleepwake.log"), encoding="utf-8") as fh:
            self.assertEqual(r.stdout, fh.read())

    def test_the_aborted_attempt_shows_its_silent_headers(self):
        r = self.decode("sleep-attempt-capture.log", "--gaps", "1", "--stray")
        self.assertEqual(r.returncode, 1)                                 # frames without a response
        self.assertIn("frames with a good checksum: 1739; BAD CHECKSUM: 0; no response: 18; bad PID parity: 0; stray bytes: 7", r.stdout)
        with open(os.path.join(XET256, "decode-sleep-attempt.log"), encoding="utf-8") as fh:
            self.assertEqual(r.stdout, fh.read())

    def test_the_soak_counters_are_all_clean(self):
        r = run_in(XET256, "sh", "check_soak_counters.sh", "soak-counters.log")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PORT samples: 120; with a non-zero error counter: 0", r.stdout)
        with open(os.path.join(XET256, "check-soak-counters.log"), encoding="utf-8") as fh:
            self.assertEqual(r.stdout, fh.read())

    def test_the_decoder_finds_a_bad_checksum_and_a_bad_parity(self):
        """the decoder is only evidence if it can fail: a hand-made capture with one good frame, one with a corrupted checksum, one with a corrupted PID"""
        import tempfile
        pid2 = 0x42                                                       # id 2 with its parity bits (P0 1, P1 0)
        data = bytes([1, 2, 3, 4, 5, 6, 7, 8])
        s = pid2
        for b in data:
            s += b
            if s > 255:
                s -= 255
        good_sum = (~s) & 0xFF
        frames = [bytes([0, 0x55, pid2]) + data + bytes([good_sum]),
                  bytes([0, 0x55, pid2]) + data + bytes([good_sum ^ 0x01]),
                  bytes([0, 0x55, pid2 ^ 0x40]) + data + bytes([good_sum])]
        with tempfile.TemporaryDirectory(prefix="lingen-cap-") as t:
            path = os.path.join(t, "cap.log")
            with open(path, "w") as fh:
                for i, f in enumerate(frames):
                    fh.write("%.3f %s\n" % (1.0 + i * 0.02, f.hex()))
            r = self.decode_path(path)
        self.assertEqual(r.returncode, 1)
        self.assertIn("frames with a good checksum: 1; BAD CHECKSUM: 1", r.stdout)
        self.assertIn("bad PID parity: 1", r.stdout)

    def decode_path(self, path):
        return subprocess.run([sys.executable, "-I", os.path.join(XET256, "decode_capture.py"), path], capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
