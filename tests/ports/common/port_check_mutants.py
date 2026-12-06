# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Every check of the port check (tools/check_port.py, tests/ports/common/) is mutation-checked, as the repository's other lints are: on a scratch copy of ports/ and
tests/ports/ the check passes (the control), and each deliberately broken copy makes it fail with that rule's code. One copy per mutant; the real tree is never edited."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
from support import compilers

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(support.ROOT, "tools"))  # check_port, check_part_header
import portspec  # noqa: E402
import manifest  # noqa: E402
import layering  # noqa: E402
import irq_model  # noqa: E402
import board_hook  # noqa: E402
import counters  # noqa: E402
import seam_link  # noqa: E402
import identity  # noqa: E402
import clock  # noqa: E402
import settings  # noqa: E402

ROOT = support.ROOT


def copy_tree(d):
    """ports/ and tests/ports/ (the specs, the suites, the models) of this checkout in d"""
    shutil.copytree(os.path.join(ROOT, "ports"), os.path.join(d, "ports"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(ROOT, "tests", "ports"), os.path.join(d, "tests", "ports"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(ROOT, "tests", "stubs"), os.path.join(d, "tests", "stubs"))
    shutil.copytree(os.path.join(ROOT, "lite", "include"), os.path.join(d, "lite", "include"))
    return d


def edit(d, rel, old, new, count=1):
    p = os.path.join(d, rel)
    if old == "DELETE":
        os.remove(p)
        return
    t = ""
    if os.path.isfile(p) or old is not None:
        with open(p, encoding="utf-8") as fh:
            t = fh.read()
    if old is None:
        t = t + new
    else:
        assert t.count(old) >= 1, "the text a mutant edits is not in %s any more: %r" % (rel, old)
        t = t.replace(old, new, count)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(t)


# contract version 1, M4 [[own]]: a register header of the S12 SCI port's own, generated from the reference manual, shipped and recorded (the control passes)
OWN_SOURCE = "MC9S12G reference manual, Rev. 1.27"
OWN_FILE = ("ports/s12-sci/include/linp_own_g96.h", None, "/* linp_own_g96.h: register names generated from the %s (a fixture of the port check) */\n" % OWN_SOURCE)
OWN_SHIP = ("ports/s12-sci/MANIFEST.toml", '"linp_part_g96.h", ', '"linp_own_g96.h", "linp_part_g96.h", ')
OWN_ROW = ("ports/s12-sci/MANIFEST.toml", None, '\n[[own]]\nname   = "linp_own_g96.h"\nrole   = "derivative-header"\npath   = "ports/s12-sci/include/linp_own_g96.h"\n'
           'source = "%s"\n' % OWN_SOURCE)
OWN = [OWN_FILE, OWN_SHIP, OWN_ROW]
# a JSON vector list ({vector: routine}, docs/PORT-CONTRACT.md M6) for the XGATE port, as its [[isr]] has it (the control passes)
VECTORS_JSON = ('{"LINP_CH_SCI0": "LINP_isr_sci0", "LINP_CH_SCI1": "LINP_isr_sci1", "LINP_CH_SCI2": "LINP_isr_sci2", "LINP_CH_SWT0": "LINP_isr_swt0", '
                '"LINP_CH_PIT0": "LINP_isr_tick"}\n')
VECTORS = [("ports/s12x-xgate/vectors.json", None, VECTORS_JSON),
           ("ports/s12x-xgate/MANIFEST.toml", 'vector_list     = "ports/s12x-xgate/INTEGRATION.md"', 'vector_list     = "ports/s12x-xgate/vectors.json"')]

# (name, check, port, [(file, old, new)], the rule's code that must be reported); old None appends
MUTANTS = [
    ("a named file is missing", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", '"linp_part_g96.h"', '"linp_part_gone.h"')], "does not exist"),
    ("an unknown core", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'core            = "open"', 'core            = "both"')], "M1"),
    ("an unknown interrupt model", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "TWO_LEVEL"')], "M2"),
    ("an unknown switch", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", "[switches]\n", "[switches]\nLINP_FAST = 1\n")], "M3"),
    ("a toolchain file that is in the repository", manifest.check, "s12-sci",
     [("ports/s12-sci/MANIFEST.toml", None, '\n[[toolchain_supplied]]\nname = "linp_engine.c"\nrole = "start-up"\nuse  = "in place"\n')], "M4"),
    ("a toolchain file with a role M4 does not know", manifest.check, "s08pa-sci",
     [("ports/s08pa-sci/MANIFEST.toml", None, '\n[[toolchain_supplied]]\nname = "mc9s08pa16.lib"\nrole = "library"\nuse  = "in place"\n')], "M4"),
    ("a resource the configuration does not select", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", '"LINP_SCI1_ENABLED=1"', '"LINP_SCI1_ENABLED=0"')], "M5"),
    ("an interrupt routine that does not exist", manifest.check, "s12x-xgate", [("ports/s12x-xgate/MANIFEST.toml", '"LINP_isr_swt0"', '"LINP_isr_swt9"')], "M6"),
    ("a board hook that is not the contract's", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", None, "\n[board_hook]\nlinp_board_led = { required = true }\n")], "M7"),
    ("a lite port's file the manifest does not name", manifest.check, "s08pa-sci", [("ports/s08pa-sci/src/linp_extra_s08pa.c", None, "/* extra */\n")], "M8"),
    ("a lite port's include that is neither shipped, in the lite core nor external", manifest.check, "s08pa-sci",
     [("ports/s08pa-sci/src/linp_isr_s08pa.c", None, '\n#include "linp_secret.h"\n')], "M8"),
    ("a lite port's external include outside an #if", manifest.check, "s08pa-sci", [("ports/s08pa-sci/src/linp_isr_s08pa.c", None, '\n#include "derivative.h"\n')], "M8"),
    ("a lite port's external include under only a header's include guard", manifest.check, "s08pa-sci",
     [("ports/s08pa-sci/include/linp_hal.h", "#define LINP_HAL_H\n", '#define LINP_HAL_H\n#include "linp_host_s08pa.h"\n')], "M8"),
    ("the port's DESIGN.md removed", manifest.check, "s12x-xgate", [("ports/s12x-xgate/DESIGN.md", "DELETE", None)], "P1"),
    ("the port's INTEGRATION.md removed", manifest.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/INTEGRATION.md", "DELETE", None)], "P1"),
    ("the integration guide's include path names another port", layering.check, "s08pa-sci",
     [("ports/s08pa-sci/INTEGRATION.md", None, "\nInclude path: `ports/s12-sci/include`, `ports/common/engine/include`.\n")], "L2"),
    ("a port macro inside a name in the shared engine", layering.check, "s08pa-sci", [("ports/common/engine/src/linp_engine.c", None, "\n#if defined(LINP_S08PA_CRYSTAL)\n#endif\n")], "L1"),
    ("a register address of a listed page in the shared engine", layering.check, "s08pa-sci", [("ports/common/engine/src/linp_engine.c", None, "\n#define LINP_SOME_REG 0x3088U\n")], "L1"),
    ("a peripheral address of the LPC55 in the shared engine", layering.check, "lpc55-flexcomm",
     [("ports/common/engine/src/linp_engine.c", None, "\n#define LINP_SOME_REG 0x40086000UL\n")], "L1"),
    ("an interrupt routine through a port accessor", layering.check, "s08pa-sci",
     [("ports/s08pa-sci/src/linp_isr_s08pa.c", None, "\nvoid linp_isr_extra(void);\nvoid linp_isr_extra(void) { (void)LINP_S08_RD(LINP_S08_R_S1); }\n")], "L3"),
    ("an interrupt routine by the part header's name", layering.check, "s08pa-sci",
     [("ports/s08pa-sci/src/linp_isr_s08pa.c", None, "\nvoid linp_isr_extra(void);\nvoid linp_isr_extra(void) { MTIM0_SC = 0x40U; }\n")], "L3"),
    ("a board fact as a variable", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\nextern const unsigned char linp_board_rxd;")], "B2"),
    ("a board fact as a macro", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\n#define LINP_BOARD_RXD 24U")], "B2"),
    ("a schema-1 port that declares no interrupt model", irq_model.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/MANIFEST.toml", "schema = 2", "schema = 1"), ("tests/ports/lpc55-flexcomm/portspec.toml", 'interrupt_model_declared = "ONE_LEVEL"', "")], "I2"),
    ("a part name in the shared engine", layering.check, "s12-sci", [("ports/common/engine/include/linp_engine.h", None, "\n#define LINP_XET256_ONLY 1\n")], "L1"),
    ("a register address in the shared engine", layering.check, "s12-sci", [("ports/common/engine/src/linp_engine.c", None, "\n#define LINP_SOME_REG 0x0123U\n")], "L1"),
    ("a part name in the shared SCI sequences", layering.check, "lpc55-flexcomm", [("ports/common/hal/linp_sci_v5.h", None, "\n#define LINP_SEQ_FOR_LPC5536 1\n")], "L1"),
    ("an include by path", layering.check, "s12-sci", [("ports/s12-sci/include/linp_part_g96.h", None, '\n#if 0\n#include "../../s12x-xgate/include/linp_hal.h"\n#endif\n')], "L2"),
    ("an interrupt routine that writes a register", layering.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/src/linp_isr_flexcomm.c", None, "\nvoid linp_isr_extra(linp_inst_t *p);\nvoid linp_isr_extra(linp_inst_t *p) { LINP_WR(p, 0U, 0U); }\n")], "L3"),
    ("assembler outside the hardware layer", layering.check, "s12-sci", [("ports/s12-sci/src/linp_isr_s12sci.c", None, '\nstatic void linp_nop(void) { __asm__("nop"); }\n')], "L4"),
    ("a build whose model the portspec misstates", irq_model.check, "s12-sci", [("tests/ports/s12-sci/portspec.toml", 'defines = ["LINP_SCI_IRQ_LEVEL=2", "LINP_TICK_IRQ_LEVEL=2"]\nmodel = "RAISED_DOORBELL"',
                                                                               'defines = ["LINP_SCI_IRQ_LEVEL=2", "LINP_TICK_IRQ_LEVEL=2"]\nmodel = "ONE_LEVEL"')], "I1"),
    ("a declared model that is not the shipped build's", irq_model.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "RAISED_DOORBELL"')], "I2"),
    ("a board-hook prototype changed", board_hook.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(int slot);")], "B1"),
    ("the transceiver hook outside its switch", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK\nvoid linp_board_lin_phy(unsigned slot, unsigned on);\n#endif",
       "void linp_board_lin_phy(unsigned slot, unsigned on);")], "B1"),
    ("a board fact in the board hook's header", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\nvoid linp_board_led(unsigned on);")], "B2"),
    ("a board hook where the portspec says none", board_hook.check, "s12x-xgate", [("ports/s12x-xgate/include/linp_board.h", None, "void linp_board_lin_pins(unsigned slot);\n")], "B3"),
    ("a counter of the set renamed", counters.check, "lpc55-flexcomm", [("ports/common/engine/include/linp_diag.h", "linp_u16 tick_merged;", "linp_u16 tick_mrg;")], "C1"),
    ("a counter of the set narrowed", counters.check, "s12-sci", [("ports/common/engine/include/linp_diag.h", "    unsigned long rx_ok;", "    linp_u16 rx_ok;")], "C1"),
    # contract version 1
    ("the bit-error count renamed", counters.check, "lpc55-flexcomm", [("ports/common/engine/include/linp_diag.h", "linp_u16 berr;              /* bit-error",
                                                                         "linp_u16 berr_n;            /* bit-error")], "C1"),
    ("an own header that does not name its source", manifest.check, "s12-sci", [OWN_FILE[:2] + ("/* linp_own_g96.h */\n",), OWN_SHIP, OWN_ROW], "M4"),
    ("an own header the manifest does not ship", manifest.check, "s12-sci", [OWN_FILE, OWN_ROW], "M4"),
    ("an own header with no source", manifest.check, "s12-sci", OWN[:2] + [(OWN_ROW[0], None, OWN_ROW[2].replace('source = "%s"\n' % OWN_SOURCE, ""))], "M4"),
    ("an own header where the toolchain supplies one", manifest.check, "s08pa-sci",
     [("ports/s08pa-sci/include/linp_own_pa16.h", None, "/* generated from the %s */\n" % OWN_SOURCE),
      ("ports/s08pa-sci/MANIFEST.toml", '"linp_board.h", ', '"linp_board.h", "linp_own_pa16.h", '),
      ("ports/s08pa-sci/MANIFEST.toml", None, '\n[[own]]\nname   = "linp_own_pa16.h"\nrole   = "derivative-header"\npath   = "ports/s08pa-sci/include/linp_own_pa16.h"\n'
       'source = "%s"\n' % OWN_SOURCE)], "M4"),
    ("a vector list that misses a routine", manifest.check, "s08pa-sci", [("ports/s08pa-sci/INTEGRATION.md", "`LINP_isr_mtim0`", "the tick's routine")], "M6"),
    ("a vector list with a routine the manifest lacks", manifest.check, "s12x-xgate", [("ports/s12x-xgate/INTEGRATION.md", None, "\n| spare | `LINP_isr_spare` |\n")], "M6"),
    ("a JSON vector list one pair off", manifest.check, "s12x-xgate", VECTORS[:1] + [(VECTORS[0][0], '"LINP_CH_PIT0": "LINP_isr_tick"', '"LINP_CH_PIT0": "LINP_isr_swt0"')] + VECTORS[1:], "M6"),
    ("a vector list outside the port", manifest.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/MANIFEST.toml", '"ports/lpc55-flexcomm/INTEGRATION.md"', '"docs/PORT-CONTRACT.md"')], "M6"),
    ("no [clock]", clock.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/MANIFEST.toml", "[clock]\n", "[clocks]\n")], "K1"),
    ("the port owns the clock", clock.check, "s08pa-sci", [("ports/s08pa-sci/MANIFEST.toml", 'set_by    = "application"', 'set_by    = "port"')], "K2"),
    ("a clock constant the build does not have", clock.check, "s08pa-sci", [("ports/s08pa-sci/MANIFEST.toml", 'constant  = "LINP_BUS_HZ"', 'constant  = "LINP_S08PA_BUS_HZ"')], "K3"),
    ("a clock constant that is not the divisor's", clock.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'constant  = "LINP_BUS_HZ"', 'constant  = "LINP_TICK_US"')], "K3"),
    ("a default the configuration does not give", clock.check, "s12x-xgate", [("ports/s12x-xgate/MANIFEST.toml", 'default   = "48000000UL"', 'default   = "24000000UL"')], "K4"),
    ("a default where the build stops", clock.check, "s08pa-sci", [("ports/s08pa-sci/MANIFEST.toml", 'default   = "none"', 'default   = "8000000UL"')], "K4"),
    ("\"none\" where the build has a default", clock.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/MANIFEST.toml", 'default   = "12000000UL"', 'default   = "none"')], "K4"),
    ("a tolerance section that does not exist", clock.check, "s08pa-sci", [("ports/s08pa-sci/MANIFEST.toml", 'tolerance = "DESIGN.md section 3.1"', 'tolerance = "DESIGN.md section 3.9"')], "K5"),
    ("a tolerance section without a temperature", clock.check, "s08pa-sci", [("ports/s08pa-sci/MANIFEST.toml", 'tolerance = "DESIGN.md section 3.1"', 'tolerance = "DESIGN.md section 4"')], "K5"),
    ("a default clock in a port written against version 1", clock.check, "s08pa-sci",
     [("ports/s08pa-sci/include/linp_s08pa_config.h", '#ifndef LINP_BUS_HZ\n#error "LINP_BUS_HZ: define the bus clock in Hz',
       '#ifndef LINP_BUS_HZ\n#define LINP_BUS_HZ 16000000UL\n#endif\n#if 0\n#error "LINP_BUS_HZ: define the bus clock in Hz'),
      ("ports/s08pa-sci/MANIFEST.toml", 'default   = "none"', 'default   = "16000000UL"')], "K4"),
    ("no tolerance statement in a port written against version 1", clock.check, "s08pa-sci",
     [("ports/s08pa-sci/MANIFEST.toml", 'tolerance = "DESIGN.md section 3.1"', 'tolerance = "not stated"')], "K5"),
    ("an 8-bit port with the trace on", settings.check, "s08pa-sci", [("ports/s08pa-sci/include/linp_s08pa_config.h", "#define LINP_TRACE_DEPTH 0U", "#define LINP_TRACE_DEPTH 16U")], "T1"),
]
SEAM_MUTANTS = [
    ("a seam function missing", "s12-sci", [("ports/common/engine/src/linp_cpu.c", "lin_status_t LIN_DRV_Deinit(", "lin_status_t LIN_DRV_Deinit_gone(")], "S1"),
    ("a global outside the namespace", "s12-sci", [("ports/s12-sci/src/linp_isr_s12sci.c", None, "\nint stray_global = 1;\n")], "S2"),
    ("an undefined symbol", "lpc55-flexcomm", [("ports/lpc55-flexcomm/src/linp_isr_flexcomm.c", None,
                                                "\nvoid undefined_thing(void);\nvoid linp_call_missing(void);\nvoid linp_call_missing(void) { undefined_thing(); }\n")], "S3"),
]


def port_of(d, name):
    return portspec.Port(name, root=d)


@unittest.skipUnless(compilers(), "no C compiler found")
class PortCheckMutants(unittest.TestCase):
    def test_the_controls_pass(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            for name in ("s12x-xgate", "s12-sci", "lpc55-flexcomm", "s08pa-sci"):
                p = port_of(d, name)
                for check in (manifest.check, layering.check, irq_model.check, board_hook.check, counters.check, clock.check, settings.check):
                    with self.subTest(port=name, check=check.__module__):
                        self.assertEqual([x for x in check(p) if not x.startswith("warning:")], [])

    def test_each_mutant_fails_its_check(self):
        seen = set()
        for what, check, port, edits, code in MUTANTS:
            with self.subTest(what):
                with tempfile.TemporaryDirectory() as d:
                    copy_tree(d)
                    for rel, old, new in edits:
                        edit(d, rel, old, new)
                    problems = check(port_of(d, port))
                    self.assertTrue(any(code in p for p in problems), "%s: %s" % (what, problems))
                    seen.add(code)
        for code in ("P1", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "L1", "L2", "L3", "L4", "I1", "I2", "B1", "B2", "B3", "C1",
                     "K1", "K2", "K3", "K4", "K5", "T1"):
            self.assertIn(code, seen, "no mutant for rule %s" % code)

    def test_the_counter_table_must_cover_the_set(self):
        saved = dict(counters.OPEN)
        try:
            del counters.OPEN["noise"]
            self.assertTrue(any("C2" in p for p in counters.check(port_of(ROOT, "s12-sci"))))
        finally:
            counters.OPEN.clear()
            counters.OPEN.update(saved)

    def test_a_port_without_the_bit_error_flag_reports_it_absent(self):
        """contract version 1, section 8: bit_errors (bit 17) is kept by the open-core ports, absent on a port without the flag (the S08PA, even with the full
        counter block) and on a direct-call port whose counter block is the common set; C3 fails a table that maps it on a port without the flag"""
        self.assertEqual(counters.presence(port_of(ROOT, "s12-sci")), 0x3FFFF)
        s08 = port_of(ROOT, "s08pa-sci")
        s08.spec = dict(s08.spec, defines=s08.spec["defines"] + ["LINP_COUNTERS=2"])
        self.assertEqual(counters.presence(s08), 0x10FFE)
        self.assertEqual(counters.check(s08), [])
        saved = counters.table_of
        try:
            counters.table_of = lambda port: counters.LITE2
            self.assertTrue(any("C3" in p for p in counters.check(s08)))
        finally:
            counters.table_of = saved
        lite = portspec.Port(spec=os.path.join(HERE, "fixtures", "s12-sci-lite.toml"))
        lite.spec = dict(lite.spec, defines=lite.spec["defines"] + ["LINP_COUNTERS=2"])
        self.assertEqual(counters.presence(lite), 0x30FFE, "the S12 SCI has the flag: the full block keeps bit_errors")

    def test_the_version_1_controls_pass(self):
        """an own header shipped and recorded, a JSON vector list that is the [[isr]] list, the clock tables as the ports ship them (warnings only)"""
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            for rel, old, new in OWN + VECTORS:
                edit(d, rel, old, new)
            self.assertEqual(manifest.check(port_of(d, "s12-sci")), [])
            self.assertEqual(manifest.check(port_of(d, "s12x-xgate")), [])
        self.assertEqual(clock.check(port_of(ROOT, "s08pa-sci")), [], "the S08PA states its tolerance (DESIGN.md section 3.1)")
        for name in ("s12x-xgate", "s12-sci", "lpc55-flexcomm"):
            with self.subTest(name):
                self.assertEqual([p[:11] for p in clock.check(port_of(ROOT, name))], ["warning: K5"])

    def test_the_seam_link_control_and_its_mutants(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            self.assertEqual(seam_link.check(port_of(d, "s12-sci"), seam_link.CONFIGS[:1]), [])
        for what, port, edits, code in SEAM_MUTANTS:
            with self.subTest(what):
                with tempfile.TemporaryDirectory() as d:
                    copy_tree(d)
                    for rel, old, new in edits:
                        edit(d, rel, old, new)
                    problems = seam_link.check(port_of(d, port), seam_link.CONFIGS[:1])
                    self.assertTrue(any(code in p for p in problems), "%s: %s" % (what, problems))

    def test_the_portspec_lists_must_be_the_suites(self):
        import check_port
        self.assertEqual(check_port.suite_lists(port_of(ROOT, "s12-sci")), [])
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            edit(d, "tests/ports/s12-sci/portspec.toml", '"rx_data_bytes_are_events"', '"rx_data_bytes_are_events", "session"')
            self.assertTrue(any("P1" in p for p in check_port.suite_lists(port_of(d, "s12-sci"))))

    def test_identity_level2_sees_a_changed_shared_file(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            self.assertEqual(identity.level2({"base": ROOT, "tip": d})[0], [])
            edit(d, "ports/common/engine/src/linp_engine.c", "linp_engine.c - the LIN byte engine", "linp_engine.c - the LIN byte engine,")
            self.assertTrue(identity.level2({"base": ROOT, "tip": d})[0])


def sub_build(d, name="alt"):
    """a second build of the S08PA port in ports/s08pa-sci/<name>/ of a scratch copy: its own include/, src/, manifest and portspec (no `sources`, no `incs`)"""
    import re
    top = os.path.join(d, "ports", "s08pa-sci")
    for sub in ("include", "src"):
        shutil.copytree(os.path.join(top, sub), os.path.join(top, name, sub))
    with open(os.path.join(top, "MANIFEST.toml"), encoding="utf-8") as fh:
        man = fh.read()
    man = man.replace('from  = "ports/s08pa-sci/include"', 'from  = "ports/s08pa-sci/%s/include"' % name).replace('from  = "ports/s08pa-sci/src"', 'from  = "ports/s08pa-sci/%s/src"' % name)
    man = re.sub(r'(?m)^port\s*=\s*"s08pa-sci"', 'port   = "s08pa-sci/%s"' % name, man)
    with open(os.path.join(top, name, "MANIFEST.toml"), "w", encoding="utf-8") as fh:
        fh.write(man)
    with open(os.path.join(d, "tests", "ports", "s08pa-sci", "portspec.toml"), encoding="utf-8") as fh:
        spec = fh.read()
    spec = spec.replace('name = "s08pa-sci"\n', 'name = "s08pa-sci"\nport_dir = "s08pa-sci/%s"\n' % name)
    path = os.path.join(d, "tests", "ports", "s08pa-sci", "portspec-%s.toml" % name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(spec)
    return portspec.Port(root=d, spec=path)


@unittest.skipUnless(compilers(), "no C compiler found")
class SecondBuildInASubdirectory(unittest.TestCase):
    """contract P6: a port may hold a second build in a subdirectory with its own manifest and portspec; the checks find its sources from its manifest, its
    documents in the port's directory, and the seam-link check compiles its own src/ (no `sources` list needed)"""

    def test_the_checks_pass_on_a_sub_build(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            p = sub_build(d)
            self.assertTrue(p.dir.endswith(os.path.join("s08pa-sci", "alt")))
            for check in (manifest.check, layering.check, board_hook.check):
                with self.subTest(check.__module__):
                    self.assertEqual(check(p), [])
            self.assertEqual(seam_link.check(p, seam_link.CONFIGS[:1]), [])

    def test_the_seam_link_check_compiles_the_manifests_files(self):
        """RV-G96-01: a second build whose manifest leaves out a source the build needs fails the seam-link check (it compiles the vendored tree)"""
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            sub_build(d)
            edit(d, "ports/s08pa-sci/alt/MANIFEST.toml", '"linp_hal_s08pa.c", ', "")         # the hardware layer the engine calls
            p = portspec.Port(root=d, spec=os.path.join(d, "tests", "ports", "s08pa-sci", "portspec-alt.toml"))
            self.assertTrue(seam_link.check(p, seam_link.CONFIGS[:1]))

    def test_the_manifests_port_is_the_directory_under_ports(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            sub_build(d)
            edit(d, "ports/s08pa-sci/alt/MANIFEST.toml", 'port   = "s08pa-sci/alt"', 'port   = "alt"')
            p = portspec.Port(root=d, spec=os.path.join(d, "tests", "ports", "s08pa-sci", "portspec-alt.toml"))
            self.assertTrue(any("directory under ports/" in x for x in manifest.check(p)))

    def test_a_sub_build_file_its_manifest_does_not_name(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            p = sub_build(d)
            edit(d, "ports/s08pa-sci/alt/src/linp_extra_alt.c", None, "/* extra */\n")
            self.assertTrue(any("M8" in x and "alt/src/linp_extra_alt.c" in x for x in manifest.check(p)))


class ToolchainRoles(unittest.TestCase):
    """contract M4: the device source and the run-time library are toolchain-supplied roles beside the derivative header and the start-up file"""

    def test_the_four_roles_are_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            edit(d, "ports/s08pa-sci/MANIFEST.toml", None, '\n[[toolchain_supplied]]\nname = "mc9s08pa16.c"\nrole = "device-source"\nuse  = "in place"\n'
                 '\n[[toolchain_supplied]]\nname = "ansiis.lib"\nrole = "runtime-library"\nuse  = "in place"\n')
            self.assertEqual([p for p in manifest.check(port_of(d, "s08pa-sci")) if "M4" in p], [])


@unittest.skipUnless(shutil.which("unifdef"), "no unifdef")
class IdentityChangedSwitch(unittest.TestCase):
    """identity level 2 with --changed-switch (a change under an old switch): the kept branch is compared token for token in every combination of the other
    switches; the other branches may change"""

    ENGINE = "ports/common/engine/src/linp_engine.c"
    ONE = "#if LINP_HAS_BREAK_WINDOW\n        if ((m == LINP_M_IDLE) || (m == LINP_M_WK))\n"
    HAL = "ports/s12x-xgate/include/linp_hal.h"
    TARGET = '#include "derivative.h"\n'
    HOST = "#define LINP_TIME16() linp_host_time16()\n"

    def level2(self, edits, allow, changed=None):
        with tempfile.TemporaryDirectory() as d:
            copy_tree(d)
            for rel, old, new in edits:
                edit(d, rel, old, new)
            return identity.level2({"base": ROOT, "tip": d}, allow, changed)[0]

    def test_a_change_in_the_other_branch_of_an_old_switch_fails_without_the_option(self):
        self.assertTrue(self.level2([(self.ENGINE, self.ONE, self.ONE + "        p->ign = 1U;\n")], ["linp_engine.c"]))

    def test_it_passes_with_the_switch_named_at_its_kept_value(self):
        self.assertEqual(self.level2([(self.ENGINE, self.ONE, self.ONE + "        p->ign = 1U;\n")], ["linp_engine.c"], {"LINP_HAS_BREAK_WINDOW": "0"}), [])

    def test_a_change_in_the_kept_branch_still_fails(self):
        self.assertTrue(self.level2([(self.ENGINE, "static void set_mode(linp_inst_t *p, linp_u8 m)\n{\n",
                                      "static void set_mode(linp_inst_t *p, linp_u8 m)\n{\n    p->ign = 1U;\n")], ["linp_engine.c"], {"LINP_HAS_BREAK_WINDOW": "0"}))

    def test_a_ports_own_file_target_branch_change(self):
        target = [(self.HAL, self.TARGET, self.TARGET + "#define LINP_RV_TARGET_ONLY 1\nextern int linp_rv_target_only;\n")]
        self.assertTrue(self.level2(target, ["linp_hal.h"]), "control: a port's own file that differs in code fails")
        self.assertEqual(self.level2(target, ["linp_hal.h"], {"LINP_TARGET_HOST": "1"}), [])
        self.assertTrue(self.level2([(self.HAL, self.HOST, self.HOST + "extern int linp_rv_host_too;\n")], ["linp_hal.h"], {"LINP_TARGET_HOST": "1"}),
                        "a change in the host branch, which the host builds compile, fails")


class IdentityListedChanges(unittest.TestCase):
    """a level-1 output change is listed (--accept hunks, --changed-units), never excused by a switch; --changed-switch takes only a switch the base
    names, and level 1 compares the S08PA port's direct-call builds"""

    ACCEPT = [{"units": ["s08pa-sci:* / linp_engine_s08pa.c"], "before": "", "after": ": 0xFFU", "why": "w"}]

    def test_a_unit_differing_by_its_accepted_hunk_passes(self):
        a, b = identity.tokens("x = p -> id ;"), identity.tokens("x = p -> id : 0xFFU ;")
        self.assertEqual(identity.accepted_hunks(self.ACCEPT, ("s08pa-sci:field build", "linp_engine_s08pa.c"), a, b), ([0], None))

    def test_another_hunk_or_another_unit_fails(self):
        a, b = identity.tokens("for ( i = 0U ; i < 2U ; i ++ ) x = p -> id ;"), identity.tokens("for ( i = 0U ; i < 1U ; i ++ ) x = p -> id : 0xFFU ;")
        self.assertEqual(identity.accepted_hunks(self.ACCEPT, ("s08pa-sci:field build", "linp_engine_s08pa.c"), a, b)[1], ("2U", "1U"))
        a, b = identity.tokens("x = p -> id ;"), identity.tokens("x = p -> id : 0xFFU ;")
        self.assertIsNotNone(identity.accepted_hunks(self.ACCEPT, ("s08pa-sci:field build", "linp_isr_s08pa.c"), a, b)[1])

    def test_level1_builds_the_s08pa_direct_call_units(self):
        units = identity.s08pa_builds(ROOT)
        self.assertIn("s08pa-sci:field build", {c for c, _, _ in units})
        self.assertIn("linp_engine_s08pa.c", {os.path.basename(s) for _, s, _ in units})

    # Expected to fail: identity.py has no level-1 recorder for the S12 SCI lite build (no s12l_builds beside s08pa_builds), so level 1 does not compare the
    # tokens of that build's units; a change of the shared engine that alters only that build is not caught at level 1.
    @unittest.expectedFailure
    def test_level1_builds_the_s12_sci_lite_direct_call_units(self):
        """the S12 SCI lite build is the one host build of the shared engine in direct-call form with the bit-error flag (RV-PC2-05): level 1 records its units"""
        builds = getattr(identity, "s12l_builds", None)
        self.assertIsNotNone(builds, "level 1 records no S12 SCI lite build")
        units = builds(ROOT)
        self.assertIn("linp_engine_s12l.c", {os.path.basename(s) for _, s, _ in units})

    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_a_switch_the_unit_cannot_see_is_not_another_value(self):
        src = os.path.join(ROOT, "ports", "s08pa-sci", "src", "linp_isr_s08pa.c")
        args = next(a for c, s, a in identity.s08pa_builds(ROOT) if s == src and c == "s08pa-sci:field build")
        cc = compilers()[0]
        self.assertIsNone(identity.off_branch(cc, src, args, {"LINP_LITE_INTERFACES": "1"}))
        self.assertEqual(identity.off_branch(cc, src, args, {"LINP_DIRECT_CALL": "0"}), ("LINP_DIRECT_CALL", "1"), "control: an old switch at another value")

    def test_changed_switch_fails_on_a_name_the_base_lacks(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "identity.py"), "--base", "HEAD", "--tip", "HEAD", "--work", d, "--levels", "",
                                "--changed-switch", "LINP_NO_SUCH_SWITCH=1"], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--new-switch", r.stdout)


@unittest.skipUnless(compilers(), "no C compiler found")
class PortCheckLiteFixture(unittest.TestCase):
    """the first user of the lite adapter (fixtures/s12-sci-lite.toml) through the checks that a lite port gets: its 13 seam symbols, and the counter set's lite table"""

    def test_the_lite_seam_links(self):
        p = portspec.Port(spec=os.path.join(HERE, "fixtures", "s12-sci-lite.toml"))
        self.assertEqual(seam_link.check(p, seam_link.CONFIGS[:1]), [])
        self.assertEqual(counters.check(p), [])
        self.assertEqual(counters.presence(p), 0x30FFE, "the fixture is an XET256 build, LINP_COUNTERS 2: the full block, with bit_errors")


class PartHeaderCheck(unittest.TestCase):
    """tools/check_part_header.py on fixture headers of our own that imitate the declaration form of the two kinds it reads (a toolchain's derivative header
    with CodeWarrior placements, an SDK's defines): agreement, a wrong address, bit, vector or base, a name the header lacks, an optional one, a byte of a
    16-bit object, the naming list"""

    CW = ("#define REG_BASE 0x0000\nextern volatile SCI1SR1STR _SCI1SR1 @(REG_BASE + 0x000000D4UL);\n#define SCI1SR1 _SCI1SR1.Byte\r\n"
          "extern volatile SCI1BDSTR _SCI1BD @(REG_BASE + 0x000000D0UL);\n        #define SCI1BDL _SCI1BD.Overlap_STR.SCI1ACR1STR.Byte\n"
          "#define SCI1SR1_RDRF_MASK 32U\n#define VectorNumber_Vsci1 21U\nextern volatile MTIM0_SCSTR _MTIM0_SC @0x00000018;\n#define MTIM0_SC _MTIM0_SC.Byte\n")
    FACTS = ('unit = "linp_cpu.c"\n[[fact]]\nkind = "address"\nours = "LINP_SCI_BASE_OF(1U) + LINP_SCI_SR1"\nheader = "SCI1SR1"\nrm = "SCISR1"\n'
             '[[fact]]\nkind = "address"\nours = "LINP_SCI_BASE_OF(1U) + LINP_SCI_BDL"\nheader = "SCI1BDL"\nrm = "SCIBDL"\noffset = 1\n'
             '[[fact]]\nkind = "mask"\nours = "LINP_SR1_RDRF"\nheader = "SCI1SR1_RDRF_MASK"\nrm = "SCISR1 RDRF"\n'
             '[[fact]]\nkind = "vector"\nours = "LINP_CH_SCI1"\nheader = "Vsci1"\nrm = "SCI1"\ntransform = "0x7F - n"\n')

    def run_check(self, header, facts, port="s12x-xgate"):
        import check_part_header as cph
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "facts.toml")
            with open(f, "w") as fh:
                fh.write(facts)
            return cph.check(port, [header], f)

    def test_agreement_and_each_kind_of_disagreement(self):
        rows, problems = self.run_check(self.CW, self.FACTS)
        self.assertEqual(problems, [])
        self.assertEqual([r["result"] for r in rows], ["agree"] * 4)
        for old, new in (("0x000000D4UL", "0x000000D5UL"), ("32U", "16U"), ("21U", "22U"), ("0x000000D0UL", "0x000000D8UL")):
            with self.subTest(new):
                self.assertTrue(self.run_check(self.CW.replace(old, new), self.FACTS)[1])

    def test_a_missing_name_fails_unless_optional(self):
        cw = self.CW.replace("#define SCI1SR1_RDRF_MASK 32U\n", "")
        self.assertTrue(any("has no SCI1SR1_RDRF_MASK" in p for p in self.run_check(cw, self.FACTS)[1]))
        facts = self.FACTS.replace('rm = "SCISR1 RDRF"\n', 'rm = "SCISR1 RDRF"\noptional = true\n')
        self.assertEqual(self.run_check(cw, facts)[1], [])

    def test_the_sdk_form(self):
        with open(os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm", "standin", "fsl_device_registers.h")) as fh:
            sdk = fh.read()
        facts = ('[[fact]]\nkind = "define"\nours = "LINP_PART_FC_BASE(5)"\nheader = "FLEXCOMM5_BASE"\nrm = "FLEXCOMM5"\n'
                 '[[fact]]\nkind = "define"\nours = "LINP_PART_FC_IRQ(5)"\nheader = "FLEXCOMM5_IRQn"\nrm = "FLEXCOMM5"\n'
                 '[[fact]]\nkind = "define"\nours = "LINP_PART_CT_IRQ(2)"\nheader = "CTIMER2_IRQn"\nrm = "CTIMER2"\n')
        self.assertEqual(self.run_check(sdk, facts, "lpc55-flexcomm")[1], [])
        self.assertTrue(self.run_check(sdk.replace("FLEXCOMM5_IRQn = 19", "FLEXCOMM5_IRQn = 20"), facts, "lpc55-flexcomm")[1])

    def test_the_naming_list(self):
        import check_part_header as cph
        self.assertEqual(cph.naming("SCISR1", "SCI0SR1"), ["instance number"])
        self.assertEqual(cph.naming("SCISR1 RDRF", "SCI0SR1_RDRF_MASK"), ["suffix _MASK", "instance number"])
        self.assertEqual(cph.naming("SCIS1", "SCI1_S1"), ["instance number", "separator"])
        self.assertEqual(cph.naming("MTIM0_SC", "MTIM0_SC"), [])
        self.assertEqual(cph.naming("TCNT", "ECT_TCNT"), ["other"])

    def test_every_port_has_facts_that_evaluate(self):
        import check_part_header as cph
        import tomllib
        for port in ("s12x-xgate", "s08pa-sci", "lpc55-flexcomm", "s12-sci"):
            with self.subTest(port):
                with open(os.path.join(ROOT, "tools", "part_header", port + ".toml"), "rb") as fh:
                    spec = tomllib.load(fh)
                rows, problems = cph.check(port, [""])
                self.assertEqual(len(rows), len(spec["fact"]))
                self.assertTrue(all(r["our_value"] is not None for r in rows), port)
