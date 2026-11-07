# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1: compile the generated accessors and drive random writes and reads through them.

The expected frame bytes come from tests/review/oracle.py (pack / get_scalar / put_scalar), never from the generator.
Per step the program updates its expectation array (only the bytes the model says changed), calls the generated macro and
compares the whole global frame buffer, so a write that disturbs any other bit of any frame of any interface fails.
"""
import os
import random
import re
import shutil
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import oracle  # noqa: E402
import oracle_gen  # noqa: E402


def _ctypes(width, arr):
    if arr:
        return []
    return ["l_bool", "l_u8"] if width == 1 else (["l_u8"] if width <= 8 else ["l_u16"])


class Inst:
    __slots__ = ("itf", "sig", "frame", "frame_handle", "buf_off", "off", "width", "many", "published", "init",
                 "flag_index", "subscribed", "frame_name", "sig_name")


def build_instances(case, ex):
    """Accessible signal instances per interface name, from the oracle's design (the harness's model)."""
    out = {}
    for it, d in zip(case.ifs, ex.design["interfaces"]):
        cl = case.clusters[it.cluster]
        count = {}
        for fr in cl.frames:
            for (n, _o) in fr.places:
                count[n] = count.get(n, 0) + 1
        lst = []
        for f in d["frames"]:
            if f["diagnostic"]:
                continue
            for s in f["signals"]:
                if not s["accessible"] or s["kind"] == "array":
                    continue
                sg = cl.signals[s["name"]]
                i = Inst()
                i.itf = it
                i.sig_name = s["name"]
                i.frame_name = f["name"]
                i.frame_handle = f["handle"]
                i.buf_off = f["buffer_offset"]
                i.off = s["bit_offset"]
                i.width = s["width"]
                i.many = count[s["name"]] > 1
                i.published = sg.pub == it.node
                i.init = sg.init
                i.flag_index = s["flag_index"]
                i.subscribed = it.node in sg.subs
                lst.append(i)
        out[it.name] = lst
    return out


def _bits_get(buf, bit, width):
    v = 0
    for k in range(width):
        b = bit + k
        v |= ((buf[b // 8] >> (b % 8)) & 1) << k
    return v


def _bits_put(buf, bit, width, value):
    for k in range(width):
        b = bit + k
        if (value >> k) & 1:
            buf[b // 8] |= 1 << (b % 8)
        else:
            buf[b // 8] &= ~(1 << (b % 8)) & 0xFF


_PATCHED = {}


def _patched_core(root):
    """A throw-away copy of the core with patches/*.patch applied (tests/support.core_copy), made once per process."""
    if root not in _PATCHED:
        import atexit
        import shutil
        import tempfile
        sys.path.insert(0, os.path.join(root, "tests"))
        import support
        d = tempfile.mkdtemp(prefix="c1core-")
        atexit.register(shutil.rmtree, d, True)
        _PATCHED[root] = support.core_copy(d)
    return _PATCHED[root]


def c_program(case, ex, rng, nsteps):
    insts = build_instances(case, ex)
    total = len(ex.buf)
    buf = bytearray(ex.buf) if total else bytearray(1)
    exp_size = max(1, total)
    L = ['#include <stdio.h>', '#include "lin_app_names.h"',
         "extern volatile l_u8 g_lin_frame_updating_flag_tbl[LIN_NUM_OF_FRMS];",
         "static int failures;", "static unsigned step;", "static int side;",
         "static unsigned nx(unsigned v) { side++; return v; }",
         "static l_u8 exp_buf[%d];" % exp_size,
         '#define CHECK(c) do { if (!(c)) { printf("FAIL step %u line %d: %s\\n", step, __LINE__, #c); failures++; } } while (0)',
         "static void check_all(void)", "{", "    unsigned i;",
         "    for (i = 0U; i < %dU; i++)" % total if total else "    for (i = 0U; i < 0U; i++)", "    {",
         "        if (g_lin_frame_data_buffer[i] != exp_buf[i])", "        {",
         '            printf("FAIL step %u: buffer[%u] = 0x%02X expected 0x%02X\\n", step, i, (unsigned)g_lin_frame_data_buffer[i], (unsigned)exp_buf[i]);',
         "            failures++;", "        }", "    }", "    for (i = 0U; i < LIN_NUM_OF_FRMS; i++)", "    {",
         "        CHECK(g_lin_frame_updating_flag_tbl[i] == 0U);", "    }", "}",
         "int main(void)", "{", "    unsigned i;"]
    L.append("    CHECK(LIN_FRAME_BUF_SIZE == %dU);" % exp_size)
    for i, b in enumerate(buf if total else []):
        L.append("    exp_buf[%d] = 0x%02XU;" % (i, b))
    L.append("    check_all();")

    def rd_name(i, ct, plain=False):
        base = i.sig_name if (plain or not i.many) else "%s_%s" % (i.sig_name, i.frame_name)
        return "%s_rd_%s_%s" % (ct, i.itf.name, base)

    def wr_name(i, ct, plain=False):
        base = i.sig_name if (plain or not i.many) else "%s_%s" % (i.sig_name, i.frame_name)
        return "%s_wr_%s_%s" % (ct, i.itf.name, base)

    def expect_val(i):
        return _bits_get(buf, 8 * i.buf_off + i.off, i.width) if not i.itf.inert else i.init

    def emit_changed(old, new):
        for k in range(len(new)):
            if old[k] != new[k]:
                L.append("    exp_buf[%d] = 0x%02XU;" % (k, new[k]))

    def reads_all(tag):
        for nm, lst in insts.items():
            for i in lst:
                if i.itf.inert:
                    for ct in _ctypes(i.width, False):
                        L.append("    CHECK(%s() == %d);" % (rd_name(i, ct), (1 if i.init else 0) if ct == "l_bool" else i.init))
                    continue
                v = expect_val(i)
                for ct in _ctypes(i.width, False):
                    if i.many and not (i.published is False):
                        pass
                    L.append("    CHECK(%s() == %d);" % (rd_name(i, ct), (1 if v else 0) if ct == "l_bool" else v))

    L.append("    step = 0U;")
    reads_all("init")
    all_insts = [i for lst in insts.values() for i in lst]
    real_insts = [i for i in all_insts if not i.itf.inert]
    if not all_insts:
        L.append('    printf("ok 0 steps\\n");\n    return failures ? 1 : 0;\n}')
        return "\n".join(L) + "\n", 0
    nsteps_done = 0
    for s in range(1, nsteps + 1):
        L.append("    step = %dU;" % s)
        i = rng.choice(all_insts)
        r = rng.random()
        if r < 0.55:
            # write through one accessor
            ct = rng.choice(_ctypes(i.width, False))
            plain = i.many and rng.random() < 0.4
            full = (1 << i.width) - 1
            if ct == "l_bool":
                raw = rng.choice([0, 1, 2, 255])
                val = 1 if raw else 0
            elif i.width == 1:
                raw = rng.choice([0, 1])
                val = raw
            else:
                maxraw = 255 if ct == "l_u8" else 65535
                if rng.random() < 0.8:
                    raw = rng.choice([0, full, rng.randrange(full + 1)]) & maxraw
                    val = raw & full
                else:
                    raw = rng.randrange(maxraw + 1)
                    val = raw & full                   # generator truncates (spec silent: only "own bits only" is required)
            if i.itf.inert:
                L.append("    side = 0;")
                L.append("    %s(nx(%d));" % (wr_name(i, ct, plain), raw))
                L.append("    CHECK(side == 1);")
                L.append("    check_all();")
                continue
            old = bytearray(buf)
            targets = [i]
            if plain:
                targets = [j for j in real_insts if j.itf is i.itf and j.sig_name == i.sig_name]
            for j in targets:
                _bits_put(buf, 8 * j.buf_off + j.off, j.width, val)
            emit_changed(old, buf)
            L.append("    side = 0;")
            L.append("    %s(nx(%d));" % (wr_name(i, ct, plain), raw))
            L.append("    CHECK(side == 1);")
            L.append("    check_all();")
            nsteps_done += 1
        elif r < 0.80:
            # read through accessors (plain read only for a published multi-frame signal whose instances agree)
            if i.itf.inert:
                for ct in _ctypes(i.width, False):
                    L.append("    CHECK(%s() == %d);" % (rd_name(i, ct), (1 if i.init else 0) if ct == "l_bool" else i.init))
                continue
            v = expect_val(i)
            for ct in _ctypes(i.width, False):
                L.append("    CHECK(%s() == %d);" % (rd_name(i, ct), (1 if v else 0) if ct == "l_bool" else v))
            if i.many and i.published:
                vals = {_bits_get(buf, 8 * j.buf_off + j.off, j.width) for j in real_insts
                        if j.itf is i.itf and j.sig_name == i.sig_name}
                first = min((j for j in real_insts if j.itf is i.itf and j.sig_name == i.sig_name),
                            key=lambda j: j.frame_handle)
                if len(vals) == 1:
                    for ct in _ctypes(i.width, False):
                        L.append("    CHECK(%s() == %d);" % (rd_name(i, ct, True), (1 if v else 0) if ct == "l_bool" else v))
        elif r < 0.92:
            # a byte arrives from the bus: the read macros of every signal must show it
            if not real_insts or total == 0:
                continue
            old = bytearray(buf)
            k = rng.randrange(total)
            b = rng.randrange(256)
            buf[k] = b
            L.append("    g_lin_frame_data_buffer[%d] = 0x%02XU;" % (k, b))
            emit_changed(old, buf)
            L.append("    check_all();")
            for j in real_insts:
                if j.buf_off <= k < j.buf_off + 8 and 8 * j.buf_off + j.off <= 8 * k + 7:
                    v = expect_val(j)
                    for ct in _ctypes(j.width, False):
                        L.append("    CHECK(%s() == %d);" % (rd_name(j, ct), (1 if v else 0) if ct == "l_bool" else v))
        else:
            # frame flags (and signal flags when enabled)
            if i.itf.inert:
                L.append("    CHECK(l_flg_tst_%s_%s_flag() == 0);" % (i.itf.name, i.frame_name))
                L.append("    l_flg_clr_%s_%s_flag();" % (i.itf.name, i.frame_name))
                continue
            L.append("    g_lin_frame_flag_handle_tbl[%d] = 1;" % i.frame_handle)
            L.append("    CHECK(l_flg_tst_%s_%s_flag() != 0);" % (i.itf.name, i.frame_name))
            for h in sorted({j.frame_handle for j in real_insts if j.frame_handle != i.frame_handle}):
                L.append("    CHECK(g_lin_frame_flag_handle_tbl[%d] == 0);" % h)
            L.append("    l_flg_clr_%s_%s_flag();" % (i.itf.name, i.frame_name))
            L.append("    CHECK(l_flg_tst_%s_%s_flag() == 0);" % (i.itf.name, i.frame_name))
            L.append("    CHECK(g_lin_frame_flag_handle_tbl[%d] == 0);" % i.frame_handle)
            if i.flag_index is not None:
                base = i.sig_name if not i.many else "%s_%s" % (i.sig_name, i.frame_name)
                L.append("    g_lin_flag_handle_tbl[%d] = 1;" % i.flag_index)
                L.append("    CHECK(l_flg_tst_%s_%s_flag() != 0);" % (i.itf.name, base))
                L.append("    l_flg_clr_%s_%s_flag();" % (i.itf.name, base))
                L.append("    CHECK(l_flg_tst_%s_%s_flag() == 0);" % (i.itf.name, base))
                L.append("    CHECK(g_lin_flag_handle_tbl[%d] == 0);" % i.flag_index)
    L.append("    step = 9999U;")
    L.append("    check_all();")
    L.append('    if (failures) { printf("%d failure(s)\\n", failures); return 1; }')
    L.append('    printf("ok %d writes\\n", ' + str(nsteps_done) + ");")
    L.append("    return 0;\n}")
    return "\n".join(L) + "\n", nsteps_done


def c_check(case, d, root):
    """Compile prop.c against the generated files of the last run in d/out. -> result dict."""
    res = {"seed": case.seed, "status": "PASS", "detail": []}
    ex = oracle_gen.expect(case, "spec")
    if ex.errors:
        res.update(status="SKIP", detail=["oracle refuses the case"])
        return res
    rng = random.Random(case.seed + ":c")
    nsteps = 120 if len(ex.buf) < 400 else 250
    src, nw = c_program(case, ex, rng, nsteps)
    out = os.path.join(d, "out")
    prog = os.path.join(d, "prop.c")
    with open(prog, "w") as fh:
        fh.write(src)
    core = _patched_core(root)          # patches/ applied: a configuration that claims a patch needs a core that carries it
    stubs = os.path.join(root, "tests", "stubs")
    incs = ["-I" + out, "-I" + stubs] + ["-I" + os.path.join(core, x) for x in ("include", "coreapi", "transport")]
    exe = os.path.join(d, "prop")
    san = []
    if zlib.crc32(case.seed.encode()) % 4 == 0:
        san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-g"]
    cc = shutil.which("clang") or shutil.which("gcc")
    cmd = [cc, "-std=c99", "-O1", "-Wall", "-Wextra", "-Wno-unknown-pragmas"] + san + incs + [prog, os.path.join(out, "lin_cfg.c"), "-o", exe]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        res.update(status="FAIL", detail=["C compile error: " + r.stderr[:700]])
        return res
    gen_warn = [l for l in r.stderr.splitlines() if "lin_cfg.c" in l and "warning" in l]
    if gen_warn:
        res["warnings"] = gen_warn[:3]
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    r = subprocess.run([exe], capture_output=True, text=True, env=env)
    res["writes"] = nw
    if r.returncode != 0 or "runtime error" in r.stderr:
        res.update(status="FAIL", detail=["C run failed: " + (r.stdout[-500:] + r.stderr[-300:])])
    return res
