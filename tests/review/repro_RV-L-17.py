#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-L-17 (MINOR, spec): S08PA: the LBKDE/RDRF interplay is not mentioned (the PA16 figures of the spec, 2048 bytes of RAM, are right)

Both reference manuals (MC9S08PA60RM covers PA60 and PA32, 4096 bytes of RAM; MC9S08PA16RM covers PA16 and PA8, 2048 bytes) say that FE and RDRF are prevented from setting while LBKDE is set; read literally that stops
byte reception with break detection on. The spec's section 7 should list it beside LBKDE (a port and hardware-rung question, not a core question). Confirmed by the chapter: no bit-error detect, LBKDE = 11 bit times, BRK13 = 13, RXEDGIF.
Exits 1 while the defect is present, 0 when it is fixed, 3 when it cannot run here (tests/review/README.md)."""
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lite"))
import lc

import subprocess
t = lc.lite()
def manual_text(var):
    """Text of a reference-manual PDF named by an environment variable, or None (optional: the verdict below is the spec text; the manuals are evidence only)."""
    pdf = os.environ.get(var)
    if not pdf or not os.path.exists(pdf):
        print("manual not given (%s): only the spec text is checked" % var)
        return None
    try:
        return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, timeout=300).stdout
    except OSError:
        print("pdftotext not installed: only the spec text is checked")
        return None


txt = manual_text("LINTOOLS_S08PA_RM")      # MC9S08PA60 reference manual (covers PA60 and PA32)
if txt:
    supports = re.search(r"Supports: (.*)", txt).group(1).strip()
    print("manual covers: %s; mentions PA16: %s; RAM 4,096 BYTES in the memory map: %s" % (supports, "PA16" in txt, "4,096 BYTES" in txt))
    print("LBKDE and BRK13 described: %s %s; BERRM or BKDFE mentioned: %s" % ("LBKDE" in txt, "BRK13" in txt, bool(re.search(r"BERRM|BKDFE", txt))))
t16 = manual_text("LINTOOLS_S08PA16_RM")   # MC9S08PA16 reference manual (covers PA16 and PA8)
if t16:
    print("PA16 manual covers: %s; 2048 BYTES RAM: %s" % (re.search(r"Supports: (.*)", t16).group(1).strip(), "2048 BYTES RAM" in t16))
f = []
if not lc.has(t, r"RDRF"):
    f.append("section 7 does not mention that the manuals make FE and RDRF unavailable while LBKDE is set (a port rung)")
lc.finish(f)
