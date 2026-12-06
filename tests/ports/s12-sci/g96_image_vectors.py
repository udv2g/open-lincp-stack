# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The vectors of a target image of the S12 SCI port's lite build, read back from the image against the manifest's [[isr]].

    python3 -I tests/ports/s12-sci/g96_image_vectors.py IMAGE.abs IMAGE.map [--manifest ports/s12-sci/lite/MANIFEST.toml]

For each [[isr]] of the manifest: the vector's address on the MC9S12G96 (vector base 0xFF, the low byte from ports/s12-sci/include/linp_part_g96.h: SCI0 0xD6,
SCI1 0xD4, SCI2 0xC2, the tick's TIM channel 0xEE - 2 x channel, channel 0 here), the 16-bit word the image (the linker's ELF output)
holds there (its loadable segments at their virtual addresses), and the routine's address in the link map. MATCH: the word is the routine's address. NOT LINKED: the map has no such routine and the image no
word there (the build does not enable that SCI). MISMATCH otherwise. Exit status 0 when no vector is a MISMATCH and every routine the map has is vectored."""
import os
import re
import struct
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PART = os.path.join(ROOT, "ports", "s12-sci", "include", "linp_part_g96.h")
TICK_CH = 0


def vector_addresses():
    """{manifest vector name: address}, from the part table's vector numbers"""
    with open(PART, encoding="utf-8") as fh:
        text = fh.read()
    lo = {n: int(re.search(r"#define LINP_SCI%d_VECTOR (0x[0-9A-Fa-f]+)U" % n, text).group(1), 16) for n in (0, 1, 2)}
    tick = int(re.search(r"#define LINP_TICK_VECTOR \((0x[0-9A-Fa-f]+)U - \(2U \* LINP_TICK_TIM_CH\)\)", text).group(1), 16) - 2 * TICK_CH
    out = {"Vsci%d" % n: 0xFF00 | v for n, v in lo.items()}
    out["Vtimch%d" % TICK_CH] = 0xFF00 | tick
    return out


def elf_bytes(path):
    """{address: byte} of the loadable segments of a 32-bit big-endian ELF file (at their virtual address: the HC12 linker leaves the physical one 0)"""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 2:
        raise SystemExit("%s: not a 32-bit big-endian ELF file" % path)
    phoff, = struct.unpack_from(">I", data, 28)
    phentsize, phnum = struct.unpack_from(">HH", data, 42)
    mem = {}
    for i in range(phnum):
        p_type, p_offset, p_vaddr, p_paddr, p_filesz = struct.unpack_from(">IIIII", data, phoff + i * phentsize)
        if p_type != 1:
            continue
        for k in range(p_filesz):
            mem[p_vaddr + k] = data[p_offset + k]
    return mem


def map_routines(path):
    """{routine name: address} of the LINP_isr_* functions in the link map's object list"""
    out = {}
    with open(path, errors="replace") as fh:
        for line in fh:
            m = re.match(r"\s+(LINP_isr_\w+)\s+([0-9A-F]{4})\s", line)
            if m:
                out.setdefault(m.group(1), int(m.group(2), 16))
    return out


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    manifest = os.path.join(ROOT, "ports", "s12-sci", "lite", "MANIFEST.toml")
    if "--manifest" in argv:
        manifest = argv[argv.index("--manifest") + 1]
        args.remove(manifest)
    image, mapfile = args
    with open(manifest, "rb") as fh:
        isrs = tomllib.load(fh)["isr"]
    addr = vector_addresses()
    mem = elf_bytes(image)
    routines = map_routines(mapfile)
    bad = 0
    print("image %s, map %s, manifest %s" % (os.path.basename(image), os.path.basename(mapfile), os.path.relpath(manifest, ROOT)))
    for e in isrs:
        a = addr[e["vector"]]
        word = (mem[a] << 8 | mem[a + 1]) if a in mem and a + 1 in mem else None
        r = routines.get(e["routine"])
        if r is not None and word == r:
            verdict = "MATCH"
        elif r is None and word is None:
            verdict = "NOT LINKED (the build does not enable it)"
        else:
            verdict = "MISMATCH"
            bad += 1
        print("%-8s 0x%04X  image %-6s  %-14s map %-6s  %s" % (e["vector"], a, "0x%04X" % word if word is not None else "none", e["routine"],
                                                             "0x%04X" % r if r is not None else "none", verdict))
    vectored = {e["routine"] for e in isrs}
    stray = sorted(set(routines) - vectored)
    for s in stray:
        print("%s is in the map but is no [[isr]] of the manifest" % s)
    print("%d vector(s), %d mismatch(es), %d routine(s) not in [[isr]]" % (len(isrs), bad, len(stray)))
    return 1 if bad or stray else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
