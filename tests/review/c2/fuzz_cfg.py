#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""TOML configuration fuzzer for the generator's command line (review item C3).

Sweep: every key of spec/config.md section 1 (set in a "full" commander+responder base and in an inert variant) times a pool of
typed values (wrong types, boundaries, NaN-like, huge, strings with quotes / newlines / comment closers) = deterministic cases.
Then random structural and textual mutations of the fixture and application configurations (duplicate / unknown / renamed tables and
keys, dotted keys, inline tables, arrays of tables, BOM, CRLF, lone CR, NUL, invalid UTF-8, huge nesting, 100k-character strings).
Per case the same checks as fuzz_ldf.py; additionally every accepted case is compiled (clang -fsyntax-only, errors only) so that a
configuration value that breaks out of the generated C shows up as COMPILE_ERROR.

  python3 -I tests/review/c2/fuzz_cfg.py --count 9000 --seed 20261017 --jobs 10 --work DIR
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
FWLDF = os.path.join(C.APP_DIR, "J3068-2-osb-LI0.ldf")

FULL = '''[core]
kind = "open"
timeout_unit_us = 500
section_style = "gnu"
state_in_cfg = false
profile_checks = "error"

[interface.LI0]
ldf = "bus.ldf"
node = "Cmdr"
role = "commander"
hardware = 0
baud = 19200
time_base_ms = 2
idle_timeout_ms = 0
data_section = "XGATE_DATA"
const_section = "XGATE_CONST"
const_tables = true
signal_flags = "none"
inert = false

[interface.LI1]
ldf = "bus.ldf"
node = "Resp"
role = "responder"
hardware = 1
baud = 19200
idle_timeout_ms = 5000
data_section = "XGATE_DATA"
const_section = "XGATE_CONST"
const_tables = true
signal_flags = "all"
inert = false
'''

INERT = '''[core]
section_style = "pragma"

[interface.LI0]
ldf = "bus.ldf"
node = "Cmdr"
role = "commander"
hardware = 0
time_base_ms = 2

[interface.LI1]
ldf = "bus.ldf"
node = "Cmdr"
role = "commander"
inert = true
'''


def read(p):
    with open(p, "rb") as fh:
        return fh.read().decode("utf-8")


def bases():
    out = [("full", FULL, BUS), ("inert", INERT, BUS)]
    for n in ("dual", "single", "bench_pair", "bench_dualcmd", "bench_dualresp"):
        out.append((n, read(os.path.join(C.FIXTURES, n + ".toml")), BUS))
    fw = os.path.join(C.APP_DIR, "lingen")
    if os.path.isdir(fw) and os.path.exists(FWLDF):
        for n in sorted(os.listdir(fw)):
            if n.endswith(".toml"):
                out.append(("app-" + n[:-5], read(os.path.join(fw, n)), FWLDF))
    return out


BASES = bases()
BYNAME = {b[0]: b for b in BASES}

# -- value pools ---------------------------------------------------------------------------------------------------
INTS = ["0", "1", "-1", "2", "7", "8", "254", "255", "256", "4000", "5000", "10000", "10001", "65535", "65536", "2147483647", "2147483648",
        "4294967295", "4294967296", "9223372036854775807", "9223372036854775808", "18446744073709551616", "1" + "0" * 30,
        "9" * 4301, "-" + "9" * 4301, "0xFF", "0o17", "0b101", "1_000", "+5", "-0", "00"[:1]]
FLOATS = ["0.0", "-0.0", "1.0", "1.5", "2.0", "0.1", "1e-9", "1e9", "1e300", "1e400", "-1e400", "nan", "+nan", "-nan", "inf", "+inf", "-inf",
          "1.0833", "5000.0", "1e-400", "0.000001", "999999.9999999", "1000000.0", "1000000.000001", "1e6", "3.0e0"]
BOOLS = ["true", "false"]
STRS = ['""', '" "', '"x"', '"1"', '"0"', '"commander"', '"responder"', '"open"', '"lite"', '"gnu"', '"pragma"', '"none"', '"all"',
        '"subscribed"', '"error"', '"warn"', '"Cmdr"', '"Resp"', '"Spare"', '"LI0"', '"commander-no-idle-sleep"', '"true"', '"false"',
        '"nan"', '"1e-9"', '"X\\n"', '"X\\r\\n"', '"X\\nY"', '"\\n"', '"a\\"b"', '"a\\\\b"', '"*/"', '"/*"', '"a*/b"', '"a;b"', '"a b"',
        '"a\\tb"', '"\\u0000"', '"a\\u0000b"', '"\\u00e9"', '"\\u540d\\u524d"', '"\\U0001f600"', '"x" * 3'[:3],
        '"' + "A" * 100000 + '"', '"' + "A" * 300 + '"', '"__attribute__"', '"DEFAULT"', '"X$Y"', '"X,Y"', '"X-Y"', '"X.Y"', '"0X"', '"-"',
        '"__DATA,lincfg"', '"#pragma"', '"\\u2028"', '"\\u0085"', '"\\x00"'[:3] + '"', "'literal'", "'a\"b'", "'''ml'''", '"""ml"""',
        '"""\nline1\nline2"""', "'..'", '"../bus.ldf"', '"/etc/passwd"', '"/"', '"."', '".."', '"nonexistent.ldf"', '"~"', '"-"', '"bus.ldf "',
        '" bus.ldf"', '"./bus.ldf"', '"' + "d/" * 3000 + 'bus.ldf"']
ARRAYS = ["[]", "[1]", '["a"]', '["commander-no-idle-sleep"]', '["commander-no-idle-sleep", "commander-no-idle-sleep"]', '["x"]',
          "[[1]]", "[{}]", '[""]', "[true]", "[1, 2]", '[1, "a"]', "[" * 2000 + "]" * 2000, "[" * 100000 + "]" * 100000, "{}", "{a = 1}",
          '{ commander = "x" }', "[\n]", "[\n  \"commander-no-idle-sleep\",\n]"]
DATES = ["1979-05-27T07:32:00Z", "1979-05-27", "07:32:00", "1979-05-27 07:32:00", "1979-05-27T07:32:00.999999-07:00"]
VALUES = INTS + FLOATS + BOOLS + STRS + ARRAYS + DATES


def full_keys():
    """(table, key) pairs of the FULL base plus the keys the base leaves out."""
    keys = []
    table = None
    for line in FULL.splitlines():
        m = re.match(r"^\[(.+)\]$", line)
        if m:
            table = m.group(1)
            continue
        m = re.match(r"^(\w+)\s*=", line)
        if m:
            keys.append((table, m.group(1)))
    return keys


FULLKEYS = full_keys()


def set_value(text, table, key, value, occurrence=0):
    """Replace the value of `key` in `table` (first table block of that name); append when it is not there."""
    lines = text.split("\n")
    cur = None
    for i, l in enumerate(lines):
        m = re.match(r"^\[(.+)\]\s*(#.*)?$", l)
        if m:
            cur = m.group(1)
            continue
        if cur == table:
            m = re.match(r"^(\s*)(%s)(\s*=\s*)" % re.escape(key), l)
            if m:
                lines[i] = "%s%s%s%s" % (m.group(1), key, m.group(3), value)
                return "\n".join(lines)
    # not present: add after the table header
    for i, l in enumerate(lines):
        if re.match(r"^\[%s\]\s*(#.*)?$" % re.escape(table), l):
            lines.insert(i + 1, "%s = %s" % (key, value))
            return "\n".join(lines)
    return text + "\n[%s]\n%s = %s\n" % (table, key, value)


def delete_key(text, table, key):
    lines = text.split("\n")
    cur = None
    out = []
    done = False
    for l in lines:
        m = re.match(r"^\[(.+)\]\s*(#.*)?$", l)
        if m:
            cur = m.group(1)
        elif not done and cur == table and re.match(r"^\s*%s\s*=" % re.escape(key), l):
            done = True
            continue
        out.append(l)
    return "\n".join(out)


UNKNOWN_KEYS = ["foo", "Hardware", "LDF", "timeout_unit", "hardware ", "idle_timeout", "section", "data-section", "role2", "kind", "patches",
                "baud_rate", "x" * 10000, "\"quoted key\"", "a.b", "a.b.c"]
HEADERS = ["interface.LI2", "interface.li0", "interface.LI0.sub", "interface.LI1.x.y", "interface", "core.x", "core", "Core", "[interface.LI0]",
           "interface.\"LI0\"", "interface . LI0", "interface.LI0 ", "interface.LI00", "interface.", "interface.LI0.", "x", "interface.LI-1", "a.b.c.d"]


def structural(rng, text):
    r = rng.randrange(22)
    lines = text.split("\n")
    if r == 0:                                       # duplicate a key line
        idx = [i for i, l in enumerate(lines) if re.match(r"^\w+\s*=", l)]
        if idx:
            i = rng.choice(idx)
            newval = "= " + rng.choice(VALUES)[:60]
            lines.insert(i, lines[i] if rng.random() < 0.5 else re.sub(r"=.*", lambda _m: newval, lines[i]))
        return "\n".join(lines), "dup-key"
    if r == 1:                                       # duplicate a whole table
        heads = [i for i, l in enumerate(lines) if l.startswith("[")]
        if heads:
            i = rng.choice(heads)
            j = next((k for k in heads if k > i), len(lines))
            lines[j:j] = lines[i:j]
        return "\n".join(lines), "dup-table"
    if r == 2:                                       # drop a table header
        heads = [i for i, l in enumerate(lines) if l.startswith("[")]
        if heads:
            del lines[rng.choice(heads)]
        return "\n".join(lines), "drop-header"
    if r == 3:                                       # rename a table
        heads = [i for i, l in enumerate(lines) if l.startswith("[")]
        if heads:
            lines[rng.choice(heads)] = "[%s]" % rng.choice(HEADERS)
        return "\n".join(lines), "rename-table"
    if r == 4:                                       # array-of-tables header
        heads = [i for i, l in enumerate(lines) if l.startswith("[") and not l.startswith("[[")]
        if heads:
            i = rng.choice(heads)
            lines[i] = "[" + lines[i] + "]"
        return "\n".join(lines), "array-of-tables"
    if r == 5:                                       # unknown key somewhere
        i = rng.randrange(len(lines) + 1)
        lines.insert(i, "%s = %s" % (rng.choice(UNKNOWN_KEYS), rng.choice(VALUES[:80])))
        return "\n".join(lines), "unknown-key"
    if r == 6:                                       # move a key into another table
        idx = [i for i, l in enumerate(lines) if re.match(r"^\w+\s*=", l)]
        heads = [i for i, l in enumerate(lines) if l.startswith("[")]
        if idx and heads:
            l = lines.pop(rng.choice(idx))
            heads = [i for i, x in enumerate(lines) if x.startswith("[")]
            lines.insert(rng.choice(heads) + 1, l)
        return "\n".join(lines), "move-key"
    if r == 7:                                       # swap two lines
        i, j = rng.randrange(len(lines)), rng.randrange(len(lines))
        lines[i], lines[j] = lines[j], lines[i]
        return "\n".join(lines), "swap-lines"
    if r == 8:                                       # dotted keys at top level
        t = re.sub(r"^\[(interface\.LI\d)\]\n", "", text, flags=re.M)
        t = re.sub(r"^(\w+)\s*=", r"interface.LI0.\1 =", t, flags=re.M)
        return t, "dotted"
    if r == 9:                                       # inline tables
        t = "interface = { LI0 = { node = \"Cmdr\", role = \"commander\", hardware = 0 }, LI1 = { node = \"Resp\", role = \"responder\", hardware = 1 } }\n"
        return t, "inline-tables"
    if r == 10:                                      # delete a line
        del lines[rng.randrange(len(lines))]
        return "\n".join(lines), "delete-line"
    if r == 11:                                      # quote the key
        idx = [i for i, l in enumerate(lines) if re.match(r"^\w+\s*=", l)]
        if idx:
            i = rng.choice(idx)
            lines[i] = re.sub(r"^(\w+)", lambda m: rng.choice(['"%s"' % m.group(1), "'%s'" % m.group(1), m.group(1) + " "]), lines[i])
        return "\n".join(lines), "quoted-key"
    if r == 12:                                      # trailing comment / odd comment placement
        i = rng.randrange(len(lines))
        lines[i] += rng.choice(["#", " # c", "# \\", "#\x00"[:1] + " " + "x" * 10000, " #  foo = 1", " # \u0085 bar = 2"])
        return "\n".join(lines), "comment"
    if r == 13:                                      # multi-line string swallowing following keys
        i = rng.randrange(len(lines))
        lines[i] = re.sub(r"=\s*.*", lambda _m: '= """', lines[i], 1) if "=" in lines[i] else lines[i]
        return "\n".join(lines), "ml-string"
    if r == 14:                                      # unicode line separators inside a comment or string (shifts splitlines)
        i = rng.randrange(len(lines))
        lines.insert(i, "# a" + rng.choice([" ", " ", "\u0085", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e"]) + "b")
        return "\n".join(lines), "unicode-linesep"
    if r == 15:                                      # reorder tables
        heads = [i for i, l in enumerate(lines) if l.startswith("[")]
        if len(heads) >= 2:
            blocks = []
            for a, b in zip(heads, heads[1:] + [len(lines)]):
                blocks.append(lines[a:b])
            rng.shuffle(blocks)
            return "\n".join(lines[:heads[0]] + [x for blk in blocks for x in blk]), "reorder-tables"
        return text, "reorder-none"
    if r == 16:                                      # truncate
        cut = rng.randrange(len(text) + 1)
        return text[:cut], "truncate"
    if r == 17:                                      # many tables
        n = rng.choice([100, 2000, 20000])
        return text + "\n" + "\n".join("[interface.LI%d]" % (i % 3) for i in range(n)), "many-tables"
    if r == 18:                                      # long key / long comment / big file
        n = rng.choice([1000, 100000, 1000000])
        return text + "\n# " + "x" * n + "\n", "big-comment"
    if r == 19:                                      # junk character
        i = rng.randrange(len(text) + 1)
        junk = rng.choice(list('[]{}=",#\n\t \'"\\.0-+') + ["\x00", "\x7f", "é", "\x1b", "\\u", "'''", '"""'])
        return text[:i] + junk + text[i:], "junk %r" % junk
    if r == 20:                                      # replace a token with another from the file
        words = re.findall(r"[\w.\-]+|\"[^\"\n]*\"", text)
        i = rng.randrange(len(text))
        m = re.compile(r"[\w.\-]+|\"[^\"\n]*\"").search(text, i)
        if m and words:
            return text[:m.start()] + rng.choice(words) + text[m.end():], "word-swap"
        return text, "word-swap-none"
    # r == 21: extra [core] keys in an interface table and vice versa
    return text + "\n[interface.LI0]\ntimeout_unit_us = 500\n", "core-key-in-iface"


def textual(rng, raw):
    r = rng.randrange(7)
    if r == 0:
        return b"\xef\xbb\xbf" + raw, "bom"
    if r == 1:
        return raw.replace(b"\n", b"\r\n"), "crlf"
    if r == 2:
        return raw.replace(b"\n", b"\r"), "cr"
    if r == 3:
        i = rng.randrange(len(raw) + 1)
        return raw[:i] + rng.choice([b"\x00", b"\xff", b"\xc3\x28", b"\xed\xa0\x80", b"\xe2\x82", b"\xc0\xaf", b"\x80"]) + raw[i:], "bad-bytes"
    if r == 4:
        return raw.replace(b" ", b"\t"), "tabs"
    if r == 5:
        i = rng.randrange(len(raw) + 1)
        return raw[:i], "cut-bytes"
    return raw + b"\x00", "trailing-nul"


def sweep_cases():
    """(base name, table, key, value) for every key of FULL (and the keys config.md names but FULL leaves out) x every pool value."""
    plan = []
    for (table, key) in FULLKEYS:
        for v in VALUES:
            plan.append(("full", table, key, v))
    inert_keys = ["hardware", "baud", "time_base_ms", "idle_timeout_ms", "data_section", "const_section", "const_tables", "signal_flags", "inert",
                  "ldf", "node", "role"]
    # keys that must agree on both interfaces (V-14) are swept on both at once, otherwise V-14 hides every accepted value
    for key in ("data_section", "const_section", "const_tables"):
        for v in VALUES:
            plan.append(("full", "interface.LI0+interface.LI1", key, v))
    for key in inert_keys:
        for v in ('1', '0', '"x"', "true", "false", "1.5", "nan", '""', "[]"):
            plan.append(("inert", "interface.LI1", key, v))
    for key in ("section_style", "state_in_cfg", "kind", "patches", "profile_checks", "timeout_unit_us"):
        for v in ('1', '"x"', "true", "[]", '"pragma"', '"lite"', "0", "70000", '"X\\n"'):
            plan.append(("inert", "core", key, v))
    return plan


PLAN = sweep_cases()
# special structural sweeps: deleting each key, each table header, and contradictory combinations spelled out
DELS = [("full", t, k) for (t, k) in FULLKEYS]
COMBOS = [
    ("full", 'inert + role-specific key', {"interface.LI1": [("inert", "true")]}),
]


def make_case(seed, idx):
    n1 = len(PLAN)
    n2 = n1 + len(DELS)
    if idx < n1:
        base, table, key, value = PLAN[idx]
        text = BYNAME[base][1]
        for t in table.split("+"):
            text = set_value(text, t, key, value)
        return D.Case(idx, base, ["sweep %s.%s = %s" % (table, key, value[:40])], config=text.encode("utf-8", "surrogatepass"),
                      ldf_arg=BYNAME[base][2])
    if idx < n2:
        base, table, key = DELS[idx - n1]
        text = delete_key(BYNAME[base][1], table, key)
        return D.Case(idx, base, ["sweep delete %s.%s" % (table, key)], config=text.encode(), ldf_arg=BYNAME[base][2])
    rng = random.Random("%s:%d" % (seed, idx))
    name, text, ldf = rng.choice(BASES)
    labels = []
    for _ in range(rng.choice([1, 1, 2, 2, 3])):
        r = rng.random()
        if r < 0.35:
            table, key = rng.choice(FULLKEYS)
            v = rng.choice(VALUES)
            text = set_value(text, table, key, v)
            labels.append("set %s.%s = %s" % (table, key, v[:30]))
        elif r < 0.85:
            text, lab = structural(rng, text)
            labels.append(lab)
        else:
            # two-key contradictions from config.md section 2/4
            kv = rng.choice([("interface.LI1", "hardware", "0"), ("interface.LI0", "inert", "true"), ("interface.LI1", "inert", "true"),
                             ("core", "kind", '"lite"'), ("interface.LI0", "idle_timeout_ms", "5000"), ("interface.LI1", "idle_timeout_ms", "0"),
                             ("interface.LI1", "time_base_ms", "1"), ("interface.LI0", "role", '"responder"'),
                             ("interface.LI0", "time_base_ms", "1.0833"), ("core", "timeout_unit_us", "1"), ("core", "timeout_unit_us", "1000000000"),
                             ("interface.LI0", "const_tables", "false"), ("interface.LI1", "data_section", '"OTHER"')])
            text = set_value(text, *kv)
            labels.append("combo %s.%s=%s" % kv)
    data = text.encode("utf-8", "surrogatepass")
    if rng.random() < 0.18:
        data, lab = textual(rng, data)
        labels.append(lab)
    return D.Case(idx, name, labels, config=data, ldf_arg=ldf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=0, help="total cases (default: the sweeps plus 3000 random)")
    ap.add_argument("--random", type=int, default=3000)
    ap.add_argument("--seed", default="20261017")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--work", default=None)
    ap.add_argument("--replay", type=int, default=None)
    ap.add_argument("--compile-every", type=int, default=2)
    ap.add_argument("--mode", choices=("inproc", "cli"), default="inproc",
                    help="inproc: lingen.__main__.main(argv) in a worker process (fast; failures and every --cli-every-th case are repeated through the "
                         "real subprocess command line); cli: every case through `python3 -m lingen`")
    ap.add_argument("--cli-every", type=int, default=11)
    ap.add_argument("--first", type=int, default=0)
    args = ap.parse_args()
    work = C.work_dir(args.work)
    n_sweep = len(PLAN) + len(DELS)
    total = args.count or n_sweep + args.random
    if args.replay is not None:
        case = make_case(args.seed, args.replay)
        d = os.path.join(work, "replay")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "fuzz.toml"), "wb").write(case.config)
        print("case %d (%s): %s -> %s (use --ldf %s)" % (args.replay, case.base, "; ".join(case.muts), d, case.ldf_arg))
        return 0
    opts = {"compile_every": args.compile_every, "compilers": ("clang",), "rerun_fail_every": 20, "mode": args.mode, "cli_every": args.cli_every}
    print("sweep cases: %d; total cases: %d; bases: %s" % (n_sweep, total, [b[0] for b in BASES]), file=sys.stderr)
    results, elapsed = D.drive(make_case, total, work, opts, args.jobs, args.seed, "config", first=args.first)
    summary = D.summarise(results, elapsed, make_case, args.seed, work, "config", os.path.join(work, "cfg-summary.json"))
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"}, indent=1))
    for f in summary["failures"]:
        print("FAIL %-14s x%-5d %s | first case %d | %s" % (f["category"], f["count"], f["detail"][:100], f["first_case"], f["first_stderr"][:100]))
        if f.get("minimised") is not None:
            print("   minimised (%d bytes): %r" % (f["minimised_bytes"], f["minimised"][:300]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
