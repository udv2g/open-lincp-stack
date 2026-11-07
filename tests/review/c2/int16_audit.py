#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""16-bit `int` audit of the generated accessors (review item C5; target: CodeWarrior S12(X) HC12, int = 16 bits, long = 32).

No 16-bit compiler is installed, so two stand-ins are used and their limits are stated in the report:

A. `clang --target=msp430-none-elf -fsyntax-only` (clang's front end knows the target even though the back end is not built):
   semantic analysis with sizeof(int) == 2 and the warnings that depend on it (-Wconversion -Wsign-conversion -Wshift-overflow
   -Wshift-count-overflow -Woverflow -Wconstant-conversion -Wsign-compare ...), over lin_cfg.c and a TU using every macro of
   lin_app_names.h, for every configuration of compile_matrix.py. Nothing is executed.

B. A small interpreter for the C subset the generated helpers use (lin_cfg_raw_rd, lin_cfg_sig_rd, lin_cfg_sig_wr, the read macros
   of lin_app_names.h) with the C90 rules for 16-bit int / 32-bit long: literal typing by suffix and size, integer promotion,
   usual arithmetic conversions, shifts (count >= width of the promoted left operand is undefined), signed overflow, array bounds,
   implicit narrowing. It runs the *emitted text* of those functions and macros over all (shift, width) pairs with many buffer
   contents and values and compares with an independent bit-level reference. It reports every undefined or value-changing event
   (UB: signed overflow, bad shift count, out-of-bounds index, use of an uninitialised variable; IMPL: out-of-range conversion to
   a signed type, right shift of a negative value; NARROW: an implicit conversion that changes the value).

  python3 -I tests/review/c2/int16_audit.py --work DIR
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c2common as C                      # noqa: E402
sys.path.insert(0, C.SRC)
import compile_matrix as M                # noqa: E402


# =========================================================================================================== interpreter
class T:
    __slots__ = ("bits", "signed", "name")

    def __init__(self, bits, signed, name):
        self.bits, self.signed, self.name = bits, signed, name

    def lo(self):
        return -(1 << (self.bits - 1)) if self.signed else 0

    def hi(self):
        return (1 << (self.bits - 1)) - 1 if self.signed else (1 << self.bits) - 1

    def __repr__(self):
        return self.name


U8, U16 = T(8, False, "unsigned char"), T(16, False, "unsigned short")
INT, UINT, LONG, ULONG = T(16, True, "int"), T(16, False, "unsigned int"), T(32, True, "long"), T(32, False, "unsigned long")
TYPES = {"l_u8": U8, "l_u16": U16, "l_u32": ULONG, "l_bool": U8, "int": INT, "unsigned": UINT, "long": LONG, "void": None}


def promote(t):
    if t.bits < INT.bits or (t.bits == INT.bits and t.signed):
        return INT if t.bits < INT.bits else t
    if t.bits == INT.bits:
        return UINT          # unsigned short does not fit in a 16-bit int
    return t


def usual(a, b):
    a, b = promote(a), promote(b)
    if a is b or (a.bits == b.bits and a.signed == b.signed):
        return a
    if a.signed == b.signed:
        return a if a.bits >= b.bits else b
    u, s = (a, b) if not a.signed else (b, a)
    if u.bits >= s.bits:
        return u
    return s


class Event(Exception):
    pass


class Interp:
    def __init__(self, source, arrays):
        self.events = []
        self.arrays = arrays                      # name -> (list, elem type)
        self.funcs = {}
        self.src = source
        self.tok = self.lex(source)
        self.pos = 0
        self.parse_unit()

    # ---- lexer -----------------------------------------------------------------------------------------------------------
    @staticmethod
    def lex(s):
        s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
        toks = re.findall(r"0[xX][0-9A-Fa-f]+[uUlL]*|[0-9]+[uUlL]*|[A-Za-z_]\w*|<<|>>|<=|>=|==|!=|&&|\|\||\+\+|--|[-+*/%&|^~!<>=?:;,(){}\[\]]", s)
        return toks

    # ---- parser -------------------------------------------------------------------------------------------------------------
    def peek(self, k=0):
        return self.tok[self.pos + k] if self.pos + k < len(self.tok) else None

    def eat(self, t=None):
        x = self.tok[self.pos]
        if t is not None and x != t:
            raise SyntaxError("expected %r got %r at %d" % (t, x, self.pos))
        self.pos += 1
        return x

    def is_type(self, x):
        return x in TYPES or x in ("static", "const", "volatile", "unsigned")

    def parse_unit(self):
        while self.pos < len(self.tok):
            while self.peek() in ("static", "const", "volatile"):
                self.eat()
            rtype = self.eat()
            name = self.eat()
            self.eat("(")
            params = []
            if self.peek() == "void" and self.peek(1) == ")":
                self.eat()
            while self.peek() != ")":
                pt = self.eat()
                pn = self.eat()
                params.append((pn, TYPES[pt]))
                if self.peek() == ",":
                    self.eat()
            self.eat(")")
            body = self.block()
            self.funcs[name] = (TYPES[rtype], params, body)

    def block(self):
        self.eat("{")
        stmts = []
        while self.peek() != "}":
            stmts.append(self.stmt())
        self.eat("}")
        return ("block", stmts)

    def stmt(self):
        x = self.peek()
        if x == "{":
            return self.block()
        if x in TYPES and x != "void" and self.peek(1) not in ("(",):
            t = TYPES[self.eat()]
            names = [self.eat()]
            while self.peek() == ",":
                self.eat()
                names.append(self.eat())
            self.eat(";")
            return ("decl", t, names)
        if x == "if":
            self.eat()
            self.eat("(")
            c = self.expr()
            self.eat(")")
            a = self.stmt()
            b = None
            if self.peek() == "else":
                self.eat()
                b = self.stmt()
            return ("if", c, a, b)
        if x == "for":
            self.eat()
            self.eat("(")
            init = self.expr()
            self.eat(";")
            cond = self.expr()
            self.eat(";")
            step = self.expr()
            self.eat(")")
            return ("for", init, cond, step, self.stmt())
        if x == "do":
            self.eat()
            body = self.stmt()
            self.eat("while")
            self.eat("(")
            c = self.expr()
            self.eat(")")
            self.eat(";")
            return ("do", body, c)
        if x == "return":
            self.eat()
            if self.peek() == ";":
                self.eat()
                return ("return", None)
            e = self.expr()
            self.eat(";")
            return ("return", e)
        e = self.expr()
        self.eat(";")
        return ("expr", e)

    PREC = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7, "<<": 8, ">>": 8, "+": 9, "-": 9,
            "*": 10, "/": 10, "%": 10}

    def expr(self):
        return self.assign()

    def assign(self):
        lhs = self.ternary()
        if self.peek() == "=":
            self.eat()
            return ("assign", lhs, self.assign())
        return lhs

    def ternary(self):
        c = self.binary(1)
        if self.peek() == "?":
            self.eat()
            a = self.expr()
            self.eat(":")
            b = self.ternary()
            return ("tern", c, a, b)
        return c

    def binary(self, minp):
        lhs = self.unary()
        while self.peek() in self.PREC and self.PREC[self.peek()] >= minp:
            op = self.eat()
            rhs = self.binary(self.PREC[op] + 1)
            lhs = ("bin", op, lhs, rhs)
        return lhs

    def unary(self):
        x = self.peek()
        if x in ("~", "!", "-", "+"):
            self.eat()
            return ("un", x, self.unary())
        if x == "(" and self.peek(1) in TYPES and self.peek(2) == ")":
            self.eat()
            t = TYPES[self.eat()]
            self.eat(")")
            return ("cast", t, self.unary())
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            x = self.peek()
            if x == "[":
                self.eat()
                idx = self.expr()
                self.eat("]")
                e = ("index", e, idx)
            elif x == "++":
                self.eat()
                e = ("postinc", e)
            else:
                return e

    def primary(self):
        x = self.eat()
        if x == "(":
            e = self.expr()
            self.eat(")")
            return e
        if re.match(r"0[xX]|[0-9]", x):
            return self.literal(x)
        if self.peek() == "(":
            self.eat()
            args = []
            while self.peek() != ")":
                args.append(self.expr())
                if self.peek() == ",":
                    self.eat()
            self.eat(")")
            return ("call", x, args)
        return ("id", x)

    @staticmethod
    def literal(x):
        m = re.match(r"(0[xX][0-9A-Fa-f]+|[0-9]+)([uUlL]*)$", x)
        v = int(m.group(1), 16) if m.group(1)[:2].lower() == "0x" else int(m.group(1))
        suf = m.group(2).lower()
        hexlit = m.group(1)[:2].lower() == "0x"
        u, l = "u" in suf, "l" in suf
        cands = []
        if not l:
            cands += [UINT] if u else ([INT, UINT] if hexlit else [INT])
        cands += [ULONG] if u else ([LONG, ULONG] if hexlit else [LONG, ULONG])
        for t in cands:
            if v <= t.hi():
                return ("num", v, t)
        raise ValueError("literal too large " + x)

    # ---- evaluation ----------------------------------------------------------------------------------------------------------
    def ev(self, kind, detail):
        self.events.append((kind, detail))

    def conv(self, val, t, how):
        v, st = val
        if v is None:
            self.ev("UB", "use of an uninitialised value")
            return (0, t)
        if t.lo() <= v <= t.hi():
            return (v, t)
        w = v & ((1 << t.bits) - 1)
        if t.signed and w > t.hi():
            w -= 1 << t.bits
        if how == "cast":
            if t.signed:
                self.ev("IMPL", "cast of %d to %s" % (v, t))
        else:
            self.ev("NARROW", "implicit conversion of %d (%s) to %s gives %d" % (v, st, t, w))
        return (w, t)

    def wrap(self, v, t, what):
        if t.lo() <= v <= t.hi():
            return v
        if t.signed:
            self.ev("UB", "signed overflow in %s: %d does not fit %s" % (what, v, t))
        w = v & ((1 << t.bits) - 1)
        if t.signed and w > t.hi():
            w -= 1 << t.bits
        return w

    def lvalue_get(self, node, env):
        if node[0] == "id":
            if node[1] not in env:
                raise KeyError(node[1])
            return env[node[1]]
        if node[0] == "index":
            arr, et = self.arrays[node[1][1]]
            i = self.eval(node[2], env)[0]
            if not 0 <= i < len(arr):
                self.ev("UB", "index %d outside %s[%d]" % (i, node[1][1], len(arr)))
                return (0, et)
            return (arr[i], et)
        raise ValueError(node)

    def lvalue_set(self, node, env, val):
        if node[0] == "id":
            t = env[node[1]][1]
            env[node[1]] = self.conv(val, t, "implicit")
        else:
            arr, et = self.arrays[node[1][1]]
            i = self.eval(node[2], env)[0]
            if not 0 <= i < len(arr):
                self.ev("UB", "store index %d outside %s[%d]" % (i, node[1][1], len(arr)))
                return
            arr[i] = self.conv(val, et, "implicit")[0]

    def eval(self, n, env):
        k = n[0]
        if k == "num":
            return (n[1], n[2])
        if k == "id":
            return env[n[1]]
        if k == "index":
            return self.lvalue_get(n, env)
        if k == "cast":
            return self.conv(self.eval(n[2], env), n[1], "cast") if n[1] is not None else self.eval(n[2], env)
        if k == "un":
            v, t = self.eval(n[2], env)
            if v is None:
                self.ev("UB", "use of an uninitialised value")
                v = 0
            p = promote(t)
            if n[1] == "~":
                return (self.wrap_nonneg(~v, p), p)
            if n[1] == "!":
                return (0 if v else 1, INT)
            if n[1] == "-":
                return (self.wrap(-v, p, "unary minus"), p)
            return (v, p)
        if k == "bin":
            return self.binop(n, env)
        if k == "tern":
            c = self.eval(n[1], env)
            a, b = self.eval(n[2], env), self.eval(n[3], env)
            t = usual(a[1], b[1])
            return self.conv(a if c[0] else b, t, "cast")
        if k == "assign":
            val = self.eval(n[2], env)
            self.lvalue_set(n[1], env, val)
            return self.lvalue_get(n[1], env)
        if k == "postinc":
            old = self.lvalue_get(n[1], env)
            t = promote(old[1])
            new = (self.wrap(old[0] + 1, t, "++"), t)
            self.lvalue_set(n[1], env, new)
            return old
        if k == "call":
            return self.call(n[1], [self.eval(a, env) for a in n[2]])
        raise ValueError(n)

    def wrap_nonneg(self, v, t):
        w = v & ((1 << t.bits) - 1)
        if t.signed and w > t.hi():
            w -= 1 << t.bits
        return w

    def binop(self, n, env):
        op = n[1]
        if op == "&&":
            a = self.eval(n[2], env)
            return (1 if (a[0] and self.eval(n[3], env)[0]) else 0, INT)
        if op == "||":
            a = self.eval(n[2], env)
            return (1 if (a[0] or self.eval(n[3], env)[0]) else 0, INT)
        a, b = self.eval(n[2], env), self.eval(n[3], env)
        if a[0] is None or b[0] is None:
            self.ev("UB", "use of an uninitialised value")
            return (0, INT)
        if op in ("<<", ">>"):
            lt, rt = promote(a[1]), promote(b[1])
            va, vb = a[0], b[0]
            if vb < 0 or vb >= lt.bits:
                self.ev("UB", "shift count %d for %s (%d bits)" % (vb, lt, lt.bits))
                vb = vb % lt.bits if vb >= 0 else 0
            if op == "<<":
                r = va << vb
                if lt.signed and (va < 0 or r > lt.hi()):
                    self.ev("UB", "left shift of %d by %d overflows %s" % (va, vb, lt))
                return (self.wrap_nonneg(r, lt), lt)
            if lt.signed and va < 0:
                self.ev("IMPL", "right shift of negative value")
            return (va >> vb, lt)
        t = usual(a[1], b[1])
        va, vb = self.conv(a, t, "cast")[0], self.conv(b, t, "cast")[0]
        if a[1] is not t and promote(a[1]) is not t:
            pass
        if op in ("<", ">", "<=", ">=", "==", "!="):
            r = {"<": va < vb, ">": va > vb, "<=": va <= vb, ">=": va >= vb, "==": va == vb, "!=": va != vb}[op]
            return (1 if r else 0, INT)
        if op == "&":
            return (va & vb, t)
        if op == "|":
            return (va | vb, t)
        if op == "^":
            return (va ^ vb, t)
        if op == "+":
            return (self.wrap(va + vb, t, "+"), t)
        if op == "-":
            return (self.wrap(va - vb, t, "-"), t)
        if op == "*":
            return (self.wrap(va * vb, t, "*"), t)
        if vb == 0:
            self.ev("UB", "division by zero")
            return (0, t)
        q = abs(va) // abs(vb) * (1 if (va < 0) == (vb < 0) else -1)
        return ((q if op == "/" else va - q * vb), t)

    class _Ret(Exception):
        def __init__(self, v):
            self.v = v

    def call(self, name, args):
        rtype, params, body = self.funcs[name]
        env = {}
        for (pn, pt), a in zip(params, args):
            env[pn] = self.conv(a, pt, "implicit")
        try:
            self.run(body, env)
        except Interp._Ret as r:
            if rtype is None or r.v is None:
                return (0, INT)
            return self.conv(r.v, rtype, "implicit")
        return (0, INT)

    def run(self, s, env):
        k = s[0]
        if k == "block":
            for x in s[1]:
                self.run(x, env)
        elif k == "decl":
            for nme in s[2]:
                env[nme] = (None, s[1])
        elif k == "expr":
            self.eval(s[1], env)
        elif k == "if":
            if self.eval(s[1], env)[0]:
                self.run(s[2], env)
            elif s[3] is not None:
                self.run(s[3], env)
        elif k == "for":
            self.eval(s[1], env)
            guard = 0
            while self.eval(s[2], env)[0]:
                self.run(s[4], env)
                self.eval(s[3], env)
                guard += 1
                if guard > 1000:
                    raise RuntimeError("loop")
        elif k == "do":
            guard = 0
            while True:
                self.run(s[1], env)
                guard += 1
                if guard > 1000:
                    raise RuntimeError("loop")
                if not self.eval(s[2], env)[0]:
                    break
        elif k == "return":
            raise Interp._Ret(self.eval(s[1], env) if s[1] is not None else None)
        else:
            raise ValueError(s)

    def eval_expr_text(self, text, env=None):
        """Evaluate one C expression (macro body) in the interpreter's global arrays."""
        sub = Interp.__new__(Interp)
        sub.__dict__.update(self.__dict__)
        sub.tok = self.lex(text)
        sub.pos = 0
        node = sub.expr()
        return self.eval(node, env or {})


# ================================================================================================== reference + checks
def bits_get(buf, bitoff, width):
    v = 0
    for i in range(width):
        b = bitoff + i
        v |= ((buf[b // 8] >> (b % 8)) & 1) << i
    return v


def bits_set(buf, bitoff, width, value):
    buf = list(buf)
    for i in range(width):
        b = bitoff + i
        bit = (value >> i) & 1
        buf[b // 8] = (buf[b // 8] & ~(1 << (b % 8)) & 0xFF) | (bit << (b % 8))
    return buf


def helpers_source(lin_cfg_c):
    i = lin_cfg_c.index("/* ---- Signal access helpers (see lin_cfg.h). ---- */")
    j = lin_cfg_c.find("\nvoid lin_cfg_wr_", i)
    return lin_cfg_c[i:j if j > 0 else len(lin_cfg_c)]


def audit_interpreter(gen, rng, report):
    src = helpers_source(open(os.path.join(gen, "lin_cfg.c")).read())
    nbuf = 64
    arrays = {"g_lin_frame_data_buffer": ([0] * nbuf, U8), "g_buffer_backup_data": ([0] * 8, U8), "g_lin_frame_updating_flag_tbl": ([0] * 8, U8)}
    it = Interp(src, arrays)
    buf = arrays["g_lin_frame_data_buffer"][0]
    bak = arrays["g_buffer_backup_data"][0]
    flg = arrays["g_lin_frame_updating_flag_tbl"][0]
    rows = {"reads": 0, "writes": 0, "mismatch": [], "events": {}}

    def note(kind_detail):
        key = "%s: %s" % kind_detail
        rows["events"][key] = rows["events"].get(key, 0) + 1

    patterns = [[0] * nbuf, [0xFF] * nbuf, [0x55] * nbuf, [0xAA] * nbuf]
    for _ in range(10):
        patterns.append([rng.randrange(256) for _ in range(nbuf)])
    values = [0, 1, 2, 0x7FFF, 0x8000, 0x8001, 0xFFFF, 0x5555, 0xAAAA, 0x00FF, 0xFF00, 0x0F0F] + [rng.randrange(65536) for _ in range(10)]
    for width in range(1, 17):
        for shift in range(8):
            if shift + width > 24:
                continue
            nbytes = (shift + width + 7) // 8
            for byte0 in (0, 1, 8 - nbytes):
                for off in (0, 5, 21):
                    for pat in patterns:
                        buf[:] = pat
                        it.events.clear()
                        v = it.call("lin_cfg_sig_rd", [(off, U16), (shift, U8), (width, U8)])[0]
                        rows["reads"] += 1
                        want = bits_get(pat, off * 8 + shift, width)
                        if v != want:
                            rows["mismatch"].append(("rd", off, shift, width, v, want))
                        for e in it.events:
                            note(e)
                    for val in values:
                        buf[:] = patterns[4 + (val % 10)]
                        before = list(buf)
                        bak[:] = [0] * 8
                        flg[:] = [0, 0, 0, 0, 0, 0, 0, 0]
                        it.events.clear()
                        it.call("lin_cfg_sig_wr", [(off, U16), (2, U8), (byte0, U8), (shift, U8), (width, U8), (val, U16)])
                        rows["writes"] += 1
                        after = list(buf)
                        want = bits_set(before, off * 8 + shift, width, val & ((1 << width) - 1))
                        # the helper takes the frame-relative byte0 and the absolute offset: it must change exactly the signal's bits
                        if after != want:
                            rows["mismatch"].append(("wr", off, shift, width, val, [i for i in range(nbuf) if after[i] != want[i]][:3]))
                        if flg[2] != 0:
                            rows["mismatch"].append(("wr-flag-not-restored", off, shift, width, flg[2]))
                        for k in range(nbytes):
                            if bak[byte0 + k] != before[off + k]:
                                rows["mismatch"].append(("wr-backup", off, shift, width, byte0 + k))
                                break
                        for e in it.events:
                            note(e)
    report["helpers"] = {"reads": rows["reads"], "writes": rows["writes"], "mismatches": rows["mismatch"][:10], "n_mismatches": len(rows["mismatch"]),
                         "events": rows["events"]}
    return it, arrays


MUTANTS = [
    ("shift of an l_u8 read without the l_u16 cast (promotes to signed 16-bit int)", "(l_u16)g_lin_frame_data_buffer[buf_offset + 1U] << 8U",
     "g_lin_frame_data_buffer[buf_offset + 1U] << 8"),
    ("1 << width with a signed constant (1 << 15 overflows a 16-bit int)", "(1U << width) - 1U", "(1 << width) - 1U"),
    ("wrong shift count 16U + shift", "(l_u8)(16U - shift)", "(l_u8)(16U + shift)"),
    ("wrong byte shift in the writer", "(8U * k) - shift", "(8U * k) + shift"),
    ("write mask built with a signed shift", "((1U << rem) - 1U) << shift", "((1 << rem) - 1) << shift"),
    ("value << shift on an int-promoted copy", "(value << shift) & 0xFFU", "((l_u16)(value << 12)) & 0xFFU"),
    ("index off by one in the third byte", "buf_offset + 2U", "buf_offset + 3U"),
    ("restore of the updating flag dropped", "g_lin_frame_updating_flag_tbl[frame] = (l_u8)(g_lin_frame_updating_flag_tbl[frame] & (l_u8)~used);",
     ""),
]


def selftest(gen, rng):
    """Can the interpreter fail? Each mutant of the emitted helper text must produce a mismatch or an event."""
    base = helpers_source(open(os.path.join(gen, "lin_cfg.c")).read())
    out = []
    for desc, old, new in MUTANTS:
        if old not in base:
            out.append((desc, "pattern not found"))
            continue
        src = base.replace(old, new, 1)
        arrays = {"g_lin_frame_data_buffer": ([0] * 64, U8), "g_buffer_backup_data": ([0] * 8, U8), "g_lin_frame_updating_flag_tbl": ([0] * 8, U8)}
        it = Interp(src, arrays)
        buf = arrays["g_lin_frame_data_buffer"][0]
        flg = arrays["g_lin_frame_updating_flag_tbl"][0]
        detected = None
        for width in range(1, 17):
            for shift in range(8):
                nbytes = (shift + width + 7) // 8
                if shift + width > 24:
                    continue
                for _ in range(6):
                    buf[:] = [rng.randrange(256) for _ in range(64)]
                    it.events.clear()
                    got = it.call("lin_cfg_sig_rd", [(3, U16), (shift, U8), (width, U8)])[0]
                    if got != bits_get(buf, 3 * 8 + shift, width) or it.events:
                        detected = detected or "read w=%d s=%d: %s" % (width, shift, it.events[:1] or "wrong value")
                    before = list(buf)
                    val = rng.randrange(65536)
                    flg[:] = [0] * 8
                    it.events.clear()
                    it.call("lin_cfg_sig_wr", [(3, U16), (2, U8), (0, U8), (shift, U8), (width, U8), (val, U16)])
                    if buf != bits_set(before, 3 * 8 + shift, width, val & ((1 << width) - 1)) or it.events or flg[2]:
                        detected = detected or "write w=%d s=%d: %s" % (width, shift, it.events[:1] or "wrong result/flag")
        out.append((desc, detected or "NOT DETECTED"))
    return out


def audit_macros(it, arrays, rng, report):
    """Read macros as emitted by emit_names._rd_expr for every (width, shift), against the reference."""
    from lingen import emit_names

    class Sig:
        def __init__(self, w):
            self.width, self.is_array, self.init = w, False, 0

    class Pl:
        def __init__(self, w, byte, shift):
            self.signal, self.byte, self.shift = Sig(w), byte, shift
            self.nbytes = (shift + w + 7) // 8

    class Tf:
        buf_offset = 17

    class Inst:
        def __init__(self, pl):
            self.placement = pl

    buf = arrays["g_lin_frame_data_buffer"][0]
    n = 0
    bad = []
    events = {}
    for w in range(1, 17):
        for shift in range(8):
            for byte in (0, 1, 3, 5):
                if byte * 8 + shift + w > 64:
                    continue
                pl = Pl(w, byte, shift)
                ctypes = emit_names._types(w, False)
                for ctype in ctypes:
                    text = emit_names._rd_expr(Tf, Inst(pl), ctype)
                    for _ in range(40):
                        buf[:] = [rng.randrange(256) for _ in range(64)]
                        it.events.clear()
                        v = it.eval_expr_text(text)
                        n += 1
                        want = bits_get(buf, (Tf.buf_offset + byte) * 8 + shift, w)
                        if ctype == "l_bool":
                            want = 1 if want else 0
                        elif ctype == "l_u8" and w > 8:
                            want &= 0xFF
                        if v[0] != want:
                            bad.append((text, v, want))
                        for e in it.events:
                            events["%s: %s" % e] = events.get("%s: %s" % e, 0) + 1
    report["read_macros"] = {"evaluations": n, "mismatches": bad[:5], "n_mismatches": len(bad), "events": events}


# ===================================================================================== part A: clang with a 16-bit int
def clang16(gen, ex_path, target, extra=()):
    shim = os.path.join(C.ROOT, "ports", "shims", "hc12")
    flags = ["--target=" + target, "-ffreestanding", "-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Wsign-conversion", "-Wshift-overflow",
             "-Wshift-count-overflow", "-Woverflow", "-Wconstant-conversion", "-Wsign-compare", "-Wshadow", "-Wundef", "-Wdeclaration-after-statement",
             "-Wimplicit-int-conversion", "-Wbitfield-enum-conversion", "-Wunused", "-fsyntax-only", "-Dinline=", "-ferror-limit=50"] + list(extra)
    incs = ["-I" + gen, "-I" + C.STUBS] + ["-isystem" + p for p in M.CORE_INCS]
    out = {}
    for name, src in (("lin_cfg.c", os.path.join(gen, "lin_cfg.c")), ("exerciser", ex_path)):
        r = subprocess.run(["clang"] + flags + incs + [src], capture_output=True, text=True)
        diags = []
        for line in r.stderr.splitlines():
            m = re.match(r"^([^:\n]+):(\d+):(\d+): (warning|error): (.*)$", line)
            if m and os.path.abspath(m.group(1)).startswith(os.path.abspath(gen)):
                diags.append("%s:%s: %s: %s" % (os.path.basename(m.group(1)), m.group(2), m.group(4), m.group(5)[:130]))
        out[name] = {"rc": r.returncode, "diags": diags, "other_errors": [l[:160] for l in r.stderr.splitlines() if "error:" in l and not l.startswith(gen)][:3]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    ap.add_argument("--seed", default="16")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    work = C.work_dir(args.work)
    rng = random.Random(args.seed)
    cfgs = M.configs(work)
    if args.only:
        cfgs = [c for c in cfgs if c[0] in args.only.split(",")]
    report = {"clang16": {}, "generation": {}}
    first_gen = None
    for name, ldfs, toml in cfgs:
        gen = os.path.join(work, "gen16", name)
        r = C.run_cli(ldfs, toml, gen, work)
        if r["status"] != 0:
            report["generation"][name] = r["stderr"][:200]
            continue
        first_gen = first_gen or gen
        ex_src, _ = M.exerciser(gen, hosted=False)
        ex_path = os.path.join(gen, "c2_exerciser16.c")
        open(ex_path, "w").write(ex_src)
        res = {}
        for target in ("msp430-none-elf", "x86_64-unknown-linux-gnu"):
            res[target] = clang16(gen, ex_path, target)
        report["clang16"][name] = res
    n_clean = 0
    uniq = {}
    for name, res in report["clang16"].items():
        for tgt, files in res.items():
            for fn, d in files.items():
                for line in d["diags"]:
                    key = (tgt, re.sub(r"^[^:]+:\d+: ", "", line))
                    uniq.setdefault(key, []).append("%s %s" % (name, fn))
    report["clang16_unique"] = [{"target": k[0], "message": k[1], "configs": sorted(set(v))[:6], "count": len(v)} for k, v in sorted(uniq.items())]
    # the interpreter, on the helpers of the first generated configuration (identical text in every configuration)
    gen = os.path.join(work, "gen16", "dual")
    if os.path.exists(os.path.join(gen, "lin_cfg.c")):
        it, arrays = audit_interpreter(gen, rng, report)
        audit_macros(it, arrays, rng, report)
        # the helper text must be the same in every configuration
        texts = set()
        for name, _l, _t in cfgs:
            p = os.path.join(work, "gen16", name, "lin_cfg.c")
            if os.path.exists(p):
                texts.add(helpers_source(open(p).read()))
        report["helper_texts_distinct"] = len(texts)
        report["selftest_mutants"] = selftest(gen, rng)
    with open(os.path.join(work, "int16-audit.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k not in ("clang16",)}, indent=1)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
