#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Decode a passive LIN capture and count what it holds.

    python3 -I decode_capture.py RAW.log [--len N] [--frame ID:LEN ...] [--payloads] [--gaps SECONDS] [--stray]

RAW.log (or RAW.log.gz) holds one line per chunk of bytes the monitor saw: `seconds hexbytes` (the seconds are the monitor's clock, here modulo 1000). A break shows up as the
byte 0x00 (a framing error), followed by the sync byte 0x55 and the protected identifier. The decoder is written from LIN 2.2A alone: the parity bits of the
protected identifier, the classic checksum for the diagnostic ids 60 to 63 and the enhanced checksum (over the PID and the data) for every other id. It reads the
bytes as one stream, finds every 00 55 followed by a PID with good parity, takes the data length of the frame (--len, default 8: every frame of the LIN
communication of SAE J3068 has 8 data bytes; --frame ID:LEN overrides it for one id), and judges what follows: a good response, a response with a wrong checksum,
or no response (the next bytes are the next break and sync). Bytes that belong to no frame are counted as stray. Output: the totals, the count per id and the
largest gap between two successive lines of the log (a silent bus shows up as a gap).

--payloads also lists, per id, how many distinct 8-byte payloads were seen and the most frequent ones. --gaps S lists every gap of S seconds or more between
two successive lines of the log (a bus that went quiet: a go-to-sleep command followed by silence). --stray lists the bytes that belong to no frame, with the
time of the log line they were in (a wake-up pulse is one such byte, 0x80).
Exit status 0 if there is no bad checksum, no bad parity and no frame without a response; 1 otherwise; 2 on a usage or input error.
"""
import gzip
import re
import sys
from collections import Counter


def parity_ok(pid):
    fid = pid & 0x3F
    b = lambda i: (fid >> i) & 1
    p0 = b(0) ^ b(1) ^ b(2) ^ b(4)
    p1 = 1 ^ (b(1) ^ b(3) ^ b(4) ^ b(5))
    return ((pid >> 6) & 1) == p0 and ((pid >> 7) & 1) == p1


def checksum(data, pid=None):
    """LIN checksum: the inverted sum with carry of the data bytes, plus the PID for the enhanced checksum (pid not None)."""
    s = 0 if pid is None else pid
    for d in data:
        s += d
        if s > 255:
            s -= 255
    return (~s) & 0xFF


def read_stream(path):
    """The byte stream, the time of the log line of every chunk as (offset of its first byte, seconds), and every gap between successive lines as
    (gap, time of the line before it). The monitor's clock wraps at 1000 s, which is allowed for in the gaps."""
    stream = bytearray()
    lines = []
    gaps = []
    last = None
    opener = (lambda p: gzip.open(p, "rt", errors="replace")) if path.endswith(".gz") else (lambda p: open(p, errors="replace"))
    with opener(path) as fh:
        for line in fh:
            m = re.match(r"\s*([\d.]+)\s+([0-9a-fA-F]+)\s*$", line)
            if not m or len(m.group(2)) % 2:
                continue
            t = float(m.group(1))
            if last is not None:
                gap = t - last
                if gap < 0:
                    gap += 1000.0
                gaps.append((gap, last))
            last = t
            lines.append((len(stream), t))
            stream += bytes.fromhex(m.group(2))
    return stream, lines, gaps


def decode(stream, default_len, lengths):
    good, bad, noresp, badparity = Counter(), Counter(), Counter(), 0
    payloads = {}
    stray = []
    i = 0
    n = len(stream)
    while i < n:
        if stream[i] == 0x00 and i + 2 < n and stream[i + 1] == 0x55:
            pid = stream[i + 2]
            if not parity_ok(pid):
                badparity += 1
                i += 1
                continue
            fid = pid & 0x3F
            ln = lengths.get(fid, default_len)
            j = i + 3
            if j + ln + 1 <= n:
                data = bytes(stream[j:j + ln])
                if checksum(data, None if fid >= 60 else pid) == stream[j + ln]:
                    good[fid] += 1
                    payloads.setdefault(fid, Counter())[data] += 1
                    i = j + ln + 1
                    continue
            if j >= n or (j + 1 < n and stream[j] == 0x00 and stream[j + 1] == 0x55):
                noresp[fid] += 1                      # the next bytes are the next break and sync: nobody answered
                i = j
                continue
            bad[fid] += 1
            i = j
            continue
        stray.append(i)
        i += 1
    return good, bad, noresp, badparity, stray, payloads


def main(argv):
    args = argv[1:]
    if not args or args[0].startswith("-"):
        print(__doc__)
        return 2
    path = args.pop(0)
    default_len, lengths, show, min_gap, show_stray = 8, {}, False, None, False
    while args:
        a = args.pop(0)
        if a == "--len" and args:
            default_len = int(args.pop(0))
        elif a == "--frame" and args:
            fid, ln = args.pop(0).split(":")
            lengths[int(fid, 0)] = int(ln)
        elif a == "--payloads":
            show = True
        elif a == "--gaps" and args:
            min_gap = float(args.pop(0))
        elif a == "--stray":
            show_stray = True
        else:
            print(__doc__)
            return 2
    try:
        stream, lines, gaps = read_stream(path)
    except OSError as e:
        print("cannot read %s: %s" % (path, e), file=sys.stderr)
        return 2
    good, bad, noresp, badparity, stray, payloads = decode(stream, default_len, lengths)
    print("%s: %d bytes" % (path, len(stream)))
    print("frames with a good checksum: %d; BAD CHECKSUM: %d; no response: %d; bad PID parity: %d; stray bytes: %d"
          % (sum(good.values()), sum(bad.values()), sum(noresp.values()), badparity, len(stray)))
    print("per id: " + ", ".join("%d x%d" % (k, good[k]) for k in sorted(good)))
    print("largest gap between two lines of the log: %.3f s (after t=%.3f)" % (max(gaps) if gaps else (0.0, 0.0)))
    if min_gap is not None:
        for gap, at in gaps:
            if gap >= min_gap:
                print("gap of %.3f s after t=%.3f" % (gap, at))
    if show_stray:
        import bisect
        starts = [o for o, _ in lines]
        for off in stray:
            k = bisect.bisect_right(starts, off) - 1
            print("stray byte 0x%02x in the line at t=%.3f" % (stream[off], lines[k][1]))
    if show:
        for fid in sorted(payloads):
            c = payloads[fid]
            print("id %d: %d distinct payloads; most frequent: %s" % (fid, len(c), ", ".join("%s x%d" % (d.hex(), k) for d, k in c.most_common(3))))
    return 0 if not (sum(bad.values()) or badparity or sum(noresp.values())) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
