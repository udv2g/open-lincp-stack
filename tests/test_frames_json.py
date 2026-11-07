# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""frames.json against hand-checked tables for tests/fixtures/bus.ldf (dual config), and per-interface independence."""
import json
import os
import unittest

import support
from support import BUS_LDF, DUAL_TOML, SINGLE_TOML, TempDir, generate_into, read, with_signal_flags, write
from test_pid import STANDARD_PID

# name, id, pid, length, publisher, subscribers, response, handle, buffer_offset, flag_offset, flag_count
LI0_FRAMES = [
    ("CmdA", 1, 0xC1, 8, "Cmdr", ["Resp", "Spare"], "PUB", 0, 0, 0, 0),
    ("CmdB", 2, 0x42, 3, "Cmdr", ["Resp"], "PUB", 1, 8, 0, 0),
    ("RespA", 16, 0x50, 8, "Resp", ["Cmdr"], "SUB", 2, 11, 0, 5),
    ("RespB", 17, 0x11, 2, "Resp", ["Cmdr"], "SUB", 3, 19, 5, 2),
    ("SpareA", 40, 0xA8, 1, "Spare", ["Cmdr"], "SUB", 4, 21, 7, 1),
    ("CmdC", 59, 0xFB, 4, "Cmdr", ["Resp", "Spare"], "PUB", 5, 22, 0, 0),
]
LI1_FRAMES = [
    ("CmdA", 1, 0xC1, 8, "Cmdr", ["Resp", "Spare"], "SUB", 7, 26, 8, 4),
    ("CmdB", 2, 0x42, 3, "Cmdr", ["Resp"], "SUB", 8, 34, 12, 1),
    ("RespA", 16, 0x50, 8, "Resp", ["Cmdr"], "PUB", 9, 37, 0, 0),
    ("RespB", 17, 0x11, 2, "Resp", ["Cmdr"], "PUB", 10, 45, 0, 0),
    ("CmdC", 59, 0xFB, 4, "Cmdr", ["Resp", "Spare"], "SUB", 11, 47, 13, 1),
]
# RespA on LI0: signal, bit offset, byte, bit in byte, width, flag index
RESPA_SIGNALS = [("RespFlag", 0, 0, 0, 1, 0), ("RespError", 1, 0, 1, 1, 1), ("RespCount", 6, 0, 6, 12, 2),
                 ("RespWord", 24, 3, 0, 16, 3), ("RespMirror", 40, 5, 0, 8, 4)]


def frame_row(fr):
    return (fr["name"], fr["id"], fr["pid"], fr["length"], fr["publisher"], fr["subscribers"], fr["response"],
            fr["handle"], fr["buffer_offset"], fr["flag_offset"], fr["flag_count"])


def load(ldf, toml):
    with TempDir() as d:
        generate_into(ldf, toml, d)
        return json.loads(read(os.path.join(d, "frames.json")))


def load_flags(toml_path, mode="subscribed"):
    with TempDir() as d:
        return load(BUS_LDF, write(d, "f.toml", with_signal_flags(read(toml_path), mode)))


class FramesJson(unittest.TestCase):
    """The layout with signal flags on ("subscribed", an extension); the default has none (test_no_flags_by_default)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = load_flags(DUAL_TOML)

    def test_no_flags_by_default(self):
        doc = load(BUS_LDF, DUAL_TOML)
        for itf in doc["interfaces"]:
            for fr in itf["frames"]:
                self.assertIn(fr.get("flag_count"), (0, None))      # the go-to-sleep entry has no flag fields
                self.assertEqual(fr["flag_offset"] or 0, 0)
                self.assertTrue(all(s["flag_index"] is None for s in fr["signals"]))
        # the frame buffer layout does not depend on flags
        self.assertEqual([f["buffer_offset"] for f in doc["interfaces"][0]["frames"]],
                         [f["buffer_offset"] for f in self.doc["interfaces"][0]["frames"]])

    def test_header(self):
        self.assertTrue(self.doc["generator"].startswith("lin-tools "))
        self.assertEqual(len(self.doc["inputs_sha256"]), 64)
        self.assertEqual([i["name"] for i in self.doc["interfaces"]], ["LI0", "LI1"])

    def test_li0_frames(self):
        li0 = self.doc["interfaces"][0]
        self.assertEqual((li0["node"], li0["role"], li0["hardware_instance"], li0["time_base_us"]),
                         ("Cmdr", "commander", 0, 2000))
        rows = [frame_row(f) for f in li0["frames"] if not f["diagnostic"]]
        self.assertEqual(rows, LI0_FRAMES)
        diag = [f for f in li0["frames"] if f["diagnostic"]][0]
        self.assertEqual((diag["id"], diag["pid"], diag["handle"], diag["response"]), (60, 0x3C, 6, "PUB"))

    def test_li1_frames(self):
        li1 = self.doc["interfaces"][1]
        self.assertEqual((li1["node"], li1["role"], li1["hardware_instance"], li1["time_base_us"]),
                         ("Resp", "responder", 2, None))
        rows = [frame_row(f) for f in li1["frames"] if not f["diagnostic"]]
        self.assertEqual(rows, LI1_FRAMES)
        diag = [f for f in li1["frames"] if f["diagnostic"]][0]
        self.assertEqual((diag["id"], diag["handle"], diag["response"]), (60, 12, "SUB"))
        self.assertEqual(li1["frame_start"], 7)

    def test_every_pid_is_the_standards_pid(self):
        for itf in self.doc["interfaces"]:
            for fr in itf["frames"]:
                self.assertEqual(fr["pid"], STANDARD_PID[fr["id"]], "%s %s" % (itf["name"], fr["name"]))

    def test_signal_positions(self):
        resp_a = [f for f in self.doc["interfaces"][0]["frames"] if f["name"] == "RespA"][0]
        got = [(s["name"], s["bit_offset"], s["byte"], s["bit"], s["width"], s["flag_index"]) for s in resp_a["signals"]]
        self.assertEqual(got, RESPA_SIGNALS)
        self.assertEqual([s["buffer_offset"] for s in resp_a["signals"]], [11, 11, 11, 14, 16])
        cmd_b = [f for f in self.doc["interfaces"][0]["frames"] if f["name"] == "CmdB"][0]
        self.assertEqual(cmd_b["signals"][0]["kind"], "array")
        self.assertEqual(cmd_b["signals"][0]["width"], 24)
        # published frame on the commander: signals are accessible, but have no flag in 'subscribed' mode
        cmd_a = [f for f in self.doc["interfaces"][0]["frames"] if f["name"] == "CmdA"][0]
        self.assertTrue(all(s["accessible"] and s["flag_index"] is None for s in cmd_a["signals"]))
        # the responder reaches only what it subscribes to or publishes: Spare's frame is not in its table
        names = [f["name"] for f in self.doc["interfaces"][1]["frames"]]
        self.assertNotIn("SpareA", names)

    def test_schedules(self):
        li0 = self.doc["interfaces"][0]
        got = {s["name"]: s for s in li0["schedules"]}
        self.assertEqual([(s["name"], s["handle"], s["kind"]) for s in li0["schedules"]],
                         [("LIN_NULL_SCHEDULE", 0, "NULL"), ("GOTO_SLEEP_SCHEDULE", 1, "GOTO_SLEEP"),
                          ("Fast", 2, "NORM"), ("Normal", 3, "NORM")])
        self.assertEqual([(s["id"], s["ticks"]) for s in got["Normal"]["slots"]],
                         [(1, 5), (16, 5), (2, 5), (40, 6), (17, 5), (59, 5)])
        self.assertEqual([s["delay_ms"] for s in got["Normal"]["slots"]], [10, 10, 10, 12, 10, 10])
        self.assertEqual([(s["id"], s["ticks"]) for s in got["GOTO_SLEEP_SCHEDULE"]["slots"]], [(60, 5)])
        self.assertEqual(self.doc["interfaces"][1]["schedules"], [])

    def test_interface_ranges_are_independent(self):
        # LI0 alone (same hardware instance 0) has exactly the same frame, buffer and flag layout as LI0 in the dual build
        with TempDir() as d:
            toml = write(d, "single0.toml", with_signal_flags(
                '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n', "subscribed"))
            single = load(BUS_LDF, toml)["interfaces"][0]
        self.assertEqual(single, self.doc["interfaces"][0])


if __name__ == "__main__":
    unittest.main()
