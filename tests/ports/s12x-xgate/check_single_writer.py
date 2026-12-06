#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Single-writer check of the S12X port: no variable shared between the CPU and the XGATE has two writers.

The rule lives in ports/common/engine/include/linp_shared.h: every field of a shared object carries a tag, W:CPU, W:XG or W:INIT. This script
  1. reads the tags (a field without one is an error),
  2. reads every source file of the port (all six: the engine and the thread entries are the XGATE's, the CPU side, the seam, the data file and the service routines the CPU's), after
     the port's own macros are expanded (a macro body that writes a field is seen where it is used), and finds every way a shared field can be written:
       - an assignment, compound assignment, increment or decrement of an lvalue rooted in a shared block (`p`, `sh`, `linp_glob`, `linp_sci0..2`);
       - the ADDRESS of a field or ring entry of the other side (`&sh->mode`, `&sh->evt[0]`, `&sh->cnt`): a pointer to it can write it from anywhere, so it may only be handed to a
         function that takes a const pointer (the readers named in READERS) and is refused everywhere else;
       - a cast of a shared block to a byte pointer (`((volatile uint8_t *)sh)[9] = 0U`), and a library call that writes memory (memset, memcpy, memmove, strcpy);
       - a raw byte loop (q[i] = ...) outside the functions that may clear the block (the one-time setup, the host models' cold start, the snapshot reader);
  3. fails when a field is written from the other side, or by both, and when a W:INIT field is written outside the one-time setup of the CPU side;
  4. reads the ORDER of the stores in the producers and consumers of the two rings and of the software trigger (check_publication_order): a ring entry is written completely before
     its index moves past it, a slot is freed only after its command or event has been dealt with, the XGATE's trigger is cleared before its commands are drained and set by the CPU
     only after the command is published. The models run a thread to completion between two CPU instructions, so no host scenario can see a store in the wrong place.
The dynamic counterpart is in the host models (tests/ports/s12x-xgate/sim/sim.c): they compare the two regions of the shared block at every XGATE thread boundary, which covers the code the
host scenarios reach; this script covers the code they do not.

Usage: python3 check_single_writer.py [--list]      exit status 0 = clean
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PORT = os.path.join(ROOT, "ports", "s12x-xgate")
SHARED = os.path.join(ROOT, "ports", "common", "engine", "include", "linp_shared.h")


def common_of(port):
    """the shared engine beside a port directory: ports/common (engine/include, engine/src, hal)"""
    return os.path.join(os.path.dirname(port), "common")


def src_path(port, fname):
    """a source of the XGATE port's build: the port's own src/, else the shared engine's"""
    own = os.path.join(port, "src", fname)
    return own if os.path.exists(own) else os.path.join(common_of(port), "engine", "src", fname)


def inc_dirs(port):
    """the include path of the XGATE port's build: its own include/, the shared engine's, the shared SCI sequences"""
    return [os.path.join(port, "include"), os.path.join(common_of(port), "engine", "include"), os.path.join(common_of(port), "hal")]

# which side runs the code of a file
SIDE = {"linp_engine.c": "XG", "linp_xgate_threads.c": "XG", "linp_cpu.c": "CPU", "linp_seam.c": "CPU", "linp_data.c": "CPU", "linp_isr_s12x.c": "CPU"}
# functions that take the address of a shared field or entry to READ it (a const pointer parameter): the engine reads the CPU's command entry, the CPU side reads the engine's
# event entries and counters and hands them to its own functions
READERS = ("do_cmd", "process_evt", "counters_get", "ctr32_get", "sizeof")
# library calls that write memory
MEM_WRITERS = ("memset", "memcpy", "memmove", "strcpy", "strncpy", "bzero")
# functions allowed to write W:INIT fields and to clear the block (the one-time setup, before any channel of the port is routed)
SETUP_FUNCTIONS = ("setup_once",)
# functions whose raw byte loops (q[i] = ...) are not field writes: the setup, the host models' cold start, the snapshot readers
RAW_OK = ("setup_once", "linp_cpu_host_reset", "LINP_DiagGet")

TAG = re.compile(r"/\*\s*W:(CPU|XG|INIT)\b")


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


# The switches of the shared engine (ports/common/DESIGN.md section 3) at the values of the ring build, the only build that has two writers: their #if blocks are
# resolved before a source is read, so the check sees the statements of the build it checks. A conditional on anything else is left as it is (read lexically, every
# branch), as before the switches; the lines a resolved block drops become empty, so line numbers stay those of the file.
SWITCHES = {"LINP_DIRECT_CALL": 0, "LINP_ROLE_SET": 3, "LINP_ROLES_BOTH": 3, "LINP_ROLES_RESPONDER": 1, "LINP_ONE_INSTANCE": 0, "LINP_COUNTERS": 2,
            "LINP_HAS_BIT_ERROR": 1, "LINP_HAS_BREAK_WINDOW": 0, "LINP_CUT_FRAME": 0, "LINP_CUT_DETECTOR": 0, "LINP_CUT_RELOCK": 1, "LINP_CUT_FE00": 2,
            "LINP_EDGE_ACTIVITY": 0}


def switch_value(expr):
    """the value of an #if expression made of switches only, or None"""
    expr = re.sub(r"/\*.*?\*/|//.*", " ", expr).strip()
    ids = re.findall(r"[A-Za-z_]\w*", re.sub(r"\b\d+[uUlL]*\b", " ", expr))
    if not ids or any(i not in SWITCHES for i in ids):
        return None
    py = re.sub(r"\b(\d+)[uUlL]+\b", r"\1", expr).replace("&&", " and ").replace("||", " or ")
    py = re.sub(r"!(?!=)", " not ", py)
    return bool(eval(py, {"__builtins__": {}}, dict(SWITCHES)))


def ring_build(text):
    out = []
    stack = []                       # per open conditional: None (left as it is) or [taking, taken]
    for line in text.split("\n"):
        m = re.match(r"\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)", line)
        if not m:
            out.append(line if all(s[0] for s in stack if s is not None) else "")
            continue
        kw, expr = m.group(1), m.group(2)
        outer = all(s[0] for s in (stack[:-1] if kw in ("elif", "else", "endif") else stack) if s is not None)
        if kw == "if":
            v = switch_value(expr)
            stack.append(None if v is None else [v, v])
            out.append(line if (v is None and outer) else "")
        elif kw in ("ifdef", "ifndef"):
            stack.append(None)
            out.append(line if outer else "")
        elif stack and stack[-1] is not None and kw in ("elif", "else"):
            v = True if kw == "else" else switch_value(expr)
            if v is None:
                raise ValueError("an #elif on something other than a switch inside a switch block: %s" % line)
            stack[-1][0] = (not stack[-1][1]) and v
            stack[-1][1] = stack[-1][1] or v
            out.append("")
        elif kw == "endif":
            top = stack.pop() if stack else None
            out.append(line if (top is None and outer) else "")
        else:
            out.append(line if outer else "")
    return "\n".join(out)


def read(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    return ring_build(text) if path.endswith((".c", ".h")) else text


def collect_macros(texts):
    """name -> (parameter list or None, body) from the #define lines of the given texts (line continuations joined; a later definition replaces an earlier one)"""
    macros = {}
    for text in texts:
        text = re.sub(r"\\\n", " ", text)
        for m in re.finditer(r"^[ \t]*#[ \t]*define[ \t]+(\w+)(\([^)]*\))?[ \t]*(.*)$", text, flags=re.M):
            params = None
            if m.group(2) is not None:
                params = [a.strip() for a in m.group(2)[1:-1].split(",") if a.strip()]
            macros[m.group(1)] = (params, m.group(3).strip())
    return macros


def expand(text, macros, depth=0):
    """expand the port's own macros in `text` (bounded: a macro does not expand inside itself)"""
    if depth > 6:
        return text
    out = []
    i = 0
    changed = False
    n = len(text)
    while i < n:
        m = re.compile(r"[A-Za-z_]\w*").match(text, i)
        if not m:
            out.append(text[i])
            i += 1
            continue
        name = m.group(0)
        mac = macros.get(name)
        if mac is None:
            out.append(name)
            i = m.end()
            continue
        params, body = mac
        if params is None:
            out.append(body)
            i = m.end()
            changed = True
            continue
        j = m.end()
        while j < n and text[j] in " \t\n":
            j += 1
        if j >= n or text[j] != "(":
            out.append(name)
            i = m.end()
            continue
        args, cur, d = [], [], 0
        k = j
        while k < n:
            ch = text[k]
            if ch == "(":
                d += 1
                if d > 1:
                    cur.append(ch)
            elif ch == ")":
                d -= 1
                if d == 0:
                    break
                cur.append(ch)
            elif ch == "," and d == 1:
                args.append("".join(cur).strip())
                cur = []
            else:
                cur.append(ch)
            k += 1
        args.append("".join(cur).strip())
        sub = body
        for pname, arg in zip(params, args):
            sub = re.sub(r"\b%s\b" % re.escape(pname), lambda _m, a=arg: a, sub)
        out.append(sub)
        i = k + 1
        changed = True
    result = "".join(out)
    return expand(result, macros, depth + 1) if changed else result


def parse_fields(port=PORT):
    """field name -> tag, from linp_shared.h"""
    text = read(os.path.join(common_of(port), "engine", "include", "linp_shared.h"))
    fields = {}
    problems = []
    typed = {}
    # typedef struct { ... } name;  (and 'typedef struct linp_inst { ... } linp_inst_t;')
    structs = {}
    for m in re.finditer(r"typedef\s+struct\s*\w*\s*\{(.*?)\}\s*(\w+)\s*;", text, flags=re.S):
        structs[m.group(2)] = m.group(1)
    # per-type default tags: the ring entries and the counters belong wholly to one side
    type_tag = {"linp_cmd_t": "CPU", "linp_evt_t": "XG", "linp_xgcnt_t": "XG", "linp_trace_t": "XG"}
    for name, body in structs.items():
        if name in ("linp_inst_t", "linp_glob_t"):
            for line in body.splitlines():
                line = line.strip()
                m = re.match(r"(?:volatile\s+)?(\w+)\s+(\w+)(\[[^\]]*\])?\s*;\s*(.*)", line)
                if not m or line.startswith("#"):
                    continue
                ftype, fname, rest = m.group(1), m.group(2), m.group(4)
                t = TAG.search(rest)
                if not t:
                    problems.append("%s.%s has no W: tag" % (name, fname))
                    continue
                fields[fname] = t.group(1)
                typed[(name, fname)] = (ftype, t.group(1))
                if ftype in type_tag and type_tag[ftype] != t.group(1):
                    problems.append("%s.%s: a %s entry belongs to %s, the field is tagged %s" % (name, fname, ftype, type_tag[ftype], t.group(1)))
    # members of the ring entry types and of the counters: their writer is the type's
    for tname, side in type_tag.items():
        body = structs.get(tname, "")
        for m in re.finditer(r"(?:volatile\s+)?\w+\s+(\w+)(\[[^\]]*\])?\s*;", re.sub(r"/\*.*?\*/", "", body, flags=re.S)):
            fields.setdefault("%s::%s" % (tname, m.group(1)), side)
    return fields, structs, problems, typed, type_tag


WRITE_OPS = r"(?:=(?!=)|\+=|-=|\|=|&=|\^=|<<=|>>=|\+\+|--)"


def functions_of(text):
    """list of (name, start, end) for the top-level functions of a C file (column-0 definitions)"""
    out = []
    for m in re.finditer(r"^[A-Za-z_][\w \*]*?\b(\w+)\s*\([^;{]*\)\s*\n?\{", text, flags=re.M):
        start = m.start()
        depth = 0
        i = text.index("{", m.end() - 1)
        j = i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        out.append((m.group(1), start, j))
    return out


# the names a file reaches the shared objects through (a pointer parameter, the CPU side's `sh`, or the named objects): a write through any other object
# (a diagnostics snapshot, the CPU's own trace ring) is not a write to the shared block
ROOTS = {"XG": ("p", "linp_glob"), "CPU": ("sh", "linp_glob", "linp_sci0", "linp_sci1", "linp_sci2")}


def resolve(root, members, typed, type_tag, side):
    """the tag of the shared field an lvalue `root.members...` names, or None when it is not a shared object"""
    typ = {"p": "linp_inst_t", "sh": "linp_inst_t", "linp_glob": "linp_glob_t", "linp_sci0": "linp_inst_t", "linp_sci1": "linp_inst_t", "linp_sci2": "linp_inst_t"}.get(root)
    tag = None
    for m in members:
        if typ in ("linp_inst_t", "linp_glob_t"):
            if (typ, m) not in typed:
                return None
            typ, tag = typed[(typ, m)]
        elif typ in type_tag:
            tag = type_tag[typ]
            typ = None
        elif typ is None and tag is not None:
            continue                                  # a member of a member (a half of a 32-bit counter, a byte of a ring entry): the writer tag is the enclosing field's
        else:
            return None
    return tag


def macros_of(path, port):
    """the port's own macros as seen from one source file: every header of include/ and the file itself"""
    texts = []
    for inc in inc_dirs(port):
        if os.path.isdir(inc):
            for name in sorted(os.listdir(inc)):
                if name.endswith(".h"):
                    texts.append(strip_comments(read(os.path.join(inc, name))))
    texts.append(strip_comments(read(path)))
    return collect_macros(texts)


def call_before(text, pos):
    """the name of the function whose argument list the position is in (the identifier before the innermost unclosed parenthesis), or None"""
    depth = 0
    i = pos - 1
    while i >= 0:
        ch = text[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                m = re.search(r"(\w+)\s*$", text[:i])
                return m.group(1) if m else None
            depth -= 1
        elif ch in ";{}" and depth == 0:
            return None
        i -= 1
    return None


MEMBER_CHAIN = r"((?:\s*(?:->|\.)\s*\w+(?:\s*\[[^\]]*\])*)+)"


def writes_in(path, fields, side, typed, type_tag, port=PORT):
    """[(field, line, function, tag)] for every way the file writes a shared field (see the module's docstring)"""
    text = expand(strip_comments(read(path)), macros_of(path, port))
    funcs = functions_of(text)
    found = []

    def func_at(pos):
        for name, s, e in funcs:
            if s <= pos <= e:
                return name
        return "?"

    def line_of(pos):
        return text.count("\n", 0, pos) + 1

    def add(members, pos, tag):
        found.append((members[-1], line_of(pos), func_at(pos), tag))

    # an lvalue rooted in a shared block, assigned or counted; the root may sit in parentheses (a macro argument)
    lvalue = re.compile(r"(\b\w+)\s*\)*" + MEMBER_CHAIN + r"\s*\)*\s*%s" % WRITE_OPS)
    for m in lvalue.finditer(text):
        root = m.group(1)
        members = re.findall(r"(?:->|\.)\s*(\w+)", m.group(2))
        if root in ROOTS[side] and members:
            tag = resolve(root, members, typed, type_tag, side)
            if tag is not None:
                add(members, m.start(), tag)
    pre = re.compile(r"(?:\+\+|--)\s*\(*\s*(\w+)\s*\)*" + MEMBER_CHAIN)
    for m in pre.finditer(text):
        members = re.findall(r"(?:->|\.)\s*(\w+)", m.group(2))
        if m.group(1) in ROOTS[side] and members:
            tag = resolve(m.group(1), members, typed, type_tag, side)
            if tag is not None:
                add(members, m.start(), tag)
    # the address of a field or a ring entry: a pointer can write it from anywhere. Handed to a reader (a const parameter) it is fine; kept in a variable, passed to a helper or to
    # memset it is a write of the field's data, and is attributed to the field like an assignment (the field's tag decides whether the file's side may)
    for m in re.finditer(r"&\s*\(*\s*(\w+)\s*\)*" + MEMBER_CHAIN, text):
        root = m.group(1)
        members = re.findall(r"(?:->|\.)\s*(\w+)", m.group(2))
        if root not in ROOTS[side] or not members:
            continue
        fn = func_at(m.start())
        if fn in RAW_OK:
            continue
        callee = call_before(text, m.start())
        if callee in READERS:
            continue
        tag = resolve(root, members, typed, type_tag, side)
        if tag is not None:
            if tag == side:
                found.append((members[-1], line_of(m.start()), fn, tag))      # its own field: allowed, but still a write to count
            else:
                found.append(("<address of %s>" % members[-1], line_of(m.start()), fn, tag))
    # a shared block cast to a byte pointer, and the library calls that write memory
    for m in re.finditer(r"\(\s*(?:volatile\s+)?(?:uint8_t|linp_u8|unsigned\s+char|void)\s*\*\s*\)\s*\(*\s*(?:&\s*)?(\w+)(?!\w)(?!\s*\)*\s*(?:->|\.))", text):
        root = m.group(1)                                        # not `(uint8_t *)(p)->base`: that is a register address computed from a field
        if root in ROOTS[side] and func_at(m.start()) not in RAW_OK:
            found.append(("<byte cast of %s>" % root, line_of(m.start()), func_at(m.start()), None))
    for m in re.finditer(r"\b(%s)\s*\(" % "|".join(MEM_WRITERS), text):
        found.append(("<call to %s>" % m.group(1), line_of(m.start()), func_at(m.start()), None))
    # raw byte writes through a pointer that is not a field: allowed only in the functions of RAW_OK
    for m in re.finditer(r"\bq\s*\[[^\]]*\]\s*=", text):
        fn = func_at(m.start())
        if fn not in RAW_OK:
            found.append(("<raw byte write through q[]>", line_of(m.start()), fn, None))
    return found


def check_publication_order(port=PORT):
    """the order of the stores in the ring producers and consumers and around the software trigger, read from the source text (macros unexpanded: the names are the point)"""
    problems = []
    for fname in sorted(SIDE):
        path = src_path(port, fname)
        if not os.path.exists(path):
            continue
        text = strip_comments(read(path))
        for name, s, e in functions_of(text):
            body = text[s:e + 1]

            def first(pattern, flags=0):
                m = re.search(pattern, body, flags)
                return m.start() if m else None

            def last(pattern):
                ms = list(re.finditer(pattern, body))
                return ms[-1].start() if ms else None

            # a producer: every store into the entry comes before the store of the head index
            for head, entry in (("evt_head", r"\be->\w+(?:\[[^\]]*\])*\s*=(?!=)|\bevt\[[^\]]*\]\.\w+\s*=(?!=)"),
                                ("cmd_head", r"->\s*cmd\[[^\]]*\]\.\w+(?:\[[^\]]*\])*\s*=(?!=)")):
                h = first(r"->\s*%s\s*=(?!=)" % head)
                if h is not None:
                    late = [m.start() for m in re.finditer(entry, body) if m.start() > h]
                    if late:
                        problems.append("%s: %s stores %s before the entry is complete: an entry store follows it (line %d of the function): the other side could take half an entry" %
                                        (fname, name, head, body.count("\n", 0, late[0]) + 1))
            # a consumer frees the slot only after dealing with it
            for tail, work in (("cmd_tail", "do_cmd"), ("evt_tail", "process_evt")):
                tl = first(r"->\s*%s\s*=(?!=)" % tail)
                if tl is not None and name not in ("LINP_DiagGet",):
                    w = first(r"\b%s\s*\(" % work)
                    if w is None or w > tl:
                        problems.append("%s: %s frees a slot (%s) before %s has dealt with its entry: the producer could overwrite it" % (fname, name, tail, work))
            # the CPU's trigger comes after the command is published
            if name == "cmd_post":
                h = first(r"->\s*cmd_head\s*=(?!=)")
                g = first(r"\bLINP_CPU_TRIGGER_XGATE\s*\(")
                if g is not None and (h is None or g < h):
                    problems.append("%s: cmd_post sets the software trigger before the command is published" % fname)
            # the XGATE's trigger is cleared before the commands are drained
            if name == "linp_engine_cmd":
                c = first(r"\bLINP_XG_SWT_CLEAR\s*\(")
                d = first(r"\btake_cmds\s*\(")
                if d is not None and (c is None or c > d):
                    problems.append("%s: linp_engine_cmd drains the command rings before it clears the software trigger: a command queued during the drain would lose its trigger" % fname)
    return problems


def check(port=PORT):
    """returns (list of problems, number of writes seen, the tags)"""
    fields, structs, problems, typed, type_tag = parse_fields(port)
    nwrites = 0
    writers = {}
    for fname, side in sorted(SIDE.items()):
        path = src_path(port, fname)
        for field, line, fn, tag in writes_in(path, fields, side, typed, type_tag, port):
            nwrites += 1
            if field.startswith("<raw"):
                problems.append("%s:%d: %s in %s (only %s may clear the block)" % (fname, line, field, fn, ", ".join(RAW_OK)))
                continue
            if field.startswith("<byte cast"):
                problems.append("%s:%d: %s in %s (a shared block is reached through its fields, not as bytes: only %s may)" % (fname, line, field, fn, ", ".join(RAW_OK)))
                continue
            if field.startswith("<call to"):
                problems.append("%s:%d: %s in %s (a library routine that writes memory is no business of the port's sources)" % (fname, line, field, fn))
                continue
            if field.startswith("<address of"):
                name = field[len("<address of "):-1]
                problems.append("%s:%d: the address of %s (W:%s) is taken from the %s side in %s: a pointer to another side's field can write it (hand it to a reader, or do not)" %
                                (fname, line, name, tag, side, fn))
                continue
            key = (field, tag)
            writers.setdefault(key, set()).add(side)
            if tag == "INIT":
                if not (side == "CPU" and fn in SETUP_FUNCTIONS):
                    problems.append("%s:%d: %s is W:INIT and is written in %s (only %s of the CPU side may)" % (fname, line, field, fn, ", ".join(SETUP_FUNCTIONS)))
            elif tag != side:
                problems.append("%s:%d: %s is W:%s and is written from the %s side (%s)" % (fname, line, field, tag, side, fn))
    for (field, tag), sides in writers.items():
        if tag in ("CPU", "XG") and len(sides) > 1:
            problems.append("%s has writers on both sides" % field)
    problems.extend(check_publication_order(port))
    return problems, nwrites, fields


def main(argv):
    problems, nwrites, fields = check()
    if "--list" in argv:
        for k in sorted(fields):
            print("%-24s W:%s" % (k, fields[k]))
    for p in problems:
        print("single-writer: " + p)
    print("single-writer: %d shared fields tagged, %d writes found, %d problem(s)" % (len(fields), nwrites, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
