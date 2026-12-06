#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review check (RV-F3-14): the hardware constants of the S12X port against the MC9S12XE reference manual, written down here independently of the port.

The host tests cannot see a wrong register bit, offset, address or channel number: the engine and the register-level models of tests/ports/s12x-xgate/sim/
include the same ports/s12x-xgate/include/linp_hal.h and use the same macros, so a wrong value is wrong on both sides and every scenario passes. This check
compares the macros of linp_hal.h, the SCI register bases of linp_cpu.c and the S12X register addresses with a table taken from MC9S12XEP100RMV1 (Rev. 1.25):
chapter 20 (SCI: Figure 20-2 register summary, tables 20-6 to 20-12), chapter 1 (interrupt vector table: vector address / 2 = XGATE channel), appendix E
(detailed register address map).  Used by repro_RV-F3-14.py and mutate_port.py (mutants H05, H06).

    python3 -I tests/review/port/check_hal_constants.py [PORT_DIR]      exit status 0 = every constant agrees, 1 = a disagreement is listed
"""
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")

# macro -> (value, where in the reference manual)
EXPECT = {
    # SCI register offsets (Figure 20-2); with AMAP = 1 the three registers at 0..2 are the alternate set
    "LINP_SCI_BDH": (0x00, "20.3.2.1 SCIBDH, offset 0 (AMAP = 0)"), "LINP_SCI_BDL": (0x01, "20.3.2.1 SCIBDL"), "LINP_SCI_CR1": (0x02, "20.3.2.2 SCICR1"),
    "LINP_SCI_ASR1": (0x00, "20.3.2.3 SCIASR1 (AMAP = 1)"), "LINP_SCI_ACR1": (0x01, "20.3.2.4 SCIACR1"), "LINP_SCI_ACR2": (0x02, "20.3.2.5 SCIACR2"),
    "LINP_SCI_CR2": (0x03, "20.3.2.6 SCICR2"), "LINP_SCI_SR1": (0x04, "20.3.2.7 SCISR1"), "LINP_SCI_SR2": (0x05, "20.3.2.8 SCISR2"),
    "LINP_SCI_DRH": (0x06, "20.3.2.9 SCIDRH"), "LINP_SCI_DRL": (0x07, "20.3.2.9 SCIDRL"),
    # SCICR2 (Table 20-10), bit 7 .. bit 0: TIE TCIE RIE ILIE TE RE RWU SBK
    "LINP_CR2_TIE": (0x80, "Table 20-10"), "LINP_CR2_TCIE": (0x40, "Table 20-10"), "LINP_CR2_RIE": (0x20, "Table 20-10"), "LINP_CR2_ILIE": (0x10, "Table 20-10"),
    "LINP_CR2_TE": (0x08, "Table 20-10"), "LINP_CR2_RE": (0x04, "Table 20-10"), "LINP_CR2_RWU": (0x02, "Table 20-10"), "LINP_CR2_SBK": (0x01, "Table 20-10"),
    # SCISR1 (Table 20-11), bit 7 .. bit 0: TDRE TC RDRF IDLE OR NF FE PF
    "LINP_SR1_TDRE": (0x80, "Table 20-11"), "LINP_SR1_TC": (0x40, "Table 20-11"), "LINP_SR1_RDRF": (0x20, "Table 20-11"), "LINP_SR1_IDLE": (0x10, "Table 20-11"),
    "LINP_SR1_OR": (0x08, "Table 20-11"), "LINP_SR1_NF": (0x04, "Table 20-11"), "LINP_SR1_FE": (0x02, "Table 20-11"), "LINP_SR1_PF": (0x01, "Table 20-11"),
    # SCISR2 (Table 20-12): AMAP bit 7, BRK13 bit 2
    "LINP_SR2_AMAP": (0x80, "Table 20-12"), "LINP_SR2_BRK13": (0x04, "Table 20-12"),
    # SCIASR1 (Table 20-6): RXEDGIF bit 7, BERRV bit 2, BERRIF bit 1, BKDIF bit 0; SCIACR1 (20-7): BERRIE bit 1, BKDIE bit 0; SCIACR2 (20-8): BKDFE bit 0
    "LINP_ASR1_RXEDGIF": (0x80, "Table 20-6"), "LINP_ASR1_BERRV": (0x04, "Table 20-6"), "LINP_ASR1_BERRIF": (0x02, "Table 20-6"), "LINP_ASR1_BKDIF": (0x01, "Table 20-6"),
    "LINP_ACR1_BERRIE": (0x02, "Table 20-7"), "LINP_ACR1_BKDIE": (0x01, "Table 20-7"), "LINP_ACR2_BKDFE": (0x01, "Table 20-8"),
    # XGATE channel = interrupt vector address / 2 (chapter 1, interrupt vector table: each row gives the CPU vector address and the XGATE channel number)
    "LINP_CH_SCI0": (0x6B, "vector 0xD6"), "LINP_CH_SCI1": (0x6A, "vector 0xD4"), "LINP_CH_SCI2": (0x45, "vector 0x8A"),
    "LINP_CH_PIT0": (0x3D, "vector 0x7A"), "LINP_CH_SWT0": (0x39, "vector 0x72 (XGATE software trigger 0)"),
}
# the S12X register addresses written as `*(volatile T *)0xNNNNU` after a macro name in the "the S12X" branch of linp_hal.h (appendix E)
ADDR = {
    "LINP_TIME16": (0x0044, "ECT TCNT"), "LINP_XGSWT_REG": (0x0398, "XGSWTM:XGSWT"), "LINP_PITTF_REG": (0x0345, "PITTF"),
    "LINP_XGMCTL_REG": (0x0380, "XGMCTL"), "LINP_INT_XGPRIO_REG": (0x0126, "INT_XGPRIO"), "LINP_INT_CFADDR_REG": (0x0127, "INT_CFADDR"),
}
SCI_BASES = (0x00C8, 0x00D0, 0x00B8)         # SCI0, SCI1, SCI2 (appendix E: 0x00C8, 0x00D0, 0x00B8)
PIT_ADDR = {"PITCFLMT": 0x0340, "PITMTLD0": 0x0346, "PITMUX": 0x0343, "PITLD0 high": 0x0348, "PITLD0 low": 0x0349, "PITTF": 0x0345, "PITINTE": 0x0344, "PITCE": 0x0342}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def check(port=PORT):
    problems = []
    hal = read(os.path.join(port, "include", "linp_hal.h"))
    cpu = read(os.path.join(os.path.dirname(port), "common", "engine", "src", "linp_cpu.c"))
    for name, (want, ref) in sorted(EXPECT.items()):
        m = re.search(r"#define\s+%s\s+(0x[0-9A-Fa-f]+|\d+)U?\b" % name, hal)
        if not m:
            problems.append("%s: not defined in linp_hal.h (reference manual: 0x%02X, %s)" % (name, want, ref))
            continue
        got = int(m.group(1), 0)
        if got != want:
            problems.append("%s = 0x%02X, the reference manual says 0x%02X (%s)" % (name, got, want, ref))
    for name, (want, ref) in sorted(ADDR.items()):
        m = re.search(r"#define\s+%s(?:\(\))?\s+\(\*\(volatile\s+\w+\s*\*\)(0x[0-9A-Fa-f]+)U?\)" % name, hal)
        if not m:
            problems.append("%s: no register address found in linp_hal.h (reference manual: 0x%04X, %s)" % (name, want, ref))
            continue
        got = int(m.group(1), 0)
        if got != want:
            problems.append("%s = 0x%04X, the reference manual says 0x%04X (%s)" % (name, got, want, ref))
    m = re.search(r"sh->base\s*=\s*\(s == 0U\)\s*\?\s*(0x[0-9A-Fa-f]+)U\s*:\s*\(\(s == 1U\)\s*\?\s*(0x[0-9A-Fa-f]+)U\s*:\s*(0x[0-9A-Fa-f]+)U\)", cpu)
    if not m:
        problems.append("linp_cpu.c: the SCI register bases are not written as the check expects")
    else:
        got = tuple(int(x, 0) for x in m.groups())
        if got != SCI_BASES:
            problems.append("SCI0/SCI1/SCI2 register bases %s, the reference manual says %s" % (tuple("0x%04X" % g for g in got), tuple("0x%04X" % g for g in SCI_BASES)))
    for label, addr in sorted(PIT_ADDR.items()):
        if not re.search(r"\*\(volatile\s+\w+\s*\*\)0x%04XU" % addr, hal):
            problems.append("PIT register %s: address 0x%04X (appendix E) not found in linp_hal.h" % (label, addr))
    return problems


def main(argv):
    port = argv[0] if argv else PORT
    problems = check(port)
    for p in problems:
        print("MISMATCH:", p)
    print("%d disagreement(s) with the reference manual table (%d macros, %d addresses, 3 SCI bases, %d PIT registers)" % (len(problems), len(EXPECT), len(ADDR), len(PIT_ADDR)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
