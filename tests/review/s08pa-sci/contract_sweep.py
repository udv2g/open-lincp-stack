# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review sweep of the S08PA SCI port against docs/PORT-CONTRACT.md at version 0 (its changes since are in its section 15): for each rule that tools/check_port.py claims for this port, a deliberately broken copy of
the port and whether the check the contract names fails it; and for the rules the contract gives to "the build", a host compile of the port that must stop.

    python3 -I tests/review/s08pa-sci/contract_sweep.py [--json FILE]

Copies live under build/review-s08pa-sweep/ of this checkout; the real tree is never edited. One line per mutant: CAUGHT or MISSED, the rule, what was broken,
and the check's first problem (or the compiler's first error). Exit status 0 always (a list for the review); test_findings.py holds the reproducers that
must fail."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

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
import board_hook  # noqa: E402
import counters  # noqa: E402
import seam_link  # noqa: E402
from port_check_mutants import copy_tree, edit  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-s08pa-sweep")
PORT = "s08pa-sci"
MAN = "ports/s08pa-sci/MANIFEST.toml"
SPEC = "tests/ports/s08pa-sci/portspec.toml"
ISR = "ports/s08pa-sci/src/linp_isr_s08pa.c"
HAL_C = "ports/s08pa-sci/src/linp_hal_s08pa.c"
BOARD = "ports/s08pa-sci/include/linp_board.h"
ISR_TAIL = "    linp_hal_tick_ack();\n    linp_adapt_lite_tick();\n}"


def suite_lists(port):
    import check_port
    return check_port.suite_lists(port)


# (rule, what, check, [(file, old, new)], the code that must be reported; None: any problem)
MUTANTS = [
    ("M0", "a named file is missing", manifest.check, [(MAN, '"linp_isr_s08pa.c"', '"linp_isr_gone.c"')], None),
    ("M1", "an unknown core", manifest.check, [(MAN, 'core            = "lite"', 'core            = "both"')], "M1"),
    ("M2", "an unknown interrupt model", manifest.check, [(MAN, 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "TWO_LEVEL"')], "M2"),
    ("M3", "a switch that is not the contract's", manifest.check, [(MAN, "[switches]\n", "[switches]\nLINP_FAST = \"1\"\n")], "M3"),
    ("M4", "a toolchain-supplied name that is a file of the repository", manifest.check, [(MAN, 'name = "Start08.c"', 'name = "linp_hal_s08pa.c"')], "M4"),
    ("M4", "a toolchain-supplied file with a role the contract does not have", manifest.check, [(MAN, 'role = "start-up"', 'role = "device-source"')], "M4"),
    ("M5", "a resource selected by a value the configuration does not have", manifest.check, [(MAN, '"LINP_S08PA_SCI=1"', '"LINP_S08PA_SCI=0"')], "M5"),
    ("M6", "an interrupt routine the sources do not define", manifest.check, [(MAN, 'routine = "LINP_isr_mtim0"', 'routine = "LINP_isr_mtim9"')], "M6"),
    ("M7", "a board hook that is not the contract's", manifest.check, [(MAN, "linp_board_lin_phy  = { required = false }", "linp_board_led = { required = false }")], "M7"),
    ("L1", "a part name (MTIM0_) in the shared engine", layering.check, [("ports/common/engine/include/linp_engine.h", None, "\n#define LINP_ONLY_FOR_MTIM0_SC 1\n")], "L1"),
    # the addresses: SCI1 at 0x3088 (MC9S08PA16 Reference Manual, Rev. 3, 15.3) and MTIM0_SC at 0x0018 (13.6), as the table of ports/s08pa-sci/DESIGN.md
    # section 2 gives them
    ("L1", "an S08PA register address (0x3088U, SCI1) in the shared engine", layering.check,
     [("ports/common/engine/src/linp_engine.c", None, "\n#define LINP_SOME_REG 0x3088U\n")], "L1"),
    ("L1", "a port switch (LINP_S08PA_CRYSTAL) tested in the shared engine", layering.check,
     [("ports/common/engine/src/linp_engine.c", None, "\n#if defined(LINP_S08PA_CRYSTAL)\n#define LINP_RV_X 1\n#endif\n")], "L1"),
    ("L1", "a part name at the start of a name (MTIM0_SC) in the shared engine (control)", layering.check,
     [("ports/common/engine/include/linp_engine.h", None, "\n#define MTIM0_SC_SHARED 1\n")], "L1"),
    ("L1", "a direct-page register address (0x0018U, MTIM0_SC) in the shared engine (control: the form the check knows)", layering.check,
     [("ports/common/engine/src/linp_engine.c", None, "\n#define LINP_SOME_REG 0x0018U\n")], "L1"),
    ("L2", "an include by path", layering.check, [("ports/s08pa-sci/include/linp_hal.h", "#include \"linp_board.h\"", "#include \"linp_board.h\"\n#if 0\n#include \"../../s12-sci/include/linp_hal.h\"\n#endif")], "L2"),
    ("L3", "the tick routine acknowledges MTIM0 itself through the layer's LINP_S08_WR", layering.check,
     [(ISR, ISR_TAIL, "    LINP_S08_WR(LINP_S08_R_MTIM_SC, LINP_S08_MTIM_SC_TOIE);\n    linp_adapt_lite_tick();\n}")], "L3"),
    ("L3", "the tick routine reads the SCI's status through LINP_S08_RD", layering.check,
     [(ISR, ISR_TAIL, "    (void)LINP_S08_RD(LINP_S08_R_S1);\n" + ISR_TAIL)], "L3"),
    ("L3", "the tick routine writes MTIM0_SC by the part header's name (a target build)", layering.check,
     [(ISR, ISR_TAIL, "#if !defined(LINP_TARGET_HOST)\n    MTIM0_SC = 0x40U;\n#endif\n    linp_adapt_lite_tick();\n}")], "L3"),
    ("L3", "the tick routine writes through LINP_WR (control: the form the check knows)", layering.check,
     [(ISR, ISR_TAIL, "    LINP_WR(&linp_sci1, LINP_S08_C2, 0U);\n" + ISR_TAIL)], "L3"),
    ("L3", "the SCI routine reads the block's mode (control)", layering.check,
     [(ISR, "    linp_engine_sci(&linp_sci1);\n", "    if (linp_sci1.mode != 0U) { linp_engine_sci(&linp_sci1); }\n")], "L3"),
    ("L4", "assembler in the interrupt routines' file", layering.check, [(ISR, ISR_TAIL, "    __asm NOP;\n" + ISR_TAIL)], "L4"),
    ("I1", "a build whose model the portspec misstates", irq_model.check,
     [(SPEC, 'defines = []\nmodel = "ONE_LEVEL"', 'defines = []\nmodel = "RAISED_DOORBELL"')], "I1"),
    ("I2", "a declared model that is not the shipped build's", irq_model.check, [(MAN, 'interrupt_model = "ONE_LEVEL"', 'interrupt_model = "RAISED_DOORBELL"')], "I2"),
    ("B1", "the pins hook's prototype changed", board_hook.check, [(BOARD, "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(int slot);")], "B1"),
    ("B1", "the transceiver hook outside its switch", board_hook.check,
     [(BOARD, "#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK\nvoid linp_board_lin_phy(unsigned slot, unsigned on);\n#endif",
       "void linp_board_lin_phy(unsigned slot, unsigned on);")], "B1"),
    ("B2", "a board fact (a function) in the hook's header", board_hook.check,
     [(BOARD, "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\nvoid linp_board_led(unsigned on);")], "B2"),
    ("B2", "a board fact (a macro) in the hook's header", board_hook.check,
     [(BOARD, "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\n#define LINP_BOARD_SCI_PINS_PTB 1")], "B2"),
    ("B3", "the portspec says no hook but the header exists", board_hook.check, [(SPEC, 'board_hook = "required"', 'board_hook = "none"')], "B3"),
    ("C1", "a counter of the common set narrowed in the direct-call block", counters.check,
     [("ports/common/engine/include/linp_inst_dc.h", "linp_u16 ovr;", "linp_u8 ovr;"), (SPEC, '"LINP_BUS_HZ=8000000UL"]', '"LINP_BUS_HZ=8000000UL", "LINP_COUNTERS=1"]')], "C1"),
    ("P5", "the portspec's not_on_a_port list is not the suite's", suite_lists,
     [(SPEC, 'not_on_a_port = ["rx_data_bytes_are_events", "sleep_and_wake"]', 'not_on_a_port = ["rx_data_bytes_are_events"]')], None),
]

SEAM_MUTANTS = [
    ("S1", "a seam function missing (lite_port_rx_count renamed)", [("ports/common/engine/src/linp_adapt_lite.c", "l_u8 lite_port_rx_count(l_u8 ifc)", "l_u8 lite_port_rx_count_gone(l_u8 ifc)")], "S1"),
    ("S1", "lite_cs_leave missing", [("ports/common/engine/src/linp_adapt_lite.c", "void lite_cs_leave(l_u8 saved)", "void lite_cs_leave_gone(l_u8 saved)")], "S1"),
    ("S2", "a global outside the namespace", [(ISR, None, "\nint stray_global = 1;\n")], "S2"),
    ("S3", "an undefined symbol", [(HAL_C, None, "\nvoid undefined_thing(void);\nvoid linp_call_missing(void);\nvoid linp_call_missing(void) { undefined_thing(); }\n")], "S3"),
]


def cc():
    for n in ("cc", "gcc", "clang"):
        if shutil.which(n):
            return n
    return None


INCS = ["ports/s08pa-sci/include", "ports/common/engine/include", "ports/common/engine/src", "lite/include"]
UNITS = ["linp_engine_s08pa.c", "linp_adapt_lite_s08pa.c", "linp_data_s08pa.c", "linp_hal_s08pa.c", "linp_isr_s08pa.c"]


def compile_unit(unit, defines, incs=None, extra_inc=()):
    """host compile (-fsyntax-only) of one port unit; (returncode, first error line)"""
    incs = list(extra_inc) + [os.path.join(ROOT, i) for i in (incs or INCS)] + [os.path.join(ROOT, "tests", "ports", "s08pa-sci", "sim")]
    r = subprocess.run([cc(), "-std=c99", "-fsyntax-only"] + ["-D" + d for d in defines] + ["-I" + i for i in incs] +
                       [os.path.join(ROOT, "ports", "s08pa-sci", "src", unit)], capture_output=True, text=True)
    first = next((l for l in r.stderr.splitlines() if "error" in l), "")
    return r.returncode, first


# (rule, what, defines, the text the error must carry); every unit must stop
HOST = ["LINP_TARGET_HOST=1", "LINP_BUS_HZ=8000000UL"]
BUILD_MUTANTS = [
    ("control", "the port as built (host)", HOST, None),
    ("config", "LINP_BUS_HZ not given", ["LINP_TARGET_HOST=1"], "LINP_BUS_HZ: define the bus clock"),
    ("config", "a bus clock above 20 MHz", ["LINP_TARGET_HOST=1", "LINP_BUS_HZ=24000000UL"], "at most 20 MHz"),
    ("R4/config", "LINP_SCI1_ENABLED set by the application", HOST + ["LINP_SCI1_ENABLED=1"], "do not set LINP_SCIn_ENABLED"),
    ("config", "LINP_S08PA_SCI 3", HOST + ["LINP_S08PA_SCI=3"], "LINP_S08PA_SCI is 0"),
    ("config", "LINP_S08PA_SCI 2 on the host model", HOST + ["LINP_S08PA_SCI=2"], "host model of the MC9S08PA16 has SCI0 and SCI1 only"),
    ("H10/R5", "LINP_CUT_FRAME the detector", HOST + ["LINP_CUT_FRAME=LINP_CUT_DETECTOR"], "LINP_CUT_FRAME"),
    ("H10", "LINP_CUT_FE00 without a crystal", HOST + ["LINP_CUT_FRAME=LINP_CUT_FE00"], "only with a crystal clock"),
    ("control", "LINP_CUT_FE00 with a crystal", HOST + ["LINP_CUT_FRAME=LINP_CUT_FE00", "LINP_S08PA_CRYSTAL=1"], None),
    ("R7", "LINP_COUNTERS 3", HOST + ["LINP_COUNTERS=3"], None),
    ("control", "a commander role asked with -D: the port's configuration fixes the role (a redefinition warning, the responder build)", HOST + ["LINP_ROLE_SET=LINP_ROLES_BOTH"], None),
]

# A target build's #error for a part without the SCI or MTIM0, compiled on the host against a scratch derivative.h of our own that names only what the case
# needs (register names as the reference manual gives them; nothing of a toolchain file).
FAKE_REGS = {
    "SCI0": ["SCI0_BDH", "SCI0_BDL", "SCI0_C1", "SCI0_C2", "SCI0_S1", "SCI0_S2", "SCI0_C3", "SCI0_D"],
    "SCI1": ["SCI1_BDH", "SCI1_BDL", "SCI1_C1", "SCI1_C2", "SCI1_S1", "SCI1_S2", "SCI1_C3", "SCI1_D"],
    "MTIM0": ["MTIM0_SC", "MTIM0_CLK", "MTIM0_MOD"],
    "SCG": ["SCG_C1", "SCG_C3"],
}


def fake_derivative(d, groups):
    lines = ["/* review scratch: register names only, each a plain byte (no address, no bit) */"]
    for g in groups:
        for n in FAKE_REGS[g]:
            lines.append("extern volatile unsigned char rv_%s;\n#define %s rv_%s" % (n, n, n))
    with open(os.path.join(d, "derivative.h"), "w") as fh:
        fh.write("\n".join(lines) + "\n")


TARGET_MUTANTS = [
    ("part control", "a part with SCI0, SCI1, MTIM0 and the gates, SCI1", ["SCI0", "SCI1", "MTIM0", "SCG"], ["LINP_BUS_HZ=8000000UL"], None),
    ("part control", "the same part, SCI0", ["SCI0", "SCI1", "MTIM0", "SCG"], ["LINP_BUS_HZ=8000000UL", "LINP_S08PA_SCI=0"], None),
    ("part", "a part without SCI1, SCI1 selected", ["SCI0", "MTIM0", "SCG"], ["LINP_BUS_HZ=8000000UL"], "SCI1 is not on the part"),
    ("part", "a part without SCI0, SCI0 selected", ["SCI1", "MTIM0", "SCG"], ["LINP_BUS_HZ=8000000UL", "LINP_S08PA_SCI=0"], "SCI0 is not on the part"),
    ("part", "SCI2 on a part without one", ["SCI0", "SCI1", "MTIM0", "SCG"], ["LINP_BUS_HZ=8000000UL", "LINP_S08PA_SCI=2"], "SCI2 is not on the part"),
    ("part", "a part without MTIM0", ["SCI0", "SCI1", "SCG"], ["LINP_BUS_HZ=8000000UL"], "MTIM0, the port's tick"),
    ("part", "a part without the clock-gate registers", ["SCI0", "SCI1", "MTIM0"], ["LINP_BUS_HZ=8000000UL"], "SCG_C1 and SCG_C3"),
]


def m8_by_hand(root=ROOT):
    """contract M8 for this port, which the vendoring check (the open core's) does not cover: every file of include/ and src/ is named, and every quoted
    include of a shipped file is shipped, in the lite core's include/ or declared [external]; [] when it holds"""
    import re
    import tomllib
    with open(os.path.join(root, MAN), "rb") as fh:
        m = tomllib.load(fh)
    shipped = {n: os.path.join(root, g["from"], n) for g in m["files"] for n in g["names"]}
    ext = set(m.get("external", {}))
    lite = set(os.listdir(os.path.join(root, "lite", "include")))
    problems = []
    for sub in ("include", "src"):
        for n in sorted(os.listdir(os.path.join(root, "ports", PORT, sub))):
            if n not in shipped:
                problems.append("M8 %s/%s is not named in the manifest" % (sub, n))
    for n, p in sorted(shipped.items()):
        with open(p, encoding="utf-8") as fh:
            for inc in re.findall(r'^\s*#\s*include\s*"([^"]+)"', fh.read(), re.M):
                if inc not in shipped and inc not in ext and inc not in lite:
                    problems.append("M8 %s includes %s, which is neither shipped, in the lite core nor [external]" % (n, inc))
    return problems


def first_problem(problems, code):
    if code is None:
        return problems[0] if problems else ""
    return next((p for p in problems if code in p), "")


def run():
    rows = []
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        copy_tree(d)
        port = portspec.Port(PORT, root=d)
        control = manifest.check(port) + layering.check(port) + irq_model.check(port) + board_hook.check(port) + counters.check(port) + suite_lists(port)
        rows.append(("control", "the port as it is: every static check", "PASS" if not control else "FAIL", "; ".join(control)[:200]))
    for rule, what, check, edits, code in MUTANTS:
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            copy_tree(d)
            for rel, old, new in edits:
                edit(d, rel, old, new)
            probs = check(portspec.Port(PORT, root=d))
            hit = first_problem(probs, code)
            rows.append((rule, what, "CAUGHT" if hit else "MISSED", hit[:200] if hit else ("other problems: " + "; ".join(probs)[:160] if probs else "")))
    m8 = m8_by_hand()
    rows.append(("control", "M8 by hand on the port as it is (the vendoring check is the open core's)", "PASS" if not m8 else "FAIL", "; ".join(m8)[:200]))
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        copy_tree(d)
        os.makedirs(os.path.join(d, "lite"))
        shutil.copytree(os.path.join(ROOT, "lite", "include"), os.path.join(d, "lite", "include"))
        edit(d, "ports/s08pa-sci/src/linp_extra_s08pa.c", None, '#include "linp_secret.h"\n')
        probs = manifest.check(portspec.Port(PORT, root=d))
        rows.append(("M8", "an unnamed source file with an unshipped include: check_port's manifest check", "CAUGHT" if probs else "MISSED", "; ".join(probs)[:200]))
        probs = m8_by_hand(d)
        rows.append(("M8", "the same: M8 by hand (control)", "CAUGHT" if probs else "MISSED", "; ".join(probs)[:200]))
    if cc():
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            copy_tree(d)
            sc = seam_link.check(portspec.Port(PORT, root=d), seam_link.CONFIGS[:1])
            rows.append(("control", "seam-link on the port as it is (first configuration)", "PASS" if not sc else "FAIL", "; ".join(sc)[:200]))
        for rule, what, edits, code in SEAM_MUTANTS:
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                copy_tree(d)
                for rel, old, new in edits:
                    edit(d, rel, old, new)
                probs = seam_link.check(portspec.Port(PORT, root=d), seam_link.CONFIGS[:1])
                hit = first_problem(probs, code)
                rows.append((rule, what, "CAUGHT" if hit else "MISSED", hit[:200]))
        for rule, what, defines, text in BUILD_MUTANTS:
            res = [compile_unit(u, defines) for u in UNITS]
            stopped = [u for u, (rc, _) in zip(UNITS, res) if rc != 0]
            first = next((e for rc, e in res if rc != 0), "")
            if text is None and rule == "control":
                rows.append((rule, what, "PASS" if not stopped else "FAIL", first[:200]))
            else:
                ok = len(stopped) == len(UNITS) and (text is None or all(text in e or rc == 0 for rc, e in res) and text in first)
                rows.append((rule, what, "CAUGHT" if ok else ("PARTIAL %d/5" % len(stopped) if stopped else "MISSED"), first[:200]))
        for rule, what, groups, defines, text in TARGET_MUTANTS:
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                fake_derivative(d, groups)
                if text is None:
                    units = [u for u in UNITS if u != "linp_hal_s08pa.c"]          # its __asm is the HC08 compiler's syntax
                    res = [compile_unit(u, defines + ["interrupt="], extra_inc=[d]) for u in units]
                    stopped = [u for u, (rc, _) in zip(units, res) if rc != 0]
                    first = next((e for rc, e in res if rc != 0), "")
                    rows.append((rule, what + " (4 units; the hardware layer's __asm is the HC08 compiler's)", "PASS" if not stopped else "FAIL %d/4" % len(stopped), first[:200]))
                    continue
                res = [compile_unit(u, defines, extra_inc=[d]) for u in UNITS]
                stopped = [u for u, (rc, _) in zip(UNITS, res) if rc != 0]
                first = next((e for rc, e in res if rc != 0), "")
                if text is None:
                    pass
                else:
                    ok = len(stopped) == len(UNITS) and text in first
                    rows.append((rule, what, "CAUGHT" if ok else ("PARTIAL %d/5" % len(stopped) if stopped else "MISSED"), first[:200]))
    return rows


def main(argv):
    rows = run()
    for rule, what, verdict, note in rows:
        print("%-8s %-14s %s -- %s" % (verdict, rule, what, note))
    print("%d rows: %d caught, %d missed" % (len(rows), sum(1 for r in rows if r[2] == "CAUGHT"), sum(1 for r in rows if r[2] == "MISSED")))
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump([dict(zip(("rule", "what", "verdict", "note"), r)) for r in rows], fh, indent=2)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
