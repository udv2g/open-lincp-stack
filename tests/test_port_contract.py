# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""T:port_contract_symbols (item c): the host analogue of T:codewarrior_link. The core, a generated configuration and
a stub port that defines exactly the contract documented in docs/BENCH.md ("The symbols a port must define") link with no undefined
and no duplicate symbol, for the dual-commander, dual-responder and single-channel-with-inert configurations. The documented list
is checked against what the linker needs (measured with nm), so a core that starts needing another symbol breaks this test, not
a port."""
import glob
import os
import re
import unittest

import support
from support import STUBS, TempDir, compilers, core_copy, generate_into, patch_macros, read, run, write

HERE = support.HERE
FIXTURES = support.FIXTURES
LDF = support.BUS_LDF
BENCH_MD = os.path.join(support.ROOT, "docs", "BENCH.md")
CONFIGS = (("dual-commander", "bench_dualcmd.toml"), ("dual-responder", "bench_dualresp.toml"),
           ("single-with-inert", "bench_inert.toml"))
FLAGS = ["-std=c99", "-Wall", "-Wextra", "-O1"]


def documented_symbols():
    """The symbol names in the contract table of docs/BENCH.md (between the port-contract markers)."""
    text = read(BENCH_MD)
    m = re.search(r"<!-- port-contract:begin -->(.*?)<!-- port-contract:end -->", text, re.S)
    assert m, "the port-contract table is missing from docs/BENCH.md"
    names = []
    for line in m.group(1).splitlines():
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| Symbol"):
            first = line.split("|")[1]
            names += re.findall(r"`((?:LIN_|lin_)\w+)\(", first)
    return names


def nm_symbols(cc, obj):
    """(defined, undefined) global symbol names of an object file (leading underscore of Mach-O stripped)."""
    defined, undefined = set(), set()
    out = run(["nm", "-g", obj])
    assert out.returncode == 0, out.stderr
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        kind, name = parts[-2], parts[-1]
        name = name[1:] if name.startswith("_") and os.uname().sysname == "Darwin" else name
        (undefined if kind == "U" else defined).add(name)
    return defined, undefined


def compile_obj(cc, src, obj, incs, defines=()):
    r = run([cc] + FLAGS + list(defines) + incs + ["-c", src, "-o", obj])
    if r.returncode != 0:
        raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:3000]))
    return r


def wrappers_source():
    """A translation unit that takes the address of every static inline wrapper of lin_driver.h: what a compiler without `inline`
    (CodeWarrior with -Dinline=) emits."""
    header = read(os.path.join(support.CORE, "include", "lin_driver.h"))
    names = re.findall(r"static\s+inline\s+[\w\s\*]+?\b(LIN_DRV_\w+)\s*\(", header)
    assert names, "no inline wrappers found"
    body = "".join("    sink[%d] = (void *)%s;\n" % (i, n) for i, n in enumerate(names))
    return ('#include "lin_driver.h"\nvoid *volatile sink[%d];\nvoid force_wrappers(void);\nvoid force_wrappers(void)\n{\n%s}\n'
            % (len(names), body)), names


@unittest.skipUnless(compilers() and run(["nm", "--version"]).returncode in (0, 1) if compilers() else False, "no C compiler or nm")
class PortContract(unittest.TestCase):
    def build_objects(self, d, cc, toml, with_j2602=True):
        """Objects of the core and of the generated configuration; returns (core_and_cfg_objs, includes, gen_dir)."""
        core = core_copy(os.path.join(d, "core"))
        gen = os.path.join(d, "gen")
        generate_into(LDF, os.path.join(FIXTURES, toml), gen)
        incs = ["-I" + p for p in [gen, STUBS] + [os.path.join(core, s) for s in ("include", "coreapi", "transport")]]
        sources = (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) + sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
                   sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) + [os.path.join(core, "lowlevel", "lin.c"),
                                                                                  os.path.join(gen, "lin_cfg.c")])
        if not with_j2602:
            sources = [s for s in sources if not s.endswith("lin_j2602_proto.c")]
        objs = []
        for src in sources:
            obj = os.path.join(d, os.path.basename(src) + ".o")
            compile_obj(cc, src, obj, incs, patch_macros())
            objs.append(obj)
        return objs, incs, gen

    @staticmethod
    def needed(cc, objs):
        defined, undefined = set(), set()
        for o in objs:
            dfn, und = nm_symbols(cc, o)
            defined |= dfn
            undefined |= und
        # what the C compiler's own runtime provides (stack-protector helpers the host compiler may insert) is not a port symbol
        return {n for n in undefined - defined if not n.startswith("__stack_chk")}

    def test_stub_defines_exactly_the_documented_contract(self):
        cc = compilers()[0]
        doc = documented_symbols()
        self.assertEqual(len(doc), len(set(doc)), "a symbol is documented twice")
        with TempDir() as d:
            core = core_copy(os.path.join(d, "core"))
            incs = ["-I" + STUBS] + ["-I" + os.path.join(core, s) for s in ("include",)]
            obj = os.path.join(d, "stub.o")
            r = compile_obj(cc, os.path.join(STUBS, "lin_port_stub.c"), obj, incs)
            self.assertEqual([l for l in r.stderr.splitlines() if "warning" in l], [])
            defined, _ = nm_symbols(cc, obj)
        self.assertEqual(sorted(defined), sorted(doc))

    def test_links_with_no_undefined_and_no_duplicate_symbol(self):
        for cc in compilers():
            for label, toml in CONFIGS:
                with self.subTest(cc=cc, config=label), TempDir() as d:
                    objs, incs, _gen = self.build_objects(d, cc, toml)
                    stub = os.path.join(d, "stub.o")
                    compile_obj(cc, os.path.join(STUBS, "lin_port_stub.c"), stub, incs)
                    main = write(d, "main.c", "int main(void)\n{\n    return 0;\n}\n")
                    mobj = os.path.join(d, "main.o")
                    compile_obj(cc, main, mobj, incs)
                    r = run([cc] + objs + [stub, mobj, "-o", os.path.join(d, "a.out")])
                    self.assertEqual(r.returncode, 0, "link failed:\n" + r.stderr[:3000])
                    self.assertNotIn("duplicate", r.stderr)

    def test_everything_the_core_needs_is_documented_and_nothing_more(self):
        cc = compilers()[0]
        doc = set(documented_symbols())
        union = set()
        wrappers_c, wrappers = wrappers_source()
        for label, toml in CONFIGS:
            with self.subTest(config=label), TempDir() as d:
                objs, incs, _gen = self.build_objects(d, cc, toml)
                plain = self.needed(cc, objs)
                self.assertTrue(plain <= doc, "the core needs symbols the document does not list: %s" % sorted(plain - doc))
                forced = os.path.join(d, "force.o")
                compile_obj(cc, write(d, "force.c", wrappers_c), forced, incs)
                with_wrappers = self.needed(cc, objs + [forced])
                self.assertTrue(with_wrappers <= doc, "a compiler without inline needs: %s" % sorted(with_wrappers - doc))
                union |= with_wrappers
        self.assertEqual(sorted(union), sorted(doc), "documented but needed by no configuration: %s" % sorted(doc - union))
        # the two the table marks (*): reached only through the inline wrappers
        self.assertTrue({"LIN_MakeChecksumByte", "LIN_AutoBaudCapture"} <= doc)

    def test_every_configuration_needs_the_same_seventeen(self):
        """measured: even a responder-only build references LIN_DRV_MasterSendHeader (lin_lld_tx_header is not guarded by the role
        switch), so a port cannot leave it out for a responder; with the two inline-only symbols the contract is 19"""
        cc = compilers()[0]
        sets = {}
        for label, toml in CONFIGS:
            with TempDir() as d:
                objs, _incs, _gen = self.build_objects(d, cc, toml)
                sets[label] = self.needed(cc, objs)
        self.assertEqual(len(sets["dual-commander"]), 17, sorted(sets["dual-commander"]))
        self.assertEqual(sets["dual-responder"], sets["dual-commander"])
        self.assertEqual(sets["single-with-inert"], sets["dual-commander"])
        self.assertEqual(len(documented_symbols()), 19)

    def test_lin_j2602_proto_is_needed_even_with_j2602_off(self):
        """the common API calls lin_update_word_status_j2602 unguarded: leaving lin_j2602_proto.c out leaves exactly that symbol undefined"""
        cc = compilers()[0]
        with TempDir() as d:
            objs, _incs, gen = self.build_objects(d, cc, "bench_dualcmd.toml", with_j2602=False)
            self.assertIn("#define SUPPORT_PROTOCOL_J2602 0", read(os.path.join(gen, "lin_cfg.h")))
            missing = self.needed(cc, objs) - set(documented_symbols())
            self.assertEqual(sorted(missing), ["lin_update_word_status_j2602"])


if __name__ == "__main__":
    unittest.main()
