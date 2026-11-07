# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""patches/ (changes to the vendored BSD core) and the rule that upstream/ itself is never edited."""
import hashlib
import os
import re
import shutil
import sys
import unittest

import support
from support import CORE, ROOT, TempDir, core_copy, generate_into, patch_files, read, write
from lingen.diag import GenError

BENCH_TOML = os.path.join(support.FIXTURES, "bench_pair.toml")
DUALCMD_TOML = os.path.join(support.FIXTURES, "bench_dualcmd.toml")


class UpstreamIsVerbatim(unittest.TestCase):
    def test_snapshot_matches_its_checksums(self):
        """upstream/mcux-lin_stack is a verbatim snapshot (upstream/UPSTREAM.md); changes live in patches/"""
        listed = {}
        for line in read(os.path.join(ROOT, "upstream", "SHA256SUMS")).splitlines():
            digest, name = line.split("  ", 1)
            listed[name] = digest
        found = {}
        for dp, _, fns in os.walk(CORE):
            for fn in fns:
                if fn == ".DS_Store":
                    continue
                path = os.path.join(dp, fn)
                with open(path, "rb") as fh:
                    found[os.path.relpath(path, CORE).replace(os.sep, "/")] = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(found, listed, "upstream/ was edited in place: make the change a patch under patches/")


class Patches(unittest.TestCase):
    def test_there_is_at_least_patch_0001(self):
        self.assertIn("0001-commander-no-idle-sleep.patch", [os.path.basename(p) for p in patch_files()])

    def test_every_patch_applies_cleanly_in_order(self):
        """each patch applies to the state its predecessors leave (name order), and carries the header the rules ask for"""
        with TempDir() as d:
            core = core_copy(os.path.join(d, "core"), patches=False)
            for p in patch_files():
                with self.subTest(patch=os.path.basename(p)):
                    text = read(p)
                    self.assertIn("SPDX-License-Identifier: BSD-3-Clause", text)
                    self.assertRegex(text, r"(?m)^Requirement: ")
                    self.assertRegex(text, r"(?m)^Test: ")
                    files = re.findall(r"(?m)^\+\+\+ b/(\S+)", text)
                    self.assertTrue(files)
                    for f in files:
                        self.assertTrue(f.split("/")[0] in ("include", "coreapi", "transport", "diagnostic", "lowlevel"), f)
                    run = support.run(["patch", "-p1", "-s", "-d", core, "-i", p])
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_patch_digests_are_recorded(self):
        """patches are pinned like the snapshot (RV-D1-11): patches/SHA256SUMS lists every patch with its digest"""
        listed = {}
        for line in read(os.path.join(ROOT, "patches", "SHA256SUMS")).splitlines():
            digest, name = line.split("  ", 1)
            listed[name] = digest
        found = {}
        for p in patch_files():
            with open(p, "rb") as fh:
                found[os.path.basename(p)] = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(found, listed, "a patch was edited or added without updating patches/SHA256SUMS (tools/patches/build_patches.py writes it)")

    def test_patch_headers_cite_tests_that_exist(self):
        """RV-D1-11: a test named in a patch header is a function or file in tests/"""
        names = set()
        for fn in os.listdir(support.HERE):
            if fn.endswith(".py"):
                names.add(fn)
                names.update(re.findall(r"def (test_\w+)|class (\w+)", read(os.path.join(support.HERE, fn))) and
                             [m for t in re.findall(r"def (test_\w+)|class (\w+)", read(os.path.join(support.HERE, fn))) for m in t if m])
        for p in patch_files():
            header = read(p).split("\n---\n")[0]
            for cited in re.findall(r"tests/(test_\w+\.py)", header):
                self.assertIn(cited, names, "%s cites %s" % (os.path.basename(p), cited))

    def test_patches_are_what_the_builder_generates(self):
        """tools/patches/build_patches.py is how the patches are written: the committed files are its output, so a hand edit shows up here"""
        r = support.run([sys.executable, "-I", os.path.join(ROOT, "tools", "patches", "build_patches.py"), "--check"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_patch_names_match_the_generators_known_names(self):
        from lingen.config import KNOWN_PATCHES, PATCH_FILES
        self.assertEqual(sorted(support.patch_names()), sorted(n for n in KNOWN_PATCHES if os.path.exists(os.path.join(ROOT, "patches", PATCH_FILES[n] + "-" + n + ".patch"))))
        self.assertTrue(set(support.patch_names()) <= set(KNOWN_PATCHES))

    def test_bench_fixtures_claim_exactly_the_patches_present(self):
        """the build applies every patch, the core refuses a missing claim, so the bench configurations claim all of them"""
        for name in ("bench_pair", "bench_dualcmd", "bench_dualresp", "bench_inert"):
            with self.subTest(fixture=name):
                m = re.search(r"(?m)^patches\s*=\s*\[(.*?)\]", read(os.path.join(support.FIXTURES, name + ".toml")))
                self.assertIsNotNone(m)
                self.assertEqual(sorted(re.findall(r'"([^"]+)"', m.group(1))), sorted(support.patch_names()))

    def test_patch_0001_changes_only_the_idle_supervision_and_adds_its_markers(self):
        text = read(os.path.join(ROOT, "patches", "0001-commander-no-idle-sleep.patch"))
        self.assertEqual(re.findall(r"(?m)^\+\+\+ b/(\S+)", text), ["include/lin.h", "lowlevel/lin.c"])
        code = text[text.index("--- a/lowlevel/lin.c"):]
        hunks = re.split(r"(?m)^@@ ", code)[1:]
        self.assertEqual(len(hunks), 2)                              # the marker check at the top of lin.c and the one-line change
        idle = [h for h in hunks if "idle_timeout_cnt" in h]
        self.assertEqual(len(idle), 1)
        added = [l for l in idle[0].splitlines() if l.startswith("+")]
        self.assertLessEqual(len(added), 6)

    def test_patched_copy_differs_from_stock_only_in_the_idle_case_and_the_markers(self):
        with TempDir() as d:
            stock = core_copy(os.path.join(d, "stock"), patches=False)
            patched = core_copy(os.path.join(d, "patched"), patches=["0001"])
            self.assertNotEqual(read(os.path.join(stock, "lowlevel", "lin.c")), read(os.path.join(patched, "lowlevel", "lin.c")))
            for sub in ("coreapi", "transport", "diagnostic"):
                for fn in os.listdir(os.path.join(stock, sub)):
                    self.assertEqual(read(os.path.join(stock, sub, fn)), read(os.path.join(patched, sub, fn)), fn)
            lines = [l for l in read(os.path.join(patched, "include", "lin.h")).splitlines() if l not in read(os.path.join(stock, "include", "lin.h")).splitlines()]
            self.assertTrue(all("CARRIES" in l or l.startswith("/*") or l.startswith(" *") or not l.strip() for l in lines), lines)
            self.assertIn("(bool)LIN_SLAVE == g_lin_protocol_user_cfg_array[iii].function", read(os.path.join(patched, "lowlevel", "lin.c")))


class S12BuildAdaptations(unittest.TestCase):
    """patch 0003 (RV-A-04): no declaration follows a statement in the patched files, and no assertion is lost"""

    def warnings(self, label, patches, tmp):
        import shutil as _sh
        cc = support.compilers()[0]
        core = core_copy(os.path.join(tmp, label), patches=patches)
        text = read(os.path.join(support.FIXTURES, "bench_pair.toml"))
        if not patches:
            text = re.sub(r"(?m)^patches\s*=.*\n", "", text)
        gen = os.path.join(tmp, "gen_" + label)
        generate_into(support.BUS_LDF, write(tmp, label + ".toml", text), gen)
        incs = ["-I" + gen, "-I" + support.STUBS] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport")]
        count = 0
        for f in ("lowlevel/lin.c", "coreapi/lin_common_api.c"):
            r = support.run([cc, "-std=c99", "-fsyntax-only", "-Wdeclaration-after-statement", "-Wno-unknown-warning-option"] + incs + [os.path.join(core, f)])
            self.assertNotIn("error", r.stderr, r.stderr[:1500])
            count += len(re.findall(r"(declaration|mixing declarations and code)", r.stderr))
        return count

    @unittest.skipUnless(support.compilers(), "no C compiler found")
    def test_stock_mixes_declarations_and_code_patched_does_not(self):
        with TempDir() as d:
            stock = self.warnings("stock", False, d)
            patched = self.warnings("patched", True, d)
        self.assertGreaterEqual(stock, 17)            # 12 functions of lowlevel/lin.c and 5 of coreapi/lin_common_api.c
        self.assertEqual(patched, 0)

    @unittest.skipUnless(support.compilers(), "no C compiler found")
    def test_live_assert_aborts_and_the_default_is_empty(self):
        cc = support.compilers()[0]
        with TempDir() as d:
            src = write(d, "t.c", '#include "fsl_common.h"\n#include <stdio.h>\nint main(void)\n{\n    DEV_ASSERT(1 == 2);\n    printf("went on\\n");\n    return 0;\n}\n')
            for flags, aborts in (([], False), (["-DLIN_STUB_LIVE_ASSERT=1"], True)):
                exe = os.path.join(d, "t_live" if flags else "t_plain")
                r = support.run([cc, "-std=c99", "-Wall", "-Werror", "-I" + support.STUBS] + flags + [src, "-o", exe])
                self.assertEqual(r.returncode, 0, r.stderr)
                r = support.run([exe])
                if aborts:
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("DEV_ASSERT failed: 1 == 2", r.stdout)
                else:
                    self.assertEqual((r.returncode, r.stdout), (0, "went on\n"))

    def test_no_assertion_is_removed(self):
        with TempDir() as d:
            stock = core_copy(os.path.join(d, "stock"), patches=False)
            patched = core_copy(os.path.join(d, "patched"), patches=True)
            for f in ("lowlevel/lin.c", "coreapi/lin_common_api.c"):
                asserts = lambda path: sorted(l.strip() for l in read(path).splitlines() if l.strip().startswith("DEV_ASSERT("))
                self.assertEqual(asserts(os.path.join(stock, f)), asserts(os.path.join(patched, f)), f)
            self.assertEqual(sum(len(re.findall(r"DEV_ASSERT\(", read(os.path.join(stock, f)))) for f in ("lowlevel/lin.c", "coreapi/lin_common_api.c")), 21)


class CorePatchesKey(unittest.TestCase):
    """core.patches tells the generator the core carries a patch; V-19 (gap G-9) is then not reported"""

    def gen(self, toml_text):
        with TempDir() as d:
            path = write(d, "c.toml", toml_text)
            return generate_into(support.BUS_LDF, path, os.path.join(d, "out"))

    def test_v19_once_per_build_without_the_patch(self):
        text = re.sub(r"(?m)^patches\s*=.*\n", "", read(DUALCMD_TOML))
        res = self.gen(text)
        v19 = [w for w in res.warnings if "V-19" in w]
        self.assertEqual(len(v19), 1, v19)          # two commander interfaces, one warning
        self.assertIn("LI0, LI1", v19[0])
        self.assertIn("0001-commander-no-idle-sleep.patch", v19[0])

    def test_no_v19_with_the_patch(self):
        res = self.gen(read(DUALCMD_TOML))
        self.assertEqual([w for w in res.warnings if "V-19" in w], [])

    PATCHES_LINE = r"(?m)^patches\s*=.*\n"

    def test_unknown_patch_name_is_an_error_with_file_and_line(self):
        text = re.sub(self.PATCHES_LINE, 'patches = ["no-such-patch"]\n', read(BENCH_TOML))
        with self.assertRaisesRegex(GenError, r"c\.toml:\d+: unknown core patch 'no-such-patch' \(known: commander-no-idle-sleep, "
                                              r"commander-flag-after-data, s12-build-adaptations, driver-event-guards, sleep-and-idle, commander-bus-activity, no-tl-descriptor, idle-through-timeouts\)"):
            self.gen(text)

    def test_bad_type_and_duplicate(self):
        for repl, rx in (('patches = "commander-no-idle-sleep"\n', "must be a list"),
                         ('patches = ["commander-no-idle-sleep", "commander-no-idle-sleep"]\n', "lists a patch twice")):
            with self.subTest(repl=repl):
                text = re.sub(self.PATCHES_LINE, repl, read(BENCH_TOML))
                with self.assertRaisesRegex(GenError, rx):
                    self.gen(text)


@unittest.skipUnless(support.compilers(), "no C compiler found")
class ClaimMarkers(unittest.TestCase):
    """RV-D1-09: a claimed patch is verified at build time, in both directions"""

    def build(self, tmp, label, toml_text, core_patches):
        cc = support.compilers()[0]
        core = core_copy(os.path.join(tmp, "core_" + label), patches=core_patches)
        gen = os.path.join(tmp, "gen_" + label)
        generate_into(support.BUS_LDF, write(tmp, label + ".toml", toml_text), gen)
        incs = ["-I" + gen, "-I" + support.STUBS] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport")]
        out = {}
        for src in (os.path.join(core, "lowlevel", "lin.c"), os.path.join(gen, "lin_cfg.c")):
            r = support.run([cc, "-std=c99", "-fsyntax-only"] + incs + [src])
            out[os.path.basename(src)] = r.stderr
        return out

    def test_the_generator_emits_one_claim_per_patch_and_one_check_per_claim(self):
        text = read(BENCH_TOML)
        with TempDir() as d:
            gen = os.path.join(d, "out")
            generate_into(support.BUS_LDF, write(d, "c.toml", text), gen)
            header, source = read(os.path.join(gen, "lin_cfg.h")), read(os.path.join(gen, "lin_cfg.c"))
        for name in support.patch_names():
            macro = name.upper().replace("-", "_")
            self.assertIn("#define LIN_CFG_CLAIMS_%s 1U" % macro, header)
            self.assertIn("#ifndef LIN_CORE_CARRIES_%s" % macro, source)

    def test_patched_core_and_matching_claim_compile(self):
        with TempDir() as d:
            out = self.build(d, "ok", read(BENCH_TOML), True)
        self.assertNotIn("error", out["lin.c"] + out["lin_cfg.c"])

    def test_patched_core_refuses_a_configuration_without_the_claim(self):
        text = re.sub(r"(?m)^patches\s*=.*\n", "", read(BENCH_TOML))
        with TempDir() as d:
            out = self.build(d, "noclaim", text, True)
        for name in support.patch_names():
            self.assertIn("core patch %s is applied: add it to core.patches" % name, out["lin.c"])

    def test_stock_core_refuses_a_claim(self):
        with TempDir() as d:
            out = self.build(d, "stock", read(BENCH_TOML), False)
        for name in support.patch_names():
            self.assertIn("core.patches claims %s but this core does not carry that patch" % name, out["lin_cfg.c"])

    def test_a_partial_claim_names_the_missing_patch(self):
        text = re.sub(r"(?m)^patches\s*=.*\n", 'patches = ["commander-no-idle-sleep"]\n', read(BENCH_TOML))
        with TempDir() as d:
            out = self.build(d, "partial", text, True)
        self.assertNotIn("commander-no-idle-sleep is applied", out["lin.c"])
        self.assertIn("core patch s12-build-adaptations is applied", out["lin.c"])


class NoTlDescriptor(unittest.TestCase):
    """T:no_tl_descriptor_without_transport (patch 0007, G-5 RAM note): with the transport layer off the core has no
    transport-layer descriptor array (61 bytes per interface on the S12) and nothing else changes; with the layer on the patched sources are the stock ones."""

    SYMBOL = "g_lin_tl_descriptor_array"
    ALL_BUT_0007 = ["0001", "0002", "0003", "0004", "0005", "0006"]
    WITH_0007 = ALL_BUT_0007 + ["0007"]                             # a core without the later patches: 0008 changes the idle count and is checked on its own

    @staticmethod
    def symbols(path):
        r = support.run(["nm", path])
        assert r.returncode == 0, r.stderr
        return r.stdout

    def build_exe(self, tmp, patches):
        import test_bench
        return test_bench.build(support.compilers()[0], tmp, BENCH_TOML, "bench_pair.c", patches=patches)

    @unittest.skipUnless(support.compilers() and shutil.which("nm"), "no C compiler or nm found")
    def test_the_symbol_is_absent_from_the_objects_and_the_linked_bench_with_the_patch_and_present_without_it(self):
        for label, patches, expect in (("patched", self.WITH_0007, False), ("without_0007", self.ALL_BUT_0007, True), ("stock", False, True)):
            with self.subTest(core=label), TempDir() as d:
                exe = self.build_exe(d, patches)
                for path in (exe, os.path.join(d, "lin.c.o")):
                    self.assertEqual(self.SYMBOL in self.symbols(path), expect, "%s in %s" % (self.SYMBOL, os.path.basename(path)))

    @unittest.skipUnless(support.compilers(), "no C compiler found")
    def test_bench_behaviour_is_the_same_with_and_without_the_patch(self):
        """the commander's status word after every tick of a mixed run and the whole scenario list: identical output on 0001-0006 and on 0001-0007"""
        out = {}
        for label, patches in (("without", self.ALL_BUT_0007), ("with", self.WITH_0007)):
            with TempDir() as d:
                exe = self.build_exe(d, patches)
                rows = [l.split()[0] for l in support.run([exe, "list"]).stdout.splitlines() if l.strip() and "args" not in l.split()[1:]]
                out[label] = {}
                for name in rows:
                    for mode in ("lost", "processed"):
                        r = support.run([exe, name], env=dict(os.environ, VB_FIRST_HEADER=mode))
                        out[label][(name, mode)] = (r.returncode, r.stdout)
        self.assertGreater(len(out["with"]), 50)
        self.assertEqual(out["without"], out["with"])

    @unittest.skipUnless(support.compilers(), "no C compiler found")
    def test_with_the_layer_on_the_preprocessed_sources_are_the_same(self):
        """SUPPORT_TRANSPORT_LAYER 1: the three patched files preprocess to the same text with and without patch 0007 (the layer keeps its array and both sites)"""
        cc = support.compilers()[0]
        text = {}
        for label, patches in (("without", self.ALL_BUT_0007), ("with", self.WITH_0007)):
            with TempDir() as d:
                core = core_copy(os.path.join(d, "core"), patches=patches)
                names = [n for n in support.patch_names() if patches is True or n in [re.sub(r"^\d+-", "", os.path.basename(p))[:-6] for p in support.patch_files() if os.path.basename(p)[:4] in patches]]
                toml = re.sub(r"(?m)^patches\s*=.*$", "patches = [%s]" % ", ".join('"%s"' % n for n in names), read(BENCH_TOML))
                gen = os.path.join(d, "gen")
                generate_into(support.BUS_LDF, write(d, "c.toml", toml), gen)
                header = read(os.path.join(gen, "lin_cfg.h"))
                self.assertIn("#define SUPPORT_TRANSPORT_LAYER 0U", header)
                write(gen, "lin_cfg.h", header.replace("#define SUPPORT_TRANSPORT_LAYER 0U", "#define SUPPORT_TRANSPORT_LAYER 1U"))
                incs = ["-I" + gen, "-I" + support.STUBS] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport")]
                text[label] = []
                for src in (("lowlevel", "lin.c"), ("coreapi", "lin_common_api.c")):
                    r = support.run([cc, "-std=c99", "-E", "-P"] + incs + [os.path.join(core, *src)])
                    self.assertEqual(r.returncode, 0, r.stderr[:2000])
                    self.assertIn(self.SYMBOL, r.stdout)
                    text[label].append(r.stdout)
        self.assertEqual(text["without"], text["with"])

    def test_the_patch_touches_only_the_array_and_its_two_sites(self):
        text = read(os.path.join(ROOT, "patches", "0007-no-tl-descriptor.patch"))
        self.assertEqual(re.findall(r"(?m)^\+\+\+ b/(\S+)", text), ["include/lin.h", "coreapi/lin_common_api.c", "lowlevel/lin.c"])
        removed = [l for l in text.split("\n---\n", 1)[1].splitlines() if l.startswith("-") and not l.startswith("---")]
        self.assertEqual(removed, [], "the patch only adds preprocessor lines and markers; it moves nothing and deletes nothing")

    def test_state_in_cfg_defines_the_array_only_when_the_core_has_it(self):
        base = read(BENCH_TOML).replace("state_in_cfg = false", "state_in_cfg = true")
        self.assertIn("state_in_cfg = true", base)
        for label, claim, expect in (("claimed", True, False), ("not_claimed", False, True)):
            with self.subTest(patch_0007=label), TempDir() as d:
                names = [n for n in support.patch_names() if claim or n != "no-tl-descriptor"]
                toml = re.sub(r"(?m)^patches\s*=.*$", "patches = [%s]" % ", ".join('"%s"' % n for n in names), base)
                gen = os.path.join(d, "gen")
                generate_into(support.BUS_LDF, write(d, "c.toml", toml), gen)
                self.assertEqual(("lin_tl_descriptor_t " + self.SYMBOL) in read(os.path.join(gen, "lin_cfg.c")), expect)



class IdleThroughTimeouts(unittest.TestCase):
    """patch 0008 (RV-B-14, gap G-20): where it touches the core, and that nothing else of the bench changes. That the new scenarios need it, and each of
    its two parts, is tests/test_bench.py (BenchWithoutPatch0008, BenchHalfPatch0008); that only the idle count differs tick by tick is BenchResponderTrace."""

    PATCH = os.path.join(ROOT, "patches", "0008-idle-through-timeouts.patch")
    CHANGED_OUTPUT = ("idle_window_cut_header", "idle_window_cut_response", "idle_timeout_event_is_not_activity", "idle_count_runs_out_while_waiting",
                      "responder_idle_trace")                 # these differ by design (or are new)

    def test_the_patch_touches_the_markers_and_two_places_of_lin_c(self):
        text = read(self.PATCH)
        self.assertEqual(re.findall(r"(?m)^\+\+\+ b/(\S+)", text), ["include/lin.h", "lowlevel/lin.c"])
        body = text.split("\n---\n", 1)[1]
        removed = [l for l in body.splitlines() if l.startswith("-") and not l.startswith("---")]
        self.assertEqual(removed, ["-    prot_state_ptr->idle_timeout_cnt = prot_user_config_ptr->max_idle_timeout_cnt;"])     # one line, which becomes conditional
        hunks = re.split(r"(?m)^@@ ", body[body.index("--- a/lowlevel/lin.c"):])[1:]
        self.assertEqual(len(hunks), 3)                              # the marker check, the decrement before the state switch, the reload at the end of CallbackHandler
        self.assertIn("(bool)LIN_SLAVE == g_lin_protocol_user_cfg_array[iii].function", body)     # the commander's path stays as patch 0001 made it

    @unittest.skipUnless(support.compilers(), "no C compiler found")
    def test_bench_behaviour_is_the_same_apart_from_the_cut_frames(self):
        """every scenario of the bench prints and returns the same on a core with 0001 to 0007 and on the patched one (both first-header modes; the window scenario and the control at three
        phases), except the scenarios of this patch, whose output differs by design"""
        import test_bench
        out = {}
        for label, patches in (("without", test_bench.PATCHES_TO_0007), ("with", True)):
            with TempDir() as d:
                exe = test_bench.build(support.compilers()[0], d, BENCH_TOML, "bench_pair.c", patches=patches)
                out[label] = {}
                for line in support.run([exe, "list"]).stdout.splitlines():
                    name, *flags = line.split()
                    if "args" in flags:
                        grid = [(0,), (250,), (499,)] if name in ("responder_idle_sleep_window", "idle_window_complete") else []
                    else:
                        grid = [()]
                    for params in grid:
                        for mode in ("lost", "processed"):
                            r = support.run([exe, name] + [str(x) for x in params], env=dict(os.environ, VB_FIRST_HEADER=mode))
                            out[label][(name, params, mode)] = (r.returncode, r.stdout)
        self.assertGreater(len(out["with"]), 100)
        self.assertEqual(sorted(out["without"]), sorted(out["with"]))
        compared = 0
        for key, got in out["with"].items():
            if key[0] not in self.CHANGED_OUTPUT:
                self.assertEqual(out["without"][key], got, key)
                compared += 1
        self.assertGreater(compared, 100)


if __name__ == "__main__":
    unittest.main()
