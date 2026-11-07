#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Check B5: do the frame ids, signal offsets and signal widths of an LDF match the normative
frame tables of SAE J3068 (Appendix D, "Bits within Frame" and "Signal Bit Count")?

    python3 -I tests/review/b/appendix_d_compare.py LDF PDF [PDF ...]

Needs `pdftotext` (poppler) on the PATH. The PDFs are licensed copies of SAE J3068, J3068/1 and J3068/2 and are not in the repository; nothing from them is written to the repository, only this comparison's
result is printed. Exit status 1 if any frame id, offset or width differs. Independent of src/lingen (own regex parse).
"""
import re
import subprocess
import sys


def text_of(pdf):
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout


SIG = re.compile(r"^\s{10,}((?:Se|Ev|Ca)[A-Za-z0-9]+)(?:\s*\([^)]*\))?\s+(?:\d\s+)?(\d+)(?:-(\d+))?\s+(\d+)\s")
LABEL = re.compile(r"^\s{0,40}Frame (\d+)\s*$")


def standard_tables(texts):
    """{frame_id: {signal: (first_bit, width)}} from the Appendix D tables.

    A table row names a signal with its first bit and bit count; the frame label ("Frame 9") is printed in the middle
    of the frame's rows, so a new frame starts whenever a signal begins at bit 0 and takes the next label it sees."""
    out = {}
    for t in texts:
        cur = None
        for line in t.splitlines():
            s = SIG.match(line)
            if s:
                name, a, b, cnt = s.group(1), int(s.group(2)), s.group(3), int(s.group(4))
                if b is not None and int(b) - a + 1 != cnt:
                    continue            # not a bit-range row of a signal (a wrapped cell)
                if a == 0:
                    cur = {"label": None, "sigs": {}}
                    out.setdefault("_segments", []).append(cur)
                if cur is not None:
                    cur["sigs"][name] = (a, cnt)
                continue
            m = LABEL.match(line)
            if m and cur is not None and cur["label"] is None:
                cur["label"] = int(m.group(1))
    return {seg["label"]: ("", seg["sigs"]) for seg in out.get("_segments", []) if seg["label"] is not None}


def ldf_tables(path):
    src = re.sub(r"//[^\n]*|/\*.*?\*/", "", open(path, encoding="utf-8", errors="replace").read(), flags=re.S)
    sigs = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s*(\w+)\s*:\s*(\d+)\s*,[^;]*;", src[src.index("Signals"):src.index("Frames")], re.M)}
    frames = {}
    body = src[src.index("Frames"):]
    body = body[:body.index("Diagnostic_frames")] if "Diagnostic_frames" in body else body
    for m in re.finditer(r"(\w+)\s*:\s*(\d+)\s*,\s*(\w+)\s*,\s*(\d+)\s*\{([^}]*)\}", body):
        name, fid, pub, size, inner = m.group(1), int(m.group(2)), m.group(3), int(m.group(4)), m.group(5)
        placements = {s: (int(o), sigs[s]) for s, o in re.findall(r"(\w+)\s*,\s*(\d+)\s*;", inner)}
        frames[fid] = (name, size, placements)
    return frames


def main(argv):
    ldf, pdfs = argv[1], argv[2:]
    std = standard_tables([text_of(p) for p in pdfs])
    ldfs = ldf_tables(ldf)
    bad = checked = unparsed_frames = unparsed_sigs = 0
    for fid, (name, size, pl) in sorted(ldfs.items()):
        if size != 8:
            print("MISMATCH frame %d %s: LDF size %d, standard says 8 data bytes (J3068 8.2)" % (fid, name, size)); bad += 1
        if fid not in std:
            unparsed_frames += 1
            continue
        sp = std[fid][1]
        for sig, (off, w) in pl.items():
            if sig not in sp:
                unparsed_sigs += 1
                continue
            checked += 1
            if sp[sig] != (off, w):
                print("MISMATCH frame %d %s signal %s: LDF offset %d width %d, standard offset %d width %d" % (fid, name, sig, off, w, sp[sig][0], sp[sig][1])); bad += 1
    print("LDF frames: %d; frames whose table layout the parser could not read: %d; signal placements compared: %d; "
          "placements not found in the parsed table: %d; mismatches: %d" % (len(ldfs), unparsed_frames, checked, unparsed_sigs, bad))
    print("(the table text layout is irregular: a clean 'mismatches: 0' covers only the placements that were compared)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
