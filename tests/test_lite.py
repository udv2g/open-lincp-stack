# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The lin-cp-lite core (lite/, spec/lite-core.md): strict-flag builds of the core, its unit test against a mock port, sanitizers."""
import os
import unittest

import support
from support import TempDir, compilers, run, sanitizer_flags

ROOT = support.ROOT
LITE = os.path.join(ROOT, "lite")
LITE_TESTS = os.path.join(support.HERE, "lite")
MINI = os.path.join(LITE_TESTS, "fixtures", "mini")
STRICT = ["-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Werror", "-O1"]


def includes(*dirs):
    return ["-I" + d for d in dirs]


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteCoreUnit(unittest.TestCase):
    def test_core_and_fixture_are_c90_clean(self):
        # the core and a hand-written table fixture build with -std=c90 -pedantic -Wall -Wextra -Wconversion -Werror (HC12 and HCS08 dialect, LP-12.2)
        for cc in compilers():
            with TempDir() as d:
                for src in (os.path.join(LITE, "src", "lite_core.c"), os.path.join(MINI, "lite_cfg.c")):
                    r = run([cc] + STRICT + includes(os.path.join(LITE, "include"), MINI) + ["-c", src, "-o", os.path.join(d, "o.o")])
                    self.assertEqual(r.returncode, 0, "%s %s:\n%s" % (cc, src, r.stderr[:3000]))

    def test_no_complement_of_a_constant_is_cast_to_a_byte(self):
        """the HC12 compiler's C2705 ("Possible loss of data"): with a 16-bit int, `(l_u8)~K` of a constant K is 0xFFxx cast to a byte, which it reports
        (lite_core.c, every lite build until it was written `(l_u8)(0xFFU ^ K)`); a complement of a byte variable is not reported"""
        import re
        with open(os.path.join(LITE, "src", "lite_core.c"), encoding="utf-8") as fh:
            text = re.sub(r"/\*.*?\*/", "", fh.read(), flags=re.S)
        hits = [l.strip() for l in text.splitlines() if re.search(r"\(l_u8\)\s*~\s*\(?\s*(?:[A-Z][A-Z0-9_]*|0[xX][0-9A-Fa-f]+[uU]?|[0-9]+[uU]?)\b", l)]
        self.assertEqual(hits, [])

    def test_unit_tests_against_a_mock_port_with_sanitizers(self):
        for cc in compilers():
            with TempDir() as d:
                exe = os.path.join(d, "unit")
                san = sanitizer_flags(cc)
                r = run([cc, "-std=c99", "-Wall", "-Wextra", "-O1"] + san +
                        includes(os.path.join(LITE, "include"), MINI) +
                        [os.path.join(LITE_TESTS, "core_unit.c"), os.path.join(LITE, "src", "lite_core.c"), os.path.join(MINI, "lite_cfg.c"), "-o", exe])
                self.assertEqual(r.returncode, 0, "%s:\n%s" % (cc, r.stderr[:3000]))
                r = run([exe])
                self.assertEqual(r.returncode, 0, "%s:\n%s%s" % (cc, r.stdout[-3000:], r.stderr[-3000:]))
                self.assertIn("core_unit: ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
