# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Robustness: mutated and garbage inputs must end in a file:line GenError or a clean result, never a crash or a hang.

Seeded and deterministic (a failure names the seed and mutation index so it can be replayed). The mutations are
the ones a hand edit or a truncated file produces: deleted spans, inserted punctuation, duplicated or swapped
lines, huge or negative numbers, truncation, invalid UTF-8.
"""
import json
import os
import random
import time
import unittest

import support
from support import BUS_LDF, DUAL_TOML, TempDir, generate, read
from lingen.config import parse_config_text
from lingen.diag import GenError
from lingen.ldf import parse_ldf_text
from lingen.model import build_bus

LDF = read(BUS_LDF)
TOML = read(DUAL_TOML)
JUNK = list('{};:,="/*\n\t 0xA-+.#[]') + ["99999999999999999999", "-1", "0", "1e400", "\x00", "é", "\\"]


def mutate(rng, text):
    kind = rng.randrange(8)
    n = len(text)
    if n == 0:
        return rng.choice(JUNK)
    i = rng.randrange(n)
    if kind == 0:                                   # delete a span
        return text[:i] + text[i + rng.randint(1, 40):]
    if kind == 1:                                   # insert junk
        return text[:i] + rng.choice(JUNK) + text[i:]
    if kind == 2:                                   # truncate
        return text[:i]
    lines = text.split("\n")
    j = rng.randrange(len(lines))
    if kind == 3:                                   # duplicate a line
        lines.insert(j, lines[j])
    elif kind == 4:                                 # swap two lines
        k = rng.randrange(len(lines))
        lines[j], lines[k] = lines[k], lines[j]
    elif kind == 5:                                 # drop a line
        del lines[j]
    elif kind == 6:                                 # replace a number on a line
        parts = lines[j].split(" ")
        idx = [x for x, p in enumerate(parts) if p.rstrip(";,").isdigit()]
        if idx:
            parts[rng.choice(idx)] = rng.choice(["0", "-3", "255", "256", "65536", "99999999999", "4.5"])
            lines[j] = " ".join(parts)
    else:                                           # replace a word on a line with another identifier from the file
        words = text.split()
        parts = lines[j].split(" ")
        if parts:
            parts[rng.randrange(len(parts))] = rng.choice(words)
            lines[j] = " ".join(parts)
    return "\n".join(lines)


def run_ldf(text, name="fuzz.ldf"):
    """Parse + build; returns None on success or the GenError. Anything else propagates and fails the test."""
    try:
        build_bus(parse_ldf_text(text.encode("utf-8", "surrogatepass"), name))
    except GenError as exc:
        assert exc.line >= 1 and exc.file == name, (exc.file, exc.line)
        assert str(exc).startswith("%s:%d: " % (name, exc.line))
        return exc
    return None


class Fuzz(unittest.TestCase):
    def test_mutated_ldf(self):
        rng = random.Random(20261015)
        ok = rejected = 0
        t0 = time.time()
        for i in range(3000):
            text = LDF
            for _ in range(rng.randint(1, 3)):
                text = mutate(rng, text)
            t1 = time.time()
            try:
                exc = run_ldf(text)
            except Exception as err:               # a crash, not a GenError
                self.fail("mutation %d (seed 20261015): %s: %s" % (i, type(err).__name__, err))
            self.assertLess(time.time() - t1, 2.0, "mutation %d took too long" % i)
            if exc is None:
                ok += 1
            else:
                rejected += 1
        self.assertGreater(rejected, 300)           # the mutations really do break things
        self.assertGreater(ok, 20)                  # and some are harmless, so the success path is exercised too
        self.assertLess(time.time() - t0, 120)

    def test_mutated_ldf_through_the_whole_generator(self):
        rng = random.Random(77)
        survived = 0
        with TempDir() as d:
            ldf = os.path.join(d, "f.ldf")
            for i in range(400):
                text = mutate(rng, LDF)
                with open(ldf, "w", encoding="utf-8", errors="surrogatepass", newline="\n") as fh:
                    fh.write(text)
                try:
                    generate([ldf], DUAL_TOML, os.path.join(d, "out"))
                except GenError:
                    continue
                except Exception as err:
                    self.fail("mutation %d (seed 77): %s: %s" % (i, type(err).__name__, err))
                survived += 1
                doc = json.loads(read(os.path.join(d, "out", "frames.json")))      # still well-formed output
                self.assertEqual(len(doc["interfaces"]), 2)
        self.assertGreater(survived, 5)

    def test_mutated_config(self):
        rng = random.Random(4242)
        ok = rejected = 0
        for i in range(2000):
            text = TOML
            for _ in range(rng.randint(1, 3)):
                text = mutate(rng, text)
            try:
                parse_config_text(text.encode("utf-8", "surrogatepass"), "fuzz.toml")
                ok += 1
            except GenError as exc:
                assert exc.line >= 1 and exc.file == "fuzz.toml"
                rejected += 1
            except Exception as err:
                self.fail("config mutation %d (seed 4242): %s: %s" % (i, type(err).__name__, err))
        self.assertGreater(rejected, 200)
        self.assertGreater(ok, 20)

    def test_mutated_config_through_the_whole_generator(self):
        rng = random.Random(99)
        with TempDir() as d:
            cfg = os.path.join(d, "f.toml")
            for i in range(300):
                text = mutate(rng, TOML)
                with open(cfg, "w", encoding="utf-8", errors="surrogatepass", newline="\n") as fh:
                    fh.write(text)
                try:
                    generate([BUS_LDF], cfg, os.path.join(d, "out"))
                except GenError:
                    pass
                except Exception as err:
                    self.fail("config mutation %d (seed 99): %s: %s" % (i, type(err).__name__, err))

    def test_garbage_bytes(self):
        rng = random.Random(1)
        for i in range(300):
            raw = bytes(rng.randrange(256) for _ in range(rng.randint(0, 400)))
            for parse in (lambda b: build_bus(parse_ldf_text(b, "g.ldf")), lambda b: parse_config_text(b, "g.toml")):
                try:
                    parse(raw)
                except GenError:
                    pass
                except Exception as err:
                    self.fail("garbage %d: %s: %s" % (i, type(err).__name__, err))

    def test_empty_and_header_only(self):
        for text in ("", "   \n", "LIN_description_file;", "LIN_description_file;\n" * 3):
            with self.subTest(text=text[:20]):
                self.assertIsNotNone(run_ldf(text))

    def test_pathological_sizes_do_not_hang_or_recurse(self):
        t0 = time.time()
        exc = run_ldf("LIN_description_file;\nDiagnostic_signals " + "{" * 200000)
        self.assertIsNotNone(exc)                    # an ignored section is parsed with its production now: a syntax error at once, no recursion
        exc = run_ldf("LIN_description_file;\nSignal_encoding_types " + "{ x; " * 50000 + "}" * 50000)
        self.assertIsNotNone(exc)                    # the section ends, then the file lacks Nodes
        exc = run_ldf(LDF.replace("CmdFlag:", "X" * 200000 + ":", 1))
        self.assertIsNotNone(exc)
        exc = run_ldf(LDF.replace("CmdByte, 8;", "CmdByte, " + "9" * 5000 + ";", 1))      # beyond Python's int-from-string limit
        self.assertIn("out of range", str(exc))
        exc = run_ldf(LDF.replace("2 ms, 0.1 ms", "1e999999999 ms, 0 ms", 1))             # would allocate a gigantic integer
        self.assertIn("out of range", str(exc))
        exc = run_ldf(LDF.replace("Signals {", "Signals {\n" + "\n".join("  S%d: 1, 0, Cmdr, Resp;" % i for i in range(20000)), 1))
        self.assertIsNone(exc)                       # 20000 signals with no frame: only warnings
        self.assertLess(time.time() - t0, 30)

    def test_config_floats_that_are_not_numbers(self):
        for value in ("inf", "-inf", "nan", "0", "-1", "1e9", "true"):
            with self.subTest(value=value):
                text = TOML.replace('role     = "commander"', 'role     = "commander"\ntime_base_ms = %s' % value, 1)
                try:
                    parse_config_text(text.encode(), "c.toml")
                except GenError as exc:
                    self.assertRegex(str(exc), r"^c\.toml:\d+: time_base_ms must be")
                else:
                    self.fail("accepted time_base_ms = " + value)

    def test_huge_numbers_are_rejected_not_crashed(self):
        for repl, needle in (("SpareA delay 12 ms;", "SpareA delay 99999999999999999999999 ms;"),
                             ("Master: Cmdr, 2 ms, 0.1 ms;", "Master: Cmdr, 0 ms, 0.1 ms;"),
                             ("Master: Cmdr, 2 ms, 0.1 ms;", "Master: Cmdr, 2 ms, 1e400 ms;"),
                             ("CmdWord:    16, 0x1234", "CmdWord:    16, 0xFFFFFFFFFFFFFFFFFFFF"),
                             ("CmdByte, 8;", "CmdByte, 99999999999999999999;")):
            with self.subTest(needle=needle):
                text = LDF.replace(repl, needle, 1)
                self.assertNotEqual(text, LDF)
                with TempDir() as d:
                    ldf = os.path.join(d, "n.ldf")
                    with open(ldf, "w") as fh:
                        fh.write(text)
                    try:
                        generate([ldf], DUAL_TOML, os.path.join(d, "o"))
                    except GenError:
                        pass


if __name__ == "__main__":
    unittest.main()
