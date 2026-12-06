# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review sweep of docs/PORT-CONTRACT.md at version 0 (its changes since are in its section 15, "Changes from version 0") against tools/check_port.py
and the build: for each rule id, a deliberately broken copy of an existing port, the template-shaped probe (tests/review/ports-common/s08shape/) or the engine's switches, and whether the check the contract names fails it.

    python3 -I tests/review/ports-common/check_port_sweep.py [--json FILE]

Copies live under build/review-pc-sweep/ of this checkout; the real tree is never edited. Prints one line per mutant: CAUGHT or MISSED, the rule, what was broken, and the
check's first problem. Exit status 0 always (a list for the review); tests/review/ports-common/test_findings.py holds the reproducers that must fail."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for p in (COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import portspec  # noqa: E402
import manifest  # noqa: E402
import layering  # noqa: E402
import irq_model  # noqa: E402
import board_hook  # noqa: E402
import counters  # noqa: E402
import seam_link  # noqa: E402
from port_check_mutants import copy_tree, edit  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-pc-sweep")


def static_checks(port):
    return manifest.check(port) + layering.check(port) + irq_model.check(port) + board_hook.check(port) + counters.check(port)


def full_checks(port):
    import check_port
    return static_checks(port) + seam_link.check(port, seam_link.CONFIGS[:1]) + check_port.suite_lists(port)


GUARD = '#if !defined(LINP_HAL_IS_S12SCI)\n#error "include path order: ports/s12-sci/include must come first (the linp_hal.h found is another port\'s, the XGATE port\'s)"\n#endif\n'

# (rule, what, check, port, edits, code that must appear; None = any problem)
FILE_MUTANTS = [
    ("P1", "the port's DESIGN.md removed", static_checks, "s12-sci", [("ports/s12-sci/DESIGN.md", "DELETE", None)], None),
    ("P1", "the port's INTEGRATION.md removed", static_checks, "s12-sci", [("ports/s12-sci/INTEGRATION.md", "DELETE", None)], None),
    ("P2", "a wrapper without its LINP_HAL_IS_ guard", static_checks, "s12-sci", [("ports/s12-sci/src/linp_engine_s12sci.c", GUARD, "")], None),
    ("P3/L2", "an include by path with angle brackets", layering.check, "s12-sci",
     [("ports/s12-sci/include/linp_part_g96.h", None, "\n#if 0\n#include <../../s12x-xgate/include/linp_hal.h>\n#endif\n")], "L2"),
    ("P3/L2", "an include by path with quotes (control)", layering.check, "s12-sci",
     [("ports/s12-sci/include/linp_part_g96.h", None, '\n#if 0\n#include "../../s12x-xgate/include/linp_hal.h"\n#endif\n')], "L2"),
    ("P4", "the integration guide's include path names another port's directory", static_checks, "s12-sci",
     [("ports/s12-sci/INTEGRATION.md", None, "\nInclude path: `ports/s12x-xgate/include`, `ports/common/engine/include`.\n")], None),
    ("L1", "__asm in the shared engine", layering.check, "s12-sci", [("ports/common/engine/src/linp_engine.c", None, '\nstatic void linp_rv_nop(void) { __asm("nop"); }\n')], "L1"),
    ("L1", "__asm__ in the shared engine (control)", layering.check, "s12-sci", [("ports/common/engine/src/linp_engine.c", None, '\nstatic void linp_rv_nop(void) { __asm__("nop"); }\n')], "L1"),
    ("L4", "__asm in a port file outside asm_in", layering.check, "s12-sci", [("ports/s12-sci/src/linp_isr_s12sci.c", None, '\nstatic void linp_rv_nop(void) { __asm("nop"); }\n')], "L4"),
    ("L3", "an interrupt routine writes the block's mode by name (dot access)", layering.check, "s12-sci",
     [("ports/s12-sci/src/linp_isr_s12sci.c", None, "\nvoid linp_rv_isr(void);\nvoid linp_rv_isr(void) { linp_sci1.mode = 0U; }\n")], "L3"),
    ("L3", "an interrupt routine writes a register through a hardware-layer hook", layering.check, "s12-sci",
     [("ports/s12-sci/src/linp_isr_s12sci.c", None, "\nvoid linp_rv_isr(linp_inst_t *p);\nvoid linp_rv_isr(linp_inst_t *p) { LINP_SCI_SEQ_DEINIT(p, 1U); }\n")], "L3"),
    ("L3", "an interrupt routine writes a register with LINP_WR (control)", layering.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/src/linp_isr_flexcomm.c", None, "\nvoid linp_isr_extra(linp_inst_t *p);\nvoid linp_isr_extra(linp_inst_t *p) { LINP_WR(p, 0U, 0U); }\n")], "L3"),
    ("B2", "a board fact as a variable in linp_board.h", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\nextern const unsigned char linp_board_rxd_pin;")], "B2"),
    ("B2", "a board fact as a macro in linp_board.h", board_hook.check, "lpc55-flexcomm",
     [("ports/lpc55-flexcomm/include/linp_board.h", "void linp_board_lin_pins(unsigned slot);", "void linp_board_lin_pins(unsigned slot);\n#define LINP_BOARD_RXD_PIO 24U")], "B2"),
    ("B1", "linp_board.h missing where the portspec requires it", board_hook.check, "lpc55-flexcomm", [("ports/lpc55-flexcomm/include/linp_board.h", "DELETE", None)], "B1"),
    ("I2", "the schema-1 port's declaration removed from its portspec", irq_model.check, "lpc55-flexcomm",
     [("tests/ports/lpc55-flexcomm/portspec.toml", 'interrupt_model_declared = "ONE_LEVEL"', "")], "I2"),
    ("M2", "the schema-2 port's interrupt_model removed (control)", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'interrupt_model = "ONE_LEVEL"', "")], "M2"),
    ("M0", "a [[files]] group from tests/ (control)", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'from  = "ports/s12-sci/src"', 'from  = "tests/ports/s12-sci/sim"')], None),
    ("M5", "a resource of an unknown kind (control)", manifest.check, "s12-sci", [("ports/s12-sci/MANIFEST.toml", 'kind        = "uart"', 'kind        = "serial"')], "M5"),
    ("M6", "an [[isr]] vector the hardware layer does not name", manifest.check, "s12x-xgate", [("ports/s12x-xgate/MANIFEST.toml", 'vector  = "LINP_CH_SCI0"', 'vector  = "LINP_CH_NO_SUCH"')], "M6"),
    ("S2", "a global function outside the namespace", lambda p: seam_link.check(p, seam_link.CONFIGS[:1]), "s12-sci",
     [("ports/s12-sci/src/linp_isr_s12sci.c", None, "\nvoid stray_function(void);\nvoid stray_function(void) {}\n")], "S2"),
]


def file_mutant(rule, what, check, port, edits, code):
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        copy_tree(d)
        for rel, old, new in edits:
            if old == "DELETE":
                os.remove(os.path.join(d, rel))
            else:
                edit(d, rel, old, new)
        try:
            problems = check(portspec.Port(port, root=d))
        except Exception as exc:                                         # a check that cannot run on the copy counts as a failure of the copy
            problems = ["(the check raised %s: %s)" % (type(exc).__name__, str(exc)[:200])]
    caught = any((code is None) or (code in p) for p in problems)
    return caught, (problems[0] if problems else "")


def counters_mutant():
    """C2: a lite port built with LINP_COUNTERS 0 (the S08PA field build) keeps none of the engine's counters; its presence mask must say so"""
    os.makedirs(WORK, exist_ok=True)
    src = os.path.join(COMMON, "fixtures", "s12-sci-lite.toml")
    with open(src) as fh:
        text = fh.read()
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        spec = os.path.join(d, "lite-no-counters.toml")
        with open(spec, "w") as fh:
            fh.write(text.replace('"LINP_TRACE_DEPTH=0U"]', '"LINP_TRACE_DEPTH=0U", "LINP_COUNTERS=0"]'))
        p = portspec.Port(spec=spec)
        mask = counters.presence(p)
        problems = counters.check(p)
    caught = (mask & 0x0FFE) == 0 or bool(problems)
    return caught, "presence mask 0x%05x, problems %s" % (mask, problems[:1])


# the build's rules (H*, R*): a unit compiled with one name removed or one value out of its list must not compile
PROBE = os.path.join(HERE, "s08shape")


def probe_compile(drop=(), extra=(), unit="linp_engine_s08x.c", cfg_drop=(), msg=None):
    """compile one wrapper of the probe with hardware-layer names `drop`ped, configuration names `cfg_drop`ped and `extra` -D; caught = it does not compile
    (with `msg` in the compiler's output when given)"""
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        inc = os.path.join(d, "include")
        shutil.copytree(os.path.join(PROBE, "include"), inc)
        for fname, names in (("linp_hal.h", drop), ("linp_s08x_config.h", cfg_drop)):
            path = os.path.join(inc, fname)
            with open(path) as fh:
                lines = fh.read().splitlines(True)
            with open(path, "w") as fh:
                fh.write("".join(l for l in lines if not any(l.startswith("#define %s" % n) and not l[len("#define %s" % n)].isalnum() and l[len("#define %s" % n)] != "_"
                                                             for n in names)))
        r = subprocess.run([portspec.cc(), "-std=c99", "-c", "-o", os.path.join(d, "u.o"), "-Wall", "-Werror=implicit-function-declaration"] + list(extra) +
                           ["-I" + inc, "-I" + os.path.join(ROOT, "ports", "common", "engine", "include"), "-I" + os.path.join(ROOT, "ports", "common", "engine", "src"),
                            "-I" + os.path.join(ROOT, "lite", "include"), os.path.join(PROBE, "src", unit)], capture_output=True, text=True)
    errs = [l for l in r.stderr.splitlines() if "error" in l]
    caught = r.returncode != 0 and (msg is None or msg in r.stderr)
    return caught, (errs[0] if errs else (r.stderr.strip().splitlines() or [""])[0])[:220]


BUILD_MUTANTS = [
    ("H1", "LINP_WR not defined", dict(drop=["LINP_WR"])),
    ("H2", "LINP_SCI_DRL not defined", dict(drop=["LINP_SCI_DRL"])),
    ("H3", "LINP_SR1_FE not defined", dict(drop=["LINP_SR1_FE"])),
    ("H3", "LINP_ASR1_BERRIF not defined while H8 is 1", dict(drop=["LINP_HAS_BIT_ERROR"])),
    ("H4", "LINP_SCI_SEQ_INIT not defined", dict(drop=["LINP_SCI_SEQ_INIT"])),
    ("H4", "LINP_SCI_SEQ_DEINIT not defined", dict(drop=["LINP_SCI_SEQ_DEINIT"])),
    ("H5", "LINP_IRQ_SAVE not defined (the adapter's critical section)", dict(drop=["LINP_IRQ_SAVE"], unit="linp_adapt_lite_s08x.c")),
    ("H6", "one instance without a constant register access (LINP_RD through p->base)", dict(drop=["LINP_RD"], extra=["-DLINP_RD(p,off)=((p)->base)"])),
    ("H9", "LINP_SCI_SEQ_FRAME_WINDOW not defined with H9 1", dict(drop=["LINP_SCI_SEQ_FRAME_WINDOW"])),
    ("R5", "LINP_CUT_FRAME relock without a break window", dict(drop=["LINP_HAS_BREAK_WINDOW"], msg="needs LINP_HAS_BREAK_WINDOW 1")),
    ("R1", "direct-call with the XGATE default left in place", dict(cfg_drop=["LINP_ENGINE_ON_XGATE"], msg="the XGATE cannot call the CPU")),
    ("R4", "one instance with two SCIs", dict(cfg_drop=["LINP_SCI1_ENABLED"], extra=["-DLINP_SCI1_ENABLED=1"], msg="exactly one LINP_SCIn_ENABLED")),
    ("R6", "the common counter set in a ring build", dict(cfg_drop=["LINP_DIRECT_CALL", "LINP_ONE_INSTANCE", "LINP_COUNTERS"], extra=["-DLINP_COUNTERS=1"],
                                                          msg="LINP_COUNTERS below 2 needs LINP_DIRECT_CALL 1")),
    ("R9", "the lite adapter outside direct-call mode", dict(cfg_drop=["LINP_DIRECT_CALL", "LINP_ONE_INSTANCE", "LINP_COUNTERS"], unit="linp_adapt_lite_s08x.c",
                                                             msg="linp_adapt_lite.c needs LINP_DIRECT_CALL 1")),
    ("R9", "the lite adapter with two SCIs", dict(cfg_drop=["LINP_ONE_INSTANCE", "LINP_SCI1_ENABLED"], extra=["-DLINP_SCI1_ENABLED=1"], unit="linp_adapt_lite_s08x.c",
                                                  msg="serves one interface")),
    ("R7", "LINP_DIRECT_CALL 2", dict(cfg_drop=["LINP_DIRECT_CALL"], extra=["-DLINP_DIRECT_CALL=2"], msg="LINP_DIRECT_CALL is 0 or 1")),
    ("R7", "LINP_COUNTERS 3", dict(cfg_drop=["LINP_COUNTERS"], extra=["-DLINP_COUNTERS=3"], msg="LINP_COUNTERS is 0, 1 or 2")),
    ("R7", "LINP_HAS_BIT_ERROR 2", dict(drop=["LINP_HAS_BIT_ERROR"], extra=["-DLINP_HAS_BIT_ERROR=2"], msg="LINP_HAS_BIT_ERROR is 0 or 1")),
    ("R7", "LINP_CUT_FRAME 7", dict(drop=["LINP_CUT_FRAME"], extra=["-DLINP_CUT_FRAME=7"], msg="LINP_CUT_FRAME is")),
    ("R7", "LINP_IRQ_MODEL 9", dict(extra=["-DLINP_IRQ_MODEL=9"], msg="LINP_IRQ_MODEL is")),
    ("R7", "LINP_ONE_INSTANCE 2", dict(cfg_drop=["LINP_ONE_INSTANCE"], extra=["-DLINP_ONE_INSTANCE=2"])),
    ("R7", "LINP_HAS_BREAK_WINDOW 2", dict(drop=["LINP_HAS_BREAK_WINDOW"], extra=["-DLINP_HAS_BREAK_WINDOW=2"])),
    ("R7", "LINP_EDGE_ACTIVITY 2", dict(drop=["LINP_EDGE_ACTIVITY"], extra=["-DLINP_EDGE_ACTIVITY=2"])),
]


def main(argv):
    out = []
    failed, first = probe_compile()
    out.append({"rule": "control", "what": "the S08PA-shaped probe as written compiles", "caught": failed, "first": first})
    for rule, what, kw in BUILD_MUTANTS:
        caught, first = probe_compile(**kw)
        out.append({"rule": rule, "what": what, "caught": caught, "first": first})
    for rule, what, check, port, edits, code in FILE_MUTANTS:
        caught, first = file_mutant(rule, what, check, port, edits, code)
        out.append({"rule": rule, "what": what, "caught": caught, "first": first})
    caught, first = counters_mutant()
    out.append({"rule": "C2", "what": "a lite port with LINP_COUNTERS 0: the presence mask", "caught": caught, "first": first})
    for r in out:
        if r["rule"] == "control":
            print("%-7s %-6s %s%s" % ("OK" if not r["caught"] else "BROKEN", r["rule"], r["what"], (": " + r["first"]) if r["caught"] else ""))
        else:
            print("%-7s %-6s %s: %s" % ("CAUGHT" if r["caught"] else "MISSED", r["rule"], r["what"], r["first"]))
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(out, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
