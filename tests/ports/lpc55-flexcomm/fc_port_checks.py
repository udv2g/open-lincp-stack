# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Static checks of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/): the layering lint with mutations, the single-writer rule and the XGATE subset on the shared sources it reuses, strict syntax of
every source in the configurations the port supports (C99, and C90 for the port's own files), the configurations the build must refuse, the contract link (the port in the stub's place), the
register numbers of the models against the headers. Run: python3 -I -m unittest discover -s tests/ports/lpc55-flexcomm -p 'fc_port_checks.py'"""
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

import check_layering_fc as cl  # noqa: E402
import fc_build  # noqa: E402
import support  # noqa: E402
from support import STUBS, TempDir, compilers, core_copy, generate_into, read, run  # noqa: E402
from test_port_contract import CONFIGS as CONTRACT_CONFIGS, documented_symbols, nm_symbols  # noqa: E402

ROOT = support.ROOT
PORT = os.path.join(ROOT, "ports", "lpc55-flexcomm")
SHARED = os.path.join(ROOT, "ports", "common", "engine")
SIM = os.path.join(HERE, "sim")
STANDIN = os.path.join(HERE, "standin")          # fsl_device_registers.h of our own for the host compiles of the target branch (the manual's values)


class Layering(unittest.TestCase):
    def test_the_sources_keep_their_layers(self):
        self.assertEqual(cl.check_all(), [])

    def test_a_part_name_or_an_address_in_the_engine_is_found(self):
        eng = cl.read(os.path.join(SHARED, "src", "linp_engine.c"))
        if os.path.isfile(cl.S12_LINT):
            self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic unsigned char y(void){ return *(volatile unsigned char *)0x00C8U; }\n"))
            self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic void z(void){ asm sei; }\n"))
        self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic void x(void){ (void)FLEXCOMM3; }\n"))
        self.assertTrue(cl.shared_problems("linp_cpu.c", cl.read(os.path.join(SHARED, "src", "linp_cpu.c")) + "\nstatic void w(void){ NVIC_EnableIRQ(17); }\n"))
        self.assertEqual(cl.shared_problems("linp_engine.c", eng), [])

    def test_an_interrupt_routine_that_touches_a_register_or_a_field_is_found(self):
        isr = cl.read(os.path.join(PORT, "src", "linp_isr_flexcomm.c"))
        self.assertEqual(cl.isr_problems("x", isr), [])
        self.assertTrue(cl.isr_problems("x", isr + "\nvoid f(void){ linp_sci0.mode = 0U; linp_glob.tick = 0U; }\n"))
        self.assertTrue(cl.isr_problems("x", isr + "\nvoid g(void){ LINP_W32(0x40028000UL, 0UL); }\n"))
        self.assertTrue(cl.isr_problems("x", isr + "\nvoid h(linp_inst_t *p){ p->mode = 0U; }\n"))
        self.assertTrue(cl.isr_problems("x", isr.replace("linp_cpu_tick(", "linp_not_the_tick(")))
        self.assertTrue(cl.isr_problems("x", isr.replace("linp_cpu_handoff(", "linp_not_the_handoff(")))

    def test_a_flag_written_with_a_value_that_was_read_is_found(self):
        hal = cl.read(os.path.join(PORT, "src", "linp_hal_flexcomm.c"))
        self.assertEqual(cl.hal_problems("x", hal), [])
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid f(uint32_t b){ FCW(b, LINP_FC_STAT, FCR(b, LINP_FC_STAT) | LINP_STAT_DELTARXBRK); }\n"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid g(void){ FCW(LINP_CT_BASE, LINP_CT_IR, FCR(LINP_CT_BASE, LINP_CT_IR) | LINP_IR_MR(0UL)); }\n"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid h(uint32_t b){ FCW(b, LINP_FC_FIFOSTAT, FCR(b, LINP_FC_FIFOSTAT)); }\n"))
        # not a W1C register: a read-modify-write of MCR is what the one-shots do and is allowed
        self.assertEqual(cl.hal_problems("x", hal + "\nvoid k(void){ FCW(LINP_CT_BASE, LINP_CT_MCR, FCR(LINP_CT_BASE, LINP_CT_MCR) | 1UL); }\n"), [])

    def test_a_register_outside_the_accessor_macros_and_a_second_assembly_statement_are_found(self):
        hal = cl.read(os.path.join(PORT, "src", "linp_hal_flexcomm.c"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid f(void){ *(volatile uint32_t *)0x40028000UL = 1UL; }\n"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid g(void){ __asm__ volatile(\"nop\"); }\n"))

    def test_a_library_routine_is_found(self):
        hal = cl.read(os.path.join(PORT, "src", "linp_hal_flexcomm.c"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid f(char *d, const char *s){ memcpy(d, s, 4U); }\n"))
        self.assertTrue(cl.library_problems("x", "#include <string.h>\nvoid f(void){}\n"))
        self.assertEqual(cl.library_problems("x", "#include <stdint.h>\nvoid f(void){}\n"), [])

    def test_the_part_table_is_complete(self):
        problems = []
        cl.check_tables(problems)
        self.assertEqual(problems, [])


class SharedSources(unittest.TestCase):
    def tool(self, *args):
        return run([sys.executable, "-I"] + list(args))

    def test_the_single_writer_rule_holds_for_the_shared_sources(self):
        """every shared field has one writer. This port runs the same CPU side and engine from interrupts at one priority, the command producer's critical section (PRIMASK) holding the engine's command
        entry: the order the rule checks (entry complete, then the index moves, then the engine is asked) is unchanged, so the lint is run as it is"""
        r = self.tool(os.path.join(support.HERE, "ports", "s12x-xgate", "check_single_writer.py"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_engine_is_still_in_the_xgate_subset(self):
        """the engine is shared with the XGATE port: a change made for this port must not leave the subset"""
        r = self.tool(os.path.join(support.HERE, "ports", "s12x-xgate", "check_xgate_subset.py"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_shared_sources_are_not_edited_by_this_port(self):
        """the port's wrappers include the shared sources whole: nothing of ports/common/engine/ is a copy or a patch of this port's (no linp_*_flexcomm name in it)"""
        for sub in ("src", "include"):
            for fn in os.listdir(os.path.join(SHARED, sub)):
                self.assertNotIn("flexcomm", read(os.path.join(SHARED, sub, fn)).lower(), fn)


STRICT = ["-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement", "-Wundef", "-Wcast-qual",
          "-Wpointer-arith", "-Wwrite-strings", "-Werror"]
SOURCES = ["linp_engine_flexcomm.c", "linp_cpu_flexcomm.c", "linp_seam_flexcomm.c", "linp_hal_flexcomm.c", "linp_isr_flexcomm.c"]
OWN = ["linp_hal_flexcomm.c", "linp_isr_flexcomm.c"]          # held to C90 too; the wrappers include shared sources, which the repository compiles as C99 + strict
SYNTAX_CONFIGS = {
    "target default (slot 0 on Flexcomm 3)": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3"], False),
    "target three slots, software-timed break, break character": (["LINP_NVIC_PRIO=1", "LINP_SCI0_ENABLED=1", "LINP_SCI1_ENABLED=1", "LINP_SCI2_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3",
                                                                   "LINP_SLOT1_FLEXCOMM=4", "LINP_SLOT2_FLEXCOMM=5", "LINP_FC_BREAK_MODE=1", "LINP_FC_BREAK_CHAR=1"], False),
    "target 96 MHz CTIMER, 48 MHz function clock, phy hook, CTIMER4": (["LINP_NVIC_PRIO=3", "LINP_SLOT0_FLEXCOMM=0", "LINP_CTIMER_HZ=96000000UL", "LINP_FC_HZ=48000000UL", "LINP_FC_CLKSEL=3",
                                                                       "LINP_FC_CLKDIV=1", "LINP_BOARD_HAS_PHY_HOOK=1", "LINP_TICK_CTIMER=4"], False),
    "host default": (["LINP_TARGET_HOST=1", "LINP_SLOT0_FLEXCOMM=3"], True),
    "host three slots, software-timed break": (["LINP_TARGET_HOST=1", "LINP_SCI0_ENABLED=1", "LINP_SCI1_ENABLED=1", "LINP_SCI2_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3", "LINP_SLOT1_FLEXCOMM=4",
                                               "LINP_SLOT2_FLEXCOMM=5", "LINP_FC_BREAK_MODE=1"], True),
}
# configurations the build must refuse, with the text of the message
REFUSED = {
    "no NVIC priority": (["LINP_SLOT0_FLEXCOMM=3"], "define LINP_NVIC_PRIO"),
    "no Flexcomm for the slot": (["LINP_NVIC_PRIO=2"], "define LINP_SLOT0_FLEXCOMM"),
    "no Flexcomm for slot 1": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_SCI1_ENABLED=1"], "define LINP_SLOT1_FLEXCOMM"),
    "no Flexcomm for slot 2": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_SCI2_ENABLED=1"], "define LINP_SLOT2_FLEXCOMM"),
    "priority 8": (["LINP_NVIC_PRIO=8", "LINP_SLOT0_FLEXCOMM=3"], "LINP_NVIC_PRIO is 0 to 7"),
    "priority -1": (["LINP_NVIC_PRIO=-1", "LINP_SLOT0_FLEXCOMM=3"], "LINP_NVIC_PRIO is 0 to 7"),
    "a raised level": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_RAISED=1"], "no raised interrupt level"),
    "function clock above 48 MHz": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_HZ=60000000UL"], "not above 48 MHz"),
    "bus clock that is not the function clock": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_BUS_HZ=48000000UL"], "defined by this port"),
    "timer clock that does not scale to 24 MHz": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_CTIMER_HZ=10000000UL"], "multiple of 24 MHz or a whole fraction"),
    "timer clock of zero": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_CTIMER_HZ=0UL"], "CTIMER's function clock in Hz"),
    "two slots on one module": (["LINP_NVIC_PRIO=2", "LINP_SCI0_ENABLED=1", "LINP_SCI1_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3", "LINP_SLOT1_FLEXCOMM=3"], "same Flexcomm module"),
    "slot 0 and 2 on one module": (["LINP_NVIC_PRIO=2", "LINP_SCI0_ENABLED=1", "LINP_SCI2_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3", "LINP_SLOT2_FLEXCOMM=3"], "same Flexcomm module"),
    "module 8": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=8"], "0 to 7"),
    "FCCLKSEL 1": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_CLKSEL=1"], "documented two ways"),
    "FCCLKSEL 7": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_CLKSEL=7"], "documented two ways"),
    "function clock divider 256": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_CLKDIV=256"], "documented two ways"),
    "tick on CTIMER 5": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_TICK_CTIMER=5"], "LINP_TICK_CTIMER is 0 to 4"),
    "timer clock source 7": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_CTIMER_CLKSEL=7"], "LINP_CTIMER_CLKSEL is 0 to 6"),
    "break mode 2": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_BREAK_MODE=2"], "LINP_FC_BREAK_MODE is 0 or 1"),
    "echo watchdog of one tick": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_ECHO_TICKS=1"], "LINP_FC_ECHO_TICKS is 2 to 255"),
    "drain bound of zero": (["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3", "LINP_FC_DRAIN_MAX=0"], "LINP_FC_DRAIN_MAX is 1 to 64"),
}


@unittest.skipUnless(compilers(), "no C compiler found")
class SyntaxAndConfiguration(unittest.TestCase):
    """every source of the port with the strictest flags the repository uses (-Werror), and the configurations the build must refuse. Syntax only: the models and the Arm build are other tests."""

    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory(prefix="lingen-fc-")
        d = cls._td.name
        cls.core = core_copy(os.path.join(d, "core"), patches=True)
        cls.core_inc = [os.path.join(cls.core, s) for s in ("include", "coreapi", "transport")]
        cls.gen = os.path.join(d, "gen")
        generate_into(support.BUS_LDF, os.path.join(support.FIXTURES, "bench_pair.toml"), cls.gen)
        cls.cc = compilers()[0]

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def syntax(self, path, defs, own, host, standin=None):
        std = ["-std=c90", "-pedantic"] if own else ["-std=c99"]
        if not host:
            defs = list(defs) + ["LINP_FC_NO_ASM=1"]
        incs = ["-I" + p for p in [self.gen, STUBS, os.path.join(PORT, "include"), os.path.join(SHARED, "include"), os.path.join(SHARED, "src"), SIM] + self.core_inc + [standin or STANDIN]]
        return run([self.cc, "-fsyntax-only"] + std + STRICT + ["-O1", "-DLINP_TRACE_DEPTH=16U"] + ["-D" + x for x in defs] + incs + [path])

    def test_every_source_in_every_supported_configuration(self):
        for name, (defs, host) in SYNTAX_CONFIGS.items():
            for src in SOURCES:
                for own in ([False, True] if (src in OWN and not host) else [False]):
                    with self.subTest(config=name, source=src, c90=own):
                        r = self.syntax(os.path.join(PORT, "src", src), defs, own, host)
                        self.assertEqual(r.returncode, 0, r.stderr[:3000])

    def test_each_refused_configuration_is_refused_with_its_message(self):
        for name, (defs, text) in REFUSED.items():
            with self.subTest(config=name):
                r = self.syntax(os.path.join(PORT, "src", "linp_hal_flexcomm.c"), defs, False, False)
                self.assertNotEqual(r.returncode, 0, "this configuration must not compile: %s" % defs)
                self.assertIn(text, r.stderr)

    def test_the_configuration_header_must_come_before_the_shared_one(self):
        """the shared linp_config.h gives its #ifndef defaults to whatever it meets first: a source that includes it before this port's configuration gets a clear error and not a build with the XGATE port's defaults"""
        with TempDir() as d:
            src = os.path.join(d, "t.c")
            with open(src, "w") as fh:
                fh.write('#include "linp_config.h"\n#include "linp_flexcomm_config.h"\nint main(void){return 0;}\n')
            r = self.syntax(src, ["LINP_NVIC_PRIO=2", "LINP_SLOT0_FLEXCOMM=3"], False, False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("must be included before linp_config.h", r.stderr)

    def test_a_part_without_a_module_the_build_uses(self):
        """PH1 (docs/PORT-CONTRACT.md): the target branch takes the bases and interrupt numbers from the SDK's device header; a slot's Flexcomm module or the tick's CTIMER that the
        part lacks stops the build with the #error that names it, and a module the build does not use may be missing"""
        defs = ["LINP_NVIC_PRIO=2", "LINP_SCI0_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3"]
        for drop, extra, text in (("FLEXCOMM3", [], "Flexcomm module 3 is not on the part"), ("CTIMER2", [], "the tick's CTIMER is not on the part"),
                                  ("FLEXCOMM6", [], None)):
            with self.subTest(drop):
                with TempDir() as d:
                    with open(os.path.join(STANDIN, "fsl_device_registers.h")) as fh:
                        lines = [l for l in fh.read().splitlines() if "STANDIN-%s */" % drop not in l]
                    with open(os.path.join(d, "fsl_device_registers.h"), "w") as fh:
                        fh.write("\n".join(lines) + "\n")
                    r = self.syntax(os.path.join(PORT, "src", "linp_hal_flexcomm.c"), defs + extra, False, False, standin=d)
                    if text is None:
                        self.assertEqual(r.returncode, 0, r.stderr[:2000])
                    else:
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn(text, r.stderr)

    def test_a_header_that_disagrees_with_the_part_table_is_refused(self):
        """the compile-time agreement of the part table and the header: a base, an interrupt number or a secure alias that differs stops the build"""
        defs = ["LINP_NVIC_PRIO=2", "LINP_SCI0_ENABLED=1", "LINP_SLOT0_FLEXCOMM=3"]
        for old, new, chk in (("#define FLEXCOMM3_BASE (0x40089000u)", "#define FLEXCOMM3_BASE (0x50089000u)", "linp_chk_fc3"),
                              ("FLEXCOMM5_IRQn = 19", "FLEXCOMM5_IRQn = 20", "linp_chk_fc5"), ("#define CTIMER2_BASE (0x40028000u)", "#define CTIMER2_BASE (0x40029000u)", "linp_chk_ct"),
                              ("#define __NVIC_PRIO_BITS 3U", "#define __NVIC_PRIO_BITS 4U", "linp_chk_prio")):
            with self.subTest(new):
                with TempDir() as d:
                    with open(os.path.join(STANDIN, "fsl_device_registers.h")) as fh:
                        text = fh.read()
                    self.assertIn(old, text)
                    with open(os.path.join(d, "fsl_device_registers.h"), "w") as fh:
                        fh.write(text.replace(old, new))
                    r = self.syntax(os.path.join(PORT, "src", "linp_hal_flexcomm.c"), defs, False, False, standin=d)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn(chk, r.stderr)

    def test_the_port_sources_are_what_the_syntax_run_covers(self):
        self.assertEqual(sorted(os.listdir(os.path.join(PORT, "src"))), sorted(SOURCES))


@unittest.skipUnless(compilers(), "no C compiler found")
class PortContract(unittest.TestCase):
    """T:port_contract_symbols with the port in the stub's place (tests/test_port_contract.py links tests/stubs/lin_port_stub.c): the port's objects define the documented LIN_DRV_* contract and
    nothing else outside their own namespace, need nothing but the host models and the board hook, and link with the core and each generated configuration with no undefined and no duplicate symbol"""

    def build(self, d, toml):
        cc = compilers()[0]
        return fc_build.build(cc, d, os.path.join(support.FIXTURES, toml), os.path.join(HERE, "c", "link_main.c"))

    def objects(self, d):
        return [os.path.join(d, "o_" + n + ".o") for n in fc_build.PORT_SOURCES]

    def test_the_port_defines_the_documented_contract_and_only_its_own_names_besides(self):
        doc = documented_symbols()
        self.assertEqual(len(doc), 19)
        with TempDir() as d:
            self.build(d, "bench_pair.toml")
            defined, undefined = set(), set()
            for o in self.objects(d):
                dfn, und = nm_symbols(compilers()[0], o)
                defined |= dfn
                undefined |= und
        self.assertTrue(set(doc) <= defined, "not defined by the port: %s" % sorted(set(doc) - defined))
        # besides the documented 19: the port's own names (linp_*, LINP_*), and the shared CPU side's LIN_DRV_GetTransmitStatus, which the core's contract table does not list (the S12 ports' CPU side has it too)
        strangers = sorted(n for n in defined if (n not in doc) and not re.match(r"(?i)linp_", n) and n != "LIN_DRV_GetTransmitStatus")
        self.assertEqual(strangers, [], "names outside the port's namespace")

    def test_the_port_needs_only_the_models_the_board_hook_and_the_core(self):
        with TempDir() as d:
            self.build(d, "bench_pair.toml")
            cc = compilers()[0]
            defined, undefined = set(), set()
            for o in self.objects(d):
                dfn, und = nm_symbols(cc, o)
                defined |= dfn
                undefined |= und
        needed = sorted(n for n in undefined - defined if not n.startswith("__stack_chk"))
        # what the port asks of the rest of the program: the core's callbacks and driver data (lin_*, l_*), the application's board hook, and on the host the register models
        stray = [n for n in needed if not re.match(r"(linp_host_|linp_board_|lin_|l_|LIN_|g_lin_|linp_)", n)]
        self.assertEqual(stray, [], "a library routine or an unknown symbol is needed: %s" % stray)

    def test_it_links_with_the_core_and_each_configuration(self):
        for label, toml in CONTRACT_CONFIGS:
            with self.subTest(config=label), TempDir() as d:
                exe = self.build(d, toml)               # fc_build.build links: an undefined or a duplicate symbol raises
                self.assertTrue(os.path.isfile(exe))


class ModelAgainstHeaders(unittest.TestCase):
    """the register models name registers by the port's own header (they read what the port reads); the manual's numbers are typed again in c/port_bench_fc.c (fc_register_constants_match_the_manual).
    Here: every register name the HAL writes or reads is defined in the port's headers"""

    def test_every_register_the_hal_touches_is_defined_in_the_header(self):
        hal = cl.strip_comments(read(os.path.join(PORT, "src", "linp_hal_flexcomm.c")))
        hdr = "".join(read(os.path.join(PORT, "include", n)) for n in ("linp_regs_lpc553x.h", "linp_hal_flexcomm.h", "linp_part_lpc5536.h", "linp_flexcomm_config.h"))
        names = set(re.findall(r"\b(LINP_(?:FC|SYSCON|CT|NVIC|IOCON)_[A-Z0-9_]+)\b", hal))
        names.discard("LINP_FC_NO_ASM")                        # a build switch of the syntax checks, not a register
        self.assertGreater(len(names), 20)
        for n in sorted(names):
            self.assertRegex(hdr, r"#define\s+%s\b" % re.escape(n), "%s is used by the HAL and not defined in the port's headers" % n)


if __name__ == "__main__":
    unittest.main()
