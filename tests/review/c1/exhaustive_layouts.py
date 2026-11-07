# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1: every scalar layout, exhaustively.

For every frame size 1..8 bytes, every width 1..16 and every bit offset at which the signal fits (about 2,900 layouts), one signal is
placed alone in a frame; the layouts are packed 60 per LDF (frame ids 0..59), all published by the commander and subscribed by the
responder, on two interfaces of one build (LI0 commander, LI1 responder), so the write macros on the publishing side and the read
macros on the receiving side are both exercised. A C program written from tests/review/oracle.py's bit model writes 0, all ones,
0x5555, 0xAAAA and a random value into every signal of the commander side, checks the whole global frame buffer after each write and
the read macros on both sides, then pokes random bytes into the receiving side and reads every signal back.

    python3 -I tests/review/c1/exhaustive_layouts.py [--jobs N]

Exit status 0 when every layout agrees. About 1 minute.
"""
import multiprocessing
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("C1_LINGEN_SRC") or os.path.join(ROOT, "src")
sys.path.insert(0, SRC)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import oracle  # noqa: E402
from lingen.generate import generate  # noqa: E402
from lingen.diag import GenError  # noqa: E402

CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")
STUBS = os.path.join(ROOT, "tests", "stubs")


def layouts():
    out = []
    for n in range(1, 9):
        for w in range(1, 17):
            for o in range(0, 8 * n - w + 1):
                out.append((n, w, o))
    return out


def chunks(lst, k):
    return [lst[i:i + k] for i in range(0, len(lst), k)]


def ctypes(w):
    return ["l_bool", "l_u8"] if w == 1 else (["l_u8"] if w <= 8 else ["l_u16"])


def one_ldf(group):
    sigs, frames = [], []
    for k, (n, w, o) in enumerate(group):
        sigs.append("  S%d: %d, %d, M, R;" % (k, w, (k * 2654435761) % (1 << w)))
        frames.append("  F%d: %d, M, %d {\n    S%d, %d;\n  }" % (k, k, n, k, o))
    ldf = ("LIN_description_file;\nLIN_protocol_version = \"2.1\";\nLIN_language_version = \"2.1\";\nLIN_speed = 19.2 kbps;\n"
           "Nodes {\n  Master: M, 1 ms, 0 ms;\n  Slaves: R;\n}\nSignals {\n%s\n}\nFrames {\n%s\n}\nSchedule_tables {\n  Norm {\n    F0 delay 10 ms;\n  }\n}\n"
           % ("\n".join(sigs), "\n".join(frames)))
    toml = ('[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n[interface.LI1]\nnode = "R"\nrole = "responder"\nhardware = 1\n')
    return ldf, toml


def program(group):
    rng = random.Random(len(group) * 7919 + group[0][0] * 31 + group[0][1] * 17 + group[0][2])
    total = sum(n for (n, _w, _o) in group)
    exp = {"LI0": bytearray(total + 0), "LI1": bytearray(total + 0)}
    # global buffer: LI0 frames first (ids ascending, all frames), then LI1's (same set, the responder subscribes to all)
    off0, off1 = {}, {}
    pos = 0
    for k, (n, w, o) in enumerate(group):
        off0[k] = pos
        pos += n
    for k, (n, w, o) in enumerate(group):
        off1[k] = pos
        pos += n
    size = pos
    buf = bytearray(size)
    inits = [(k * 2654435761) % (1 << w) for k, (n, w, o) in enumerate(group)]
    for k, (n, w, o) in enumerate(group):
        for base in (off0[k], off1[k]):
            for b in range(w):
                if (inits[k] >> b) & 1:
                    bit = 8 * base + o + b
                    buf[bit // 8] |= 1 << (bit % 8)
    L = ['#include <stdio.h>', '#include "lin_app_names.h"', "static int failures;", "static unsigned step;",
         "static l_u8 exp_buf[%d];" % size,
         '#define CHECK(c) do { if (!(c)) { printf("FAIL step %u line %d: %s\\n", step, __LINE__, #c); failures++; } } while (0)',
         "static void check_all(void)", "{", "    unsigned i;", "    for (i = 0U; i < %dU; i++)" % size, "    {",
         "        if (g_lin_frame_data_buffer[i] != exp_buf[i])", "        {",
         '            printf("FAIL step %u: buffer[%u] = 0x%02X expected 0x%02X\\n", step, i, (unsigned)g_lin_frame_data_buffer[i], (unsigned)exp_buf[i]);',
         "            failures++;", "        }", "    }", "}", "int main(void)", "{", "    CHECK(LIN_FRAME_BUF_SIZE == %dU);" % size]
    for i, b in enumerate(buf):
        L.append("    exp_buf[%d] = 0x%02XU;" % (i, b))
    L.append("    check_all();")

    def get(base, o, w):
        v = 0
        for b in range(w):
            bit = 8 * base + o + b
            v |= ((buf[bit // 8] >> (bit % 8)) & 1) << b
        return v

    def put(base, o, w, val):
        for b in range(w):
            bit = 8 * base + o + b
            if (val >> b) & 1:
                buf[bit // 8] |= 1 << (bit % 8)
            else:
                buf[bit // 8] &= ~(1 << (bit % 8)) & 0xFF

    def sync(old):
        for i in range(size):
            if old[i] != buf[i]:
                L.append("    exp_buf[%d] = 0x%02XU;" % (i, buf[i]))

    s = 0
    for k, (n, w, o) in enumerate(group):
        full = (1 << w) - 1
        for val in (0, full, 0x5555 & full, 0xAAAA & full, rng.randrange(full + 1)):
            s += 1
            L.append("    step = %dU;" % s)
            old = bytearray(buf)
            put(off0[k], o, w, val)
            sync(old)
            ct = ctypes(w)[s % len(ctypes(w))]
            L.append("    %s_wr_LI0_S%d(%d);" % (ct, k, (1 if val else 0) if ct == "l_bool" else val))
            L.append("    check_all();")
            for c2 in ctypes(w):
                L.append("    CHECK(%s_rd_LI0_S%d() == %d);" % (c2, k, (1 if val else 0) if c2 == "l_bool" else val))
        # the receiving side: poke random bytes into LI1's frame, read the signal back through the macro
        for _ in range(3):
            s += 1
            L.append("    step = %dU;" % s)
            old = bytearray(buf)
            for j in range(n):
                b = rng.randrange(256)
                buf[off1[k] + j] = b
                L.append("    g_lin_frame_data_buffer[%d] = 0x%02XU;" % (off1[k] + j, b))
            sync(old)
            val = get(off1[k], o, w)
            for c2 in ctypes(w):
                L.append("    CHECK(%s_rd_LI1_S%d() == %d);" % (c2, k, (1 if val else 0) if c2 == "l_bool" else val))
    L.append("    step = 9999U;\n    check_all();")
    L.append('    if (failures) { printf("%d failure(s)\\n", failures); return 1; }')
    L.append('    printf("ok %d steps\\n", ' + str(s) + ");\n    return 0;\n}")
    return "\n".join(L) + "\n", s


def work(args):
    idx, group = args
    d = tempfile.mkdtemp(prefix="c1exh-")
    try:
        ldf, toml = one_ldf(group)
        with open(os.path.join(d, "x.ldf"), "w") as fh:
            fh.write(ldf)
        with open(os.path.join(d, "x.toml"), "w") as fh:
            fh.write(toml)
        out = os.path.join(d, "out")
        try:
            generate([os.path.join(d, "x.ldf")], os.path.join(d, "x.toml"), out)
        except GenError as exc:
            return idx, 0, "generator refused: %s" % exc
        src, steps = program(group)
        with open(os.path.join(d, "t.c"), "w") as fh:
            fh.write(src)
        cc = shutil.which("clang") or shutil.which("gcc")
        san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-g"] if idx % 3 == 0 else []
        incs = ["-I" + out, "-I" + STUBS] + ["-I" + os.path.join(CORE, x) for x in ("include", "coreapi", "transport")]
        r = subprocess.run([cc, "-std=c99", "-O1", "-Wall", "-Wextra", "-Wno-unknown-pragmas"] + san + incs +
                           [os.path.join(d, "t.c"), os.path.join(out, "lin_cfg.c"), "-o", os.path.join(d, "t")], capture_output=True, text=True)
        if r.returncode != 0:
            return idx, 0, "compile error: " + r.stderr[:400]
        r = subprocess.run([os.path.join(d, "t")], capture_output=True, text=True, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
        if r.returncode != 0 or "runtime error" in r.stderr:
            return idx, 0, "run failed: " + (r.stdout[-300:] + r.stderr[-300:])
        return idx, steps, ""
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv):
    jobs = max(1, (os.cpu_count() or 2) - 1)
    if "--jobs" in argv:
        jobs = int(argv[argv.index("--jobs") + 1])
    lay = layouts()
    groups = chunks(lay, 60)
    print("%d layouts in %d LDFs" % (len(lay), len(groups)), flush=True)
    bad = 0
    steps = 0
    with multiprocessing.Pool(jobs) as pool:
        for idx, st, err in pool.imap_unordered(work, list(enumerate(groups))):
            steps += st
            if err:
                bad += 1
                print("FAIL group %d (first layout %r): %s" % (idx, groups[idx][0], err))
    print("%d layouts, %d writes and reads checked, %d failing LDF groups" % (len(lay), steps, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
