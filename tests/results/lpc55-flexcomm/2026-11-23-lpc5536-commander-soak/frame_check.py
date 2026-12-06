# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Checks the commander's console of a soak against its go/no-go counters, line by line.

Usage: python3 -I frame_check.py soak_console.log > frame-check.log
Every `B t=...` line after the last banner (the line that starts with `boot:`) is read. A line fails if any of the twelve engine error counters,
`mrg`, `lost`, the HAL's `late`, `txdrop`, `wd` or `backstop`, `bwaitmiss` or `clkfail` is not 0. Ticks must advance by 1900 to 2100 a second
(the tick count is printed modulo 65536). The last line's headers, frames received and sent, and the schedule sequence are printed.
Exit status 0 only if every line passes and at least 590 lines were read.
"""
import re
import sys

ERR = ["fe", "ovr", "nf", "csum", "rdbk", "berr", "hdr", "shrt", "orph", "evdrop", "stale", "cmddrop"]
HAL = ["late", "chr", "txdrop", "wd", "backstop", "drain"]


def parse(line):
    d = dict(re.findall(r"\b([a-z_]+)=(-?\d+|[A-Za-z]+)(?=\s|$)", line))
    m = re.search(r"err\[[^\]]*\]=([\d,]+)", line)
    for k, x in zip(ERR, m.group(1).split(",")):
        d["err_" + k] = x
    m = re.search(r"hal\[[^\]]*\]=([\d,]+)", line)
    for k, x in zip(HAL, m.group(1).split(",")):
        d["hal_" + k] = x
    return d


def main(path):
    lines = open(path, errors="replace").read().splitlines()
    last_boot = max((i for i, l in enumerate(lines) if l.startswith("boot:")), default=-1)
    rows = [l for l in lines[last_boot + 1:] if l.startswith("B t=")]
    bad, prev, scheds = [], None, []
    zero = ["err_" + k for k in ERR] + ["mrg", "lost", "hal_late", "hal_txdrop", "hal_wd", "hal_backstop", "bwaitmiss", "clkfail"]
    maxima = {"bwaitmax": 0, "dec": 0}
    for l in rows:
        d = parse(l)
        for k in zero:
            if d.get(k, "0") != "0":
                bad.append("t=%s %s=%s" % (d.get("t"), k, d.get(k)))
        if prev is not None:
            dt = int(d["t"]) - int(prev["t"])
            dtick = (int(d["tick"]) - int(prev["tick"])) % 65536
            if dt == 1 and not 1900 <= dtick <= 2100:
                bad.append("t=%s tick advanced %d" % (d["t"], dtick))
        if not scheds or scheds[-1] != d.get("sch"):
            scheds.append(d.get("sch"))
        for k in maxima:
            if k in d and d[k].lstrip("-").isdigit():
                maxima[k] = max(maxima[k], int(d[k]))
        prev = d
    print("lines after the banner: %d (t=%s to t=%s)" % (len(rows), parse(rows[0])["t"] if rows else "-", prev["t"] if prev else "-"))
    if prev:
        print("last line: headers (brk) %s, frames received %s, sent %s" % (prev.get("brk"), prev.get("rx"), prev.get("tx")))
    print("schedule sequence (changes): %s%s" % (" ".join(scheds[:12]), " ..." if len(scheds) > 12 else ""))
    print("maxima: %s" % ", ".join("%s %d" % kv for kv in maxima.items()))
    print("failures: %d" % len(bad))
    for b in bad[:40]:
        print("  " + b)
    return 0 if not bad and len(rows) >= 590 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
