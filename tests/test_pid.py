# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""T:frame_pid_table: frame ID -> protected ID with parity, against the 64 values of LIN 2.2A table 2.8.2 ("valid frame identifiers", checked by hand)."""
import unittest

import support  # noqa: F401
from lingen.model import compute_pid, frame_max_time_ms

# PID byte for frame IDs 0..63, as listed in the standard's "table of valid frame identifiers" (section 2.8.2).
STANDARD_PID = [
    0x80, 0xC1, 0x42, 0x03, 0xC4, 0x85, 0x06, 0x47, 0x08, 0x49, 0xCA, 0x8B, 0x4C, 0x0D, 0x8E, 0xCF,
    0x50, 0x11, 0x92, 0xD3, 0x14, 0x55, 0xD6, 0x97, 0xD8, 0x99, 0x1A, 0x5B, 0x9C, 0xDD, 0x5E, 0x1F,
    0x20, 0x61, 0xE2, 0xA3, 0x64, 0x25, 0xA6, 0xE7, 0xA8, 0xE9, 0x6A, 0x2B, 0xEC, 0xAD, 0x2E, 0x6F,
    0xF0, 0xB1, 0x32, 0x73, 0xB4, 0xF5, 0x76, 0x37, 0x78, 0x39, 0xBA, 0xFB, 0x3C, 0x7D, 0xFE, 0xBF,
]


class PidTable(unittest.TestCase):
    def test_all_64_ids(self):
        for fid, pid in enumerate(STANDARD_PID):
            with self.subTest(id=fid):
                self.assertEqual(compute_pid(fid), pid)

    def test_parity_properties(self):
        for fid in range(64):
            pid = compute_pid(fid)
            self.assertEqual(pid & 0x3F, fid)
            p0 = bin(fid & 0b010111).count("1") & 1          # ID0 ^ ID1 ^ ID2 ^ ID4
            p1 = 1 - (bin(fid & 0b111010).count("1") & 1)    # ~(ID1 ^ ID3 ^ ID4 ^ ID5)
            self.assertEqual(pid >> 6, p0 | (p1 << 1))

    def test_go_to_sleep_and_slave_response_ids(self):
        self.assertEqual(compute_pid(0x3C), 0x3C)
        self.assertEqual(compute_pid(0x3D), 0x7D)    # the value the upstream 2.1.0 fix is about

    def test_frame_time_bound(self):
        # 1.4 * (34 + 10*(8+1)) bit times at 19200 bit/s
        self.assertAlmostEqual(float(frame_max_time_ms(8)), 1.4 * 124 / 19.2, places=9)


if __name__ == "__main__":
    unittest.main()
