#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Static checks of the layering of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/): the byte engine and the CPU side (ports/common/engine/src, shared by every CPU-engine port) know no part and no register
address; the interrupt routines touch no register and no shared field; the HAL (src/linp_hal_flexcomm.c) reaches registers only through its accessor macros, writes a flag that clears by writing 1
only with its own bit (never with a value that was read), and holds the port's one place of inline assembly; no port source uses a library routine; the part table is complete.

    python3 tests/ports/lpc55-flexcomm/check_layering_fc.py          exit status 0 = clean, 1 = a problem

Why each rule (ports/lpc55-flexcomm/DESIGN.md sections 2, 4 and 5):
  * a new Flexcomm part is a new part header and a new model, nothing else: that holds only while the shared sources name neither;
  * the interrupt routines are the seam between the hardware and the shared sources: all they do is call the engine, the hand-off and the tick;
  * `STAT |= DELTARXBRK` is a read-modify-write that writes back, and so clears, every other pending flag of the word: the HAL's one write of a flag is a plain store of its own bit;
  * the critical section is one pair of inline-assembly statements, in one file, so the rest of the port is plain C."""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SHARED = os.path.join(ROOT, "ports", "common", "engine")
PORT = os.path.join(ROOT, "ports", "lpc55-flexcomm")
S12_LINT = os.path.join(ROOT, "tests", "ports", "s12-sci", "check_layering.py")


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def lines_of(text):
    return [(n, l) for n, l in enumerate(text.split("\n"), start=1)]


def shared_problems(name, text):
    """one of the shared sources (the engine, the CPU side, the seam, the shared blocks), by its text: the rule of the S12 port's lint, which is the same rule for the same files (a part name, a register
    address, an `asm` statement or a volatile access in code that every port runs); this port adds the Flexcomm and LPC names"""
    problems = []
    if os.path.isfile(S12_LINT):
        spec = importlib.util.spec_from_file_location("s12_check_layering_for_fc", S12_LINT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        problems.extend(mod.shared_problems(name, text))
    for n, l in lines_of(strip_comments(text)):
        if re.search(r"\bFLEXCOMM|\bLPC55|LPC553|\bCTIMER\b|\bNVIC\b|\bNVIC_|\bIOCON\b|\bSYSCON\b", l):
            problems.append("%s:%d names a part of this port: %s" % (name, n, l.strip()))
    return problems


ISR_CALLS = ("linp_engine_sci(", "linp_engine_tick(", "linp_cpu_handoff(", "linp_cpu_tick(")


def isr_problems(name, text):
    """the interrupt routines' source, by its text"""
    problems = []
    text = strip_comments(text)
    for n, l in lines_of(text):
        if re.search(r"->|\bLINP_R32\(|\bLINP_W32\(|\bFCR\(|\bFCW\(|\bLINP_RD\(|\bLINP_WR\(|\bvolatile\b|\basm\b|__asm__|\blinp_glob\b", l) and not l.lstrip().startswith("#"):
            problems.append("%s:%d: an interrupt routine touches a register or a shared field: %s" % (name, n, l.strip()))
    for call in ISR_CALLS:
        if call not in text:
            problems.append("%s does not call %s" % (name, call))
    return problems


# registers whose flags clear by writing 1 (or that a write of a stale value would corrupt): written with a value that holds a read of anything, they would clear what they did not read
W1C = r"LINP_FC_STAT|LINP_FC_FIFOSTAT|LINP_CT_IR|LINP_NVIC_ICPR0|LINP_NVIC_ICER0|LINP_FC_INTENCLR|LINP_FC_FIFOINTENCLR"
LIBRARY_CALLS = r"\b(memcpy|memset|memmove|strlen|strcpy|malloc|calloc|free|printf|sprintf|puts|abs|assert)\s*\("


def hal_problems(name, text):
    """the HAL's register code, by its text"""
    problems = []
    stripped = strip_comments(text)
    for n, l in lines_of(stripped):
        if re.search(r"\(\s*volatile\b", l) and not l.lstrip().startswith("#"):
            problems.append("%s:%d: a register is reached outside the accessor macros: %s" % (name, n, l.strip()))
        m = re.search(r"\b(FCW|LINP_W32)\(\s*([^;]*)\)\s*;", l)
        if m:
            args = m.group(2)
            parts = [p.strip() for p in args.split(",", 2)]
            if len(parts) == 3:
                target, value = parts[1], parts[2]
            else:
                target, value = parts[0], parts[-1]
            if re.search(W1C, target) and re.search(r"\b(FCR|LINP_R32)\(", value):
                problems.append("%s:%d: a flag that clears by writing 1 is written with a value that was read (it would clear every other flag that is set): %s" % (name, n, l.strip()))
        if re.search(LIBRARY_CALLS, l):
            problems.append("%s:%d: a library routine in the HAL: %s" % (name, n, l.strip()))
    asm = len(re.findall(r"__asm__|\basm\b", stripped))
    if asm != 2:
        problems.append("%s has %d inline assembly statements; the critical section's two (PRIMASK save, restore) are the only ones" % (name, asm))
    return problems


def library_problems(name, text):
    problems = []
    stripped = strip_comments(text)
    for n, l in lines_of(stripped):
        if re.search(r"#\s*include\s*<(?!stdint\.h>)", l):
            problems.append("%s:%d: a library header: %s" % (name, n, l.strip()))
        if re.search(LIBRARY_CALLS, l):
            problems.append("%s:%d: a library routine: %s" % (name, n, l.strip()))
    return problems


def check_shared(problems):
    for name in ("linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c"):
        problems.extend(shared_problems(name, read(os.path.join(SHARED, "src", name))))


def check_isr(problems):
    problems.extend(isr_problems("linp_isr_flexcomm.c", read(os.path.join(PORT, "src", "linp_isr_flexcomm.c"))))


def check_hal_source(problems):
    problems.extend(hal_problems("linp_hal_flexcomm.c", read(os.path.join(PORT, "src", "linp_hal_flexcomm.c"))))


def check_no_assembly_elsewhere(problems):
    for sub in ("src", "include"):
        for fn in sorted(os.listdir(os.path.join(PORT, sub))):
            if fn == "linp_hal_flexcomm.c":
                continue
            text = strip_comments(read(os.path.join(PORT, sub, fn)))
            for n, l in lines_of(text):
                if re.search(r"__asm__|\basm\b", l):
                    problems.append("%s/%s:%d: inline assembly outside linp_hal_flexcomm.c: %s" % (sub, fn, n, l.strip()))


def check_no_library(problems):
    for fn in sorted(os.listdir(os.path.join(PORT, "src"))):
        problems.extend(library_problems(fn, read(os.path.join(PORT, "src", fn))))


PART_NEEDS = ("LINP_PART_NAME", "LINP_PART_FC_MAX_HZ", "LINP_PART_NFC", "LINP_PART_FC_BASES", "LINP_PART_FC_IRQ", "LINP_PART_NCTIMER", "LINP_PART_CT_BASE", "LINP_PART_CT_IRQ",
              "LINP_PART_CT_GATE_SET", "LINP_PART_CT_GATE_BIT", "LINP_PART_FC_GATE_BIT")


def check_tables(problems):
    text = read(os.path.join(PORT, "include", "linp_part_lpc5536.h"))
    for need in PART_NEEDS:
        if not re.search(r"#define\s+%s\b" % need, text):
            problems.append("linp_part_lpc5536.h does not define %s" % need)


def check_all():
    problems = []
    check_shared(problems)
    check_isr(problems)
    check_hal_source(problems)
    check_no_assembly_elsewhere(problems)
    check_no_library(problems)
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
