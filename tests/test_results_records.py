# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""tests/results/: the records of validation runs (format in tests/results/README.md).
  * every record directory has RECORD.md with the sections the format requires, a Verdict line, and a SHA256SUMS that matches every other file in it;
  * the XET256 soak and sleep/wake record of the XGATE port: its decoder reproduces, from the shipped captures, the figures RECORD.md quotes, and its shipped
    decode and check logs are what the commands print today (so a record cannot drift from its data)."""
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
