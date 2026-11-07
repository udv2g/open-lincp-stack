#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Grammar-aware LDF fuzzer for the generator's command line (review item C2).

Corpus: tests/fixtures/bus.ldf and the six J3068*.ldf of LINTOOLS_APP_DIR (skipped when absent).
Every case goes through `python3 -m lingen --ldf F --config C --out DIR` as a subprocess with a 20 s timeout.
Checked per case: no Python traceback, exit status 0 or 1, a `file:line:` diagnostic on exit 1 (the file is the LDF or the
configuration, the line exists), nothing written on error, byte-identical output on a second run, C90 text rules on the output,
and (every Nth accepted case) that lin_cfg.c compiles. Cases are reproducible from (--seed, index).

  python3 -I tests/review/c2/fuzz_ldf.py --count 22000 --seed 20261017 --jobs 10 --work DIR
  python3 -I tests/review/c2/fuzz_ldf.py --seed 20261017 --replay 1234 --work DIR      # writes DIR/replay/fuzz.ldf and fuzz.toml
"""
import argparse
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c2common as C                      # noqa: E402
import fuzzdriver as D                    # noqa: E402

BUS = os.path.join(C.FIXTURES, "bus.ldf")
BUS_CFG = open(os.path.join(C.FIXTURES, "dual.toml"), "rb").read()
FW_CFG = (b'[core]\n[interface.LI0]\nnode = "EVSE_Master"\nrole = "commander"\nhardware = 0\n'
          b'time_base_ms = 1\n[interface.LI1]\nnode = "VehicleAC_charger_slave"\nrole = "responder"\nhardware = 1\n')

PIECE = re.compile(r'/\*.*?\*/|//[^\n]*|"[^"\n]*"|0[xX][0-9A-Fa-f]+|(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][+-]?[0-9]+)?|'
                   r'[A-Za-z_][A-Za-z0-9_]*|[ \t\r\f\v]+|\n|.', re.S)


def load_bases():
    bases = [("bus", open(BUS, "rb").read(), BUS_CFG)]
    for name in ("J3068-1.ldf", "J3068-2-osb-LI0.ldf", "J3068_20kbpsVer11_3.ldf", "J3068-1B.ldf", "J3068-2-osb-LI1.ldf",
                 "J3068_20kbpsVer11_3B.ldf"):
        p = os.path.join(C.APP_DIR, name)
        if os.path.exists(p):
            bases.append((name[:-4], open(p, "rb").read(), FW_CFG))
    return bases


BASES = load_bases()


def kind(p):
    if not p:
        return "ws"
    if p.startswith("/*") or p.startswith("//"):
        return "comment"
    if p.startswith('"'):
        return "string"
    if p[0].isspace():
        return "ws"
    if p[0].isdigit() or (p[0] == "." and len(p) > 1 and p[1].isdigit()):
        return "num"
    if p[0].isalpha() or p[0] == "_":
        return "ident"
    return "punct"


# -- number forms ------------------------------------------------------------------------------------------------
def num_forms(text):
    forms = []
    v = None
    try:
        v = int(text, 16) if text.lower().startswith("0x") else int(text)
    except ValueError:
        try:
            f = float(text)
            if f == int(f) and abs(f) < 1e15:
                v = int(f)
        except (ValueError, OverflowError):
            pass
    if v is not None:
        forms += ["0x%X" % v, "0X%x" % v, str(v), "%d.0" % v, "%d." % v, "%de0" % v, "+%d" % v, "-%d" % v, "0%d" % v,
                  "%d.000000000000000000000000000000000001" % v, "%d.5" % v, "0x0%X" % v, "%d%s" % (v, "0" * 30),
                  "%d" % (v + 1), "%d" % max(v - 1, 0), "%d" % (v * 2), "%d" % (v + 256), "%d" % (v + 65536), "%d" % (v + 2 ** 31),
                  "%d" % (v + 2 ** 32), "%d.%de-1" % (v // 10, v % 10)]
    else:
        forms += [text + "0", text + "e0", "0x" + text.replace(".", ""), text.replace(".", ""), "-" + text, "+" + text,
                  text + "0000000000000000000000000000001", "1e-1", ".1", "0.10", "0.1e0"]
    if not os.environ.get("C2_AVOID_UDIGITS"):
        forms += ["\u0663", "\u00b2"]
    forms += ["1e400", "-1e400", str(2 ** 80), "0x" + "F" * 40, "0x" + "F" * 38, "9" * 41, "9" * 5000, "1e-400", "1e30", "1e31",
              "0.0", "00", "0x", "0x0", "-0", ".5", "5.", "1e", "1e+", "0x1G", "1_000", "1.5e", "0.1e1",
              "1,5", "NaN", "inf", "-", "+", "1.2.3", "08", "0b101", "1e9", "1e-9", "4294967296", "18446744073709551616",
              "0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF", "1" + "0" * 39, "0." + "0" * 38 + "1"]
    return forms


UNITS = ["ms", "MS", "Ms", "msec", "millis", "s", "us", "µs", "kbps", "KBPS", "Kbps", "kbit", "bps", "", "ms ms", "m s"]


def apply_number_form(toks, i, form, rng=None, unit=None, glue=False):
    toks = list(toks)
    toks[i] = form
    j = i + 1
    if unit is not None:
        # unit word following the number (after optional whitespace)
        k = j
        while k < len(toks) and kind(toks[k]) == "ws":
            k += 1
        if k < len(toks) and toks[k] in ("ms", "kbps"):
            toks[k] = unit
            if glue:
                del toks[j:k]
    return toks


# -- token-level mutators -------------------------------------------------------------------------------------------
def nonws(toks):
    return [i for i, t in enumerate(toks) if kind(t) not in ("ws",)]


COMMENTS = ["// c\n", "/* c */", "/* unterminated", "/* /* nested */ */", "//", "/*/ */", "/**/", "/* * / */", "/* \n\n\n */",
            "// \\\n", "/* \"str */", "// \"str", "/*" + "x" * 5000 + "*/", "/* 0x */ ", "*/", "/", "/ /"]


def m_drop(rng, toks):
    idx = nonws(toks)
    if idx:
        del toks[rng.choice(idx)]
    return toks, "drop"


def m_dup(rng, toks):
    idx = nonws(toks)
    if idx:
        i = rng.choice(idx)
        toks.insert(i, toks[i])
    return toks, "dup"


def m_swap_adjacent(rng, toks):
    idx = nonws(toks)
    if len(idx) > 1:
        k = rng.randrange(len(idx) - 1)
        a, b = idx[k], idx[k + 1]
        toks[a], toks[b] = toks[b], toks[a]
    return toks, "swap-adjacent"


def m_swap_same_kind(rng, toks):
    idx = nonws(toks)
    if len(idx) > 2:
        a = rng.choice(idx)
        same = [i for i in idx if kind(toks[i]) == kind(toks[a]) and i != a]
        if same:
            b = rng.choice(same)
            toks[a], toks[b] = toks[b], toks[a]
    return toks, "swap-same-kind"


def m_number(rng, toks):
    idx = [i for i, t in enumerate(toks) if kind(t) == "num"]
    if not idx:
        return toks, "number(none)"
    i = rng.choice(idx)
    form = rng.choice(num_forms(toks[i]))
    unit = rng.choice(UNITS) if rng.random() < 0.4 else None
    return apply_number_form(toks, i, form, unit=unit, glue=rng.random() < 0.5), "number %r unit=%r" % (form[:20], unit)


def m_number_small(rng, toks):
    idx = [i for i, t in enumerate(toks) if kind(t) == "num"]
    if not idx:
        return toks, "small(none)"
    i = rng.choice(idx)
    toks[i] = str(rng.choice([rng.randint(0, 70), rng.randint(0, 300), rng.randint(0, 70000), 0, 1, 7, 8, 9, 15, 16, 17, 59,
                              60, 61, 63, 64, 254, 255, 256]))
    return toks, "small"


def m_comment(rng, toks):
    i = rng.randrange(len(toks) + 1)
    c = rng.choice(COMMENTS)
    num_idx = [k for k, t in enumerate(toks) if kind(t) == "num" and len(t) > 1]
    if num_idx and rng.random() < 0.4:
        k = rng.choice(num_idx)
        t = toks[k]
        cut = rng.randrange(1, len(t))
        toks[k:k + 1] = [t[:cut], c, t[cut:]]
        return toks, "comment-in-number"
    toks.insert(i, c)
    return toks, "comment %r" % c[:12]


WS = ["\t", "\f", "\v", "\x00", " ", " ", "​", "﻿", "\x1a", "\x7f", "\r", "\r\n", "\x0b\x0c", "　", "\x85"]


def m_ws(rng, toks):
    i = rng.randrange(len(toks) + 1)
    w = rng.choice(WS)
    if rng.random() < 0.5 and any(t == "\n" for t in toks):
        j = rng.choice([k for k, t in enumerate(toks) if t == "\n"])
        toks[j] = w if rng.random() < 0.5 else w + "\n"
    else:
        toks.insert(i, w)
    return toks, "ws %r" % w


UNI = ["Ünïcöde", "名前", "á", "\U0001f600", "ΑΒ", "٣", "²", "①", "०", "１",
       "µs", "K", "ﬁ", "İ", "ẞ", "σς"]
if os.environ.get("C2_AVOID_UDIGITS"):          # campaign B: keep the known lexer crash (non-ASCII digit) from masking other findings
    UNI = [u for u in UNI if not any(c.isdigit() for c in u)]


def m_unicode(rng, toks):
    idx = [i for i, t in enumerate(toks) if kind(t) in ("ident", "string", "num", "punct")]
    if not idx:
        return toks, "unicode(none)"
    i = rng.choice(idx)
    u = rng.choice(UNI)
    where = rng.randrange(4)
    t = toks[i]
    if t.startswith('"'):
        toks[i] = '"' + t[1:-1] + u + '"'
    elif where == 0:
        toks[i] = u
    elif where == 1:
        toks[i] = t + u
    elif where == 2:
        toks[i] = u + t
    else:
        toks.insert(i, u)
    return toks, "unicode %r" % u


def m_braces(rng, toks):
    i = rng.randrange(len(toks) + 1)
    k = rng.choice([1, 2, 3, 50, 5000, 100000])
    toks.insert(i, rng.choice(["{", "}", "{ ", "} ", "{}", "};"]) * k)
    return toks, "braces x%d" % k


def m_semicolons(rng, toks):
    idx = [i for i, t in enumerate(toks) if t == ";"]
    if not idx:
        return toks, "semicolons(none)"
    if rng.random() < 0.3:
        return [("" if t == ";" else t) for t in toks], "no-semicolons"
    for i in rng.sample(idx, min(len(idx), rng.randint(1, 3))):
        toks[i] = rng.choice(["", ",", ":", ";;", ";;;"])
    return toks, "semicolons"


def m_junk(rng, toks):
    i = rng.randrange(len(toks) + 1)
    junk = rng.choice(list('{};:,="/*\n\t 0xA-+.#[]()<>|&^%$@!~`\\\'?') + ["1e400", "\x00", "é", "\\\n", "--", "++", "=="])
    toks.insert(i, junk)
    return toks, "junk %r" % junk


def m_replace_word(rng, toks):
    idx = [i for i, t in enumerate(toks) if kind(t) == "ident"]
    if len(idx) < 2:
        return toks, "replace-word(none)"
    a, b = rng.sample(idx, 2)
    toks[a] = toks[b]
    return toks, "replace-word"


KEYWORDS = ["Nodes", "Signals", "Frames", "Schedule_tables", "Node_attributes", "Master", "Slaves", "delay", "ms", "kbps", "LIN_speed",
            "LIN_description_file", "Diagnostic_frames", "MasterReq", "SlaveResp", "Sporadic_frames", "Event_triggered_frames",
            "Signal_groups", "Node_composition", "Channel_name", "response_error", "configurable_frames", "LIN_NULL_SCHEDULE",
            "GOTO_SLEEP_SCHEDULE", "LI0_x", "LIN_x", "l_x", "lin_x", "AssignNAD", "DataDump", "FreeFormat", "int", "while", "main",
            "_", "__attribute__", "defined", "a" * 31, "a" * 32, "a" * 300, "A" * 100000]


def m_keyword(rng, toks):
    idx = [i for i, t in enumerate(toks) if kind(t) == "ident"]
    if not idx:
        return toks, "keyword(none)"
    toks[rng.choice(idx)] = rng.choice(KEYWORDS)
    return toks, "keyword"


def m_line_ops(rng, toks):
    text = "".join(toks)
    lines = text.split("\n")
    j = rng.randrange(len(lines))
    r = rng.randrange(4)
    if r == 0:
        lines.insert(j, lines[j])
    elif r == 1:
        del lines[j]
    elif r == 2:
        k = rng.randrange(len(lines))
        lines[j], lines[k] = lines[k], lines[j]
    else:
        l = lines.pop(j)
        lines.insert(rng.randrange(len(lines) + 1), l)
    return PIECE.findall("\n".join(lines)), "line-op %d" % r


def m_block_ops(rng, toks):
    text = "".join(toks)
    spans = []
    depth = 0
    for m in re.finditer(r'/\*.*?\*/|//[^\n]*|"[^"\n]*"|[{}]|[A-Za-z_][A-Za-z0-9_]*', text, re.S):
        s = m.group()
        if s == "{":
            depth += 1
        elif s == "}":
            depth -= 1
            if depth == 0 and spans and spans[-1][1] is None:
                spans[-1] = (spans[-1][0], m.end())
        elif depth == 0 and s[0].isalpha() and not s.startswith(("/", '"')):
            nxt = text[m.end():m.end() + 4000]
            if re.match(r"\s*(?::[^{;]*)?\{", nxt) and (not spans or spans[-1][1] is not None):
                spans.append((m.start(), None))
    spans = [s for s in spans if s[1] is not None]
    if len(spans) < 2:
        return toks, "block-op(none)"
    a, b = rng.sample(range(len(spans)), 2)
    (a0, a1), (b0, b1) = sorted([spans[a], spans[b]])
    r = rng.randrange(3)
    if r == 0:
        text = text[:a1] + text[a0:a1] + text[a1:]
    elif r == 1:
        text = text[:a0] + text[a1:]
    else:
        text = text[:a0] + text[b0:b1] + text[a1:b0] + text[a0:a1] + text[b1:]
    return PIECE.findall(text), "block-op %d" % r


def m_truncate(rng, toks):
    text = "".join(toks)
    cut = rng.randrange(len(text) + 1) if rng.random() < 0.7 else len(text) - rng.randint(0, min(40, len(text)))
    return PIECE.findall(text[:max(cut, 0)]), "truncate"


def m_eol(rng, toks):
    mode = rng.randrange(4)
    if mode == 0:
        return [t.replace("\n", "\r\n") for t in toks], "eol-crlf"
    if mode == 1:
        return [t.replace("\n", "\r") for t in toks], "eol-cr"
    if mode == 2:
        return [(t.replace("\n", "\r\n") if rng.random() < 0.5 else t) for t in toks], "eol-mixed"
    return [(t.replace("\n", "\n\r")) for t in toks], "eol-lfcr"


def m_bom(rng, toks):
    if rng.random() < 0.6:
        toks.insert(0, "﻿")
    else:
        toks.insert(rng.randrange(len(toks) + 1), "﻿")
    return toks, "bom"


def m_leading(rng, toks):
    toks.insert(0, rng.choice(["#!/bin/sh\n", "\n\n\n", "  ", "/* x */", "\x00", ";", "{", "LIN_description_file;\n", "// \n",
                              "é"]))
    return toks, "leading"


TOKEN_MUTATORS = [(m_drop, 5), (m_dup, 5), (m_swap_adjacent, 4), (m_swap_same_kind, 4), (m_number, 12), (m_number_small, 8),
                  (m_comment, 7), (m_ws, 4), (m_unicode, 5), (m_braces, 2), (m_semicolons, 4), (m_junk, 5),
                  (m_replace_word, 4), (m_keyword, 4), (m_line_ops, 5), (m_block_ops, 4), (m_truncate, 3), (m_eol, 2),
                  (m_bom, 1), (m_leading, 1)]


# -- byte-level --------------------------------------------------------------------------------------------------------
BAD_UTF8 = [b"\xff", b"\xfe\xff", b"\xc3\x28", b"\xc0\xaf", b"\x80", b"\xe2\x82", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xef\xbb",
            b"\xbf", b"\xf0\x9f", b"\x00", b"\x00\x00", b"\xc0\x80"]


def byte_mutation(rng, raw):
    r = rng.randrange(5)
    if r == 0:
        i = rng.randrange(len(raw) + 1)
        return raw[:i] + rng.choice(BAD_UTF8) + raw[i:], "bytes: invalid utf-8 at %d" % i
    if r == 1:
        return b"\xef\xbb\xbf" + raw, "bytes: bom"
    if r == 2:
        i = rng.randrange(len(raw) + 1)
        return raw[:i] + b"\x00" * rng.choice([1, 2, 100]) + raw[i:], "bytes: NUL"
    if r == 3:
        return raw + rng.choice(BAD_UTF8), "bytes: invalid utf-8 at end"
    i = rng.randrange(len(raw) + 1)
    return raw[:i], "bytes: cut at %d" % i


# -- scale mutations (text-level, generic over the bases) -----------------------------------------------------------------
def master_name(text):
    m = re.search(r"Master:\s*([A-Za-z_][A-Za-z0-9_]*)", text)
    return m.group(1) if m else "Cmdr"


def scale_mutation(rng, text, big=False):
    """Returns (text, label). The sizes of the non-big variants keep a case under about 100 ms of generator time."""
    sizes = [200, 1000, 3000] if not big else [20000, 50000, 100000]
    n = rng.choice(sizes)
    kinds = ["signals", "signals-mapped", "frames", "schedules", "slots", "longident", "longident-sched", "longident-frame", "longnode",
             "comment", "comments-many", "blank-lines", "deep-braces-skipped", "many-diag", "many-attrs", "array-init", "array-init-huge",
             "many-slaves", "long-string", "long-line"]
    k = rng.choice(kinds)
    master = master_name(text)
    if k == "signals":
        text = text.replace("Signals {", "Signals {\n" + "\n".join("  Q%d: 1, 0, %s;" % (i, master) for i in range(n)), 1)
    elif k == "signals-mapped":
        text = text.replace("Signals {", "Signals {\n" + "\n".join("  Q%d: 8, 1, %s;" % (i, master) for i in range(n)), 1)
        text = text.replace("Frames {", "Frames {\n" + "\n".join("  QF%d: %d, %s, 8 {\n Q%d, 0;\n }" % (i, i % 60, master, i)
                                                                  for i in range(n)), 1)
    elif k == "frames":
        text = text.replace("Frames {", "Frames {\n" + "\n".join("  QF%d: %d, %s, 1 { }" % (i, i % 60, master) for i in range(n)), 1)
    elif k == "schedules":
        fr = re.search(r"Frames\s*\{\s*([A-Za-z_][A-Za-z0-9_]*)", text).group(1)
        text = text.replace("Schedule_tables {", "Schedule_tables {\n" + "\n".join("  QS%d { %s delay 100 ms; }" % (i, fr)
                                                                                     for i in range(n)), 1)
    elif k == "slots":
        fr = re.search(r"Frames\s*\{\s*([A-Za-z_][A-Za-z0-9_]*)", text).group(1)
        text = text.replace("Schedule_tables {", "Schedule_tables {\n  QS { " + " ".join("%s delay 100 ms;" % fr for _ in range(n)) + " }", 1)
    elif k == "longident":
        m = re.search(r"Signals\s*\{\s*([A-Za-z_][A-Za-z0-9_]*)", text)
        text = text.replace(m.group(1), "L" * (n * 5 if big else n), 1) if m else text
    elif k == "longident-sched":
        m = re.search(r"Schedule_tables\s*\{\s*([A-Za-z_][A-Za-z0-9_]*)", text)
        text = text.replace(m.group(1), "S" * (n * 5 if big else n)) if m else text
    elif k == "longident-frame":
        m = re.search(r"Frames\s*\{\s*([A-Za-z_][A-Za-z0-9_]*)", text)
        text = text.replace(m.group(1), "F" * (n * 5 if big else n)) if m else text
    elif k == "longnode":
        text = text.replace(master, "N" * (n * 5 if big else n))
    elif k == "comment":
        text = "/*" + "x" * (n * 10) + "*/\n" + text
    elif k == "comments-many":
        text = text + "\n" + "// c\n" * n
    elif k == "blank-lines":
        text = "\n" * n * 10 + text
    elif k == "deep-braces-skipped":
        text = text + "\nSignal_encoding_types " + "{ " * n + "}" * n + "\n"
    elif k == "many-diag":
        text = text + "\nDiagnostic_signals { " + "A: 8, 0; " * n + "}\n"
    elif k == "many-attrs":
        text = text.replace("Node_attributes {", "Node_attributes {\n" + "\n".join("  Z%d { LIN_protocol = \"2.1\"; }" % i for i in range(n)), 1)
    elif k == "array-init":
        text = text.replace("Signals {", "Signals {\n  QA: 64, {" + ", ".join(["255"] * 8) + "}, %s;" % master, 1)
    elif k == "array-init-huge":
        text = text.replace("Signals {", "Signals {\n  QA: 64, {" + ", ".join(["255"] * n) + "}, %s;" % master, 1)
    elif k == "many-slaves":
        text = re.sub(r"(Slaves:[^;]*);", lambda m: m.group(1) + "".join(", ZS%d" % i for i in range(n)) + ";", text, count=1)
    elif k == "long-string":
        text = re.sub(r'(LIN_protocol_version\s*=\s*)"[^"]*"', lambda m: m.group(1) + '"' + "9" * (n * 10) + '"', text, count=1)
    elif k == "long-line":
        text = text.replace("\n", " " * n + "\n", 3)
    return text, "scale:%s:%d" % (k, n)


# -- case construction ------------------------------------------------------------------------------------------------
def pick_mutators(rng, k):
    pool = [m for m, w in TOKEN_MUTATORS]
    weights = [w for m, w in TOKEN_MUTATORS]
    return rng.choices(pool, weights, k=k)


def sweep_plan():
    """Deterministic sweeps on bus.ldf: every number token x every form, and every token dropped / duplicated / swapped."""
    name, raw, cfg = BASES[0]
    toks = PIECE.findall(raw.decode("utf-8"))
    plan = []
    num_idx = [i for i, t in enumerate(toks) if kind(t) == "num"]
    for i in num_idx:
        for f in num_forms(toks[i]):
            plan.append(("number", i, f))
        for u in UNITS:
            plan.append(("unit", i, u))
    for i in nonws(toks):
        plan.extend([("drop", i, None), ("dup", i, None), ("swapnext", i, None)])
    return toks, plan


_SWEEP = None


def sweep():
    global _SWEEP
    if _SWEEP is None:
        _SWEEP = sweep_plan()
    return _SWEEP


def make_case(seed, idx):
    toks0, plan = sweep()
    name, raw, cfg = BASES[0]
    if idx < len(plan):
        op, i, arg = plan[idx]
        toks = list(toks0)
        if op == "number":
            toks[i] = arg
            label = ["sweep-number %d -> %r" % (i, arg[:30])]
        elif op == "unit":
            toks = apply_number_form(toks, i, toks[i], unit=arg, glue=idx % 2 == 0)
            label = ["sweep-unit %d unit=%r" % (i, arg)]
        elif op == "drop":
            del toks[i]
            label = ["sweep-drop %d (%r)" % (i, toks0[i])]
        elif op == "dup":
            toks.insert(i, toks[i])
            label = ["sweep-dup %d (%r)" % (i, toks0[i])]
        else:
            nxt = [j for j in nonws(toks) if j > i]
            if nxt:
                toks[i], toks[nxt[0]] = toks[nxt[0]], toks[i]
            label = ["sweep-swapnext %d" % i]
        data = "".join(toks).encode("utf-8", "surrogatepass")
        return D.Case(idx, "bus", label, ldf=data, config=cfg)
    rng = random.Random("%s:%d" % (seed, idx))
    name, raw, cfg = rng.choice(BASES) if rng.random() < 0.55 else BASES[0] if rng.random() < 0.5 else rng.choice(BASES)
    text = raw.decode("utf-8", "replace")
    labels = []
    if rng.random() < 0.06:
        text, lab = scale_mutation(rng, text, big=False)
        labels.append(lab)
    toks = PIECE.findall(text)
    for m in pick_mutators(rng, rng.choice([1, 1, 1, 2, 2, 3, 4])):
        if not toks:
            break
        toks, lab = m(rng, toks)
        labels.append(lab)
    data = "".join(toks).encode("utf-8", "surrogatepass")
    if rng.random() < 0.12:
        data, lab = byte_mutation(rng, data)
        labels.append(lab)
    return D.Case(idx, name, labels, ldf=data, config=cfg)


def make_big_case(seed, k):
    """Big inputs (about 1 MB and more): run alone and timed."""
    rng = random.Random("%s:big:%d" % (seed, k))
    name, raw, cfg = BASES[0] if k % 2 == 0 else rng.choice(BASES)
    text, lab = scale_mutation(random.Random("%s:bigscale:%d" % (seed, k)), raw.decode("utf-8", "replace"), big=True)
    return text, lab, name, cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=22000)
    ap.add_argument("--mode", choices=("inproc", "cli"), default="inproc",
                    help="inproc: lingen.__main__.main(argv) in a worker process (fast; failures and every --cli-every-th case are repeated through the "
                         "real subprocess command line); cli: every case through `python3 -m lingen`")
    ap.add_argument("--cli-every", type=int, default=11)
    ap.add_argument("--first", type=int, default=0, help="first case index (skip the sweeps with --first 8705)")
    ap.add_argument("--seed", default="20261017")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--work", default=None)
    ap.add_argument("--replay", type=int, default=None)
    ap.add_argument("--big", type=int, default=24, help="number of large (up to 100k signals / 1 MB+) cases, run one at a time")
    ap.add_argument("--compile-every", type=int, default=7, help="compile every Nth accepted case with clang -fsyntax-only (0: never)")
    args = ap.parse_args()
    work = C.work_dir(args.work)
    if args.replay is not None:
        case = make_case(args.seed, args.replay)
        d = os.path.join(work, "replay")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "fuzz.ldf"), "wb").write(case.ldf)
        open(os.path.join(d, "fuzz.toml"), "wb").write(case.config)
        print("case %d (%s): %s -> %s" % (args.replay, case.base, "; ".join(case.muts), d))
        return 0
    opts = {"compile_every": args.compile_every, "compilers": ("clang",), "rerun_fail_every": 20, "mode": args.mode, "cli_every": args.cli_every}
    n_sweep = len(sweep()[1])
    print("sweep cases: %d; random cases: %d; big cases: %d; bases: %s" % (n_sweep, max(args.count - n_sweep, 0), args.big,
                                                                      [b[0] for b in BASES]), file=sys.stderr)
    results, elapsed = D.drive(make_case, args.count, work, opts, args.jobs, args.seed, "ldf", first=args.first)
    # big cases, serially
    for k in range(args.big):
        text, lab, name, cfg = make_big_case(args.seed, k)
        idx = args.count + k
        case = D.Case(idx, name, [lab], ldf=text.encode("utf-8"), config=cfg, timeout=20.0, big=True)
        rec = D.run_case((case, work, dict(opts, mode="cli")))
        rec["bytes"] = len(case.ldf)
        results.append(rec)
        print("  big %d %s %d bytes: %.1f s exit %s %s" % (k, lab, len(case.ldf), rec["elapsed"], rec["status"], rec["found"]),
              file=sys.stderr, flush=True)
    summary = D.summarise(results, elapsed, make_case, args.seed, work, "ldf", os.path.join(work, "ldf-summary.json"))
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"}, indent=1))
    for f in summary["failures"]:
        print("FAIL %-9s x%-5d %s | first case %d | %s" % (f["category"], f["count"], f["detail"][:100], f["first_case"], f["first_stderr"][:100]))
        if f.get("minimised") is not None:
            print("   minimised (%d bytes): %r" % (f["minimised_bytes"], f["minimised"][:300]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
