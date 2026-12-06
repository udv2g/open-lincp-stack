#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Static checks of the layering of the CPU-engine S12 port (ports/s12-sci/): the byte engine and the CPU side (ports/common/engine/src, shared by the ports) know no part and no
register address; the interrupt routines touch no register and no shared field; the part's register code (ports/s12-sci/src/linp_hal_s12sci.c) reaches registers only through
its accessor macros, and a flag that clears by writing 1 is never written with a bit operation; the part tables are complete.

    python3 tests/ports/s12-sci/check_layering.py          exit status 0 = clean, 1 = a problem

Why each rule (ports/s12-sci/DESIGN.md sections 1.4 and 4):
  * a new SCI version or a new part is a new HAL file / part table and a new model, nothing else: that holds only while the shared sources name neither;
  * the interrupt routines are the seam between the hardware and the shared sources: all they do is call the engine, the hand-off and the tick;
  * `TFLG1 |= mask` on the S12 timer is a read-modify-write that writes back, and so clears, every other pending flag (the application's own timers.h says so): the port's one flag
    register access per timer is a plain store of its own bit."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SHARED = os.path.join(ROOT, "ports", "common", "engine")
PORT = os.path.join(ROOT, "ports", "s12-sci")


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def lines_of(text):
    return [(n, l) for n, l in enumerate(text.split("\n"), start=1)]


def shared_problems(name, text):
    """one of the shared sources (the engine, the CPU side, the seam, the shared blocks), by its text"""
    problems = []
    text = strip_comments(text)
    # the XGATE port's own defaults for the HAL hooks (its register addresses) sit in one block of linp_cpu.c
    if name == "linp_cpu.c":
        text = re.sub(r"#if LINP_ENGINE_ON_XGATE\n#define LINP_CMD_KICK.*?\n#endif\n", "\n", text, count=1, flags=re.S)
    for n, l in lines_of(text):
        if re.search(r"\bLINP_PART_|XET256|G96\b|S12G|S12XE\b", l):
            problems.append("%s:%d names a part: %s" % (name, n, l.strip()))
        if re.search(r"\(\s*volatile\s+[\w\s]*\*\s*\)\s*(0x|\()", l) or re.search(r"\basm\b", l):
            problems.append("%s:%d reaches a register or the CPU outside the HAL: %s" % (name, n, l.strip()))
        if re.search(r"\b0x0[0-9A-Fa-f]{3}U\b", l):
            problems.append("%s:%d has a register-address-like constant: %s" % (name, n, l.strip()))
    return problems


def isr_problems(name, text):
    """the interrupt routines' source, by its text"""
    problems = []
    text = strip_comments(text)
    for n, l in lines_of(text):
        if re.search(r"->|\bLINP_RD\(|\bLINP_WR\(|\bvolatile\b|\basm\b|\blinp_glob\b", l) and not l.lstrip().startswith("#"):
            problems.append("%s:%d: an interrupt routine touches a register or a shared field: %s" % (name, n, l.strip()))
    if "linp_engine_sci(" not in text or "linp_engine_tick(" not in text:
        problems.append("%s does not call the engine's entry points" % name)
    return problems


def hal_problems(name, text):
    """the part's register code, by its text"""
    problems = []
    text = strip_comments(text)
    for n, l in lines_of(text):
        if "(volatile" in l and not l.lstrip().startswith("#define"):
            problems.append("%s:%d: a register is reached outside the accessor macros: %s" % (name, n, l.strip()))
        m = re.search(r"\bLINP_(BSET8|BCLR8)\(\s*([^,]+),", l)
        if m and re.search(r"TFLG|PITTF", m.group(2)):
            problems.append("%s:%d: a flag that clears by writing 1 is written with a bit operation (it would clear every other pending flag): %s" % (name, n, l.strip()))
    return problems


def check_shared(problems):
    for name in ("linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c"):
        problems.extend(shared_problems(name, read(os.path.join(SHARED, "src", name))))


def check_isr(problems):
    problems.extend(isr_problems("linp_isr_s12sci.c", read(os.path.join(PORT, "src", "linp_isr_s12sci.c"))))


def check_hal_source(problems):
    problems.extend(hal_problems("linp_hal_s12sci.c", read(os.path.join(PORT, "src", "linp_hal_s12sci.c"))))


def check_tables(problems):
    for part in ("xet256", "g96"):
        text = read(os.path.join(PORT, "include", "linp_part_%s.h" % part))
        for need in ("LINP_PART_NAME", "LINP_PART_HAS_INT_LEVELS", "LINP_PART_MAX_BUS_HZ", "LINP_SCI0_BASE", "LINP_SCI1_BASE", "LINP_SCI2_BASE", "LINP_SCI0_VECTOR", "LINP_SCI1_VECTOR",
                     "LINP_SCI2_VECTOR", "LINP_CH_SCI0", "LINP_CH_SCI1", "LINP_CH_SCI2", "LINP_CH_PIT0", "LINP_TICK_VECTOR", "LINP_TCNT_ADDR", "LINP_SCI_BASE_OF", "LINP_SCI_VECTOR_OF"):
            if not re.search(r"#define\s+%s\b" % need, text):
                problems.append("linp_part_%s.h does not define %s" % (part, need))


def check_all():
    problems = []
    check_shared(problems)
    check_isr(problems)
    check_hal_source(problems)
    check_tables(problems)
    return problems


def main():
    problems = check_all()
    for p in problems:
        print("layering: " + p)
    print("layering: %d problem(s)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
