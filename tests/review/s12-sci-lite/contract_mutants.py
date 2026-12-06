# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The port check (tools/check_port.py) against the S12 SCI port's lite build (ports/s12-sci/lite/, portspec tests/ports/s12-sci/portspec-lite.toml): on a scratch copy of
ports/ and tests/ports/ the checks pass (the control), and each deliberately broken copy of the lite build makes the check of the rule it breaks fail with that rule's
code. One copy per mutant; the real tree is never edited. A mutant that no check reports is printed as SURVIVED (the findings it backs are in test_findings.py).

    python3 -I tests/review/s12-sci-lite/contract_mutants.py            # the table
    python3 -I -m unittest discover -s tests/review/s12-sci-lite -p contract_mutants.py -v

Scratch copies go under build/review-s12-sci-lite/ of this checkout."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import portspec  # noqa: E402
import manifest  # noqa: E402
import layering  # noqa: E402
import irq_model  # noqa: E402
import counters  # noqa: E402
import seam_link  # noqa: E402
import check_port  # noqa: E402
from port_check_mutants import copy_tree, edit  # noqa: E402
from support import compilers  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-s12-sci-lite")
SPEC = os.path.join("tests", "ports", "s12-sci", "portspec-lite.toml")
L = "ports/s12-sci/lite/"
MAN = L + "MANIFEST.toml"
ISR = L + "src/linp_isr_s12l.c"
WRAP = L + "src/linp_adapt_lite_s12l.c"                     # the wrapper of the shared lite adapter (the build's seam)
ADAPTER = "ports/common/engine/src/linp_adapt_lite.c"
CFG = L + "include/linp_s12l_config.h"
TICK = L + "src/linp_hal_s12l.c"


def lite(d):
    return portspec.Port(root=d, spec=os.path.join(d, SPEC))


def seam1(p):
    return seam_link.check(p, seam_link.CONFIGS[:1])


def everything(p):
    """every check of check_port but the suite (the suite compiles the repository's files, not the manifest's)"""
    return (manifest.check(p) + layering.check(p) + irq_model.check(p) + counters.check(p) + seam1(p) + check_port.suite_lists(p))


# (what, the rule the lite build claims, check, [(file, old, new)] (old None appends), the code the check must report)
MUTANTS = [
    ("core is not open or lite", "M1", manifest.check, [(MAN, 'core            = "lite"', 'core            = "both"')], "M1"),
    ("an unknown interrupt model", "M2", manifest.check, [(MAN, 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "TWO_LEVEL"')], "M2"),
    ("an unknown switch", "M3", manifest.check, [(MAN, "[switches]\n", "[switches]\nLINP_FAST = 1\n")], "M3"),
    ("a toolchain file that is in the repository", "M4", manifest.check,
     [(MAN, None, '\n[[toolchain_supplied]]\nname = "linp_hal_s12l.c"\nrole = "start-up"\nuse  = "in place"\n')], "M4"),
    ("a resource the configuration does not select", "M5", manifest.check, [(MAN, '"LINP_SCI1_ENABLED=1"', '"LINP_SCI1_ENABLED=0"')], "M5"),
    ("the tick channel the configuration does not select", "M5", manifest.check, [(MAN, '"LINP_TICK_TIM_CH=0"', '"LINP_TICK_TIM_CH=3"')], "M5"),
    ("an interrupt routine that does not exist", "M6", manifest.check, [(MAN, '"LINP_isr_sci2"', '"LINP_isr_sci9"')], "M6"),
    ("a named file is missing", "M0", manifest.check, [(MAN, '"linp_hal.h", "linp_s12l_config.h"]', '"linp_hal.h", "linp_s12l_gone.h"]')], "does not exist"),
    ("the port key is not the directory", "M0", manifest.check, [(MAN, 'port   = "s12-sci/lite"', 'port   = "s12-sci-lite"')], "the directory under ports/ is"),
    ("an include by path", "L2", layering.check, [(CFG, None, '\n#if 0\n#include "../../include/linp_part_g96.h"\n#endif\n')], "L2"),
    ("an interrupt routine that writes a register", "L3", layering.check,
     [(ISR, "    linp_hal_tick_ack();\n", "    linp_hal_tick_ack();\n    LINP_WR(&linp_sci0, 0U, 0U);\n")], "L3"),
    ("an interrupt routine that reaches a shared field", "L3", layering.check,
     [(ISR, "    linp_engine_sci(&linp_sci0);\n", "    linp_sci0.activity = 0U;\n    linp_engine_sci(&linp_sci0);\n")], "L3"),
    ("assembler outside the hardware layer", "L4", layering.check, [(WRAP, None, '\nstatic void linp_nop(void) { __asm__("nop"); }\n')], "L4"),
    ("a part name in the shared engine", "L1", layering.check, [("ports/common/engine/include/linp_engine.h", None, "\n#define LINP_FOR_S12G 1\n")], "L1"),
    ("a build whose model the portspec misstates", "I1", irq_model.check,
     [(SPEC, 'defines = []\nmodel = "ONE_LEVEL"', 'defines = []\nmodel = "RAISED_DOORBELL"')], "I1"),
    ("a declared model that is not the shipped build's", "I2", irq_model.check, [(MAN, 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "RAISED_DOORBELL"')], "I2"),
    ("the portspec's list is not the suite's", "P5", check_port.suite_lists, [(SPEC, '"refused_header_not_activity"]', '"refused_header_not_activity", "session"]')], "P1"),
    ("a seam function missing", "S1", seam1, [(ADAPTER, "l_u8 lite_port_idle(l_u8 ifc)", "l_u8 lite_port_idle_gone(l_u8 ifc)")], "S1"),
    ("a seam function defined twice (a port file defines one the adapter has)", "S1", seam1,
     [(TICK, None, "\nl_u8 lite_port_abort(l_u8 ifc)\n{\n    (void)ifc;\n    return 1U;\n}\n")], "S1"),
    ("a global outside the namespace", "S2", seam1, [(WRAP, None, "\nint stray_global = 1;\n")], "S2"),
    ("an undefined symbol", "S3", seam1, [(WRAP, None, "\nvoid undefined_thing(void);\nvoid linp_call_missing(void);\nvoid linp_call_missing(void) { undefined_thing(); }\n")], "S3"),
    ("the hardware layer's name missing (P2: every wrapper's #error)", "P2", seam1, [(L + "include/linp_hal.h", "#define LINP_HAL_IS_S12SCI_LITE 1\n", "")], "S3"),
    ("a one-interface adapter on a build of two SCIs (R9's #error)", "R9", seam1,
     [(CFG, "#ifndef LINP_LITE_INTERFACES\n#define LINP_LITE_INTERFACES 2\n", "#ifndef LINP_LITE_INTERFACES\n#define LINP_LITE_INTERFACES 1\n")], "S3"),
    ("a counter of the set narrowed", "C1", counters.check, [("ports/common/engine/include/linp_inst_dc.h", "linp_u32 brk;", "linp_u8 brk;")], "C1"),
    # the vendored tree (M8, S3 on what an integrator compiles): the seam-link check compiles the manifest's tree (RV-G96-01, fixed), so these are reported
    ("the adapter's wrapper left out of the manifest", "M8/S3", everything,
     [(MAN, '"linp_adapt_lite_s12l.c", "linp_data_s12l.c"', '"linp_data_s12l.c"')], ""),
    ("the configuration header left out of the manifest", "M8/S3", everything, [(MAN, '"linp_hal.h", "linp_s12l_config.h"]', '"linp_hal.h"]')], ""),
    ("the shared adapter left out of the manifest", "M8/S3", everything, [(MAN, '"linp_adapt_lite.c"', '"linp_adapt_lite_gone.c"')], ""),
]


def run_mutant(edits, check):
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        copy_tree(d)
        for rel, old, new in edits:
            edit(d, rel, old, new)
        return check(lite(d))


def table():
    rows = []
    for what, rule, check, edits, code in MUTANTS:
        try:
            problems = run_mutant(edits, check)
        except Exception as exc:                          # a check that cannot run counts as reporting the mutant, and is shown
            problems = ["(the check raised %s: %s)" % (type(exc).__name__, str(exc)[:200])]
        hit = [p for p in problems if (code in p if code else True)]
        rows.append((what, rule, check.__name__ if hasattr(check, "__name__") else str(check), "caught" if hit else "SURVIVED", (hit or problems or [""])[0][:160]))
    return rows


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteContractMutants(unittest.TestCase):
    def test_the_control_passes(self):
        os.makedirs(WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            copy_tree(d)
            self.assertEqual(everything(lite(d)), [])

    def test_each_claimed_rule_is_caught(self):
        for what, rule, check, edits, code in MUTANTS:
            if rule == "M8/S3":
                continue                                   # test_findings.py RV_G96_01
            with self.subTest(what):
                problems = run_mutant(edits, check)
                self.assertTrue(any(code in p for p in problems), "%s (%s): %s" % (what, rule, problems))


if __name__ == "__main__":
    for row in table():
        print("%-72s %-6s %-14s %-9s %s" % row)
