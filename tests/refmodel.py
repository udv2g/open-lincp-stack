# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Independent bit-level reference model of LIN signal packing (LIN 2.2A, 2.2.3 and 9.2.4.1).

A frame is a list of bits, bit 0 of byte 0 first (the order in which bits go on the wire); a signal's least
significant bit sits at its offset and its bits follow upward. Deliberately written with no shifts or masks
over whole bytes so it shares no technique with the generator or the emitted C.
"""


def pack(length, items):
    """items: iterable of (bit_offset, width, value) -> bytes of the frame. Bits no item covers are 1: recessive on the wire (LIN 2.2A 2.3.3, LP-5.7)."""
    bits = [1] * (8 * length)
    for offset, width, value in items:
        assert 0 <= value < (1 << width), (offset, width, value)
        for i in range(width):
            bits[offset + i] = 1 if (value >> i) & 1 else 0           # the covered bits take the value, 0 or 1
    out = []
    for byte in range(length):
        v = 0
        for k in range(8):
            if bits[8 * byte + k]:
                v += 2 ** k
        out.append(v)
    return bytes(out)


def unpack(data, offset, width):
    bits = []
    for byte in data:
        for k in range(8):
            bits.append((byte >> k) & 1)
    v = 0
    for i in range(width):
        if bits[offset + i]:
            v += 2 ** i
    return v
