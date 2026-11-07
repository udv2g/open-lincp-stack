# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The application needs only lin_app_names.h

In a real S12 application a file that included lin_app_names.h alone called l_sch_set through an implicit declaration (C1801): the HC12 compiler then passed the 8-bit arguments as
16-bit words, the commander read them swapped and never started a schedule, with no diagnostic at all. The core's lin.h declares no API function (they are in lin_common_api.h) and
the generated header said that application code needs only it. The host benches include lin_common_api.h themselves and could not show it."""

import os
import re
import unittest

import support
from support import TempDir, compilers, generate_into, read, write

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
STUBS = os.path.join(HERE, "stubs")
CORE_INCLUDES = [os.path.join(support.CORE, sub) for sub in ("include", "coreapi", "transport")]

# The functions of spec/interface-names.md section 1 that the core declares in lin_common_api.h (the node-state query and the low-power call belong to the port or the driver header)
COMMON = r'''
#include "lin_app_names.h"

void application_uses_the_api(void)
{
    l_u16 status;
    l_bool ok;

    ok = l_sys_init();
    ok = (l_bool)(ok | l_ifc_init(LI0));
    l_ifc_wake_up(LI0);
    status = l_ifc_read_status(LI0);
%s    (void)ok;
    (void)status;
}
'''
# commander only in the core (lin_common_api.h: SUPPORT_MASTER_MODE): l_sch_set and l_sch_tick
COMMANDER_ONLY = ("    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);\n"
                  "    ok = (l_bool)(ok | (l_bool)l_sch_tick(LI0));\n")

RESPONDER = '[interface.LI0]\nnode = "Resp"\nrole = "responder"\nhardware = 0\n'
TWO_COMMANDERS = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                  '[interface.LI1]\nnode = "Cmdr"\nrole = "commander"\nhardware = 1\n')
CFLAGS = ["-std=c99", "-Wall", "-Wextra", "-Werror=implicit-function-declaration", "-Werror=implicit-int"]


def compile_app(cc, d, source_text):
    src = write(d, "app.c", source_text)
    return support.run([cc] + CFLAGS + ["-I" + os.path.join(d, "gen"), "-I" + STUBS] + ["-I" + p for p in CORE_INCLUDES] + ["-c", src, "-o", os.path.join(d, "app.o")])


@unittest.skipUnless(compilers(), "no C compiler found")
class AppNamesDeclaresTheApi(unittest.TestCase):
    def test_header_includes_the_api_header(self):
        """T:app_names_declares_the_api: lin_app_names.h pulls in lin_common_api.h after lin_cfg.h"""
        with TempDir() as d:
            generate_into(os.path.join(FIXTURES, "bus.ldf"), os.path.join(FIXTURES, "bench_pair.toml"), os.path.join(d, "gen"))
            text = read(os.path.join(d, "gen", "lin_app_names.h"))
        self.assertIsNotNone(re.search(r'(?m)^#include "lin_common_api.h"', text))
        self.assertLess(text.index('#include "lin_cfg.h"'), text.index('#include "lin_common_api.h"'))

    def test_a_file_that_includes_only_the_names_header_calls_the_api(self):
        """T:app_names_declares_the_api: with implicit function declarations an error (C1801 on the S12 compiler: a silent miscall of l_sch_set), a translation unit
        that includes only lin_app_names.h compiles in a commander, a responder and a two-commander build, with every compiler found"""
        configs = (("bench_pair.toml", None, True), ("responder", RESPONDER, False), ("two-commanders", TWO_COMMANDERS, True))
        for cc in compilers():
            for name, text, commander in configs:
                with self.subTest(cc=cc, config=name), TempDir() as d:
                    cfg = os.path.join(FIXTURES, name) if text is None else write(d, name + ".toml", text)
                    generate_into(os.path.join(FIXTURES, "bus.ldf"), cfg, os.path.join(d, "gen"))
                    r = compile_app(cc, d, COMMON % (COMMANDER_ONLY if commander else ""))
                    self.assertEqual(r.returncode, 0, r.stderr[:1500])
                    self.assertNotIn("implicit", r.stderr)

    def test_the_old_header_fails_the_same_file(self):
        """the control: the header without the API include (what the generator emitted before this was fixed) cannot compile that file, so the test above is not vacuous"""
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                generate_into(os.path.join(FIXTURES, "bus.ldf"), os.path.join(FIXTURES, "bench_pair.toml"), os.path.join(d, "gen"))
                path = os.path.join(d, "gen", "lin_app_names.h")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(re.sub(r'(?m)^#include "lin_common_api.h".*\n', "", read(path)))
                r = compile_app(cc, d, COMMON % COMMANDER_ONLY)
                self.assertNotEqual(r.returncode, 0)
                self.assertRegex(r.stderr, r"(implicit|undeclared)")


@unittest.skipUnless(compilers(), "no C compiler found")
class ResponderOnlyHasNoScheduleApi(unittest.TestCase):
    """Spec revision 8, LP-4.3, interface-names.md 1a and 3: LIN 2.2A 7.2.4.1 and 7.2.4.2 give l_sch_set and l_sch_tick "master node only"; the core declares them
    under SUPPORT_MASTER_MODE, so in a build with no commander interface a call does not compile, and it names the function"""

    CALL = {"l_sch_set": "    l_sch_set(LI0, LI0_LIN_NULL_SCHEDULE, 0U);\n", "l_sch_tick": "    ok = (l_bool)(ok | (l_bool)l_sch_tick(LI0));\n"}

    def build(self, cc, d, toml, body):
        generate_into(os.path.join(FIXTURES, "bus.ldf"), write(d, "c.toml", toml), os.path.join(d, "gen"))
        return compile_app(cc, d, COMMON % body)

    def test_a_call_in_a_responder_only_build_does_not_compile(self):
        """T:responder_only_has_no_schedule_api: each of the two calls fails alone, with its own name in the diagnostic, in a one-responder and a two-responder build"""
        two_responders = RESPONDER + '[interface.LI1]\nnode = "Spare"\nrole = "responder"\nhardware = 1\n'
        for cc in compilers():
            for name, toml in (("responder", RESPONDER), ("two-responders", two_responders)):
                for fn, body in self.CALL.items():
                    with self.subTest(cc=cc, config=name, call=fn), TempDir() as d:
                        r = self.build(cc, d, toml, body)
                        self.assertNotEqual(r.returncode, 0, "%s compiled in a responder-only build" % fn)
                        self.assertRegex(r.stderr, r"(?m)(error|warning).*\b%s\b" % fn)
                        self.assertRegex(r.stderr, r"(implicit|undeclared)")

    def test_the_same_calls_compile_with_a_commander(self):
        """T:responder_only_has_no_schedule_api: the same unit compiles in a build with a commander, also when the other interface is a responder (l_sch_set then ignores it)"""
        mixed = TWO_COMMANDERS.replace('node = "Cmdr"\nrole = "commander"\nhardware = 1', 'node = "Spare"\nrole = "responder"\nhardware = 1')
        for cc in compilers():
            for name, toml in (("commander", '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'), ("commander-and-responder", mixed)):
                with self.subTest(cc=cc, config=name), TempDir() as d:
                    r = self.build(cc, d, toml, "".join(self.CALL.values()))
                    self.assertEqual(r.returncode, 0, r.stderr[:1500])

    def test_the_comment_for_a_responder_schedule_id_matches_the_spec(self):
        """the generated comment says what interface-names.md section 3 says (not the old "l_sch_set ignores them")"""
        with TempDir() as d:
            generate_into(os.path.join(FIXTURES, "bus.ldf"), write(d, "c.toml", TWO_COMMANDERS.replace('node = "Cmdr"\nrole = "commander"\nhardware = 1', 'node = "Spare"\nrole = "responder"\nhardware = 1')), os.path.join(d, "gen"))
            text = read(os.path.join(d, "gen", "lin_app_names.h"))
        self.assertIn("in a build that has a commander interface l_sch_set ignores them, in one without it l_sch_set is not declared", text)
        self.assertNotIn("l_sch_set ignores them)", text)


if __name__ == "__main__":
    unittest.main()
