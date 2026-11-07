# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Command line: python3 -m lingen --ldf FILE --config FILE --out DIR"""
import os
import subprocess
import sys
import unittest

import support
from support import BUS_LDF, DUAL_TOML, ROOT, TempDir, read, write

ENV = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "lingen"] + list(args), capture_output=True, text=True, env=ENV, cwd=cwd)


class Cli(unittest.TestCase):
    def test_success(self):
        with TempDir() as d:
            r = cli("--ldf", BUS_LDF, "--config", DUAL_TOML, "--out", os.path.join(d, "new", "dir"))
            self.assertEqual(r.returncode, 0, r.stderr)
            # the only warning is the commander's idle supervision (V-19, gap G-9); response_error is informational (--verbose)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
            self.assertRegex(r.stderr, r"^warning: .*dual\.toml:\d+: V-19: LI0: a commander must not sleep on bus inactivity")
            self.assertNotIn("response_error", r.stderr)
            names = sorted(os.listdir(os.path.join(d, "new", "dir")))
            self.assertEqual(names, ["frames.json", "lin_app_names.h", "lin_cfg.c", "lin_cfg.h"])
            self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("wrote ")]), 4)

    def test_verbose_prints_informational_lines(self):
        with TempDir() as d:
            r = cli("--verbose", "--ldf", BUS_LDF, "--config", DUAL_TOML, "--out", os.path.join(d, "o"))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(r.stderr, r"info: .*bus\.ldf:\d+: V-16: LI1: response_error signal 'RespError'")

    def test_unsupported_construct_message_and_exit_status(self):
        text = read(BUS_LDF).replace("Signals {", "Signal_groups {\n}\n\nSignals {", 1)
        with TempDir() as d:
            ldf = write(d, "cluster.ldf", text)
            out = os.path.join(d, "out")
            r = cli("--ldf", ldf, "--config", DUAL_TOML, "--out", out)
            self.assertEqual(r.returncode, 1)
            n = text.split("\n").index("Signal_groups {") + 1
            self.assertEqual(r.stderr.strip(), "%s:%d: unsupported (outside the LIN-CP profile): signal groups "
                                               "(Signal_groups)" % (ldf, n))
            self.assertFalse(os.path.exists(os.path.join(out, "lin_cfg.c")))

    def test_validator_error_goes_to_stderr(self):
        with TempDir() as d:
            toml = write(d, "g.toml", read(DUAL_TOML).replace('"commander"', '"responder"'))
            r = cli("--ldf", BUS_LDF, "--config", toml, "--out", os.path.join(d, "o"))
            self.assertEqual(r.returncode, 1)
            self.assertRegex(r.stderr, r"g\.toml:\d+: node 'Cmdr' is the master")

    def test_missing_arguments_and_files(self):
        self.assertEqual(cli("--config", DUAL_TOML).returncode, 2)
        with TempDir() as d:
            r = cli("--ldf", os.path.join(d, "nope.ldf"), "--config", DUAL_TOML, "--out", d)
            self.assertEqual(r.returncode, 1)
            self.assertIn("cannot read LDF", r.stderr)
            self.assertRegex(r.stderr, r"dual\.toml:\d+:")

    def test_version(self):
        r = cli("--version")
        self.assertEqual(r.returncode, 0)
        self.assertRegex(r.stdout, r"^lin-tools \d+\.\d+\.\d+")

    def test_two_ldfs_selected_by_name(self):
        with TempDir() as d:
            a = write(d, "a.ldf", read(BUS_LDF))
            b = write(d, "b.ldf", read(BUS_LDF))
            toml = write(d, "g.toml", read(DUAL_TOML).replace("[interface.LI0]", '[interface.LI0]\nldf = "a.ldf"')
                         .replace("[interface.LI1]", '[interface.LI1]\nldf = "b.ldf"'))
            r = cli("--ldf", a, "--ldf", b, "--config", toml, "--out", os.path.join(d, "o"))
            self.assertEqual(r.returncode, 0, r.stderr)
            # without an 'ldf' key and with two --ldf files the choice is ambiguous
            r = cli("--ldf", a, "--ldf", b, "--config", DUAL_TOML, "--out", os.path.join(d, "o2"))
            self.assertEqual(r.returncode, 1)
            self.assertIn("has no 'ldf' key and 2 --ldf files were given", r.stderr)


if __name__ == "__main__":
    unittest.main()
