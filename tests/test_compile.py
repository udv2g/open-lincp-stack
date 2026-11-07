# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Compile the generated files together with the open core and run the host harness.

The core's coreapi/, transport/ and diagnostic/ sources are built unmodified from upstream/ with
-std=c99 -Wall -Wextra; SDK-specific pieces are our stubs in tests/stubs/. Warnings from our files fail the
test (also -Wdeclaration-after-statement, a C90 rule); warnings from upstream files are only reported.
"""
import glob
import os
import re
import shutil
import sys
import unittest

import support
from support import (BUS_LDF, CORE, DUAL_TOML, SINGLE_TOML, STUBS, CDIR, ROOT, TempDir, compilers, generate_into,
                     read, run, sanitizer_flags, with_signal_flags, write)
import scenario

CORE_SOURCES = (sorted(glob.glob(os.path.join(CORE, "coreapi", "*.c"))) +
                sorted(glob.glob(os.path.join(CORE, "transport", "*.c"))) +
                sorted(glob.glob(os.path.join(CORE, "diagnostic", "*.c"))))
CORE_INCLUDES = [os.path.join(CORE, d) for d in ("include", "coreapi", "transport")]
_RE_DIAG = re.compile(r"^(?P<file>[^:\n]+):(?P<line>\d+):(?:\d+:)? (?P<kind>warning|error)")


def compile_all(cc, build_dir, gen_dir, our_sources, extra_flags=(), link_to=None, link_flags=()):
    """Return (our_warnings, upstream_warnings, errors). Builds objects in build_dir; links when link_to is set."""
    flags = ["-std=c99", "-Wall", "-Wextra", "-Wdeclaration-after-statement"] + list(extra_flags)
    incs = ["-I" + p for p in [gen_dir, STUBS, build_dir] + CORE_INCLUDES]
    ours, theirs, errors, objs = [], [], [], []
    ours_dirs = (os.path.abspath(gen_dir), os.path.abspath(STUBS), os.path.abspath(CDIR), os.path.abspath(build_dir))
    for src in CORE_SOURCES + our_sources:
        obj = os.path.join(build_dir, os.path.basename(src) + ".o")
        r = run([cc] + flags + incs + ["-c", src, "-o", obj])
        for line in r.stderr.splitlines():
            m = _RE_DIAG.match(line)
            if not m:
                continue
            is_ours = os.path.abspath(m.group("file")).startswith(ours_dirs)
            if m.group("kind") == "error":
                errors.append(line)
            elif is_ours:
                ours.append(line)
            else:
                theirs.append(line)
        if r.returncode != 0 and not errors:
            errors.append("%s failed: %s" % (src, r.stderr[:400]))
        objs.append(obj)
    if link_to and not errors:
        r = run([cc] + list(link_flags) + objs + ["-o", link_to])
        if r.returncode != 0:
            errors.append("link failed: " + r.stderr[:800])
    return ours, theirs, errors


@unittest.skipUnless(compilers(), "no C compiler found")
class CompileWithCore(unittest.TestCase):
    def test_dual_fixture_builds_and_runs(self):
        for cc in compilers():
            for mode in ("none", "subscribed"):          # signal flags are an extension; frame flags are always there
                with self.subTest(cc=cc, signal_flags=mode), TempDir() as d:
                    gen = os.path.join(d, "gen")
                    generate_into(BUS_LDF, write(d, "d.toml", with_signal_flags(read(DUAL_TOML), mode)), gen)
                    bld = os.path.join(d, "bld")
                    os.makedirs(bld)
                    write(bld, "harness_expect.h", scenario.harness_expect())
                    exe = os.path.join(bld, "harness")
                    extra = ["-DHARNESS_SIGNAL_FLAGS"] if mode != "none" else []
                    ours, theirs, errors = compile_all(
                        cc, bld, gen, [os.path.join(gen, "lin_cfg.c"), os.path.join(STUBS, "lin_lld_stub.c"),
                                       os.path.join(CDIR, "core_harness.c")], extra_flags=extra, link_to=exe)
                    self.assertEqual(errors, [])
                    self.assertEqual(ours, [], "warnings in our files:\n" + "\n".join(ours))
                    r = run([exe])
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertIn("all checks passed", r.stdout)

    def test_harness_under_sanitizers(self):
        """The whole core + generated config + harness under AddressSanitizer and UBSan (out-of-range index, UB shifts)."""
        ran = 0
        for cc in compilers():
            flags = sanitizer_flags(cc)
            if not flags:
                continue
            ran += 1
            with self.subTest(cc=cc), TempDir() as d:
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, write(d, "d.toml", with_signal_flags(read(DUAL_TOML), "subscribed")), gen)
                bld = os.path.join(d, "bld")
                os.makedirs(bld)
                write(bld, "harness_expect.h", scenario.harness_expect())
                exe = os.path.join(bld, "harness")
                ours, theirs, errors = compile_all(
                    cc, bld, gen, [os.path.join(gen, "lin_cfg.c"), os.path.join(STUBS, "lin_lld_stub.c"),
                                   os.path.join(CDIR, "core_harness.c")], extra_flags=flags + ["-DHARNESS_SIGNAL_FLAGS"],
                    link_to=exe, link_flags=flags)
                self.assertEqual(errors, [])
                self.assertEqual(ours, [], "\n".join(ours))
                r = run([exe], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", UBSAN_OPTIONS="print_stacktrace=1"))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("all checks passed", r.stdout)
                self.assertNotIn("runtime error", r.stderr)
        if not ran:
            self.skipTest("no compiler with working sanitizers")

    def _builds(self, toml_text, name):
        for cc in compilers():
            with self.subTest(cc=cc, config=name), TempDir() as d:
                if "[core]" not in toml_text:     # these builds link our driver double, so the state arrays come from lin_cfg.c
                    toml_text = "[core]\nstate_in_cfg = true\n" + toml_text
                cfg = write(d, name + ".toml", toml_text)
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, cfg, gen)
                bld = os.path.join(d, "bld")
                os.makedirs(bld)
                main = write(bld, "main.c", '#include "lin_common_api.h"\nint main(void) { return (int)l_sys_init(); }\n')
                ours, _theirs, errors = compile_all(
                    cc, bld, gen, [os.path.join(gen, "lin_cfg.c"), os.path.join(STUBS, "lin_lld_stub.c"), main],
                    link_to=os.path.join(bld, "a.out"))
                self.assertEqual(errors, [])
                self.assertEqual(ours, [], "\n".join(ours))

    def test_single_commander(self):
        self._builds(read(SINGLE_TOML), "single")

    def test_single_responder(self):
        self._builds('[interface.LI0]\nnode = "Resp"\nrole = "responder"\nhardware = 0\n', "responder")

    def test_two_commanders_one_ldf(self):
        self._builds('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                     '[interface.LI1]\nnode = "Cmdr"\nrole = "commander"\nhardware = 1\n', "cc")

    def test_two_responders_one_ldf(self):
        self._builds('[interface.LI0]\nnode = "Resp"\nrole = "responder"\nhardware = 0\n'
                     '[interface.LI1]\nnode = "Spare"\nrole = "responder"\nhardware = 1\nsignal_flags = "all"\n', "rr")

    def test_section_placement_gnu(self):
        data, const = ("__DATA,lincfg", "__TEXT,lincfgc") if sys.platform == "darwin" else (".lincfg_d", ".lincfg_c")
        toml = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                'data_section = "%s"\nconst_section = "%s"\nconst_tables = false\n' % (data, const))
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                cfg = write(d, "p.toml", toml)
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, cfg, gen)
                text = read(os.path.join(gen, "lin_cfg.c"))
                self.assertIn('__attribute__((section("%s")))' % data, text)
                self.assertIn("static lin_frame_t s_lin_frames", text)       # mutable: lives in the data section
                self.assertIn("const lin_protocol_user_config_t g_lin_protocol_user_cfg_array", text)
                bld = os.path.join(d, "bld")
                os.makedirs(bld)
                ours, _t, errors = compile_all(cc, bld, gen, [os.path.join(gen, "lin_cfg.c")])
                self.assertEqual(errors, [])
                self.assertEqual(ours, [], "\n".join(ours))

    def test_section_placement_pragma(self):
        toml = ('[core]\nsection_style = "pragma"\n[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                'data_section = "XGATE_DATA"\nconst_section = "XGATE_CONST"\n')
        with TempDir() as d:
            cfg = write(d, "p.toml", toml)
            generate_into(BUS_LDF, cfg, d)
            text = read(os.path.join(d, "lin_cfg.c"))
            self.assertIn("#pragma DATA_SEG XGATE_DATA\nvolatile l_u8 g_lin_frame_data_buffer", text)
            self.assertIn("#pragma CONST_SEG XGATE_CONST\nstatic const lin_frame_t s_lin_frames", text)
            self.assertEqual(text.count("#pragma DATA_SEG DEFAULT"), text.count("#pragma DATA_SEG XGATE_DATA"))
            self.assertEqual(text.count("#pragma CONST_SEG DEFAULT"), text.count("#pragma CONST_SEG XGATE_CONST"))
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, write(d, "p.toml", toml), gen)
                bld = os.path.join(d, "bld")
                os.makedirs(bld)
                ours, _t, errors = compile_all(cc, bld, gen, [os.path.join(gen, "lin_cfg.c")],
                                               extra_flags=["-Wno-unknown-pragmas"])
                self.assertEqual(errors, [])
                self.assertEqual(ours, [], "\n".join(ours))

    def test_state_defined_elsewhere(self):
        """state_in_cfg = false leaves the three state arrays to the upstream lowlevel/lin.c (no duplicate symbols)."""
        ld = shutil.which("ld")
        if not ld:
            self.skipTest("no ld")
        cc = compilers()[0]
        for state_in_cfg, expect_ok in (("false", True), ("true", False)):
            with self.subTest(state_in_cfg=state_in_cfg), TempDir() as d:
                toml = write(d, "s.toml", read(DUAL_TOML).replace("state_in_cfg = true", "state_in_cfg = %s" % state_in_cfg))
                gen = os.path.join(d, "gen")
                generate_into(BUS_LDF, toml, gen)
                text = read(os.path.join(gen, "lin_cfg.c"))
                self.assertEqual("lin_protocol_state_t g_lin_protocol_state_array" in text, state_in_cfg == "true")
                objs = []
                for src in (os.path.join(gen, "lin_cfg.c"), os.path.join(CORE, "lowlevel", "lin.c")):
                    obj = os.path.join(d, os.path.basename(src) + ".o")
                    r = run([cc, "-std=c99", "-Wall", "-Wextra", "-fno-common", "-I" + gen, "-I" + STUBS] +
                            ["-I" + p for p in CORE_INCLUDES] + ["-c", src, "-o", obj])
                    self.assertEqual(r.returncode, 0, r.stderr)
                    objs.append(obj)
                r = run([ld, "-r"] + objs + ["-o", os.path.join(d, "both.o")])
                self.assertEqual(r.returncode == 0, expect_ok, r.stderr)
                if not expect_ok:
                    self.assertIn("g_lin_protocol_state_array", r.stderr)

    def test_c90_text_rules(self):
        with TempDir() as d:
            generate_into(BUS_LDF, DUAL_TOML, d)
            for name in ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h"):
                text = read(os.path.join(d, name))
                self.assertNotIn("//", text, name)
                self.assertIsNone(re.search(r"^\s*\.[A-Za-z_]+\s*=", text, re.M), name + ": designated initialiser")
                self.assertNotIn("\t", text)
                self.assertNotIn("\r", text)
                for n, line in enumerate(text.split("\n"), 1):
                    m = re.match(r"#define (LIN_NUM_\w+|LIN_FRAME_BUF_SIZE|LIN_FLAG_BUF_SIZE|HARDWARE_INSTANCE_COUNT|"
                                 r"TIME_OUT_UNIT_US|LIN_LI\d_\w+) (\S+)$", line)
                    if m:
                        self.assertRegex(m.group(2), r"^\d+UL?$", "%s:%d: size macro without U suffix" % (name, n))


if __name__ == "__main__":
    unittest.main()
