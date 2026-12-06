# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The vectors of the S08PA port's target build, read back from its image, against the link map and the port's manifest.

    python3 -I check_vectors.py IMAGE.s19 VECTORS.txt MANIFEST.toml [--sci 1]

VECTORS.txt is the VECTOR-ALLOCATION section of the build's link map (address, routine address, routine name per line), with the routines' addresses
taken from the map's object list (name, address). For each [[isr]] of the manifest that this build's SCI uses, the vector's address is the reference
manual's (Vsci1rxd 0xFFC8, Vsci0rxd 0xFFCE, Vmtim0 0xFFD8; RM table 4-1, as the port's INTEGRATION.md section 3 gives them): the image's two bytes
there must be the address the map gives the routine the manifest names, and the map's vector table must name that routine at that address. The
reset vector (0xFFFE) must hold the map's entry point. Prints one line per vector; exit status 1 on any disagreement. Read only."""
import re
import sys
import tomllib

RM = {"Vsci1rxd": 0xFFC8, "Vsci0rxd": 0xFFCE, "Vmtim0": 0xFFD8}


def s19(path):
    mem = {}
    for line in open(path, encoding="ascii"):
        line = line.strip()
        if not line.startswith("S") or line[1] not in "123":
            continue
        n = int(line[2:4], 16)
        alen = {"1": 2, "2": 3, "3": 4}[line[1]]
        addr = int(line[4:4 + 2 * alen], 16)
        data = bytes.fromhex(line[4 + 2 * alen:2 + 2 * (n + 1) - 2])
        csum = (sum(bytes.fromhex(line[2:-2])) + int(line[-2:], 16)) & 0xFF
        if csum != 0xFF:
            raise SystemExit("bad S-record checksum: %s" % line)
        for i, b in enumerate(data):
            mem[addr + i] = b
    return mem


def main(argv):
    img, vec, man = argv[:3]
    sci = int(argv[argv.index("--sci") + 1]) if "--sci" in argv else 1
    mem = s19(img)
    table = {}
    entry = None
    for line in open(vec, encoding="utf-8"):
        m = re.match(r"\s*0x([0-9A-F]{4})\s+0x([0-9A-F]{4})\s+(\w+)", line)
        if m:
            table[int(m.group(1), 16)] = (int(m.group(2), 16), m.group(3))
        m = re.match(r"Entry point: 0x([0-9A-F]{4})", line)
        if m:
            entry = int(m.group(1), 16)
    with open(man, "rb") as fh:
        isrs = tomllib.load(fh)["isr"]
    used = {"Vmtim0", "Vsci%drxd" % sci}
    bad = 0
    for e in isrs:
        if e["vector"] not in used:
            print("%-9s %-15s not this build's SCI: not checked" % (e["vector"], e["routine"]))
            continue
        a = RM[e["vector"]]
        img_word = (mem.get(a, -1) << 8 | mem.get(a + 1, -1)) if a in mem and a + 1 in mem else None
        mapped = table.get(a)
        ok = mapped is not None and mapped[1] == e["routine"] and img_word == mapped[0]
        bad += 0 if ok else 1
        print("%-9s 0x%04X  manifest %-15s  map %-24s  image %s  %s" % (e["vector"], a, e["routine"], ("0x%04X %s" % mapped) if mapped else "none",
                                                                        ("0x%04X" % img_word) if img_word is not None else "none", "ok" if ok else "DIFFERS"))
    rst = (mem[0xFFFE] << 8 | mem[0xFFFF]) if 0xFFFE in mem and 0xFFFF in mem else None
    ok = rst is not None and entry is not None and rst == entry and table.get(0xFFFE, (None,))[0] == entry
    bad += 0 if ok else 1
    print("reset     0xFFFE  entry point %s  image %s  %s" % (("0x%04X" % entry) if entry is not None else "none", ("0x%04X" % rst) if rst is not None else "none",
                                                           "ok" if ok else "DIFFERS"))
    print("vectors: %s" % ("all agree" if bad == 0 else "%d disagree" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
