# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Break, delimiter and sync timing of the commander's headers from captures of the pilot wire (CP) saved by the bench scope's capture tool.

Usage: python3 -I break_timing.py BASE [BASE ...] > break-timing.log
BASE is the path without suffix: BASE.json and BASE.CH1.i16.gz (native little-endian int16, as the bench scope's capture tool writes them).

Per capture, the recessive and dominant levels are the medians of the samples above and below the midpoint of the 1st and 99th percentiles.
Two thresholds are used: 6.0 V and 40 % of the recessive level (the low-phase reference of the conformance test's break measurement, taken on CP).
Each comparison has a hysteresis of +-0.5 V around its threshold, so that ringing near a threshold does not make extra edges.
A break is a dominant run longer than 500 us. Its delimiter is the recessive run that follows, up to the start bit of the sync field.
The bit time is taken from the sync field: (5th falling edge - 1st falling edge) / 8, at 6.0 V. Bit times are given against 1/19200 s = 52.083 us.
"""
import array
import gzip
import json
import statistics
import sys

BIT = 1 / 19200.0


def load(base):
    c = json.load(open(base + ".json"))["channels"]["CH1"]
    a = array.array("h")
    a.frombytes(gzip.open(base + ".CH1.i16.gz", "rb").read())
    v = [(x - c["YOFF"]) * c["YMULT"] + c["YZERO"] for x in a]
    return v, c["XINCR"]


def runs(v, th, h=0.5):
    """dominant runs (start, end) with hysteresis: enter below th-h, leave above th+h; the edge time is the last crossing of th."""
    out, s, low, last = [], None, False, 0
    for i, x in enumerate(v):
        if (x < th) != (v[i - 1] < th if i else x < th):
            last = i
        if not low and x < th - h:
            low, s = True, last
        elif low and x > th + h:
            low = False
            out.append((s, last))
    return out


def main(bases):
    allb6, allb40, alld, alld40, allbit = [], [], [], [], []
    for base in bases:
        v, dt = load(base)
        srt = sorted(v)
        lo, hi = srt[len(srt) // 100], srt[-len(srt) // 100]
        mid = (lo + hi) / 2
        rec = statistics.median([x for x in v if x > mid])
        dom = statistics.median([x for x in v if x < mid])
        th40 = 0.4 * rec
        print("%s: %d samples, dt %.0f ns, recessive %.2f V, dominant %.2f V, thresholds 6.00 V and %.2f V" % (base, len(v), dt * 1e9, rec, dom, th40))
        r6 = runs(v, 6.0)
        r40 = runs(v, th40)
        for k, (s, e) in enumerate(r6):
            if (e - s) * dt <= 500e-6 or s == 0 or k + 1 >= len(r6):
                continue
            b6 = (e - s) * dt
            # same break at 40 %: the run in r40 that overlaps it
            b40, d40 = None, None
            for j2, (s2, e2) in enumerate(r40):
                if s2 <= e and e2 >= s and (e2 - s2) * dt > 400e-6:
                    b40 = (e2 - s2) * dt
                    if j2 + 1 < len(r40):
                        d40 = (r40[j2 + 1][0] - e2) * dt
                    break
            # delimiter: from the break's end to the next falling edge (the sync start bit)
            ns = r6[k + 1][0]
            delim = (ns - e) * dt
            # sync field: the next five falling edges (start bit and bits 1, 3, 5, 7 of 0x55)
            fe = [r6[k + j][0] for j in range(1, 6) if k + j < len(r6)]
            if len(fe) < 5:
                continue
            bit = (fe[4] - fe[0]) * dt / 8
            t0 = s * dt + json.load(open(base + ".json"))["channels"]["CH1"]["XZERO"]
            print("  header at %+9.6f s: break %.1f us = %.2f bits (6 V), %s (40 %%); delimiter %.1f us = %.2f bits (6 V), %s (40 %%); sync bit %.3f us (%+.2f %%)" % (
                t0, b6 * 1e6, b6 / BIT, ("%.1f us = %.2f bits" % (b40 * 1e6, b40 / BIT)) if b40 else "n/a",
                delim * 1e6, delim / BIT, ("%.1f us = %.2f bits" % (d40 * 1e6, d40 / BIT)) if d40 else "n/a", bit * 1e6, (bit / BIT - 1) * 100))
            if d40:
                alld40.append(d40)
            allb6.append(b6)
            alld.append(delim)
            allbit.append(bit)
            if b40:
                allb40.append(b40)
    if not allb6:
        print("no header found")
        return 1
    f = lambda xs, u=1e6: "min %.1f, median %.1f, max %.1f us" % (min(xs) * u, statistics.median(xs) * u, max(xs) * u)
    print("summary over %d headers in %d captures:" % (len(allb6), len(bases)))
    print("  break at 6 V:   %s (%.2f to %.2f bit times)" % (f(allb6), min(allb6) / BIT, max(allb6) / BIT))
    if allb40:
        print("  break at 40 %%: %s (%.2f to %.2f bit times)" % (f(allb40), min(allb40) / BIT, max(allb40) / BIT))
    print("  delimiter at 6 V:  %s (%.2f to %.2f bit times)" % (f(alld), min(alld) / BIT, max(alld) / BIT))
    if alld40:
        print("  delimiter at 40 %%: %s (%.2f to %.2f bit times)" % (f(alld40), min(alld40) / BIT, max(alld40) / BIT))
    print("  sync bit time:  min %.3f, median %.3f, max %.3f us (nominal 52.083)" % (min(allbit) * 1e6, statistics.median(allbit) * 1e6, max(allbit) * 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
