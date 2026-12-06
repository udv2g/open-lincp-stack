#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""A check that the byte engine stays inside the XGATE C subset of ports/s12x-xgate/DESIGN.md section 2, on the code the XGATE compiler will see, so that a host
run catches a violation at once; the XGATE compiler (tests/ports/s12x-xgate/README.md, "S12X build") and its listing are the final word.

What is read. A translation unit is run through the C preprocessor with the S12X hardware layer (`cc -E -DLINP_TARGET_S12X=1`): every macro is expanded before the
rules look at the text, so a multiplication or a divide hidden in a macro body is seen where it is used. The rules apply to the lines that come from the unit itself and from
the protocol helpers it includes (linp_proto.h); the headers that only declare (linp_shared.h, linp_hal.h, linp_config.h) are seen through the macros they expand to. Without a C
compiler the unit is read as written, macro definitions included.

The subset (DESIGN.md 2) and where each rule is enforced:
  * types: only unsigned char and unsigned short (linp_u8, linp_u16) and the port's structures; no int (but the thread entries' `int dataptr`), long, short, char, signed,
    float, double, enum, union, register; no bit-fields; no integer constant above 65535 and no L suffix (32-bit arithmetic: the XGATE has none);
  * no divide, remainder or multiply between operands (no instruction; the compiler would call a library routine that is not there). A product of two constants is
    folded at compile time and passes;
  * a shift count is an integer constant below 16 (the XGATE shifts by an immediate or by RS[3:0], and a variable count can become a table lookup in constant data it cannot read);
  * every loop has a constant bound: a `for` or `while` condition holds a conjunct that compares something with a constant (`i < n && i < 8U`), and `while (1)` / `for (;;)` do not;
  * no structure assignment (the compiler calls a block-copy routine): no `a->cnt = b->cnt`, no `*p = *q`, no struct local with an initialiser;
  * no switch, goto, setjmp; no function pointers; no recursion (the call graph of the unit is acyclic); no static local; no initialised local aggregate;
  * no library: no #include of a system header, no call to a function the unit does not define (the intrinsics _sif, _ssem, _csem excepted);
  * the only objects it names are its shared blocks (linp_glob, linp_sci0..2) and what it is passed.

The compiler's listing is read as well when there is one (`check_listing`; the vendor XGATE compiler writes `linp_engine.lst` when asked for a listing): every function is an XGATE
function (`__X_` prefix), no multiply or divide mnemonic, no mnemonic that is not an XGATE instruction (a CPU12 instruction in an XGATE listing is a wrong compiler), and the map's
`USES` lines name nothing a thread may not call (`check_map_uses`).

Usage: python3 check_xgate_subset.py [--listing FILE]... [--map FILE]... [file ...]      exit status 0 = clean
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")
COMMON = os.path.join(ROOT, "ports", "common")      # the shared engine (engine/include, engine/src) and the S12SCIV5 sequences (hal), beside the port


def common_of(port):
    """the shared engine beside a port directory"""
    return os.path.join(os.path.dirname(port), "common")

FORBIDDEN_KEYWORDS = ("int", "long", "short", "char", "signed", "float", "double", "switch", "goto", "setjmp", "longjmp", "register", "union", "enum")
TYPES = {"linp_u8", "linp_u16", "linp_u32", "linp_inst_t", "linp_cmd_t", "linp_evt_t", "linp_glob_t", "linp_trace_t", "linp_xgcnt_t", "void", "const", "volatile", "static", "unsigned",
         "interrupt"}
STRUCT_TYPES = {"linp_u32", "linp_inst_t", "linp_cmd_t", "linp_evt_t", "linp_glob_t", "linp_trace_t", "linp_xgcnt_t"}
ALLOWED_GLOBALS = {"linp_glob", "linp_sci0", "linp_sci1", "linp_sci2"}
INTRINSICS = {"_sif", "_ssem", "_csem"}
C_KEYWORDS = {"if", "for", "while", "return", "sizeof", "else", "do"}
SHARED_FILES = ("linp_proto.h",)           # included code the rules apply to, beside the unit itself
# the thread entries of the XGATE vector table take the data word the hardware loads into R1; it is an int by the compiler's convention and unused
ENTRY_PARAM = re.compile(r"^interrupt\s+void\s+\w+\s*\(\s*int\s+dataptr\s*\)")

NUM = re.compile(r"^(0[xX][0-9A-Fa-f]+|\d+)([uU]?[lL]*)$")
REL_OPS = ("<", "<=", ">", ">=", "!=", "==")


def strip(text):
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


def tokens(text):
    return re.findall(r"[A-Za-z_]\w*|\d[\w\.]*|<<=|>>=|\+\+|--|->|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^~!<>=?:;,.(){}\[\]#]", text)


def find_cc():
    for name in ("cc", "gcc", "clang"):
        path = shutil.which(name)
        if path:
            return path
    return None


def preprocess(path, port):
    """[(source file, text)] of `cc -E` for the unit, one entry per output line; None when no compiler is available or it fails."""
    cc = find_cc()
    if not cc:
        return None
    cmd = [cc, "-E", "-DLINP_TARGET_S12X=1", "-I", os.path.join(port, "include"), "-I", os.path.join(common_of(port), "engine", "include"), "-I", os.path.join(common_of(port), "hal"), "-I", os.path.dirname(os.path.abspath(path)),
           "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "standin"), os.path.abspath(path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    lines = []
    cur = path
    for line in r.stdout.splitlines():
        m = re.match(r'^#\s*(\d+)\s+"([^"]+)"', line)
        if m:
            cur = m.group(2)
            continue
        lines.append((cur, line))
    return lines


def in_scope(src, path):
    base = os.path.basename(src)
    return os.path.abspath(src) == os.path.abspath(path) or base in SHARED_FILES


def struct_fields(port):
    """field name -> (type, is_array) for the members of the port's structures that are themselves structures, from linp_shared.h"""
    out = {}
    try:
        with open(os.path.join(common_of(port), "engine", "include", "linp_shared.h"), encoding="utf-8") as fh:
            text = strip(fh.read())
    except OSError:
        return out
    for m in re.finditer(r"typedef\s+struct\s*\w*\s*\{(.*?)\}\s*(\w+)\s*;", text, flags=re.S):
        for f in re.finditer(r"(?:volatile\s+)?(\w+)\s+(\w+)\s*(\[[^\]]*\])?\s*;", m.group(1)):
            if f.group(1) in STRUCT_TYPES:
                out[f.group(2)] = (f.group(1), f.group(3) is not None)
    return out


def match_close(toks, i):
    """index of the token closing the bracket opened at toks[i]"""
    open_, close = toks[i], {"(": ")", "[": "]", "{": "}"}[toks[i]]
    depth = 0
    for j in range(i, len(toks)):
        if toks[j] == open_:
            depth += 1
        elif toks[j] == close:
            depth -= 1
            if depth == 0:
                return j
    return len(toks) - 1


def is_num(t):
    return NUM.match(t) is not None


def is_const_expr(toks):
    """tokens that make a constant: numbers, operators, parentheses and the type names of casts, nothing that names an object"""
    if not toks:
        return False
    for t in toks:
        if re.match(r"^[A-Za-z_]", t) and t not in TYPES and t != "sizeof":
            return False
    return any(is_num(t) for t in toks)


def split_top(toks, seps):
    """split a token list at top-level separators (outside any bracket)"""
    parts, cur, depth = [], [], 0
    for t in toks:
        if t in "([{":
            depth += 1
        elif t in ")]}":
            depth -= 1
        if depth == 0 and t in seps:
            parts.append(cur)
            cur = []
        else:
            cur.append(t)
    parts.append(cur)
    return parts


def unwrap(toks):
    while len(toks) >= 2 and toks[0] == "(" and match_close(toks, 0) == len(toks) - 1:
        toks = toks[1:-1]
    return toks


def bounded(cond):
    """True when the loop condition has a conjunct that compares something with a constant"""
    cond = unwrap(cond)
    if not cond:
        return False
    if len(cond) == 1 and is_num(cond[0]):
        return False                                      # while (1)
    for conj in split_top(cond, ("&&",)):
        conj = unwrap(conj)
        for op in REL_OPS:
            sides = split_top(conj, (op,)) if op in ("<", ">") else None
            if sides is None:
                # two-character operators are single tokens: find them at top level
                depth = 0
                idx = None
                for k, t in enumerate(conj):
                    depth += (t in "([{") - (t in ")]}")
                    if depth == 0 and t == op:
                        idx = k
                        break
                if idx is None:
                    continue
                left, right = conj[:idx], conj[idx + 1:]
            else:
                if len(sides) != 2:
                    continue
                left, right = sides
            if (is_const_expr(unwrap(right)) and any(re.match(r"^[A-Za-z_]", t) and t not in TYPES for t in left)) or \
               (is_const_expr(unwrap(left)) and any(re.match(r"^[A-Za-z_]", t) and t not in TYPES for t in right)):
                return True
    return False


def check_tokens(name, toks, sfields, funcs_out, problems, entry_ok):
    """apply the rules to one translation unit's tokens"""
    depth = 0
    cur = None
    struct_ptrs = set()
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        prv = toks[i - 1] if i else ""
        if t in FORBIDDEN_KEYWORDS:
            if t == "int" and entry_ok and nxt == "dataptr":
                continue
            problems.append("%s: keyword '%s' (not in the XGATE subset)" % (name, t))
        if t in ("/", "%"):
            problems.append("%s: '%s' (no divide instruction)" % (name, t))
        if is_num(t):
            m = NUM.match(t)
            lit = m.group(1)
            val = int(lit, 16) if lit.lower().startswith("0x") else int(lit)
            if "l" in m.group(2).lower() or val > 0xFFFF:
                problems.append("%s: constant %s (32-bit arithmetic: the XGATE has none)" % (name, t))
        if t == "*":
            left_operand = re.match(r"^(\d|\))", prv) or (re.match(r"^[A-Za-z_]", prv) and prv not in TYPES and prv not in ("return", "else", "do"))
            right_operand = re.match(r"^(\d|\(|[A-Za-z_])", nxt)
            if left_operand and right_operand and not (is_num(prv) and is_num(nxt)):
                problems.append("%s: multiplication '%s * %s' (no multiply instruction)" % (name, prv, nxt))
        if t in ("<<", ">>"):
            k = nxt
            if not (is_num(k) and int(re.match(r"^(0[xX][0-9A-Fa-f]+|\d+)", k).group(0), 0) < 16):
                problems.append("%s: shift '%s %s' (the count must be a constant below 16)" % (name, t, nxt))
        if t == "(" and nxt == "*" and toks[i + 3:i + 5] == [")", "("]:
            problems.append("%s: '(*%s)(' is a function pointer or a call through one" % (name, toks[i + 2] if i + 2 < len(toks) else ""))
        if t == "{":
            depth += 1
        elif t == "}":
            depth -= 1
            if depth == 0:
                cur = None
        if depth == 0 and t == "(" and re.match(r"^[A-Za-z_]", prv) and prv not in TYPES and prv not in C_KEYWORDS:
            j = match_close(toks, i)
            if j + 1 < len(toks) and toks[j + 1] == "{":
                cur = prv
                funcs_out.setdefault(cur, set())
        elif cur and t == "(" and re.match(r"^[A-Za-z_]", prv) and prv not in TYPES and prv not in C_KEYWORDS:
            funcs_out[cur].add(prv)
        if t == "static" and depth > 0:
            problems.append("%s: static local variable" % name)
        if t == ":" and depth > 0 and re.match(r"^\d+$", nxt) and re.match(r"^[A-Za-z_]", prv):
            problems.append("%s: bit-field '%s : %s'" % (name, prv, nxt))
        if t in STRUCT_TYPES and nxt == "*" and i + 2 < len(toks) and re.match(r"^[A-Za-z_]", toks[i + 2]):
            struct_ptrs.add(toks[i + 2])
        # loops
        if t in ("for", "while") and nxt == "(":
            j = match_close(toks, i + 1)
            head = toks[i + 2:j]
            if t == "for":
                parts = split_top(head, (";",))
                cond = parts[1] if len(parts) == 3 else []
                ok = bounded(cond)
            else:
                ok = bounded(head)
            if not ok:
                problems.append("%s: loop without a constant bound: %s (%s)" % (name, t, " ".join(head)[:60]))
        # structure assignment and a structure local with an initialiser
        if t == "=" and prv not in ("+", "-", "*", "/", "%", "&", "|", "^", "<", ">", "!", "=") and nxt != "=":
            k = i - 1
            lhs = []
            while k >= 0 and toks[k] not in (";", "{", "}"):
                lhs.insert(0, toks[k])
                k -= 1
            # the member the assignment names: the identifier before the trailing subscripts of the left-hand side
            q = len(lhs) - 1
            subs = 0
            while q >= 0 and lhs[q] == "]":
                d = 0
                while q >= 0:
                    d += (lhs[q] == "]") - (lhs[q] == "[")
                    if d == 0:
                        break
                    q -= 1
                q -= 1
                subs += 1
            member = lhs[q] if (q >= 0 and re.match(r"^[A-Za-z_]", lhs[q])) else None
            if member in sfields and subs == (1 if sfields[member][1] else 0):
                problems.append("%s: structure assignment to '%s' (the compiler calls a block-copy routine)" % (name, member))
            if len(lhs) >= 2 and lhs[0] == "*" and lhs[1] in struct_ptrs:
                problems.append("%s: structure assignment '*%s = ...' (the compiler calls a block-copy routine)" % (name, lhs[1]))
            if len(lhs) >= 2 and lhs[0] in STRUCT_TYPES and re.match(r"^[A-Za-z_]", lhs[1]) and depth > 0:
                problems.append("%s: structure local '%s' with an initialiser" % (name, lhs[1]))
        # an initialised local aggregate: `x[..] = {` or `x = {` inside a function
        if t == "=" and nxt == "{" and depth > 0:
            problems.append("%s: initialised local aggregate" % name)


def check(path, extra_defined=(), port=None):
    """(problems, funcs) for one file of the engine's side (the .c or a header with helper functions)"""
    port = port or PORT
    problems = []
    base = os.path.basename(path)
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    for n, line in enumerate(strip(raw).splitlines(), start=1):
        if line.strip().startswith("#include") and "<" in line:
            problems.append("%s:%d: system header %s" % (base, n, line.strip()))
    pre = preprocess(path, port)
    if pre is not None:
        text = "\n".join(t for src, t in pre if in_scope(src, path))
        text = "\n".join(l for l in strip(text).splitlines() if not l.strip().startswith("#"))
        raw_view = "expanded"
    else:
        text = "\n".join(l for l in strip(raw).splitlines() if not l.strip().startswith("#"))
        # without a preprocessor the macro bodies of the file itself are the only ones that can be looked at
        text += "\n" + "\n".join(re.sub(r"^\s*#\s*define\s+\w+(\([^)]*\))?", "", l) for l in strip(raw).splitlines() if re.match(r"^\s*#\s*define\b", l))
        raw_view = "as written"
    toks = tokens(text)
    funcs = {}
    entry_ok = any(ENTRY_PARAM.match(l.strip()) for l in text.splitlines())
    check_tokens(base, toks, struct_fields(port), funcs, problems, entry_ok)
    # calls to functions the unit does not define: only the compiler's intrinsics are allowed
    defined = set(funcs) | set(extra_defined)
    for f, calls in funcs.items():
        for c in calls:
            if c not in defined and c not in INTRINSICS and c != "sizeof":
                problems.append("%s: %s calls %s, which is not defined in the unit and is no XGATE intrinsic" % (base, f, c))
    # recursion: a cycle in the call graph
    state = {}

    def visit(f, stack):
        if state.get(f) == 1:
            problems.append("%s: recursion %s" % (base, " -> ".join(stack + [f])))
            return
        if state.get(f) == 2:
            return
        state[f] = 1
        for c in funcs.get(f, ()):
            if c in funcs:
                visit(c, stack + [f])
        state[f] = 2

    for f in funcs:
        visit(f, [])
    # data the unit may name: its shared blocks only
    for m in re.finditer(r"\b(linp_\w+)\b", text):
        name = m.group(1)
        if name.startswith("linp_engine_") or name in ALLOWED_GLOBALS or name in TYPES or name.startswith("linp_pid_") or name == "linp_checksum":
            continue
        if re.match(r"^linp_(u8|u16|u32|inst_t|cmd_t|evt_t|glob_t|trace_t|xgcnt_t)$", name):
            continue
        problems.append("%s: names %s, which is not one of the shared blocks or the protocol helpers" % (base, name))
    funcs["<view:%s>" % raw_view] = set()
    return sorted(set(problems)), {k: v for k, v in funcs.items() if not k.startswith("<view")}


# ---- the compiler's listing and the linker's map ---------------------------------------------------------------------------------------------
# the XGATE instruction set (MC9S12XE RM 10.8, the mnemonics a listing may show; the assembler's aliases included)
XGATE_MNEMONICS = set("""ADC ADD ADDH ADDL AND ANDH ANDL ASR ASR BCC BCS BEQ BFEXT BFFO BFINS BFTST BGE BGT BHI BHS BITH BITL BLE BLO BLS BLT BMI BNE BPL BRA BRK BVC BVS CMP CMPL COM CPC CPCH CPH CPL CSEM CSL
CSR JAL LDB LDH LDL LDW LSL LSR MOV NEG NOP OR ORH ORL PAR ROL ROR RTS SBC SEX SIF SSEM STB STW SUB SUBH SUBL TBEQ TBNE TFR TST XNOR XNORH XNORL ASL CLR DEC INC""".split())
FORBIDDEN_MNEMONICS = {"MUL", "MULS", "MULU", "DIV", "DIVS", "DIVU", "MULL", "DIVL"}
LISTING_LINE = re.compile(r"^\s+[0-9a-fA-F]{4}\s+(?:[0-9a-fA-F]{4})+\s+([A-Z][A-Z0-9]*)\b")


def check_listing(path):
    """problems of one XGATE compiler listing (the assembly it writes with -Lasm)"""
    problems = []
    base = os.path.basename(path)
    funcs = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    for n, line in enumerate(lines, start=1):
        m = re.match(r"^Function:\s+(\S+)", line)
        if m:
            funcs.append(m.group(1))
            if not m.group(1).startswith("__X_"):
                problems.append("%s:%d: function %s is not an XGATE function (no __X_ prefix): the CPU compiler's listing?" % (base, n, m.group(1)))
            continue
        m = LISTING_LINE.match(line)
        if m:
            mn = m.group(1)
            if mn in FORBIDDEN_MNEMONICS:
                problems.append("%s:%d: %s (the XGATE has no multiply or divide instruction)" % (base, n, mn))
            elif mn not in XGATE_MNEMONICS:
                problems.append("%s:%d: mnemonic %s is not an XGATE instruction" % (base, n, mn))
    if not funcs:
        problems.append("%s: no function in the listing" % base)
    return problems


def check_map_uses(path):
    """the `USES` lines of the linker's map for the XGATE functions the port's entry points reach: a name that is no XGATE function, no shared object and no intrinsic is a library routine
    (the rule lives in port_map_lint.py next to this file, which also checks the blocks' addresses)"""
    sys.path.insert(0, HERE)
    import port_map_lint
    with open(path, encoding="utf-8", errors="replace") as fh:
        return ["%s: %s" % (os.path.basename(path), p) for p in port_map_lint.uses_problems(fh.read())]


def main(argv):
    listings, maps, files = [], [], []
    it = iter(argv)
    for a in it:
        if a == "--listing":
            listings.append(next(it))
        elif a == "--map":
            maps.append(next(it))
        else:
            files.append(a)
    proto = os.path.join(COMMON, "engine", "include", "linp_proto.h")
    files = files or [proto, os.path.join(COMMON, "engine", "src", "linp_engine.c"), os.path.join(PORT, "src", "linp_xgate_threads.c")]
    bad = 0
    pp, helper_funcs = check(proto)
    helper_defs = set(helper_funcs)
    # the thread entries call the engine's three entry points, which are declared in linp_engine.h
    helper_defs |= {"linp_engine_sci", "linp_engine_cmd", "linp_engine_tick"}
    for f in files:
        problems, funcs = check(f, extra_defined=helper_defs)
        for p in problems:
            print("xgate-subset: " + p)
        print("xgate-subset: %s: %d function(s), %d problem(s)" % (os.path.basename(f), len(funcs), len(problems)))
        bad += len(problems)
    for lst in listings:
        problems = check_listing(lst)
        for p in problems:
            print("xgate-subset: " + p)
        print("xgate-subset: listing %s: %d problem(s)" % (os.path.basename(lst), len(problems)))
        bad += len(problems)
    for mp in maps:
        problems = check_map_uses(mp)
        for p in problems:
            print("xgate-subset: " + p)
        print("xgate-subset: map %s: %d problem(s)" % (os.path.basename(mp), len(problems)))
        bad += len(problems)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
