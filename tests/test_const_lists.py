# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""T:ids_and_user_config_const (LP-11.12, spec revision 9, Q-R1): with const_tables = true (the default) the identifier lists (s_lin_ids_LIx) and the driver
configurations (s_lin_user_config_LIx) are emitted const, in the const section; with const_tables = false they stay mutable, in the data section. The core's
pointers to them are not const-qualified, so the protocol configuration takes explicit casts; the generated files stay free of messages."""
import os
import re
import shutil
import tempfile
import unittest

import support
from support import BUS_LDF, FIXTURES, TempDir, compilers, generate_into, read, run, write
from test_compile import compile_all
import test_bench

BENCH_TOML = os.path.join(FIXTURES, "bench_pair.toml")
SECTIONS = ('data_section = "XGATE_DATA"\nconst_section = "XGATE_CONST"\n')


def toml(const_tables, extra=""):
    key = "" if const_tables is None else "const_tables = %s\n" % ("true" if const_tables else "false")
    return ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n%s%s'
            '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 1\n%s%s') % (key, extra, key, extra)


class Text(unittest.TestCase):
    def gen(self, text, **kw):
        with TempDir() as d:
            generate_into(BUS_LDF, write(d, "c.toml", text), os.path.join(d, "out"))
            return read(os.path.join(d, "out", "lin_cfg.c"))

    def test_const_by_default_with_casts_for_the_cores_pointers(self):
        for label, text in (("default", toml(None)), ("explicit", toml(True))):
            with self.subTest(const_tables=label):
                c = self.gen(text)
                for i in ("LI0", "LI1"):
                    self.assertIn("static const lin_user_config_t s_lin_user_config_%s =" % i, c)
                    self.assertRegex(c, r"static const l_u8 s_lin_ids_%s\[\d+\] =" % i)
                    self.assertIn("(l_u8 *)s_lin_ids_%s," % i, c)
                    self.assertIn("(lin_user_config_t *)&s_lin_user_config_%s " % i, c)

    def test_mutable_when_const_tables_is_false_and_no_casts(self):
        c = self.gen(toml(False))
        for i in ("LI0", "LI1"):
            self.assertIn("static lin_user_config_t s_lin_user_config_%s =" % i, c)
            self.assertRegex(c, r"static l_u8 s_lin_ids_%s\[\d+\] =" % i)
            self.assertNotIn("(l_u8 *)s_lin_ids_", c)
            self.assertNotIn("(lin_user_config_t *)", c)

    def test_placement_follows_the_sections(self):
        pragma = '[core]\nsection_style = "pragma"\n'
        c = self.gen(pragma + toml(True, SECTIONS))
        for name in ("s_lin_user_config_LI0", "s_lin_ids_LI1"):
            self.assertRegex(c, r"#pragma CONST_SEG XGATE_CONST\nstatic const [\w ]+ %s" % name)
        c = self.gen(pragma + toml(False, SECTIONS))
        for name in ("s_lin_user_config_LI0", "s_lin_ids_LI1"):
            self.assertRegex(c, r"#pragma DATA_SEG XGATE_DATA\nstatic [\w ]+ %s" % name)
        self.assertEqual(c.count("#pragma CONST_SEG DEFAULT"), c.count("#pragma CONST_SEG XGATE_CONST"))


@unittest.skipUnless(compilers(), "no C compiler found")
class Compiled(unittest.TestCase):
    def test_no_message_from_the_generated_files_with_conversion_checks(self):
        for cc in compilers():
            for ct in (True, False):
                with self.subTest(cc=cc, const_tables=ct), TempDir() as d:
                    gen = os.path.join(d, "gen")
                    generate_into(BUS_LDF, write(d, "c.toml", toml(ct)), gen)
                    bld = os.path.join(d, "bld")
                    os.makedirs(bld)
                    ours, _t, errors = compile_all(cc, bld, gen, [os.path.join(gen, "lin_cfg.c")], extra_flags=["-Wconversion"])
                    self.assertEqual(errors, [])
                    self.assertEqual(ours, [], "\n".join(ours))

    def section_of(self, asm, label):
        current = None
        for line in asm.splitlines():
            s = line.strip()
            if s.startswith((".section", ".data", ".text", ".const", ".rodata")) or s.startswith(".const_data"):
                current = s
            if re.match(r"[_lL.]*%s:" % label, s):
                return current
        self.fail("%s not in the assembly" % label)

    def test_the_objects_are_in_a_read_only_section_exactly_when_const(self):
        cc = compilers()[0]
        for ct in (True, False):
            with self.subTest(const_tables=ct), TempDir() as d:
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, write(d, "c.toml", toml(ct)), gen)
                r = run([cc, "-std=c99", "-O1", "-S", "-I" + gen, "-I" + support.STUBS] +
                        ["-I" + os.path.join(support.CORE, s) for s in ("include", "coreapi", "transport")] +
                        [os.path.join(gen, "lin_cfg.c"), "-o", os.path.join(d, "cfg.s")])
                self.assertEqual(r.returncode, 0, r.stderr)
                asm = read(os.path.join(d, "cfg.s"))
                for label in ("s_lin_ids_LI0", "s_lin_user_config_LI0", "s_lin_ids_LI1", "s_lin_user_config_LI1"):
                    sec = self.section_of(asm, label)
                    read_only = bool(re.search(r"rodata|__const|\.const|__TEXT", sec))
                    self.assertEqual(read_only, ct, "%s is in %s" % (label, sec))


@unittest.skipUnless(compilers(), "no C compiler found")
class Bench(unittest.TestCase):
    """every scenario of the pair bench runs on the const build (bench_pair.toml, the default) in BenchPair; here the mutable build and the driver model's check"""

    def mutable_toml(self, d):
        text = read(BENCH_TOML)
        text = re.sub(r"(?m)^(hardware\s*=\s*\d+)$", r"\1\nconst_tables = false", text)
        self.assertEqual(text.count("const_tables = false"), 2)
        return write(d, "mutable.toml", text)

    def test_a_write_to_the_configuration_is_a_failure_on_a_mutable_build_and_the_const_build_is_unchanged(self):
        cc = compilers()[0]
        with TempDir() as d:
            exe = test_bench.build(cc, d, self.mutable_toml(d), "bench_pair.c")
            r = run([exe, "driver_config_untouched", "0"])
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run([exe, "driver_config_untouched", "1"])
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("driver configuration of hardware instance", r.stdout)
        with TempDir() as d:
            exe = test_bench.build(cc, d, BENCH_TOML, "bench_pair.c")
            self.assertEqual(run([exe, "driver_config_untouched", "0"]).returncode, 0)


@unittest.skipUnless(compilers(), "no C compiler found")
class BenchMutableTables(test_bench.BenchPair):
    """the whole pair bench on a build with const_tables = false: the lists and configurations are mutable and every scenario is as before"""

    @property
    def toml(self):
        d = tempfile.mkdtemp(prefix="lingen-mut-")
        self.addCleanup(shutil.rmtree, d, True)
        text = re.sub(r"(?m)^(hardware\s*=\s*\d+)$", r"\1\nconst_tables = false", read(BENCH_TOML))
        return write(d, "mutable.toml", text)


if __name__ == "__main__":
    unittest.main()
