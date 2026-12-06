# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the MC9S08PA16 register models (tests/ports/s08pa-sci/sim/): every case of c/model_tests.c on its own (break detect with LBKDE/LBKDIF, the BRK13
break lengths, framing, the read-back of the node's own bytes in software, wake-up pulse shapes, the MTIM0 tick), built with the strict flags of our C and again under
AddressSanitizer and UndefinedBehaviorSanitizer; the register facts of ports/s08pa-sci/DESIGN.md section 2 against the model's header; and the port directory
holding what its manifest ships. The port itself on the model: s08_port_tests.py."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import support  # noqa: E402
from support import TempDir, compilers, run, sanitizer_flags  # noqa: E402

SIM = os.path.join(HERE, "sim")
SOURCES = [os.path.join(SIM, "s08pa_model.c"), os.path.join(HERE, "c", "model_tests.c")]
HEADER = os.path.join(SIM, "s08pa_model.h")
PORT = os.path.join(support.ROOT, "ports", "s08pa-sci")
STRICT = ["-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement",
          "-Wundef", "-Wcast-qual", "-Wpointer-arith", "-Wwrite-strings", "-Werror", "-O1", "-g"]


def case_names():
    """The cases of c/model_tests.c, in table order (read from the source, so a new case becomes a test without an edit here)."""
    text = support.read(SOURCES[1])
    return re.findall(r'^\s*\{ "([a-z0-9_]+)", t_\w+ \},$', text, re.M)


CASES = case_names()


def build(d, extra=()):
    cc = compilers()[0]
    exe = os.path.join(d, "model_tests")
    r = run([cc] + STRICT + list(extra) + ["-I" + SIM] + SOURCES + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("build failed:\n" + r.stderr[:4000])
    return exe


class _ModelCases(unittest.TestCase):
    extra = ()
    _td = None
    exe = None

    @classmethod
    def setUpClass(cls):
        if not compilers():
            raise unittest.SkipTest("no C compiler found")
        flags = list(cls.extra)
        if cls.sanitize:
            san = sanitizer_flags(compilers()[0])
            if not san:
                raise unittest.SkipTest("no sanitizers on this compiler")
            flags = san
        cls._td = TempDir()
        d = cls._td.__enter__()
        cls.exe = build(d, flags)

    @classmethod
    def tearDownClass(cls):
        if cls._td is not None:
            cls._td.__exit__(None, None, None)

    def run_case(self, name):
        r = run([self.exe, name], timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "PASS " + name, r.stdout + r.stderr)


def _add_cases(cls):
    for name in CASES:
        def t(self, name=name):
            self.run_case(name)
        t.__doc__ = "model case %s (tests/ports/s08pa-sci/c/model_tests.c)" % name
        setattr(cls, "test_" + name, t)
    return cls


@_add_cases
class S08paModel(_ModelCases):
    """The model cases with the strict flags."""
    sanitize = False


@_add_cases
class S08paModelSanitized(_ModelCases):
    """The same cases under ASan and UBSan."""
    sanitize = True


@unittest.skipUnless(compilers(), "no C compiler found")
class S08paModelHarness(unittest.TestCase):
    def test_the_case_list_is_what_the_program_runs(self):
        with TempDir() as d:
            exe = build(d)
            r = run([exe, "list"])
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout.split(), CASES)
            self.assertGreaterEqual(len(CASES), 40)
            r = run([exe, "no_such_case"])
            self.assertNotEqual(r.returncode, 0, "an unknown case must fail, not pass silently")


def header_defines():
    out = {}
    for m in re.finditer(r"^#define (S08M_\w+) (0x[0-9A-Fa-f]+|\d+)U\b", support.read(HEADER), re.M):
        out[m.group(1)] = int(m.group(2), 0)
    return out


class S08paDesignFacts(unittest.TestCase):
    def test_the_register_facts_of_the_design_are_the_models(self):
        """Each row of the facts table of DESIGN.md section 2 that names a model constant gives the same value as the model's header: the facts are typed once
        from the manual and checked against each other."""
        text = support.read(os.path.join(PORT, "DESIGN.md"))
        rows = re.findall(r"^\|[^|\n]*\| `(S08M_\w+)` \| `(0x[0-9A-Fa-f]+|\d+)` \|", text, re.M)
        self.assertGreaterEqual(len(rows), 20, "the facts table of DESIGN.md section 2 is missing or was reformatted")
        defs = header_defines()
        for name, value in rows:
            self.assertIn(name, defs, "%s is in DESIGN.md but not in s08pa_model.h" % name)
            self.assertEqual(defs[name], int(value, 0), "%s: DESIGN.md says %s, the model %#x" % (name, value, defs[name]))

    def test_the_port_directory_is_what_its_manifest_ships(self):
        """The port's directory holds its four documents and the files its manifest names, nothing else (the port's code is checked by
        tests/ports/s08pa-sci/s08_port_tests.py and tools/check_port.py)."""
        import tomllib
        with open(os.path.join(PORT, "MANIFEST.toml"), "rb") as fh:
            m = tomllib.load(fh)
        shipped = {"%s/%s" % (g["from"], n) for g in m["files"] if g["from"].startswith("ports/s08pa-sci/") for n in g["names"]}
        have = set()
        for sub in ("include", "src"):
            have |= {"ports/s08pa-sci/%s/%s" % (sub, n) for n in os.listdir(os.path.join(PORT, sub))}
        self.assertEqual(have, shipped)
        self.assertEqual(sorted(n for n in os.listdir(PORT) if os.path.isfile(os.path.join(PORT, n))), ["DESIGN.md", "INTEGRATION.md", "MANIFEST.toml", "README.md"])
        self.assertNotIn("design only", support.read(os.path.join(PORT, "README.md")).lower())

if __name__ == "__main__":
    unittest.main()
