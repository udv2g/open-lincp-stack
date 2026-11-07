# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Independent reference for the LIN-CP arithmetic.

Written from the public LIN 2.x rules and spec/model.md only. It was written WITHOUT reading tests/refmodel.py,
tests/test_pid.py or tests/test_packing.py, so that agreement with them is evidence and not copying. Standard library
only. Run it directly to check every test vector printed in spec/model.md and spec/lincp-profile.md:

    python3 -I tests/review/oracle.py
"""
from fractions import Fraction

T_BIT = Fraction(1, 19200)            # seconds at 19.2 kbit/s
MS = Fraction(1, 1000)


# ---- protected identifier and checksum -------------------------------------------------------------------------
def bit(v, i):
    return (v >> i) & 1


def parity_bits(fid):
    """(P0, P1) of a 6-bit frame id."""
    p0 = bit(fid, 0) ^ bit(fid, 1) ^ bit(fid, 2) ^ bit(fid, 4)
    p1 = 1 ^ (bit(fid, 1) ^ bit(fid, 3) ^ bit(fid, 4) ^ bit(fid, 5))
    return p0, p1


def pid(fid):
    assert 0 <= fid <= 63
    p0, p1 = parity_bits(fid)
    return fid | (p0 << 6) | (p1 << 7)


def checksum(data, extra=None):
    """Inverted 8-bit sum with end-around carry. extra = the PID for the enhanced checksum, None for classic."""
    total = 0 if extra is None else extra
    for b in data:
        total += b
        if total > 0xFF:
            total -= 0xFF           # add the carry back in
    return (~total) & 0xFF


def classic_ids():
    """Frame ids that use the classic checksum in the profile (LP-2.4: 60 and 61)."""
    return (60, 61)


def frame_checksum(fid, data):
    return checksum(data) if fid in classic_ids() else checksum(data, pid(fid))


# ---- time arithmetic (exact) -------------------------------------------------------------------------------------
def t_header_max():
    return Fraction(7, 5) * 34 * T_BIT


def t_response_max(n):
    return Fraction(7, 5) * 10 * (n + 1) * T_BIT


def t_frame_max(n):
    return t_header_max() + t_response_max(n)


def slot_valid(ticks, t_act, jitter, n):
    """LP-3.2: strictly greater."""
    return ticks * t_act > jitter + t_frame_max(n)


def min_slot_ticks(t_act, jitter, n):
    """Smallest whole number of ticks that satisfies the strict rule."""
    need = (jitter + t_frame_max(n)) / t_act
    k = int(need)                    # floor
    return k + 1                     # strictly greater: floor + 1 whether or not 'need' is an integer


def ticks_of(delay, t_decl):
    """n = delay / T_decl; None when it is not a whole number."""
    q = Fraction(delay) / Fraction(t_decl)
    return int(q) if q.denominator == 1 else None


def schedule_period(delays, t_decl, t_act):
    """Sum of n*T_act over the slots."""
    total = Fraction(0)
    for d in delays:
        n = ticks_of(d, t_decl)
        assert n is not None
        total += n * t_act
    return total


def mains_multiple(period):
    """J3068 8.5.1.2 as the spec reads it: period an integer multiple of a 50 Hz or a 60 Hz mains period."""
    period = Fraction(period)
    return (period / Fraction(1, 50)).denominator == 1 or (period / Fraction(1, 60)).denominator == 1


def max_cyclic_gap(starts, period):
    """Longest gap between consecutive starts of one frame in a cyclic schedule (wrap-around included)."""
    starts = sorted(starts)
    if len(starts) == 1:
        return period
    gaps = [starts[i + 1] - starts[i] for i in range(len(starts) - 1)]
    gaps.append(period - starts[-1] + starts[0])
    return max(gaps)


# ---- signal packing ----------------------------------------------------------------------------------------------
def put_scalar(buf, offset, size, value):
    """Write the LSB-first scalar into buf (a bytearray), touching only its own bits."""
    assert 1 <= size <= 16 and 0 <= value < (1 << size)
    for i in range(size):
        b = offset + i
        byte, bt = divmod(b, 8)
        if (value >> i) & 1:
            buf[byte] |= 1 << bt
        else:
            buf[byte] &= ~(1 << bt) & 0xFF


def get_scalar(buf, offset, size):
    v = 0
    for i in range(size):
        byte, bt = divmod(offset + i, 8)
        v |= ((buf[byte] >> bt) & 1) << i
    return v


def put_bytes(buf, offset, values):
    """Byte array: element i is data byte offset/8 + i (LP-5.6)."""
    assert offset % 8 == 0
    for i, v in enumerate(values):
        buf[offset // 8 + i] = v


def get_bytes(buf, offset, count):
    return list(buf[offset // 8: offset // 8 + count])


def pack(frame_len, entries):
    """entries: list of (offset, size_bits, value) where value is an int (scalar) or a list of ints (byte array)."""
    buf = bytearray(frame_len)
    for off, size, val in entries:
        if isinstance(val, (list, tuple)):
            put_bytes(buf, off, val)
        else:
            put_scalar(buf, off, size, val)
    return bytes(buf)


def pack_initial(frame_len, entries):
    """The initial content of a frame buffer (what a node transmits until a signal is written): the signals' initial values and
    every bit that no signal covers set to 1 (LIN 2.2A 2.3.3: unused bits are recessive; spec revision 4, RV-B-08)."""
    buf = bytearray(pack(frame_len, entries))
    covered = set()
    for off, size, _val in entries:
        covered.update(range(off, off + size))
    for b in range(8 * frame_len):
        if b not in covered:
            buf[b // 8] |= 1 << (b % 8)
    return bytes(buf)


def disjoint(entries):
    """True if no two (offset, size) ranges overlap."""
    spans = sorted((off, off + size) for off, size, _ in entries)
    return all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1))


# ---- self-check against every vector printed in the spec ---------------------------------------------------------
def _selfcheck():
    bad = []

    def eq(name, got, want):
        if got != want:
            bad.append("%s: got %r want %r" % (name, got, want))

    # model.md section 3: PID vectors
    for fid, want in {0x00: 0x80, 0x01: 0xC1, 0x02: 0x42, 0x03: 0x03, 0x0F: 0xCF, 0x10: 0x50, 0x3B: 0xFB, 0x3C: 0x3C,
                      0x3D: 0x7D, 0x3E: 0xFE, 0x3F: 0xBF}.items():
        eq("pid(0x%02X)" % fid, pid(fid), want)
    # checksum vectors
    d = [0x4A, 0x55, 0x93, 0xE5]
    eq("classic 4A 55 93 E5", checksum(d), 0xE6)
    eq("enhanced pid 3C", checksum(d, 0x3C), 0xAA)
    eq("enhanced pid CF", checksum(d, 0xCF), 0x17)
    eq("go-to-sleep checksum", frame_checksum(60, [0x00] + [0xFF] * 7), 0x00)
    eq("go-to-sleep PID", pid(60), 0x3C)
    # model.md section 2: table of T_Frame_Maximum and the smallest valid slot at 1 ms, jitter 0
    table = {1: (Fraction(393750, 100), 4), 2: (Fraction(466667, 100), 5), 3: (Fraction(539583, 100), 6),
             4: (Fraction(612500, 100), 7), 5: (Fraction(685417, 100), 7), 6: (Fraction(758333, 100), 8),
             7: (Fraction(831250, 100), 9), 8: (Fraction(904167, 100), 10)}
    for n, (us, slot) in table.items():
        got_us = t_frame_max(n) * 10 ** 6
        if abs(got_us - us) > Fraction(1, 100):                # the table is printed to 0.01 us
            eq("T_Frame_Maximum(%d) us" % n, float(got_us), float(us))
        eq("min slot N=%d at 1 ms" % n, min_slot_ticks(MS, 0, n), slot)
    # model.md boundary vector: T = 0.125 ms, jitter 0, N = 4: 49 invalid, 50 valid
    t = Fraction(125, 1000) * MS                 # 0.125 ms
    eq("boundary 49", slot_valid(49, t, 0, 4), False)
    eq("boundary 50", slot_valid(50, t, 0, 4), True)
    eq("T_Frame_Maximum(4) == 49 bases", t_frame_max(4) / t, 49)
    # legacy timing vector: T_decl = 1 ms, T_act = 1.0833 ms
    ta = Fraction("1.0833") * MS
    eq("legacy slot ticks of 10 ms", ticks_of(10 * MS, MS), 10)
    eq("legacy slot valid for N=8", slot_valid(10, ta, 0, 8), True)
    eq("legacy slot wire time (ms)", float(10 * ta / MS), 10.833)
    eq("go-to-sleep slot at 1 ms", min_slot_ticks(MS, 0, 8), 10)
    eq("go-to-sleep slot at 1.0833 ms", min_slot_ticks(ta, 0, 8), 9)
    eq("9 ticks at 1.0833 ms (ms)", round(float(9 * ta / MS), 2), 9.75)
    eq("Op 52 ms at 1.0833 (ms)", round(float(52 * ta / MS), 2), 56.33)
    # profile numbers
    eq("T_Bit us", round(float(T_BIT * 10 ** 6), 3), 52.083)
    eq("mains: 20 ms", mains_multiple(20 * MS), True)
    eq("mains: 1/60 s", mains_multiple(Fraction(1, 60)), True)
    eq("mains: 52 ms", mains_multiple(52 * MS), False)
    eq("mains: 56.3316 ms", mains_multiple(52 * ta), False)
    eq("gap rule threshold 1000/9 ms", float(Fraction(1000, 9)), 111.11111111111111)
    # packing sanity
    eq("pack 3 bits at 6 crossing bytes", pack(2, [(6, 3, 0b101)]), bytes([0x40, 0x01]))
    eq("pack 16 bits at 4", pack(3, [(4, 16, 0xABCD)]), bytes([0xD0, 0xBC, 0x0A]))
    eq("pack byte array", pack(4, [(8, 16, [1, 2])]), bytes([0, 1, 2, 0]))
    eq("initial frame content, unused bits recessive", pack_initial(2, [(0, 4, 5)]), bytes([0xF5, 0xFF]))
    eq("initial content, a signal across bytes", pack_initial(2, [(4, 8, 0x00)]), bytes([0x0F, 0xF0]))
    return bad


if __name__ == "__main__":
    import sys
    problems = _selfcheck()
    for p in problems:
        print("MISMATCH", p)
    print("oracle self-check against spec vectors: %s" % ("FAILED (%d)" % len(problems) if problems else "all vectors agree"))
    sys.exit(1 if problems else 0)
