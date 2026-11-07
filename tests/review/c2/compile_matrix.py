#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Output audit (review item C5): a matrix of generated configurations x compilers x -O0/-O2/-Os x sanitizers.

For each configuration the generator is run through its command line, the generated text is scanned for C90 / LP-12.2 rules, and
then, per (compiler, optimisation, sanitizer) combination:
  * the generated lin_cfg.c and an exerciser TU that uses every macro of lin_app_names.h are compiled with
    -std=c90 -pedantic -Wall -Wextra -Wconversion -Wshadow -Wdeclaration-after-statement -Werror (core headers as -isystem, so
    -Werror judges the generated files only; `-Dinline=` is the CodeWarrior way of coping with the core's `static inline`);
  * the core's coreapi/ transport/ diagnostic/ sources and tests/stubs are compiled with the same flags but without -Werror,
    and their warnings are only counted (they are not ours);
  * lin_cfg.c + the exerciser are linked and run (write/read-back of every accessor, neighbours unchanged).
The exerciser writes through the real macros; it is regenerated per configuration from lin_app_names.h and frames.json.

  python3 -I tests/review/c2/compile_matrix.py --work DIR [--jobs 4] [--quick]
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c2common as C                      # noqa: E402

BUS = os.path.join(C.FIXTURES, "bus.ldf")
FWLDF = os.path.join(C.APP_DIR, "J3068-2-osb-LI0.ldf")
def core_for(gen):
    """(sources, include dirs) of the core a generated configuration belongs with: the patched core when it claims patches, the stock one when not."""
    with open(os.path.join(gen, "lin_cfg.h"), encoding="utf-8") as fh:
        claims = "LIN_CFG_CLAIMS_" in fh.read()
    root = C.patched_core() if claims else C.CORE
    sources = []
    for sub in ("coreapi", "transport", "diagnostic"):
        d = os.path.join(root, sub)
        sources += sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".c"))
    return sources, [os.path.join(root, d) for d in ("include", "coreapi", "transport")]


# module-level defaults (the stock core: what int16_audit.py and the other users of these names take); the matrix cells use core_for(gen)
CORE_SOURCES = []
for _sub in ("coreapi", "transport", "diagnostic"):
    _d = os.path.join(C.CORE, _sub)
    CORE_SOURCES += sorted(os.path.join(_d, f) for f in os.listdir(_d) if f.endswith(".c"))
CORE_INCS = [os.path.join(C.CORE, d) for d in ("include", "coreapi", "transport")]

HDR = "LIN_description_file;\nLIN_protocol_version = \"2.1\";\nLIN_language_version = \"2.1\";\nLIN_speed = 19.2 kbps;\n"


def mini_ldf(frames, signals, schedules, extra_nodes="Resp", jitter="0 ms", tb="1 ms"):
    """frames: [(name, id, publisher, size, [(signal, offset)])]; signals: [(name, size, init, publisher, [subs])];
    schedules: [(name, [(frame, delay_ms)])]."""
    t = HDR + "Nodes {\n  Master: Cmdr, %s, %s;\n  Slaves: %s;\n}\n" % (tb, jitter, extra_nodes)
    t += "Signals {\n" + "".join("  %s: %d, %s, %s%s;\n" % (n, w, init, pub, "".join(", " + s for s in subs)) for n, w, init, pub, subs in signals) + "}\n"
    t += "Frames {\n" + "".join("  %s: %d, %s, %d {\n%s  }\n" % (n, i, pub, sz, "".join("    %s, %d;\n" % (s, o) for s, o in sl))
                                for n, i, pub, sz, sl in frames) + "}\n"
    t += "Node_attributes {\n  Resp {\n    LIN_protocol = \"2.1\";\n    configured_NAD = 0x01;\n  }\n}\n"
    t += "Schedule_tables {\n" + "".join("  %s {\n%s  }\n" % (n, "".join("    %s delay %s ms;\n" % (f, d) for f, d in sl)) for n, sl in schedules) + "}\n"
    return t


def ldf_variants():
    v = {}
    v["zero_schedules"] = mini_ldf([("F0", 1, "Cmdr", 2, [("A", 0)])], [("A", 8, 1, "Cmdr", ["Resp"])], [])
    v["one_frame"] = mini_ldf([("F0", 5, "Cmdr", 1, [("A", 0)])], [("A", 8, 3, "Cmdr", ["Resp"])], [("T", [("F0", 10)])])
    fr, sg, sl = [], [], []
    for i in range(60):
        size = (i % 8) + 1
        pub = "Cmdr" if i % 3 else "Resp"
        sub = "Resp" if pub == "Cmdr" else "Cmdr"
        sigs = [("S%d" % i, min(16, size * 8), (i * 37) & ((1 << min(16, size * 8)) - 1), pub, [sub])]
        sg += sigs
        fr.append(("F%d" % i, i, pub, size, [("S%d" % i, 0)]))
        sl.append(("F%d" % i, 10))
    v["sixty_frames"] = mini_ldf(fr, sg, [("All", sl)])
    v["no_signals_no_frames"] = mini_ldf([], [], [])
    v["frames_no_signals"] = mini_ldf([("F0", 1, "Cmdr", 1, [])], [], [("T", [("F0", 10)])])
    long_sig = "SignalWithAVeryLongNameThatGoesBeyondThirtyOneCharacters_%d"
    long_frame = "FrameWithAVeryLongNameThatGoesBeyondThirtyOneCharacters_%d"
    v["long_names"] = mini_ldf(
        [(long_frame % 1, 1, "Cmdr", 4, [(long_sig % 1, 0), (long_sig % 2, 16)]), (long_frame % 2, 2, "Cmdr", 4, [(long_sig % 1, 0)]),
         (long_frame % 3, 3, "Resp", 2, [(long_sig % 3, 4)])],
        [(long_sig % 1, 12, 5, "Cmdr", ["Resp"]), (long_sig % 2, 16, 7, "Cmdr", ["Resp"]), (long_sig % 3, 9, 9, "Resp", ["Cmdr"])],
        [("ScheduleWithAVeryLongNameThatGoesBeyondThirtyOneChars_A", [(long_frame % 1, 10), (long_frame % 3, 10)]),
         ("ScheduleWithAVeryLongNameThatGoesBeyondThirtyOneChars_B", [(long_frame % 2, 10)])])
    # signals of every width at several shifts, one frame each (all in one cluster)
    fr, sg = [], []
    k = 0
    for w in range(1, 17):
        for s in (0, 1, 3, 5, 7):
            if k >= 60:
                break
            size = min(8, (s + w + 7) // 8 + 1)
            sg.append(("W%d_%d" % (w, s), w, (1 << w) - 1 if (k % 2) else 0, "Cmdr", ["Resp"]))
            fr.append(("FW%d_%d" % (w, s), k, "Cmdr", size, [("W%d_%d" % (w, s), s)]))
            k += 1
    v["widths"] = mini_ldf(fr, sg, [("S", [(f[0], 10) for f in fr[:20]])])
    return v


def configs(work):
    d = os.path.join(work, "cfgs")
    os.makedirs(d, exist_ok=True)

    def w(name, text):
        p = os.path.join(d, name)
        with open(p, "w") as fh:
            fh.write(text)
        return p

    cfgs = []
    read = lambda p: open(p).read()
    # 1..5 bench fixtures
    for n in ("dual", "single", "bench_pair", "bench_dualcmd", "bench_dualresp"):
        cfgs.append((n, [BUS], os.path.join(C.FIXTURES, n + ".toml")))
    # 6..11 the configurations of an application, when LINTOOLS_APP_DIR names one
    fw = os.path.join(C.APP_DIR, "lingen")
    if os.path.exists(FWLDF) and os.path.isdir(fw):
        for n in sorted(x[:-5] for x in os.listdir(fw) if x.endswith(".toml")):
            cfgs.append(("app-" + n, [FWLDF], os.path.join(fw, n + ".toml")))
    B = '[core]\nstate_in_cfg = true\n'
    cmd = 'node = "Cmdr"\nrole = "commander"\n'
    rsp = 'node = "Resp"\nrole = "responder"\n'
    cfgs.append(("resp-only-LI1", [BUS], w("resp_only.toml", B + '[interface.LI1]\n' + rsp + 'hardware = 3\n')))
    cfgs.append(("cmd-inert-LI1", [BUS], w("cmd_inert.toml", B + '[interface.LI0]\n' + cmd + 'hardware = 0\n[interface.LI1]\n' + cmd + 'inert = true\n')))
    cfgs.append(("resp-inert-LI0", [BUS], w("resp_inert.toml", B + '[interface.LI0]\n' + rsp + 'inert = true\n[interface.LI1]\n' + rsp + 'hardware = 0\n')))
    cfgs.append(("gnu-sections", [BUS], w("gnu.toml", B + '[interface.LI0]\n' + cmd + 'hardware = 0\ndata_section = "__DATA,lincfg"\nconst_section = "__DATA,lincfgc"\n'
                                          '[interface.LI1]\n' + rsp + 'hardware = 1\ndata_section = "__DATA,lincfg"\nconst_section = "__DATA,lincfgc"\n')))
    cfgs.append(("pragma-sections", [BUS], w("pragma.toml", '[core]\nstate_in_cfg = true\nsection_style = "pragma"\n[interface.LI0]\n' + cmd + 'hardware = 0\n'
                                              'data_section = "XGATE_DATA"\nconst_section = "XGATE_CONST"\n[interface.LI1]\n' + rsp + 'hardware = 1\n'
                                              'data_section = "XGATE_DATA"\nconst_section = "XGATE_CONST"\n')))
    cfgs.append(("mutable-tables", [BUS], w("mut.toml", B + '[interface.LI0]\n' + cmd + 'hardware = 0\nconst_tables = false\n[interface.LI1]\n' + rsp + 'hardware = 1\nconst_tables = false\n')))
    cfgs.append(("signal-flags-all", [BUS], w("flags_all.toml", B + '[interface.LI0]\n' + cmd + 'hardware = 0\nsignal_flags = "all"\n[interface.LI1]\n' + rsp + 'hardware = 1\nsignal_flags = "all"\n')))
    cfgs.append(("signal-flags-subscribed", [BUS], w("flags_sub.toml", B + '[interface.LI0]\n' + cmd + 'hardware = 0\nsignal_flags = "subscribed"\n[interface.LI1]\n' + rsp + 'hardware = 1\nsignal_flags = "subscribed"\n')))
    cfgs.append(("state-outside", [BUS], w("state_out.toml", '[interface.LI0]\n' + cmd + 'hardware = 0\n[interface.LI1]\n' + rsp + 'hardware = 1\n')))
    for name, text in ldf_variants().items():
        p = os.path.join(d, name + ".ldf")
        with open(p, "w") as fh:
            fh.write(text)
        if name in ("sixty_frames", "widths", "long_names", "no_signals_no_frames", "frames_no_signals"):
            both = B + '[interface.LI0]\n' + cmd + 'hardware = 0\n[interface.LI1]\n' + rsp + 'hardware = 1\nsignal_flags = "all"\n'
        else:
            both = B + '[interface.LI0]\n' + cmd + 'hardware = 0\n[interface.LI1]\n' + rsp + 'hardware = 1\n'
        cfgs.append((name, [p], w(name + ".toml", both)))
    cfgs.append(("two-ldfs", [BUS, os.path.join(d, "one_frame.ldf")],
                 w("two_ldfs.toml", B + '[interface.LI0]\nldf = "bus.ldf"\n' + cmd + 'hardware = 0\n[interface.LI1]\nldf = "one_frame.ldf"\n' + cmd + 'hardware = 1\ntime_base_ms = 2\n')))
    return cfgs


# -- exerciser ----------------------------------------------------------------------------------------------------
def itf_is_multi_plain_reader(itf, key, info, multi):
    return info is not None and (itf, info[0]) in multi and key == info[0]


def exerciser(gen, hosted=True):
    """C source that calls every accessor macro of lin_app_names.h (one tiny function per macro, so the TU stays small), checks
    write/read-back through the real macros and that no other signal changes."""
    names = open(os.path.join(gen, "lin_app_names.h")).read()
    doc = json.load(open(os.path.join(gen, "frames.json")))
    info = {}                                      # (itf, accessor key) -> (base signal name, width, kind)
    multi = set()
    first_key = {}                                 # (itf, base signal) -> accessor key of its first instance (the plain read aliases it)
    for itf in doc["interfaces"]:
        count = {}
        for fr in itf["frames"]:
            for sg in fr["signals"]:
                count[sg["name"]] = count.get(sg["name"], 0) + 1
        for fr in itf["frames"]:
            for sg in fr["signals"]:
                if not sg["accessible"]:
                    continue
                m = count[sg["name"]] > 1
                if m:
                    multi.add((itf["name"], sg["name"]))
                    first_key.setdefault((itf["name"], sg["name"]), sg["name"] + "_" + fr["name"])
                info[(itf["name"], sg["name"] + ("_" + fr["name"] if m else ""))] = (sg["name"], sg["width"], sg["kind"])
                info.setdefault((itf["name"], sg["name"]), (sg["name"], sg["width"], sg["kind"]))
    rd, wr, ftst, fclr, sched = [], [], [], [], []
    for m in re.finditer(r"^#define (l_(u8|u16|bool)_(rd|wr)_(LI\d)_(\w+))\((v?)\) (.*)$", names, re.M):
        full, ctype, kind, itf, key = m.groups()[:5]
        if kind == "wr" and m.group(7).startswith("((void)(v))"):      # an inert interface: the write stores nothing, so there is nothing to read back
            wr.append((full, ctype, itf, key, None))
            continue
        (rd if kind == "rd" else wr).append((full, ctype, itf, key, info.get((itf, key))))
    for m in re.finditer(r"^#define (l_flg_(tst|clr)_\w+_flag)\(\)", names, re.M):
        (ftst if m.group(2) == "tst" else fclr).append(m.group(1))
    for m in re.finditer(r"^#define (LI\d_\w+) \(\(l_schedule_handle\)", names, re.M):
        sched.append(m.group(1))
    o = (["#include <stdio.h>"] if hosted else []) + ['#include "lin_cfg.h"', '#include "lin_app_names.h"', "", "static unsigned long acc;", "static int bad;", ""]
    for i, r in enumerate(rd):
        o.append("static unsigned long rd%d(void) { return (unsigned long)%s(); }" % (i, r[0]))
    for i, wv in enumerate(wr):
        o.append("static void wr%d(unsigned long v) { %s(v); }" % (i, wv[0]))
    for i, f in enumerate(ftst):
        o.append("static unsigned long ft%d(void) { return (unsigned long)%s(); }" % (i, f))
    for i, f in enumerate(fclr):
        o.append("static void fc%d(void) { %s(); }" % (i, f))
    o.append("")
    o.append("typedef unsigned long (*rd_fn)(void);")
    o.append("typedef void (*wr_fn)(unsigned long);")
    o.append("typedef void (*vd_fn)(void);")
    o.append("static const rd_fn rds[%d] = { %s };" % (max(1, len(rd)), ", ".join("rd%d" % i for i in range(len(rd))) or "0"))
    o.append("static const rd_fn fts[%d] = { %s };" % (max(1, len(ftst)), ", ".join("ft%d" % i for i in range(len(ftst))) or "0"))
    o.append("static const wr_fn wrs[%d] = { %s };" % (max(1, len(wr)), ", ".join("wr%d" % i for i in range(len(wr))) or "0"))
    o.append("static const vd_fn fcs[%d] = { %s };" % (max(1, len(fclr)), ", ".join("fc%d" % i for i in range(len(fclr))) or "0"))
    # which readers does writer i change, and by how many bits
    sets, starts, widths = [], [], []
    for wfull, wctype, witf, wkey, winfo in wr:
        starts.append(len(sets))
        if winfo is None:
            widths.append(0)
            sets.append(-1)
            continue
        base, width, kind = winfo
        widths.append(1 if wctype == "l_bool" else (width if kind == "scalar" else 8))
        plain_multi = (witf, wkey) in multi and wkey == base
        for k, (rfull, rctype, ritf, rkey, rinfo) in enumerate(rd):
            if ritf != witf or rinfo is None:
                continue
            alias = (itf_is_multi_plain_reader(ritf, rkey, rinfo, multi) and first_key.get((ritf, rinfo[0])) == wkey)
            if rkey == wkey or (plain_multi and rinfo[0] == base) or alias:
                sets.append(k)
        sets.append(-1)
    o.append("static const int wsets[%d] = { %s };" % (max(1, len(sets)), ", ".join(str(x) for x in sets) or "-1"))
    o.append("static const int wstart[%d] = { %s };" % (max(1, len(starts)), ", ".join(str(x) for x in starts) or "0"))
    o.append("static const int wwidth[%d] = { %s };" % (max(1, len(widths)), ", ".join(str(x) for x in widths) or "0"))
    o.append("static const unsigned long pats[5] = { 0UL, 0xFFFFUL, 0x5555UL, 0xAAAAUL, 1UL };")
    o.append("static unsigned long shadow[%d];" % max(1, len(rd)))
    o.append("")
    o.append("int main(void)\n{")
    o.append("    unsigned i, j, p;")
    o.append("    int k;")
    o.append("    unsigned long v;")
    if rd:
        o.append("    for (i = 0U; i < %dU; i++) { shadow[i] = rds[i](); acc += shadow[i]; }" % len(rd))
    if ftst:
        o.append("    for (i = 0U; i < %dU; i++) { acc += fts[i](); }" % len(ftst))
    if fclr:
        o.append("    for (i = 0U; i < %dU; i++) { fcs[i](); }" % len(fclr))
    o.append("    acc += %s;" % (" + ".join("(unsigned long)%s" % s for s in sched) or "0UL"))
    if wr and rd:
        o.append("    for (i = 0U; i < %dU; i++)" % len(wr))
        o.append("    {")
        o.append("        if (wwidth[i] == 0)")
        o.append("        {")
        o.append("            wrs[i](1UL);")
        o.append("            for (j = 0U; j < %dU; j++) { shadow[j] = rds[j](); }" % len(rd))
        o.append("            continue;")
        o.append("        }")
        o.append("        for (p = 0U; p < 5U; p++)")
        o.append("        {")
        o.append("            v = pats[p] & ((1UL << wwidth[i]) - 1UL);")
        o.append("            wrs[i](v);")
        o.append("            for (k = wstart[i]; wsets[k] >= 0; k++) { shadow[wsets[k]] = v; }")
        o.append("            for (j = 0U; j < %dU; j++)" % len(rd))
        o.append("            {")
        if hosted:
            o.append("                if (rds[j]() != shadow[j]) { bad++; if (bad < 10) printf(\"FAIL writer %u pattern %u reader %u: got %lu want %lu\\n\", i, p, j, rds[j](), shadow[j]); }")
        else:
            o.append("                if (rds[j]() != shadow[j]) { bad++; }")
        o.append("            }")
        o.append("        }")
        o.append("    }")
    elif wr:
        o.append("    for (i = 0U; i < %dU; i++) { wrs[i](1UL); }" % len(wr))
        o.append("    (void)j; (void)p; (void)k; (void)v;")
    else:
        o.append("    (void)i; (void)j; (void)p; (void)k; (void)v;")
    if hosted:
        o.append("    printf(\"%s bad=%d acc=%lu\\n\", bad ? \"BAD\" : \"ok\", bad, acc);")
    o.append("    return bad ? 1 : 0;")
    o.append("}")
    return "\n".join(o) + "\n", {"rd": len(rd), "wr": len(wr), "flags": len(ftst) + len(fclr), "sched": len(sched)}


# -- compile -------------------------------------------------------------------------------------------------------------
_RE_DIAG = re.compile(r"^(?P<file>[^:\n]+):(?P<line>\d+):(?:\d+:)? (?P<kind>warning|error|fatal error): (?P<msg>.*?)(?: \[(?P<flag>-W[\w=-]+)\])?$")


def compile_one(cc, flags, src, obj, incs, sysincs, werror, gen_dir):
    cmd = [cc] + flags + (["-Werror"] if werror else []) + ["-I" + p for p in incs] + ["-isystem" + p for p in sysincs] + ["-c", src, "-o", obj]
    r = subprocess.run(cmd, capture_output=True, text=True)
    diags = []
    for line in r.stderr.splitlines():
        m = _RE_DIAG.match(line)
        if m:
            diags.append({"file": os.path.abspath(m.group("file")), "line": int(m.group("line")), "kind": m.group("kind"),
                          "msg": m.group("msg"), "flag": m.group("flag") or ""})
    return r.returncode, diags, r.stderr


def group_of(path, gen_dir):
    if os.path.basename(path).startswith("c2_exerciser"):
        return "harness"                                  # our own test program, written into the same directory
    if path.startswith(os.path.abspath(gen_dir)):
        return "generated"
    if path.startswith(os.path.abspath(C.CORE)) or (C._PATCHED and path.startswith(os.path.abspath(C._PATCHED[0]))):
        return "core"
    if path.startswith(os.path.abspath(C.STUBS)):
        return "stubs"
    return "other"


def run_matrix_cell(args):
    name, gen, ccname, cc, opt, san, ex_path, pragma = args
    CORE_SOURCES, CORE_INCS = core_for(gen)
    d = os.path.join(gen, "_b_%s_%s%s" % (ccname, opt.strip("-"), "_san" if san else ""))
    os.makedirs(d, exist_ok=True)
    base = ["-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Wshadow", "-Wdeclaration-after-statement", "-Dinline=", opt]
    if pragma:
        base.append("-Wno-unknown-pragmas")
    sanflags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-fno-omit-frame-pointer", "-g"] if san else []
    res = {"config": name, "compiler": ccname, "opt": opt, "san": bool(san), "generated_diags": [], "core": {}, "stubs": 0, "errors": [],
           "link": None, "run": None}
    # our files: -Werror, core headers as system headers
    for src in (os.path.join(gen, "lin_cfg.c"), ex_path):
        obj = os.path.join(d, os.path.basename(src) + ".o")
        rc, diags, err = compile_one(cc, base + sanflags + (["-Wno-unused-variable", "-Wno-unused-const-variable"] if src == ex_path else []), src, obj, [gen, C.STUBS], CORE_INCS, True, gen)
        for dg in diags:
            if group_of(dg["file"], gen) == "generated":
                res["generated_diags"].append("%s:%d: %s %s [%s]" % (os.path.basename(dg["file"]), dg["line"], dg["kind"], dg["msg"][:100], dg["flag"]))
        if rc != 0 and not [x for x in diags if group_of(x["file"], gen) == "generated"]:
            res["errors"].append("%s failed (%s)" % (os.path.basename(src), err[:200].replace("\n", " ")))
    # the core and the stubs: same flags, no -Werror, counted only
    for src in CORE_SOURCES + [os.path.join(C.STUBS, "lin_lld_stub.c")]:
        obj = os.path.join(d, os.path.basename(src) + ".o")
        rc, diags, err = compile_one(cc, base + sanflags, src, obj, [gen, C.STUBS] + CORE_INCS, [], False, gen)
        for dg in diags:
            g = group_of(dg["file"], gen)
            if g == "generated":
                res["generated_diags"].append("%s:%d: %s %s [%s] (while compiling %s)" % (os.path.basename(dg["file"]), dg["line"], dg["kind"],
                                                                                         dg["msg"][:100], dg["flag"], os.path.basename(src)))
            elif g == "core":
                key = dg["flag"] or ("error" if "error" in dg["kind"] else "other")
                res["core"][key] = res["core"].get(key, 0) + 1
            elif g == "stubs":
                res["stubs"] += 1
        if rc != 0:
            res["errors"].append("core/stub %s failed to compile: %s" % (os.path.basename(src), [x["msg"][:80] for x in diags if x["kind"] != "warning"][:2]))
    # link + run lin_cfg.c with the exerciser (objects of their own: gnu99, no -Dinline=, so that the core's `static inline` header
    # functions that reference the driver are not emitted as ordinary functions at -O0)
    exe = os.path.join(d, "exe")
    objs = []
    for src in (os.path.join(gen, "lin_cfg.c"), ex_path):
        obj = os.path.join(d, "run_" + os.path.basename(src) + ".o")
        r0 = subprocess.run([cc, "-std=gnu99", opt, "-w"] + sanflags + (["-Wno-unknown-pragmas"] if pragma else []) +
                            ["-I" + p for p in [gen, C.STUBS] + CORE_INCS] + ["-c", src, "-o", obj], capture_output=True, text=True)
        if r0.returncode == 0:
            objs.append(obj)
        else:
            res["errors"].append("run build of %s failed: %s" % (os.path.basename(src), r0.stderr[:200].replace("\n", " ")))
    if len(objs) == 2:
        r = subprocess.run([cc] + sanflags + objs + ["-o", exe], capture_output=True, text=True)
        res["link"] = "ok" if r.returncode == 0 else r.stderr[:300]
        if r.returncode == 0:
            env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", UBSAN_OPTIONS="print_stacktrace=1")
            rr = subprocess.run([exe], capture_output=True, text=True, env=env, timeout=60)
            res["run"] = "ok" if rr.returncode == 0 and rr.stdout.startswith("ok") else (rr.stdout + rr.stderr)[:400]
    shutil.rmtree(d, ignore_errors=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--quick", action="store_true", help="only -O2, no sanitizer cell (smoke test)")
    ap.add_argument("--only", default=None, help="comma-separated configuration names")
    args = ap.parse_args()
    work = C.work_dir(args.work)
    cfgs = configs(work)
    if args.only:
        cfgs = [c for c in cfgs if c[0] in args.only.split(",")]
    gens = {}
    report = {"generation": {}, "scan": {}, "cells": [], "exerciser": {}}
    for name, ldfs, toml in cfgs:
        gen = os.path.join(work, "gen", name)
        shutil.rmtree(gen, ignore_errors=True)
        r = C.run_cli(ldfs, toml, gen, work)
        report["generation"][name] = {"status": r["status"], "stderr": r["stderr"][:300], "warnings": r["stderr"].count("warning:")}
        if r["status"] != 0:
            continue
        probs, stats = C.scan_text(gen)
        report["scan"][name] = {"problems": probs, **stats}
        ex_src, ex_stats = exerciser(gen)
        ex_path = os.path.join(gen, "c2_exerciser.c")
        with open(ex_path, "w") as fh:
            fh.write(ex_src)
        report["exerciser"][name] = ex_stats
        gens[name] = (gen, ex_path, "pragma" in open(toml).read() or "section_style" in open(toml).read())
    compilers = []
    for ccname, cc in (("gcc15", "/opt/homebrew/bin/gcc-15"), ("clang", "clang")):
        if shutil.which(cc):
            compilers.append((ccname, cc))
    opts = ["-O2"] if args.quick else ["-O0", "-O2", "-Os"]
    sans = [False] if args.quick else [False, True]
    jobs = []
    for name, (gen, ex_path, pragma) in gens.items():
        for ccname, cc in compilers:
            for opt in opts:
                for san in sans:
                    jobs.append((name, gen, ccname, cc, opt, san, ex_path, "pragma" in open(os.path.join(work, "cfgs", name + ".toml")).read()
                                 if os.path.exists(os.path.join(work, "cfgs", name + ".toml")) else pragma))
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as ex:
        for res in ex.map(run_matrix_cell, jobs):
            report["cells"].append(res)
    report["elapsed_s"] = round(time.time() - t0, 1)
    report["cells_total"] = len(report["cells"])
    bad = [c for c in report["cells"] if c["generated_diags"] or c["errors"] or c["link"] != "ok" or c["run"] != "ok"]
    report["cells_bad"] = len(bad)
    with open(os.path.join(work, "compile-matrix.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print("configs generated: %d of %d; cells: %d; with a problem: %d; %.0f s" % (len(gens), len(cfgs), len(report["cells"]), len(bad), report["elapsed_s"]))
    for name in sorted(report["generation"]):
        g = report["generation"][name]
        if g["status"] != 0:
            print("GENERATION FAILED %s: %s" % (name, g["stderr"][:200]))
    for name, s in sorted(report["scan"].items()):
        if s["problems"]:
            print("TEXT %s: %s" % (name, s["problems"]))
    seen = set()
    for c in bad:
        key = (c["config"], c["compiler"], tuple(c["generated_diags"][:1]), str(c["errors"][:1]), str(c["run"])[:60])
        if key in seen:
            continue
        seen.add(key)
        print("CELL %s %s %s san=%s: gen=%s err=%s link=%s run=%s" % (c["config"], c["compiler"], c["opt"], c["san"], c["generated_diags"][:3],
                                                                     c["errors"][:2], str(c["link"])[:80], str(c["run"])[:160]))
    summarise(report)
    return 0


def summarise(report):
    """Unique diagnostics of generated files (by compiler, optimisation, sanitizer) and the core's warning counts by flag."""
    uniq = {}
    for c in report["cells"]:
        for line in c["generated_diags"]:
            msg = re.sub(r"^[^:]+:\d+: ", "", line)
            key = (c["compiler"], c["opt"], c["san"], msg)
            uniq.setdefault(key, set()).add(c["config"])
    print("\nUNIQUE DIAGNOSTICS IN GENERATED FILES (compiler, opt, san, message: configurations)")
    for key, cfgs in sorted(uniq.items()):
        print("  %s %s san=%s | %s | %d configs, e.g. %s" % (key[0], key[1], key[2], key[3][:150], len(cfgs), sorted(cfgs)[:3]))
    core = {}
    for c in report["cells"]:
        for flag, n in c["core"].items():
            k = (c["compiler"], flag)
            core[k] = max(core.get(k, 0), n)
    print("\nCORE WARNINGS per compile of the core sources under the matrix flags (max over cells)")
    for (cc, flag), n in sorted(core.items()):
        print("  %s %-34s %d" % (cc, flag, n))
    runs = {}
    for c in report["cells"]:
        runs[(c["compiler"], c["san"], str(c["run"])[:2])] = runs.get((c["compiler"], c["san"], str(c["run"])[:2]), 0) + 1
    print("\nRUN RESULTS (compiler, san, first chars of result): count", sorted(runs.items()))


if __name__ == "__main__":
    sys.exit(main())
