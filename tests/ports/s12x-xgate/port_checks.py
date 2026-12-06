# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Static checks of the S12X port (ports/s12x-xgate/): the single-writer rule, the XGATE C subset, strict C for the engine, what the engine object refers to."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_single_writer as csw  # noqa: E402
import check_xgate_subset as cxs  # noqa: E402
import port_map_lint as pml  # noqa: E402
import support  # noqa: E402
from support import TempDir, compilers, run  # noqa: E402

PORT = csw.PORT


# the shared engine beside PORT (ports/common: engine/include, engine/src, and hal for the S12SCIV5 sequences); functions of PORT, which a mutation harness redirects
def engine_inc():
    return os.path.join(csw.common_of(PORT), "engine", "include")


def engine_src():
    return os.path.join(csw.common_of(PORT), "engine", "src")


STANDIN = os.path.join(HERE, "standin")          # derivative.h of our own for the host compiles of the target branch (the reference manual's addresses)


def xg_incs():
    return ["-I", os.path.join(PORT, "include"), "-I", engine_inc(), "-I", os.path.join(csw.common_of(PORT), "hal"), "-I", STANDIN]


def copy_port(d):
    """a scratch copy of the XGATE port and the shared engine beside it, laid out as ports/ is; returns the port directory of the copy"""
    shutil.copytree(PORT, os.path.join(d, "ports", "s12x-xgate"))
    shutil.copytree(csw.common_of(PORT), os.path.join(d, "ports", "common"))
    return os.path.join(d, "ports", "s12x-xgate")


def header_of(p, fname):
    """a header of the port's build in a copy: the port's own include/, else the shared engine's, else ports/common/hal"""
    for inc in csw.inc_dirs(p):
        if os.path.exists(os.path.join(inc, fname)):
            return os.path.join(inc, fname)
    raise AssertionError("no header %s in %s" % (fname, p))


def optional_build_output(variable, name):
    """Path of a file a vendor toolchain wrote (a compiler listing, a linker map), or None: the environment variable `variable` if it names an existing file,
    else the newest build/<tool>/<run>/<config>/<name> under the repository root (build/ is not tracked)."""
    import glob
    path = os.environ.get(variable)
    if path:
        return path if os.path.isfile(path) else None
    root = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    found = sorted(glob.glob(os.path.join(root, "build", "*", "*", "*", name)), key=os.path.getmtime)
    return found[-1] if found else None


class PortSingleWriter(unittest.TestCase):
    def test_the_port_passes(self):
        """no variable shared between the CPU and the XGATE has two writers; every field is tagged"""
        problems, nwrites, fields = csw.check()
        self.assertEqual(problems, [])
        self.assertGreater(nwrites, 40)
        self.assertGreater(len(fields), 50)

    def test_the_check_finds_a_violation(self):
        with TempDir() as d:
            p = copy_port(d)
            eng = csw.src_path(p, "linp_engine.c")
            cpu = csw.src_path(p, "linp_cpu.c")
            with open(eng) as fh:
                e = fh.read()
            with open(cpu) as fh:
                c = fh.read()
            with open(eng, "w") as fh:
                fh.write(e.replace("p->evt_head = nx;", "p->evt_head = nx;\n    p->cmd_head = 0U;"))
            with open(cpu, "w") as fh:
                fh.write(c.replace("sh->cmd_head = nx;", "sh->cmd_head = nx;\n    sh->mode = 1U;"))
            problems, _, _ = csw.check(p)
            text = "\n".join(problems)
            self.assertIn("cmd_head is W:CPU and is written from the XG side", text)
            self.assertIn("mode is W:XG and is written from the CPU side", text)

    def test_an_untagged_field_is_refused(self):
        with TempDir() as d:
            p = copy_port(d)
            h = header_of(p, "linp_shared.h")
            with open(h) as fh:
                t = fh.read()
            with open(h, "w") as fh:
                fh.write(t.replace("volatile linp_u8 fseq;                 /* W:XG", "volatile linp_u8 fseq;                 /*"))
            problems, _, _ = csw.check(p)
            self.assertTrue(any("fseq has no W: tag" in p for p in problems), problems)


    def mutated(self, edits, extra_head=None):
        """check() on a copy of the port with `edits` = [(file, old, new)] applied (src/ for a .c file, include/ for a header); returns the problems"""
        with TempDir() as d:
            p = copy_port(d)
            for fname, old, new in edits:
                path = header_of(p, fname) if fname.endswith(".h") else csw.src_path(p, fname)
                with open(path) as fh:
                    text = fh.read()
                self.assertIn(old, text, "the text this test edits is not in %s any more" % fname)
                with open(path, "w") as fh:
                    fh.write(text.replace(old, new, 1))
            problems, _, _ = csw.check(p)
            return problems

    PUBLISH = "sh->cmd_head = nx;                               /* published last */"

    def test_a_write_by_any_route_is_refused(self):
        """the CPU side writes an engine field through an alias, a helper, a macro, a byte cast, a ring entry's pointer and a library call: each is found (the first lexical version of the check saw only `root->field = ...`)"""
        helper = "static void poke8(volatile uint8_t *x, uint8_t v) { *x = v; }\nstatic uint8_t cmd_post("
        routes = [
            ("alias pointer", [("linp_cpu.c", self.PUBLISH, self.PUBLISH + " { volatile uint8_t *z = &sh->mode; *z = 0U; }")]),
            ("helper handed the address", [("linp_cpu.c", "static uint8_t cmd_post(", helper), ("linp_cpu.c", self.PUBLISH, self.PUBLISH + " poke8(&sh->mode, 0U);")]),
            ("byte cast of the block", [("linp_cpu.c", self.PUBLISH, self.PUBLISH + " ((volatile uint8_t *)sh)[9] = 0U;")]),
            ("pointer to a ring entry", [("linp_cpu.c", self.PUBLISH, self.PUBLISH + " { linp_evt_t *e = &sh->evt[0]; e->ev = 0U; }")]),
            ("memset", [("linp_cpu.c", self.PUBLISH, self.PUBLISH + " (void)memset((void *)&sh->cnt, 0, 4);")]),
            ("macro in the engine", [("linp_engine.c", "static void take_cmds(linp_inst_t *p)", "#define LINP_POKE_HEAD(q) ((q)->cmd_head = 1U)\nstatic void take_cmds(linp_inst_t *p)"),
                                     ("linp_engine.c", "t = p->cmd_tail;\n        do_cmd(", "t = p->cmd_tail;\n        LINP_POKE_HEAD(p);\n        do_cmd(")]),
            ("a counter incremented from the wrong side", [("linp_cpu.c", self.PUBLISH, self.PUBLISH + " sat_inc(&sh->cnt.fe);"),
                                                         ("linp_cpu.c", "static uint8_t cmd_post(", "static void sat_inc(uint16_t *x) { *x = (uint16_t)(*x + 1U); }\nstatic uint8_t cmd_post(")]),
            ("the thread entries are scanned: the engine's block from the CPU's interrupt routine", [("linp_isr_s12x.c", "    LINP_XGIF_CLEAR(LINP_CH_SCI2);\n", "    LINP_XGIF_CLEAR(LINP_CH_SCI2);\n    linp_sci2.mode = 0U;\n")]),
        ]
        for label, edits in routes:
            with self.subTest(route=label):
                self.assertTrue(self.mutated(edits), "not seen: " + label)

    def test_the_order_of_the_stores_is_read(self):
        """the producer's index store before its entry is complete, a slot freed before its command ran, the XGATE's trigger cleared after its drain, the CPU's trigger set before its
        command is published: each is refused (the models run a thread to completion between two instructions, so no scenario can see these)"""
        reorders = [
            ("event head before the entry", [("linp_engine.c", "    p->evt_head = nx;                    /* published last: the CPU never sees a half-written entry */\n    p->fresh = 1U;", "    p->fresh = 1U;"),
                                             ("linp_engine.c", "    e = &p->evt[h];\n    e->ev = ev;", "    p->evt_head = nx;\n    e = &p->evt[h];\n    e->ev = ev;")]),
            ("command slot released before the command ran", [("linp_engine.c", "        do_cmd(p, &p->cmd[t]);\n        p->cmd_tail = (linp_u8)((t + 1U) & (LINP_CMD_DEPTH - 1U));",
                                                               "        p->cmd_tail = (linp_u8)((t + 1U) & (LINP_CMD_DEPTH - 1U));\n        do_cmd(p, &p->cmd[t]);")]),
            ("trigger cleared after the drain", [("linp_engine.c", "    LINP_XG_SWT_CLEAR();\n#if LINP_SCI0_ENABLED\n    take_cmds(&linp_sci0);", "#if LINP_SCI0_ENABLED\n    take_cmds(&linp_sci0);"),
                                                 ("linp_engine.c", "    take_cmds(&linp_sci2);\n    notify_if_fresh(&linp_sci2);\n#endif\n", "    take_cmds(&linp_sci2);\n    notify_if_fresh(&linp_sci2);\n#endif\n    LINP_XG_SWT_CLEAR();\n")]),
            ("command head before its entry", [("linp_cpu.c", "    sh->cmd[h].op = op;\n", "    sh->cmd_head = nx;\n    sh->cmd[h].op = op;\n")]),
            ("the CPU's trigger before the command is published", [("linp_cpu.c", self.PUBLISH, "    LINP_CPU_TRIGGER_XGATE();\n    " + self.PUBLISH)]),
        ]
        for label, edits in reorders:
            with self.subTest(order=label):
                self.assertTrue(self.mutated(edits), "not seen: " + label)

    def test_the_port_in_its_own_order_is_clean(self):
        self.assertEqual(csw.check_publication_order(PORT), [])


class PortXgateSubset(unittest.TestCase):
    HELPERS = ("linp_pid_make", "linp_pid_check", "linp_checksum", "linp_engine_sci", "linp_engine_cmd", "linp_engine_tick")

    def test_the_engine_stays_in_the_subset(self):
        for f in (os.path.join(engine_inc(), "linp_proto.h"), os.path.join(engine_src(), "linp_engine.c")):
            problems, funcs = cxs.check(f, extra_defined=self.HELPERS)
            self.assertEqual(problems, [], f)
            self.assertGreater(len(funcs), 2)

    def test_the_thread_entries_stay_in_the_subset(self):
        problems, funcs = cxs.check(os.path.join(PORT, "src", "linp_xgate_threads.c"), extra_defined=self.HELPERS)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(len(funcs), 5)

    def check_snippet(self, body):
        with TempDir() as d:
            path = os.path.join(d, "t.c")
            with open(path, "w") as fh:
                fh.write('#include "linp_shared.h"\n#include "linp_hal.h"\n' + body + "\n")
            problems, _ = cxs.check(path, extra_defined=self.HELPERS)
        return "\n".join(problems)

    def test_what_a_macro_hides_is_seen(self):
        """a multiplication or a division in the body of a macro is looked at where the macro is used (the first version dropped every preprocessor line)"""
        self.assertIn("multiplication", self.check_snippet("#define LINP_SCALE(x) ((x) * 3U)\nstatic linp_u16 f(linp_u16 a) { return (linp_u16)LINP_SCALE(a); }"))
        self.assertIn("'/'", self.check_snippet("#define LINP_HALVE(x) ((x) / 2U)\nstatic linp_u16 f(linp_u16 a) { return (linp_u16)LINP_HALVE(a); }"))
        self.assertEqual(self.check_snippet("static linp_u16 f(linp_u16 a) { return (linp_u16)(a + (3U * 4U)); }"), "")    # a product of constants is folded by the compiler

    def test_32_bit_arithmetic_is_seen(self):
        self.assertIn("32-bit", self.check_snippet("static linp_u16 f(linp_u16 a) { return (linp_u16)((a + 100000UL) >> 15); }"))
        self.assertIn("32-bit", self.check_snippet("static linp_u16 f(linp_u16 a) { return (linp_u16)(a + 70000U); }"))

    def test_a_shift_count_must_be_a_constant_below_16(self):
        self.assertIn("shift", self.check_snippet("static linp_u16 f(linp_u8 n) { return (linp_u16)(1U << n); }"))
        self.assertIn("shift", self.check_snippet("static linp_u16 f(linp_u16 a, linp_u8 n) { return (linp_u16)(a >> (n + 8U)); }"))
        self.assertIn("shift", self.check_snippet("static linp_u16 f(linp_u16 a) { return (linp_u16)(a << 16U); }"))
        self.assertEqual(self.check_snippet("static linp_u16 f(linp_u16 a) { return (linp_u16)((a << 15) | (a >> 1)); }"), "")

    def test_a_structure_assignment_is_seen(self):
        self.assertIn("structure assignment", self.check_snippet("static void f(linp_inst_t *p, linp_inst_t *q) { p->cnt = q->cnt; }"))
        self.assertIn("structure assignment", self.check_snippet("static void f(linp_inst_t *p, linp_inst_t *q) { p->evt[1] = q->evt[0]; }"))
        self.assertIn("structure assignment", self.check_snippet("static void f(linp_cmd_t *p, linp_cmd_t *q) { *p = *q; }"))
        self.assertEqual(self.check_snippet("static void f(linp_inst_t *p, linp_inst_t *q) { p->cnt.fe = q->cnt.fe; p->evt[1].ev = q->evt[0].ev; }"), "")

    def test_every_loop_needs_a_constant_bound(self):
        self.assertIn("loop without a constant bound", self.check_snippet("static linp_u8 f(linp_inst_t *p, linp_u8 n) { linp_u8 i; linp_u8 s = 0U; for (i = 0U; i < n; i++) { s = (linp_u8)(s + p->pend[i]); } return s; }"))
        self.assertIn("loop without a constant bound", self.check_snippet("static void f(linp_inst_t *p) { while (1) { p->k = 0U; } }"))
        self.assertIn("loop without a constant bound", self.check_snippet("static void f(linp_inst_t *p) { for (;;) { p->k = 0U; } }"))
        self.assertEqual(self.check_snippet("static linp_u8 f(linp_inst_t *p, linp_u8 n) { linp_u8 i; linp_u8 s = 0U; for (i = 0U; (i < n) && (i < 8U); i++) { s = (linp_u8)(s + p->pend[i]); } return s; }"), "")

    def test_the_check_finds_violations_the_first_version_missed_in_the_listing(self):
        listing = ("*** EVALUATION ***\nANSI-C/cC++ Compiler for XGATE V-5.0.12\n\nFunction: __X_f\nSource  : f.c\n\n  0000 7e1e             STW        R6,(R0,-R7)\n"
                   "  0002 0000             MUL        R1,R2\n  0004 06f6             JAL        R6\n\nFunction: g\n  0006 aaaa             DIVS       R1,R2\n  0008 abcd             PSHX\n")
        with TempDir() as d:
            path = os.path.join(d, "f.lst")
            with open(path, "w") as fh:
                fh.write(listing)
            text = "\n".join(cxs.check_listing(path))
        self.assertIn("MUL (the XGATE has no multiply or divide instruction)", text)
        self.assertIn("DIVS", text)
        self.assertIn("function g is not an XGATE function", text)
        self.assertIn("mnemonic PSHX is not an XGATE instruction", text)

    def test_a_map_that_uses_a_library_routine_is_seen(self):
        with TempDir() as d:
            path = os.path.join(d, "x.map")
            with open(path, "w") as fh:
                fh.write("__X_linp_engine_sci      USES linp_sci2 linp_glob __X_on_byte \n__X_on_byte USES _LMUL16 \n")
            problems = cxs.check_map_uses(path)
        self.assertEqual(len(problems), 1)
        self.assertIn("_LMUL16", problems[0])

    def test_the_listing_of_the_last_xgate_build_is_clean(self):
        """the XGATE compiler's own listing of the engine from your build of ports/s12x-xgate: LINTOOLS_XGATE_LISTING=<path of linp_engine.lst>, else the newest
        build/<tool>/<run>/<config>/linp_engine.lst of this checkout. Optional: it needs a vendor XGATE compiler, which this repository does not ship"""
        found = optional_build_output("LINTOOLS_XGATE_LISTING", "linp_engine.lst")
        if not found:
            self.skipTest("no XGATE compiler listing (optional: set LINTOOLS_XGATE_LISTING to the linp_engine.lst of your build)")
        self.assertEqual(cxs.check_listing(found), [], found)

    def test_the_check_finds_violations(self):
        bad = """
#include <string.h>
#include "linp_shared.h"
static long x;
static linp_u8 f(linp_u8 a) { return (linp_u8)(a / 3); }
static linp_u8 g(linp_u8 a, linp_u8 b) { return (linp_u8)(a * b); }
static linp_u8 h(linp_u8 a) { return g(h(a), 2U); }
static void k(linp_u8 a) { switch (a) { case 1: break; default: break; } memcpy(0, 0, 1); static linp_u8 z; (void)z; }
"""
        with TempDir() as d:
            path = os.path.join(d, "bad.c")
            with open(path, "w") as fh:
                fh.write(bad)
            problems, _ = cxs.check(path)
            text = "\n".join(problems)
            for needle in ("system header", "keyword 'long'", "'/'", "multiplication", "recursion", "keyword 'switch'", "static local", "memcpy"):
                self.assertIn(needle, text)


@unittest.skipUnless(compilers(), "no C compiler found")
class PortEngineStrictC(unittest.TestCase):
    """the engine as the XGATE compiler will see it (the S12X hardware layer, no host models): C90, pedantic, every warning an error"""

    def build(self, d, cc, extra=()):
        obj = os.path.join(d, "engine.o")
        flags = ["-std=c90", "-pedantic-errors", "-Wall", "-Wextra", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wundef",
                 "-Wcast-qual", "-Wdeclaration-after-statement", "-Werror", "-Wno-int-to-pointer-cast", "-Wno-unknown-pragmas", "-O1", "-DLINP_TARGET_S12X=1"] + list(extra)   # the register casts are 16-bit addresses on the part; the CodeWarrior pragmas (CODE_SEG, DATA_SEG, push, pop) are its own
        r = run([cc] + flags + xg_incs() + ["-c", os.path.join(engine_src(), "linp_engine.c"), "-o", obj])
        self.assertEqual(r.returncode, 0, r.stderr[:3000])
        return obj

    def test_engine_is_strict_c90(self):
        with TempDir() as d:
            for cc in compilers():
                self.build(d, cc)

    def test_engine_without_its_trace_is_strict_c90(self):
        """LINP_XG_TRACE=0 (the engine writes no trace entries: the first thing to switch off when RAM_FC is short) compiles clean as well: no unused parameter or variable"""
        with TempDir() as d:
            for cc in compilers():
                self.build(d, cc, ["-DLINP_XG_TRACE=0", "-Wunused"])

    def test_engine_refers_to_nothing_but_its_blocks(self):
        """what the object leaves undefined: the shared blocks and the SIF intrinsic; no library routine, no other data (nm)"""
        if not shutil.which("nm"):
            self.skipTest("no nm")
        cc = compilers()[0]
        with TempDir() as d:
            obj = self.build(d, cc)
            out = run(["nm", "-u", obj]).stdout
            names = sorted(l.split()[-1].lstrip("_") for l in out.splitlines() if l.strip())
            allowed = {"linp_glob", "linp_sci0", "linp_sci1", "linp_sci2", "sif"}
            self.assertEqual(sorted(set(names) - allowed), [], out)
            self.assertIn("linp_glob", names)

    def test_engine_has_no_read_only_data(self):
        """the XGATE cannot read the flash that tables would live in (RM 10.4 / MMC 3.4.2.4: its window maps another block): the engine object has no const data"""
        if not shutil.which("size"):
            self.skipTest("no size")
        cc = compilers()[0]
        with TempDir() as d:
            obj = self.build(d, cc, ["-fno-jump-tables"])
            out = run(["size", "-m", obj]).stdout if sys.platform == "darwin" else run(["size", "-A", obj]).stdout
            self.assertNotRegex(out, r"__const|__cstring|\.rodata", out)


class PortMapLint(unittest.TestCase):
    MAP = ("OBJECT-ALLOCATION SECTION\n"
           "Name                                  Addr Size(hex) Size(dec) Ref Section\n"
           "     g_lin_flag_handle_tbl                     29A4       1       1       4   SHARED_NEAR_DATA\n"
           "     linp_glob                                 %s      68    %d      11   SHARED_NEAR_DATA\n"
           "     linp_sci0                                 %s     12C     300       3   %s\n"
           "SECTION USE IN OBJECT-ALLOCATION SECTION\n")

    def lint(self, glob_addr, sci_addr, section="SHARED_NEAR_DATA"):
        sizes = {"glob": 104, "inst": 300}
        return pml.lint(self.MAP % (glob_addr, 104, sci_addr, section), sizes)

    def test_even_addresses_in_the_right_section_are_clean(self):
        self.assertEqual(self.lint("2A0A", "2A72"), [])

    def test_an_odd_address_is_refused(self):
        problems = self.lint("2A0B", "2A72")
        self.assertEqual(len(problems), 1)
        self.assertIn("linp_glob is at the odd address 0x2A0B", problems[0])
        self.assertIn("ALIGN 2[1:1]", problems[0])
        self.assertTrue(any("linp_sci0" in p and "odd" in p for p in self.lint("2A0A", "2A73")))

    def test_another_section_and_another_size_are_refused(self):
        self.assertTrue(any("not SHARED_NEAR_DATA" in p for p in self.lint("2A0A", "2A72", "DEFAULT_RAM")))
        self.assertTrue(any("bytes, linp_shared.h gives" in p for p in pml.lint(self.MAP % ("2A0A", 100, "2A72", "SHARED_NEAR_DATA"), {"glob": 104, "inst": 300})))

    def test_a_library_routine_used_by_an_xgate_function_is_refused(self):
        """a routine the port's threads reach (directly or through the engine's helpers) must be an XGATE function of the port or a shared block; the firmware's own XGATE code is not the port's business"""
        base = self.MAP % ("2A0A", 104, "2A72", "SHARED_NEAR_DATA")
        reached = base + "__X_LINP_xg_sci0 USES linp_sci0 __X_linp_engine_sci \n__X_linp_engine_sci USES linp_sci0 __X_on_byte \n__X_on_byte USES linp_sci0 _LDIV \n"
        self.assertTrue(any("__X_on_byte uses _LDIV" in p for p in pml.lint(reached, {"glob": 104, "inst": 300})))
        firmware_own = base + "__X_LINP_xg_sci0 USES linp_sci0 __X_linp_engine_sci \n__X_linp_engine_sci USES linp_sci0 \n__X_SCI4_XGATE_ISR USES _SCI4SR1 print_buf \n"
        self.assertEqual(pml.lint(firmware_own, {"glob": 104, "inst": 300}), [])

    def test_the_maps_of_this_checkout_s_last_builds_are_clean(self):
        """the linker map of your link of the port: LINTOOLS_XGATE_MAP=<path of the map file>, else the newest build/<tool>/<run>/<config>/porttest.map of this
        checkout. Optional: it needs a vendor S12X toolchain, which this repository does not ship"""
        found = optional_build_output("LINTOOLS_XGATE_MAP", "porttest.map")
        if not found:
            self.skipTest("no S12X linker map (optional: set LINTOOLS_XGATE_MAP to the map file of your link)")
        self.assertEqual(pml.lint_file(found), [], found)


class PortConfiguration(unittest.TestCase):
    """compile-time rules of the configuration (RV-F-10) and the S12X register addresses against the reference manual (RV-F-24: the models share the macros with the engine)"""

    def compile_engine(self, define):
        cc = compilers()[0]
        with TempDir() as d:
            flags = ["-std=c90", "-pedantic-errors", "-Wall", "-Wextra", "-Werror", "-Wno-int-to-pointer-cast", "-Wno-unknown-pragmas", "-O1", "-DLINP_TARGET_S12X=1", "-D" + define]
            return run([cc] + flags + xg_incs() + ["-c", os.path.join(engine_src(), "linp_engine.c"), "-o", os.path.join(d, "e.o")])

    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_a_ring_depth_that_is_not_a_power_of_two_does_not_compile(self):
        """the rings are indexed with (i + 1) & (DEPTH - 1): a depth of 6 reuses two slots and drops events, and nothing else notices"""
        for define in ("LINP_EVT_DEPTH=6U", "LINP_CMD_DEPTH=12U", "LINP_TRACE_DEPTH=12U", "LINP_CMD_DEPTH=1U"):
            with self.subTest(define=define):
                r = self.compile_engine(define)
                self.assertNotEqual(r.returncode, 0, define + " compiled")
                self.assertIn("linp_chk_pow2", r.stderr)

    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_depths_that_are_powers_of_two_do_compile(self):
        for define in ("LINP_EVT_DEPTH=16U", "LINP_CMD_DEPTH=4U", "LINP_TRACE_DEPTH=32U", "LINP_TRACE_DEPTH=0U"):
            with self.subTest(define=define):
                r = self.compile_engine(define)
                self.assertEqual(r.returncode, 0, r.stderr[:1500])

    def test_the_s12x_register_addresses_are_the_manuals(self):
        """MC9S12XE reference manual, register map (appendix E): ECT TCNT 0x0044; PIT 0x0340..0x0349; INT_XGPRIO 0x0126, INT_CFADDR 0x0127, INT_CFDATA0 0x0128; XGMCTL 0x0380,
        XGIF 0x0388..0x0396 (XGIF_0F_00 at 0x0396), XGSWT 0x0398; the SCI bases 0x00C8 (SCI0), 0x00D0 (SCI1), 0x00B8 (SCI2). A target build takes these from the part
        header by name (docs/PORT-CONTRACT.md PH1); the host's stand-in derivative.h and the shared engine's XGATE defaults (the host models') hold them as the manual gives them."""
        with open(os.path.join(STANDIN, "derivative.h")) as fh:
            standin = fh.read()
        with open(os.path.join(engine_src(), "linp_cpu.c")) as fh:
            cpu = fh.read()
        want = {"ECT_TCNT": "0x0044U", "XGSWT": "0x0398U", "PITTF": "0x0345U", "XGMCTL": "0x0380U", "INT_XGPRIO": "0x0126U", "INT_CFADDR": "0x0127U", "INT_CFDATA0": "0x0128U",
                "XGIF_0F_00": "0x0396U", "XGIF_7F_70": "0x0388U", "PITCFLMT": "0x0340U", "PITMTLD0": "0x0346U", "PITMUX": "0x0343U", "PITLD0": "0x0348U", "PITINTE": "0x0344U",
                "PITCE": "0x0342U", "SCI0BDH": "0x00C8U", "SCI1BDH": "0x00D0U", "SCI2BDH": "0x00B8U", "SCI0SR1": "0x00CCU"}
        for name, addr in want.items():
            m = re.search(r"#define %s\b[^\n]*" % name, standin)
            self.assertIsNotNone(m, name)
            self.assertIn(addr, m.group(0), "%s: %s" % (name, m.group(0)))
        for name, bit in (("XGMCTL_XGE_MASK", "0x0080U"), ("XGMCTL_XGIE_MASK", "0x0001U"), ("PITTF_PTF0_MASK", "0x01U"), ("PITCFLMT_PITE_MASK", "0x80U")):
            self.assertRegex(standin, r"#define %s %s" % (name, bit))
        self.assertIn("(s == 0U) ? 0x00C8U : ((s == 1U) ? 0x00D0U : 0x00B8U)", cpu)

    def test_the_target_branch_takes_every_register_from_the_part_header(self):
        """PH1 (docs/PORT-CONTRACT.md): the target branch includes derivative.h and reaches no register by a literal address; an instance the part lacks stops the build"""
        with open(os.path.join(PORT, "include", "linp_hal.h")) as fh:
            hal = fh.read()
        target = hal[hal.index('#include "derivative.h"'):hal.index("/* The XGATE channel numbers")]
        self.assertEqual(re.findall(r"\b0x0[0-9A-Fa-f]{3}U\b(?!\s*\))", re.sub(r"0x0(?:101|100)U", "", target)), [], "a literal address in the target branch")
        for n in range(3):
            self.assertIn("#if LINP_SCI%d_ENABLED && !defined(SCI%dCR2)" % (n, n), target)
            self.assertIn("#define LINP_XG_SCI%d_BASE ((linp_u16)&SCI%dBDH)" % (n, n), target)
        self.assertIn("#define LINP_SCI_BASE_OF(s)", target)             # the SCI bases too, which the shared default (the host models') gives otherwise
        with open(os.path.join(engine_src(), "linp_cpu.c")) as fh:
            self.assertIn("#ifndef LINP_SCI_BASE_OF", fh.read())


@unittest.skipUnless(compilers(), "no C compiler found")
class PortTargetPartHeader(unittest.TestCase):
    """the target branch on the host against the stand-in derivative.h: the full part preprocesses in every unit; a part without an enabled SCI, the XGATE, PIT, the
    ECT or the interrupt router stops each unit with the #error that names it"""

    UNITS = ("linp_engine.c", "linp_xgate_threads.c", "linp_isr_s12x.c")

    def preprocess(self, d, unit, drop=None, defines=()):
        inc = os.path.join(d, "standin")
        os.makedirs(inc, exist_ok=True)
        with open(os.path.join(STANDIN, "derivative.h")) as fh:
            text = fh.read()
        if drop:
            text = "\n".join(l for l in text.splitlines() if "STANDIN-%s */" % drop not in l)
        with open(os.path.join(inc, "derivative.h"), "w") as fh:
            fh.write(text)
        src = os.path.join(engine_src(), unit) if unit == "linp_engine.c" else os.path.join(PORT, "src", unit)
        incs = ["-I", os.path.join(PORT, "include"), "-I", engine_inc(), "-I", os.path.join(csw.common_of(PORT), "hal"), "-I", inc]
        return run([compilers()[0], "-E", "-DLINP_TARGET_S12X=1"] + ["-D" + x for x in defines] + incs + [src])

    def test_the_full_part(self):
        with TempDir() as d:
            for unit in self.UNITS:
                with self.subTest(unit):
                    r = self.preprocess(d, unit)
                    self.assertEqual(r.returncode, 0, r.stderr[:1500])

    def test_a_part_without_a_module_the_port_needs(self):
        for drop, defines, message in (("SCI2", (), "SCI2 is not on the part that derivative.h selects"), ("SCI0", (), "SCI0 is not on the part"),
                                       ("XGATE", (), "the XGATE (XGMCTL, XGSWT, XGIF_0F_00) is not on the part"), ("PIT", (), "PIT channel 0, the port's tick"),
                                       ("ECT", (), "the ECT's TCNT"), ("INT", (), "the interrupt router")):
            with self.subTest(drop):
                with TempDir() as d:
                    r = self.preprocess(d, "linp_engine.c", drop, defines)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn(message, r.stderr)

    def test_a_part_without_sci2_builds_without_it(self):
        with TempDir() as d:
            r = self.preprocess(d, "linp_engine.c", "SCI2", ["LINP_SCI2_ENABLED=0"])
            self.assertEqual(r.returncode, 0, r.stderr[:1500])

if __name__ == "__main__":
    unittest.main()
