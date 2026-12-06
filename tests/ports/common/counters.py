# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The common counter set (ports/common/DESIGN.md section 9.5, docs/PORT-CONTRACT.md section 8, "The common counter set"): one table that says, for every counter of the set and every port, which
field of the port's diagnostics fills it, or that the port does not keep it (a presence mask: absent is reported as absent, never as zero). The check (C1) reads each
named field in the port's headers and its width (16 or 32 bits: linp_u16, unsigned short; unsigned long, linp_u32) and fails when a field is missing or narrower than
the set's width, and (C2) that the table covers every counter of the set for the port. A lite (direct-call) port's row follows its LINP_COUNTERS: 1 the common set
(mask 0x10FFE), 2 the same counters from the full block, 0 none of the engine's (mask 0x10000, the core's node state only). The bit-error interrupt count (`bit_errors`,
contract version 1, the 18th counter, bit 17) is kept only by a port whose UART has the flag (LINP_HAS_BIT_ERROR 1) and whose counter block has the field (an open-core
port, or a direct-call port with LINP_COUNTERS 2); every other port reports it absent (C3). Returns a list of problems."""
import os
import re

from portspec import strip_comments

# counter: width in bits
SET = [("ticks", 16), ("breaks", 32), ("frames_received", 32), ("frames_sent", 32), ("framing", 16), ("overrun", 16), ("noise", 16), ("checksum", 16),
       ("read_back", 16), ("header", 16), ("short_response", 16), ("wake_ups", 16), ("ticks_merged", 16), ("ticks_lost", 16), ("longest_engine_run", 16),
       ("longest_decision", 16), ("node_state", 8), ("bit_errors", 16)]
# the open-core ports' diagnostics: linp_diag_t (ports/common/engine/include/linp_diag.h), its `xg` block being linp_diag_cnt_t
OPEN = {"ticks": "linp_diag_t.tick", "breaks": "linp_diag_cnt_t.brk", "frames_received": "linp_diag_cnt_t.rx_ok", "frames_sent": "linp_diag_cnt_t.tx_ok",
        "framing": "linp_diag_cnt_t.fe", "overrun": "linp_diag_cnt_t.ovr", "noise": "linp_diag_cnt_t.nf", "checksum": "linp_diag_cnt_t.csum",
        "read_back": "linp_diag_cnt_t.rdbk", "header": "linp_diag_cnt_t.hdr", "short_response": "linp_diag_cnt_t.shrt", "wake_ups": "linp_diag_cnt_t.wake",
        "ticks_merged": "linp_diag_t.tick_merged", "ticks_lost": "linp_diag_t.tick_lost", "longest_engine_run": "linp_diag_cnt_t.thr_max",
        "longest_decision": "linp_diag_cnt_t.dec_max", "node_state": "linp_diag_t.node_state", "bit_errors": "linp_diag_cnt_t.berr"}
# a direct-call port with LINP_COUNTERS 1: the engine block's linp_cnt1_t (ports/common/engine/include/linp_inst_dc.h); the node state is the lite core's
LITE = {"breaks": "linp_cnt1_t.brk", "frames_received": "linp_cnt1_t.rx_ok", "frames_sent": "linp_cnt1_t.tx_ok", "framing": "linp_cnt1_t.fe",
        "overrun": "linp_cnt1_t.ovr", "noise": "linp_cnt1_t.nf", "checksum": "linp_cnt1_t.csum", "read_back": "linp_cnt1_t.rdbk", "header": "linp_cnt1_t.hdr",
        "short_response": "linp_cnt1_t.shrt", "wake_ups": "linp_cnt1_t.wake", "ticks": None, "ticks_merged": None, "ticks_lost": None, "longest_engine_run": None,
        "longest_decision": None, "node_state": "lite core", "bit_errors": None}
# the same with LINP_COUNTERS 2 (the full block, linp_xgcnt_t, of which linp_cnt1_t is the common part), and with LINP_COUNTERS 0: no engine counter, the node state only
LITE2 = dict((c, (s.replace("linp_cnt1_t.", "linp_xgcnt_t.") if s and s.startswith("linp_cnt1_t.") else s)) for c, s in LITE.items())
LITE2["bit_errors"] = "linp_xgcnt_t.berr"                    # the full block has it; linp_cnt1_t (the common set) does not
LITE0 = dict((c, (None if c != "node_state" else s)) for c, s in LITE.items())
TABLE = {"open": OPEN, "lite": LITE}
LITE_BY_SET = {0: LITE0, 1: LITE, 2: LITE2}
WIDTH = {"linp_u8": 8, "unsigned char": 8, "linp_u16": 16, "unsigned short": 16, "unsigned long": 32, "linp_u32": 32, "uint32_t": 32, "uint16_t": 16, "uint8_t": 8}
HEADERS = ("ports/common/engine/include/linp_diag.h", "ports/common/engine/include/linp_shared.h", "ports/common/engine/include/linp_inst_dc.h")


def struct_fields(root):
    """typedef name -> {field: declared type}, from the shared engine's headers"""
    out = {}
    for rel in HEADERS:
        with open(os.path.join(root, rel), encoding="utf-8") as fh:
            text = strip_comments(fh.read())
        for body, name in re.findall(r"typedef struct\s*\w*\s*\{(.*?)\}\s*(\w+)\s*;", text, re.S):
            fields = {}
            for t, f in re.findall(r"^\s*(?:volatile\s+)?((?:unsigned\s+)?\w+)\s+(\w+)(?:\[[^\]]*\])?\s*;", body, re.M):
                fields[f] = t
            out[name] = fields
    return out


def counter_set(port):
    """the port's LINP_COUNTERS: the portspec's defines if they set it, else the value in force in the port's engine unit (its configuration header), else the
    engine's default (2)"""
    for d in port.spec.get("defines", []):
        k, _, v = d.partition("=")
        if k == "LINP_COUNTERS":
            return int(v.rstrip("uUlL") or "1", 0)
    unit = port.spec.get("engine_unit")
    if unit and port.manifest is not None:
        v = port.macros(unit).get("LINP_COUNTERS")
        if v is not None:
            return int(v.strip("()").rstrip("uUlL"), 0)
    return 2


def has_bit_error(port):
    """the port's LINP_HAS_BIT_ERROR: the portspec's defines if they set it, else the value in force in its engine unit (its hardware layer), else the engine's
    default (1)"""
    for d in port.spec.get("defines", []):
        k, _, v = d.partition("=")
        if k == "LINP_HAS_BIT_ERROR":
            return int(v.rstrip("uUlL") or "1", 0) != 0
    unit = port.spec.get("engine_unit")
    if unit and port.manifest is not None:
        v = port.macros(unit).get("LINP_HAS_BIT_ERROR")
        if v is not None:
            return int(v.strip("()").rstrip("uUlL"), 0) != 0
    return True


def table_of(port):
    """the port's row of the table: for a lite (direct-call) port it depends on its counter set; a port without the bit-error flag reports bit_errors absent"""
    core = port.get("core", "open")
    if core == "lite":
        table = LITE_BY_SET.get(counter_set(port))
    else:
        table = TABLE.get(core)
    if table is not None and table.get("bit_errors") is not None and not has_bit_error(port):
        table = dict(table, bit_errors=None)
    return table


def presence(port):
    """the presence mask of the port: bit i set when counter i of SET is kept"""
    table = table_of(port) or {}
    return sum(1 << i for i, (c, _) in enumerate(SET) if table.get(c) is not None)


def check(port):
    problems = []
    table = table_of(port)
    if table is None:
        return ["C2 %s: no counter table for core %r" % (port.name, port.get("core"))]
    fields = struct_fields(port.root)
    for counter, width in SET:
        if counter not in table:
            problems.append("C2 %s: the common counter %s is neither mapped nor marked absent" % (port.name, counter))
            continue
        src = table[counter]
        if src is None or "." not in src:
            continue
        tname, field = src.split(".")
        t = fields.get(tname, {}).get(field)
        if t is None:
            problems.append("C1 %s: %s is %s, which does not exist" % (port.name, counter, src))
        elif WIDTH.get(t, 0) < width:
            problems.append("C1 %s: %s is %s (%s), narrower than %d bits" % (port.name, counter, src, t, width))
    if table.get("bit_errors") is not None and not has_bit_error(port):
        problems.append("C3 %s: bit_errors is mapped to %s, but the port has no bit-error flag (LINP_HAS_BIT_ERROR 0): it must be absent, never a zero"
                        % (port.name, table["bit_errors"]))
    return problems
