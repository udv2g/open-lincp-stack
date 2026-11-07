# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Property test of signal packing: random layouts, the emitted C accessors checked against a bit-level model.

For each seeded random cluster (frames of 1..8 bytes, scalar signals of 1..16 bits at arbitrary bit offsets,
including ones that cross byte boundaries) the generator runs, a C program written from the reference model
writes random values through the generated l_*_wr_* macros, and after every write the whole frame buffer
must equal the model's bytes, the read macro must return the value, and the core's "updating" flag must be
clear again. Reads on the other interface are checked against bytes poked into the buffer.
"""
import json
import os
import random
import unittest

import support
from support import CORE, STUBS, TempDir, compilers, generate_into, read, run, sanitizer_flags, write
from refmodel import pack, unpack
from test_pid import STANDARD_PID

CORE_INCLUDES = [os.path.join(CORE, d) for d in ("include", "coreapi", "transport")]
SEEDS = list(range(100, 112))


def ctype_for(width, rng):
    if width == 1:
        return rng.choice(["l_bool", "l_u8"])
    return "l_u8" if width <= 8 else "l_u16"


def random_cluster(rng):
    n_frames = rng.randint(2, 5)
    ids = rng.sample(range(0, 60), n_frames)
    frames = []
    for k, fid in enumerate(ids):
        length = rng.randint(1, 8)
        taken = [False] * (8 * length)
        sigs = []
        for _ in range(rng.randint(1, 7)):
            width = rng.choice([1, 1, 2, 3, 4, 5, 6, 7, 8, 8, 9, 10, 11, 12, 13, 15, 16, 16])
            options = [o for o in range(0, 8 * length - width + 1) if not any(taken[o:o + width])]
            if width > 8 * length or not options:
                continue
            off = rng.choice(options)
            for i in range(width):
                taken[off + i] = True
            sigs.append({"name": "F%d_S%d" % (fid, len(sigs)), "width": width, "offset": off,
                         "init": rng.randrange(0, 1 << width)})
        if not sigs:
            sigs.append({"name": "F%d_S0" % fid, "width": 1, "offset": 0, "init": 0})
        frames.append({"name": "Frm%d" % fid, "id": fid, "length": length, "signals": sigs,
                       "publisher": "Cmdr" if k % 2 == 0 else "Resp"})
    return frames


def ldf_text(frames):
    sig_lines = []
    frame_lines = []
    for fr in frames:
        sub = "Resp" if fr["publisher"] == "Cmdr" else "Cmdr"
        for s in fr["signals"]:
            sig_lines.append("  %s: %d, %d, %s, %s;" % (s["name"], s["width"], s["init"], fr["publisher"], sub))
        frame_lines.append("  %s: %d, %s, %d {" % (fr["name"], fr["id"], fr["publisher"], fr["length"]))
        for s in fr["signals"]:
            frame_lines.append("    %s, %d;" % (s["name"], s["offset"]))
        frame_lines.append("  }")
    return ("LIN_description_file;\nLIN_protocol_version = \"2.1\";\nLIN_language_version = \"2.1\";\n"
            "LIN_speed = 19.2 kbps;\nNodes {\n  Master: Cmdr, 1 ms, 0 ms;\n  Slaves: Resp;\n}\n"
            "Signals {\n" + "\n".join(sig_lines) + "\n}\nFrames {\n" + "\n".join(frame_lines) + "\n}\nNode_attributes {\n}\nSchedule_tables {\n}\n")


def cbytes(data):
    return "{ %s }" % ", ".join("0x%02XU" % b for b in data)


def c_program(rng, frames, doc):
    """C source: initial state, random writes on the publisher's interface, reads on the other interface."""
    by_name = {}
    for itf in doc["interfaces"]:
        by_name[itf["name"]] = {f["name"]: f for f in itf["frames"] if not f["diagnostic"]}
    own = {"Cmdr": "LI0", "Resp": "LI1"}
    other = {"LI0": "LI1", "LI1": "LI0"}
    out = ['#include <stdio.h>', '#include "lin_app_names.h"',
           "extern volatile l_u8 g_lin_frame_updating_flag_tbl[LIN_NUM_OF_FRMS];", "static int failures;",
           "#define CHECK(c) do { if (!(c)) { printf(\"FAIL line %d: %s\\n\", __LINE__, #c); failures++; } } while (0)",
           "static void frame_is(unsigned off, unsigned n, const l_u8 *exp, unsigned step)", "{",
           "    unsigned i;", "    for (i = 0U; i < n; i++)", "    {",
           "        if (g_lin_frame_data_buffer[off + i] != exp[i])", "        {",
           '            printf("FAIL step %u: buffer[%u] = 0x%02X expected 0x%02X\\n", step, off + i,'
           " (unsigned)g_lin_frame_data_buffer[off + i], (unsigned)exp[i]);", "            failures++;", "        }",
           "    }", "}", "int main(void)", "{", "    unsigned step = 0U;"]
    state = {fr["name"]: {s["name"]: s["init"] for s in fr["signals"]} for fr in frames}

    def model_bytes(fr):
        return pack(fr["length"], [(s["offset"], s["width"], state[fr["name"]][s["name"]]) for s in fr["signals"]])

    # initial buffers on both interfaces
    for itf in ("LI0", "LI1"):
        for fr in frames:
            row = by_name[itf].get(fr["name"])
            if row is None:
                continue
            out.append("    { static const l_u8 e[%d] = %s; frame_is(%d, %d, e, 0U); }" % (
                fr["length"], cbytes(model_bytes(fr)), row["buffer_offset"], fr["length"]))
    # random writes by the publisher
    steps = 0
    for _ in range(160):
        fr = rng.choice(frames)
        s = rng.choice(fr["signals"])
        itf = own[fr["publisher"]]
        value = rng.randrange(0, 1 << s["width"])
        raw = value
        if s["width"] < 16 and rng.random() < 0.25:
            raw = value | (rng.randrange(1, 1 << (16 - s["width"])) << s["width"])   # bits above the width must be ignored
        ct = ctype_for(s["width"], rng)
        if ct == "l_bool":
            raw = value
        elif ct == "l_u8":
            raw = raw & 0xFF if s["width"] <= 8 else raw
        state[fr["name"]][s["name"]] = value
        row = by_name[itf][fr["name"]]
        steps += 1
        out.append("    step = %dU;" % steps)
        out.append("    %s_wr_%s_%s(%d);" % (ct, itf, s["name"], raw))
        out.append("    { static const l_u8 e[%d] = %s; frame_is(%d, %d, e, step); }" % (
            fr["length"], cbytes(model_bytes(fr)), row["buffer_offset"], fr["length"]))
        out.append("    CHECK(%s_rd_%s_%s() == %d);" % (ct, itf, s["name"], value))
        out.append("    CHECK(g_lin_frame_updating_flag_tbl[%d] == 0U);" % row["handle"])
    # reads on the subscribing interface: poke random frame bytes, read every signal back
    for fr in frames:
        itf = other[own[fr["publisher"]]]
        row = by_name[itf][fr["name"]]
        data = bytes(rng.randrange(256) for _ in range(fr["length"]))
        for i, b in enumerate(data):
            out.append("    g_lin_frame_data_buffer[%d] = 0x%02XU;" % (row["buffer_offset"] + i, b))
        for s in fr["signals"]:
            ct = ctype_for(s["width"], rng)
            out.append("    CHECK(%s_rd_%s_%s() == %d);" % (ct, itf, s["name"], unpack(data, s["offset"], s["width"])))
    out.append('    if (failures) { printf("%d failure(s)\\n", failures); return 1; }')
    out.append('    printf("ok %u steps\\n", step);')
    out.append("    return 0;")
    out.append("}")
    return "\n".join(out) + "\n"


@unittest.skipUnless(compilers(), "no C compiler found")
class PackingProperty(unittest.TestCase):
    def test_random_layouts(self):
        cc = compilers()[0]
        toml = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
                '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 1\nsignal_flags = "all"\n')
        for seed in SEEDS:
            with self.subTest(seed=seed), TempDir() as d:
                rng = random.Random(seed)
                frames = random_cluster(rng)
                ldf = write(d, "rand.ldf", ldf_text(frames))
                cfg = write(d, "rand.toml", toml)
                gen = os.path.join(d, "gen")
                generate_into(ldf, cfg, gen)
                doc = json.loads(read(os.path.join(gen, "frames.json")))
                # IDs and PIDs printed for every random frame equal the standard's table
                for itf in doc["interfaces"]:
                    for f in itf["frames"]:
                        self.assertEqual(f["pid"], STANDARD_PID[f["id"]])
                    sizes = sorted((f["buffer_offset"], f["length"]) for f in itf["frames"] if not f["diagnostic"])
                    for (o1, l1), (o2, _l2) in zip(sizes, sizes[1:]):
                        self.assertLessEqual(o1 + l1, o2)          # frame buffers never overlap
                prog = write(d, "prog.c", c_program(rng, frames, doc))
                exe = os.path.join(d, "prog")
                incs = ["-I" + gen, "-I" + STUBS] + ["-I" + p for p in CORE_INCLUDES]
                san = sanitizer_flags(cc)       # AddressSanitizer + UBSan when available: the random layouts probe every edge
                r = run([cc, "-std=c99", "-Wall", "-Wextra"] + san + incs + [prog, os.path.join(gen, "lin_cfg.c"), "-o", exe])
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("warning", r.stderr.replace("lin_tl_descriptor", ""), r.stderr)
                r = run([exe], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("ok 160 steps", r.stdout)
                self.assertNotIn("runtime error", r.stderr)


if __name__ == "__main__":
    unittest.main()
