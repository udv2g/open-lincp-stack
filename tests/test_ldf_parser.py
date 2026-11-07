# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""LDF-subset parser: the fixture parses, and every construct outside the profile is rejected with file:line."""
import unittest
from fractions import Fraction

import support
from support import BUS_LDF, read, line_of
from lingen.diag import GenError, UnsupportedError
from lingen.ldf import parse_ldf_text

PREFIX = "unsupported (outside the LIN-CP profile): "
BASE = read(BUS_LDF)


def parse(text, name="case.ldf"):
    return parse_ldf_text(text.encode("utf-8"), name)


def insert_before(text, needle, block):
    """Insert block (own lines) before the first line containing needle; return (text, line of block start)."""
    n = line_of(text, needle)
    lines = text.split("\n")
    lines[n - 1:n - 1] = block.split("\n")
    return "\n".join(lines), n


class ParseFixture(unittest.TestCase):
    def test_fixture_structure(self):
        ldf = parse(BASE)
        self.assertEqual(ldf.protocol_version, "2.1")
        self.assertEqual(ldf.speed_kbps, Fraction(192, 10))
        self.assertEqual(ldf.nodes.master, "Cmdr")
        self.assertEqual(ldf.nodes.time_base_ms, 2)
        self.assertEqual(ldf.nodes.jitter_ms, Fraction(1, 10))
        self.assertEqual(ldf.nodes.slaves, ["Resp", "Spare"])
        self.assertEqual(len(ldf.signals), 11)
        self.assertEqual(len(ldf.frames), 6)
        self.assertEqual([s.name for s in ldf.schedules], ["Normal", "Fast"])
        blob = [s for s in ldf.signals if s.name == "CmdBlob"][0]
        self.assertTrue(blob.is_array)
        self.assertEqual(blob.init, [1, 2, 3])
        self.assertEqual(blob.size, 24)
        self.assertFalse([s for s in ldf.signals if s.name == "CmdWord"][0].is_array)
        resp = [a for a in ldf.node_attrs if a.node == "Resp"][0]
        self.assertEqual(resp.response_error, "RespError")
        self.assertEqual(ldf.schedules[0].slots[3].delay_ms, 12)

    def test_accepted_and_ignored_sections(self):
        ldf = parse(BASE)
        self.assertEqual(ldf.skipped_sections, ["Diagnostic_signals", "Diagnostic_frames", "Signal_encoding_types",
                                                "Signal_representation"])

    def test_protocol_2_2_and_comments_and_numbers(self):
        text = BASE.replace('"2.1"', '"2.2"').replace("LIN_speed = 19.2 kbps;", "LIN_speed = 19.2 kbps; // comment\n/* block\n comment */")
        ldf = parse(text)
        self.assertEqual(ldf.protocol_version, "2.2")
        # hex and decimal, real numbers
        self.assertEqual([s for s in ldf.signals if s.name == "CmdByte"][0].init, 0xA5)

    def test_line_numbers_survive_comments(self):
        text = BASE.replace("Signals {", "/* two\nline\ncomment */ Signals {", 1)
        ldf = parse(text)
        sig = [s for s in ldf.signals if s.name == "CmdFlag"][0]
        self.assertEqual(sig.line, line_of(text, "CmdFlag:    1"))

    def test_syntax_errors_name_file_and_line(self):
        text = BASE.replace("CmdNibble:  4,  5,      Cmdr, Resp;", "CmdNibble:  4  5,      Cmdr, Resp;")
        with self.assertRaises(GenError) as cm:
            parse(text, "x.ldf")
        self.assertEqual(cm.exception.file, "x.ldf")
        self.assertEqual(cm.exception.line, line_of(text, "CmdNibble:  4  5"))
        self.assertNotIsInstance(cm.exception, UnsupportedError)
        self.assertRegex(str(cm.exception), r"^x\.ldf:\d+: expected ','")

    def test_unterminated_comment(self):
        with self.assertRaises(GenError) as cm:
            parse(BASE + "\n/* never closed", "y.ldf")
        self.assertIn("unterminated comment", str(cm.exception))

    def test_unknown_top_level_keyword(self):
        text = BASE + "\nFrobnicate { }\n"
        with self.assertRaises(GenError) as cm:
            parse(text)
        self.assertEqual(cm.exception.line, line_of(text, "Frobnicate"))
        self.assertNotIsInstance(cm.exception, UnsupportedError)


class RejectOutsideProfile(unittest.TestCase):
    def check(self, text, line, construct, name="case.ldf"):
        with self.assertRaises(UnsupportedError) as cm:
            parse(text, name)
        self.assertEqual(str(cm.exception), "%s:%d: %s%s" % (name, line, PREFIX, construct))
        self.assertEqual(cm.exception.line, line)

    def test_sporadic_frames(self):
        text, n = insert_before(BASE, "Diagnostic_frames {", "Sporadic_frames {\n  Spor: CmdA, CmdC;\n}")
        self.check(text, n, "sporadic frames (Sporadic_frames)")

    def test_event_triggered_frames(self):
        text, n = insert_before(BASE, "Diagnostic_frames {",
                                "Event_triggered_frames {\n  Evt: Fast, 3, RespA;\n}")
        self.check(text, n, "event-triggered frames (Event_triggered_frames)")

    def test_node_composition(self):
        text, n = insert_before(BASE, "Signals {", "Node_composition {\n  configuration cfg { }\n}")
        self.check(text, n, "node composition (Node_composition)")

    def test_signal_groups(self):
        text, n = insert_before(BASE, "Signal_encoding_types {", "Signal_groups {\n  Grp: 8 { CmdByte, 0; }\n}")
        self.check(text, n, "signal groups (Signal_groups)")

    def test_channel_name(self):
        text = BASE.replace("Nodes {", 'Channel_name = "net1";\n\nNodes {', 1)
        self.check(text, line_of(text, "Channel_name"), "Channel_name postfix (Channel_name)")

    def test_schedule_commands(self):
        commands = {
            "MasterReq": "MasterReq",
            "SlaveResp": "SlaveResp",
            "AssignNAD": "AssignNAD { Resp }",
            "ConditionalChangeNAD": "ConditionalChangeNAD { 0x7F, 0x06, 1, 0xFF, 0, 0x01 }",
            "DataDump": "DataDump { Resp, 1, 2, 3, 4, 5 }",
            "SaveConfiguration": "SaveConfiguration { Resp }",
            "AssignFrameIdRange": "AssignFrameIdRange { Resp, 0 }",
            "FreeFormat": "FreeFormat { 1, 2, 3, 4, 5, 6, 7, 8 }",
            "AssignFrameId": "AssignFrameId { Resp, RespA }",
        }
        for name, command in commands.items():
            with self.subTest(command=name):
                text = BASE.replace("  Fast {\n    CmdA delay 10 ms;\n    RespA delay 10 ms;",
                                    "  Fast {\n    CmdA delay 10 ms;\n    %s delay 10 ms;" % command)
                self.assertIn(command, text)
                self.check(text, line_of(text, command + " delay"), "schedule command " + name)

    def test_diagnostic_boilerplate_is_only_accepted_when_unscheduled(self):
        # present and unscheduled: fine (the fixture has both); scheduled: rejected as a schedule command
        parse(BASE)
        text = BASE.replace("    CmdC delay 10 ms;\n  }\n  Fast", "    CmdC delay 10 ms;\n    MasterReq delay 10 ms;\n  }\n  Fast")
        self.check(text, line_of(text, "MasterReq delay"), "schedule command MasterReq")

    def test_speed(self):
        text = BASE.replace("19.2 kbps", "20 kbps")
        self.check(text, line_of(text, "LIN_speed"), "LIN_speed 20 kbps (accepted: 19.2 kbps)")

    def test_protocol_version(self):
        for version in ("2.0", "1.3", "3.0"):
            with self.subTest(version=version):
                text = BASE.replace('LIN_protocol_version = "2.1"', 'LIN_protocol_version = "%s"' % version)
                self.check(text, line_of(text, "LIN_protocol_version"),
                           'LIN_protocol_version "%s" (accepted: "2.1", "2.2")' % version)

    def test_language_version(self):
        text = BASE.replace('LIN_language_version = "2.1"', 'LIN_language_version = "2.0"')
        self.check(text, line_of(text, "LIN_language_version"), 'LIN_language_version "2.0" (accepted: "2.1", "2.2")')

    def test_error_names_the_given_file(self):
        text, n = insert_before(BASE, "Signals {", "Node_composition {\n}")
        self.check(text, n, "node composition (Node_composition)", name="some/dir/j3068.ldf")


if __name__ == "__main__":
    unittest.main()
