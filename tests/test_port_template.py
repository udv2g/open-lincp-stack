# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""ports/template/: the skeleton of a port for an imaginary UART (tport_hal.h, tport_port.c). It is the starting point of a new port, so it must keep building:
  * the header alone and the port source compile as strict C90 (-std=c90 -pedantic -Wall -Wextra -Werror), with the registers in RAM (the default) and memory-mapped (-DTPORT_MMIO);
  * the object defines exactly the 19 symbols of docs/BENCH.md ("The LIN_DRV_* contract") and nothing else but its own tport_* names, and needs no library routine;
  * it links with the core and a generated configuration the way tests/test_port_contract.py links tests/stubs/lin_port_stub.c: dual-commander, dual-responder, single with inert;
  * its parity and checksum functions give the vectors of docs/BENCH.md and agree with an independent reference on every id and on random data;
  * the README of the template names every file and every TODO number the sources carry."""
import glob
import os
import random
import re
import shutil
import unittest

import support
from support import STUBS, TempDir, compilers, core_copy, generate_into, patch_macros, read, run, write
from test_port_contract import CONFIGS, FLAGS, LDF, documented_symbols, nm_symbols

ROOT = support.ROOT
TEMPLATE = os.path.join(ROOT, "ports", "template")
FIXTURES = support.FIXTURES
# The port is held to strict C90. The core's lin_driver.h uses `inline` and `bool`: an old compiler needs -Dinline= and a <stdbool.h> (ports/shims/hc12/ has one); here the core's include
# directories are -isystem (not our code, so no warnings from them) and `inline` is spelled the way a C90 gcc or clang accepts.
STRICT_C90 = ["-std=c90", "-pedantic", "-Wall", "-Wextra", "-Werror", "-O1"]
VARIANTS = (("registers in RAM", []), ("memory-mapped", ["-DTPORT_MMIO"]))
CLOCK = ["-DTPORT_CLOCK_HZ=48000000UL"]  # the application's clock: the template gives no default


def template_flags(core, extra=()):
    return (STRICT_C90 + CLOCK + ["-Dinline=__inline__"] + list(extra) +
            ["-isystem", os.path.join(core, "include"), "-isystem", STUBS, "-I", TEMPLATE])


def compile_template(cc, d, core, extra=(), name="tport_port.o"):
    obj = os.path.join(d, name)
    r = run([cc] + template_flags(core, extra) + ["-c", os.path.join(TEMPLATE, "tport_port.c"), "-o", obj])
    return r, obj


def build_core_objects(d, cc, toml):
    """The patched core (coreapi, transport, diagnostic, lowlevel/lin.c) and the generated lin_cfg.c of one configuration, compiled as test_port_contract does. Returns (objects, includes, core)."""
    core = core_copy(os.path.join(d, "core"))
    gen = os.path.join(d, "gen")
    generate_into(LDF, os.path.join(FIXTURES, toml), gen)
    incs = ["-I" + p for p in [gen, STUBS] + [os.path.join(core, s) for s in ("include", "coreapi", "transport")]]
    sources = (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) + sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
               sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) + [os.path.join(core, "lowlevel", "lin.c"), os.path.join(gen, "lin_cfg.c")])
    objs = []
    for src in sources:
        obj = os.path.join(d, os.path.basename(src) + ".o")
        r = run([cc] + FLAGS + patch_macros() + incs + ["-c", src, "-o", obj])
        if r.returncode != 0:
            raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:3000]))
        objs.append(obj)
    return objs, incs, core


# ---- an independent reference for parity and checksum (LP-2.3, LP-2.4), written from the rules, not from the C ----
def ref_pid(i):
    b = [(i >> k) & 1 for k in range(6)]
    p0 = b[0] ^ b[1] ^ b[2] ^ b[4]
    p1 = 1 - (b[1] ^ b[3] ^ b[4] ^ b[5])
    return i | (p0 << 6) | (p1 << 7)


def ref_checksum(data, pid):
    s = 0 if pid in (0x3C, 0x7D) else pid
    for x in data:
        s += x
        if s > 255:
            s -= 255
    return (~s) & 0xFF


# the vectors printed in docs/BENCH.md (ids to PIDs, and the checksum examples)
PARITY_VECTORS = ((0x00, 0x80), (0x01, 0xC1), (0x02, 0x42), (0x03, 0x03), (0x0F, 0xCF), (0x10, 0x50), (0x3B, 0xFB), (0x3C, 0x3C), (0x3D, 0x7D), (0x3E, 0xFE), (0x3F, 0xBF))
CHECKSUM_VECTORS = (((0x4A, 0x55, 0x93, 0xE5), 0x3C, 0xE6), ((0x4A, 0x55, 0x93, 0xE5), 0xCF, 0x17), ((0x00,) + (0xFF,) * 7, 0x3C, 0x00))


def vectors_program():
    """main.c: the documented vectors, all 64 ids, and seeded random buffers against the reference, through the template's LIN_ProcessParity and LIN_MakeChecksumByte."""
    rng = random.Random(2026)
    cases = []
    for pid_id in range(64):
        for n in (1, 2, 3, 8):
            data = [rng.randrange(256) for _ in range(n)]
            cases.append((data, ref_pid(pid_id), ref_checksum(data, ref_pid(pid_id))))
    # carry-heavy buffers: all 0xFF, and sums that wrap more than once
    for n in range(1, 9):
        cases.append(([0xFF] * n, 0xCF, ref_checksum([0xFF] * n, 0xCF)))
        cases.append(([0xFF] * n, 0x3C, ref_checksum([0xFF] * n, 0x3C)))
    for data, pid, want in CHECKSUM_VECTORS:
        cases.append((list(data), pid, want))
        assert ref_checksum(list(data), pid) == want, "the reference disagrees with docs/BENCH.md"
    for i, pid in PARITY_VECTORS:
        assert ref_pid(i) == pid, "the reference disagrees with docs/BENCH.md"
    rows = ",\n".join("    { { %s }, %d, 0x%02XU, 0x%02XU }" % (", ".join("0x%02XU" % x for x in data + [0] * (8 - len(data))), len(data), pid, want)
                      for data, pid, want in cases)
    return '''#include <stdio.h>
#include "lin_driver.h"

typedef struct
{
    uint8_t data[8];
    uint8_t size;
    uint8_t pid;
    uint8_t want;
} vec_t;

static const vec_t vecs[] =
{
%s
};

int main(void)
{
    unsigned i;
    unsigned bad = 0U;

    for (i = 0U; i < 64U; i++)
    {
        uint8_t pid = LIN_ProcessParity((uint8_t)i, MAKE_PARITY);
        if ((LIN_ProcessParity(pid, CHECK_PARITY) != i) || (LIN_ProcessParity((uint8_t)(pid ^ 0x40U), CHECK_PARITY) != 0xFFU) ||
            (LIN_ProcessParity((uint8_t)(pid ^ 0x80U), CHECK_PARITY) != 0xFFU))
        {
            printf("parity round trip fails for id 0x%%02X\\n", i);
            bad++;
        }
    }
    for (i = 0U; i < sizeof(vecs) / sizeof(vecs[0]); i++)
    {
        uint8_t got = LIN_MakeChecksumByte(vecs[i].data, vecs[i].size, vecs[i].pid);
        if (got != vecs[i].want)
        {
            printf("checksum %%u: pid 0x%%02X size %%u: got 0x%%02X want 0x%%02X\\n", i, vecs[i].pid, vecs[i].size, got, vecs[i].want);
            bad++;
        }
    }
%s    printf("checked %%u checksums, %%u bad\\n", (unsigned)(sizeof(vecs) / sizeof(vecs[0])), bad);
    return bad == 0U ? 0 : 1;
}
''' % (rows, "".join('    if (LIN_ProcessParity(0x%02X, MAKE_PARITY) != 0x%02XU)\n    {\n        printf("parity vector 0x%02X fails\\n");\n        bad++;\n    }\n' % (i, pid, i)
                      for i, pid in PARITY_VECTORS))


@unittest.skipUnless(compilers(), "no C compiler found")
class TemplateStrictC90(unittest.TestCase):
    def test_the_header_alone_is_strict_c90(self):
        """tport_hal.h includes nothing and stands on its own: it compiles in a translation unit by itself, so a port that replaces the core's headers still has a usable HAL"""
        for cc in compilers():
            for label, extra in VARIANTS:
                with self.subTest(cc=cc, variant=label), TempDir() as d:
                    src = write(d, "hal_only.c", '#include "tport_hal.h"\n\nint tport_hal_only_unit;\n')
                    r = run([cc] + STRICT_C90 + CLOCK + extra + ["-I", TEMPLATE, "-c", src, "-o", os.path.join(d, "x.o")])
                    self.assertEqual(r.returncode, 0, r.stderr[:2000])
                    self.assertEqual(r.stderr, "")

    def test_the_header_gives_no_default_clock(self):
        """without TPORT_CLOCK_HZ the build stops with a message that names it (docs/PORT-CONTRACT.md K4: a port written against version 1 gives no default)"""
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                src = write(d, "hal_only.c", '#include "tport_hal.h"\n\nint tport_hal_only_unit;\n')
                r = run([cc] + STRICT_C90 + ["-I", TEMPLATE, "-c", src, "-o", os.path.join(d, "x.o")])
                self.assertNotEqual(r.returncode, 0, "the header compiled without TPORT_CLOCK_HZ")
                self.assertIn("TPORT_CLOCK_HZ", r.stderr)

    def test_the_port_source_is_strict_c90(self):
        for cc in compilers():
            for label, extra in VARIANTS:
                with self.subTest(cc=cc, variant=label), TempDir() as d:
                    core = core_copy(os.path.join(d, "core"))
                    r, _obj = compile_template(cc, d, core, extra)
                    self.assertEqual(r.returncode, 0, r.stderr[:3000])
                    self.assertEqual(r.stderr, "")


@unittest.skipUnless(compilers() and shutil.which("nm"), "no C compiler or nm found")
class TemplateSymbols(unittest.TestCase):
    def test_defines_the_nineteen_symbols_and_only_its_own_names(self):
        doc = documented_symbols()
        self.assertEqual(len(doc), 19)
        exports = {"registers in RAM": ["tport_regs", "tport_uart_isr"], "memory-mapped": ["tport_uart_isr"]}
        cc = compilers()[0]
        for label, extra in VARIANTS:
            with self.subTest(variant=label), TempDir() as d:
                core = core_copy(os.path.join(d, "core"))
                r, obj = compile_template(cc, d, core, extra)
                self.assertEqual(r.returncode, 0, r.stderr[:3000])
                defined, undefined = nm_symbols(cc, obj)
                self.assertTrue(set(doc) <= defined, "not defined: %s" % sorted(set(doc) - defined))
                self.assertEqual(sorted(defined - set(doc)), exports[label], "globals other than the 19 and the template's own")
                # what it leaves undefined: nothing (the compiler's own stack-protector helpers are not the port's)
                self.assertEqual(sorted(n for n in undefined if not n.startswith(("__stack_chk", "_GLOBAL_OFFSET_TABLE_"))), [],
                                 "the template needs a library routine or a symbol of the core")

    def test_the_stub_and_the_template_define_the_same_symbols(self):
        cc = compilers()[0]
        with TempDir() as d:
            core = core_copy(os.path.join(d, "core"))
            _r, obj = compile_template(cc, d, core)
            stub = os.path.join(d, "stub.o")
            r = run([cc] + FLAGS + ["-I" + STUBS, "-I" + os.path.join(core, "include"), "-c", os.path.join(STUBS, "lin_port_stub.c"), "-o", stub])
            self.assertEqual(r.returncode, 0, r.stderr[:2000])
            from_template = {n for n in nm_symbols(cc, obj)[0] if not n.startswith("tport_")}
            self.assertEqual(sorted(from_template), sorted(nm_symbols(cc, stub)[0]))


@unittest.skipUnless(compilers() and shutil.which("nm"), "no C compiler or nm found")
class TemplateLinks(unittest.TestCase):
    def test_links_with_the_core_and_each_generated_configuration(self):
        """the way tests/test_port_contract.py links the stub: no undefined and no duplicate symbol for dual-commander, dual-responder and single-with-inert"""
        for cc in compilers():
            for label, toml in CONFIGS:
                with self.subTest(cc=cc, config=label), TempDir() as d:
                    objs, incs, core = build_core_objects(d, cc, toml)
                    r, obj = compile_template(cc, d, core)
                    self.assertEqual(r.returncode, 0, r.stderr[:3000])
                    main = write(d, "main.c", "int main(void)\n{\n    return 0;\n}\n")
                    mobj = os.path.join(d, "main.o")
                    r = run([cc] + FLAGS + incs + ["-c", main, "-o", mobj])
                    self.assertEqual(r.returncode, 0, r.stderr[:2000])
                    r = run([cc] + objs + [obj, mobj, "-o", os.path.join(d, "a.out")])
                    self.assertEqual(r.returncode, 0, "link failed:\n" + r.stderr[:3000])
                    self.assertNotIn("duplicate", r.stderr)


@unittest.skipUnless(compilers(), "no C compiler found")
class TemplateVectors(unittest.TestCase):
    def test_parity_and_checksum_agree_with_the_vectors_and_an_independent_reference(self):
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                core = core_copy(os.path.join(d, "core"))
                r, obj = compile_template(cc, d, core)
                self.assertEqual(r.returncode, 0, r.stderr[:3000])
                main = write(d, "vectors.c", vectors_program())
                exe = os.path.join(d, "vectors")
                r = run([cc, "-std=c99", "-Wall", "-Wextra", "-I" + STUBS, "-I" + os.path.join(core, "include"), main, obj, "-o", exe])
                self.assertEqual(r.returncode, 0, r.stderr[:3000])
                r = run([exe])
                self.assertEqual(r.returncode, 0, r.stdout[:2000])
                self.assertIn(" 0 bad", r.stdout)


class TemplateReadme(unittest.TestCase):
    def test_the_readme_names_every_file_and_every_todo(self):
        """the one-page README is the way in: every file of the template is named in it, and every TODO number the sources carry is in its list of steps"""
        readme = read(os.path.join(TEMPLATE, "README.md"))
        files = sorted(n for n in os.listdir(TEMPLATE) if n.endswith((".h", ".c")))
        self.assertEqual(files, ["tport_hal.h", "tport_port.c"])
        for f in files:
            self.assertIn(f, readme, "README.md does not mention %s" % f)
        todos = set()
        for f in files:
            todos |= set(re.findall(r"TODO (\d+)", read(os.path.join(TEMPLATE, f))))
        self.assertTrue(todos, "the sources carry no TODO numbers")
        for n in sorted(todos, key=int):
            self.assertIn("TODO %s" % n, readme, "README.md has no step for TODO %s" % n)
        self.assertEqual(sorted(todos, key=int), [str(i) for i in range(1, max(int(x) for x in todos) + 1)], "TODO numbers are not 1..n without gaps")

    def test_every_file_has_an_spdx_header(self):
        for dirpath, _dirs, names in os.walk(TEMPLATE):
            for n in names:
                text = read(os.path.join(dirpath, n))
                self.assertIn("SPDX-License-Identifier: BSD-3-Clause", text, n)
                self.assertIn("Copyright (c) 2026, Systems and Standards Group", text, n)


if __name__ == "__main__":
    unittest.main()
