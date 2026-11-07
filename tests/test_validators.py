# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Validators and configuration errors: each names the file and the line of the offending text."""
import os
import unittest

import support
from support import BUS_LDF, DUAL_TOML, SINGLE_TOML, TempDir, generate_into, line_of, read, write
from lingen.diag import GenError
from lingen.generate import generate

BASE = read(BUS_LDF)
DUAL = read(DUAL_TOML)


def run_case(ldf_text=None, toml_text=None):
    """Generate from (possibly modified) fixture text; return the GenError raised, or None."""
    with TempDir() as d:
        ldf = write(d, "bus.ldf", ldf_text if ldf_text is not None else BASE)
        cfg = write(d, "gen.toml", toml_text if toml_text is not None else DUAL)
        try:
            generate([ldf], cfg, os.path.join(d, "out"))
        except GenError as exc:
            return exc
    return None


class LdfValidators(unittest.TestCase):
    def expect(self, text, needle, message, nth=1):
        exc = run_case(ldf_text=text)
        self.assertIsNotNone(exc, "no error for: " + message)
        self.assertEqual(exc.file, os.path.join(exc.file.rsplit(os.sep, 1)[0], "bus.ldf"))
        self.assertEqual(exc.line, line_of(text, needle, nth), str(exc))
        self.assertIn(message, str(exc))
        self.assertRegex(str(exc), r"bus\.ldf:\d+: ")

    def test_fixture_is_clean(self):
        self.assertIsNone(run_case())

    def test_overlap(self):
        text = BASE.replace("CmdWord, 16;", "CmdWord, 10;")
        self.expect(text, "CmdWord, 10;", "signal 'CmdWord' overlaps signal 'CmdByte' in frame 'CmdA'")

    def test_signal_outside_frame(self):
        text = BASE.replace("RespWord, 24;", "RespWord, 56;")
        self.expect(text, "RespWord, 56;", "does not fit in the 8-byte frame 'RespA'")

    def test_signal_with_other_publisher(self):
        text = BASE.replace("    RespFlag, 8;\n", "    RespFlag, 8;\n    CmdFlag, 12;\n")
        self.expect(text, "CmdFlag, 12;", "frame 'RespB' is published by 'Resp' but signal 'CmdFlag' is published by 'Cmdr'")

    def test_signal_twice_in_one_frame(self):
        text = BASE.replace("    CmdFlag, 0;\n", "    CmdFlag, 0;\n    CmdFlag, 40;\n")
        self.expect(text, "CmdFlag, 40;", "lists signal 'CmdFlag' twice")

    def test_unknown_signal_in_frame(self):
        text = BASE.replace("CmdBlob, 0;", "CmdBlobX, 0;")
        self.expect(text, "CmdBlobX, 0;", "unknown signal 'CmdBlobX'")

    def test_duplicate_frame_id(self):
        text = BASE.replace("CmdB: 2,", "CmdB: 1,")
        self.expect(text, "CmdB: 1,", "id 1 is already used by frame 'CmdA'")

    def test_frame_id_out_of_range(self):
        for fid in (60, 61, 64):
            with self.subTest(id=fid):
                text = BASE.replace("CmdC: 59,", "CmdC: %d," % fid)
                self.expect(text, "CmdC: %d," % fid, "outside 0..59")

    def test_frame_size(self):
        text = BASE.replace("CmdC: 59, Cmdr, 4 {", "CmdC: 59, Cmdr, 9 {")
        self.expect(text, "CmdC: 59, Cmdr, 9", "size 9 (1..8 bytes)")

    def test_duplicate_frame_name(self):
        text = BASE.replace("CmdC: 59,", "CmdA: 59,")
        self.expect(text, "CmdA: 59,", "frame 'CmdA' is declared more than once")

    def test_reserved_frame_name(self):
        text = BASE.replace("CmdC: 59,", "MasterReq: 59,")
        self.expect(text, "MasterReq: 59,", "reserved")

    def test_byte_array_alignment(self):
        text = BASE.replace("CmdBlob, 0;", "CmdBlob, 4;").replace("CmdB: 2, Cmdr, 3 {", "CmdB: 2, Cmdr, 4 {")
        self.expect(text, "CmdBlob, 4;", "must start on a byte boundary")

    def test_byte_array_size_and_init(self):
        text = BASE.replace("CmdBlob:    24, {0x01, 0x02, 0x03}", "CmdBlob:    24, {0x01, 0x02}")
        self.expect(text, "CmdBlob:    24", "needs 3 initial bytes, found 2")
        text = BASE.replace("CmdBlob:    24, {0x01, 0x02, 0x03}", "CmdBlob:    12, {0x01, 0x02}")
        self.expect(text, "CmdBlob:    12", "byte array 'CmdBlob' has size 12")

    def test_scalar_size_and_init(self):
        self.expect(BASE.replace("CmdWord:    16, 0x1234", "CmdWord:    17, 0x1234"), "CmdWord:    17",
                    "scalar signal 'CmdWord' has size 17")
        self.expect(BASE.replace("CmdNibble:  4,  5,", "CmdNibble:  4,  16,"), "CmdNibble:  4,  16",
                    "does not fit in 4 bits")

    def test_duplicate_signal(self):
        text = BASE.replace("RespError:  1,  0,", "CmdFlag:    1,  0,")
        self.expect(text, "CmdFlag:    1,  0,      Resp", "signal 'CmdFlag' is declared more than once", nth=1)

    def test_unknown_nodes(self):
        self.expect(BASE.replace("CmdFlag:    1,  0,      Cmdr, Resp;", "CmdFlag:    1,  0,      Nobody, Resp;"),
                    "Nobody, Resp", "unknown publisher node 'Nobody'")
        self.expect(BASE.replace("CmdFlag:    1,  0,      Cmdr, Resp;", "CmdFlag:    1,  0,      Cmdr, Nobody;"),
                    "Cmdr, Nobody", "unknown subscriber node 'Nobody'")

    def test_schedule_errors(self):
        text = BASE.replace("SpareA delay 12 ms;", "NoSuchFrame delay 12 ms;")
        self.expect(text, "NoSuchFrame delay", "unknown frame 'NoSuchFrame'")
        text = BASE.replace("  Fast {", "  Normal {", 1)
        self.expect(text, "  Normal {", "declared more than once", nth=2)
        text = BASE.replace("  Fast {", "  LIN_NULL_SCHEDULE {", 1)
        self.expect(text, "LIN_NULL_SCHEDULE {", "supplied by the stack")

    def test_delay_not_a_multiple_of_the_declared_time_base(self):
        """V-12a: the slot count is delay / T_decl, T_decl being the LDF's declared base; the message cites the LDF's Master line"""
        text = BASE.replace("SpareA delay 12 ms;", "SpareA delay 11 ms;")
        self.expect(text, "SpareA delay 11 ms", "is not a multiple of the 2 ms time base declared in the LDF")
        exc = run_case(ldf_text=text)
        self.assertIn("bus.ldf line %d)" % line_of(text, "Master:"), str(exc))
        # the actual period does not change the count: 11 ms is a multiple of 1 ms but still an error against the declared 2 ms
        toml = DUAL.replace('role     = "commander"', 'role     = "commander"\ntime_base_ms = 3', 1)
        self.assertIn("is not a multiple of the 2 ms time base declared in the LDF", str(run_case(ldf_text=text, toml_text=toml)))

    def test_delay_shorter_than_the_frame(self):
        text = BASE.replace("CmdA delay 10 ms;\n    RespA delay 10 ms;\n    CmdB", "CmdA delay 8 ms;\n    RespA delay 10 ms;\n    CmdB")
        self.expect(text, "CmdA delay 8 ms", "is not longer than its maximum frame time plus jitter")

    def test_delay_ticks_range(self):
        text = BASE.replace("SpareA delay 12 ms;", "SpareA delay 600 ms;")
        self.expect(text, "SpareA delay 600 ms", "300 time bases (1..255)")

    def test_response_error_signal(self):
        text = BASE.replace("response_error = RespError;", "response_error = RespCount;")
        self.expect(text, "response_error = RespCount", "must be a 1-bit scalar")
        text = BASE.replace("response_error = RespError;", "response_error = CmdFlag;")
        self.expect(text, "response_error = CmdFlag", "is published by 'Cmdr'")
        text = BASE.replace("response_error = RespError;", "response_error = Missing;")
        self.expect(text, "response_error = Missing", "is not declared")

    def test_node_attributes_for_master_or_unknown(self):
        text = BASE.replace("  Spare {\n    LIN_protocol", "  Cmdr {\n    LIN_protocol")
        self.expect(text, "  Cmdr {", "is the master")
        text = BASE.replace("  Spare {\n    LIN_protocol", "  Ghost {\n    LIN_protocol")
        self.expect(text, "  Ghost {", "unknown node 'Ghost'")

    def test_duplicate_node(self):
        text = BASE.replace("Slaves: Resp, Spare;", "Slaves: Resp, Cmdr;")
        self.expect(text, "Slaves: Resp, Cmdr", "node 'Cmdr' is declared more than once")

    def test_unmapped_signal_is_a_warning(self):
        text = BASE.replace("  SpareStatus: 3, 2,      Spare, Cmdr;", "  SpareStatus: 3, 2,      Spare, Cmdr;\n  Orphan: 2, 0, Cmdr;")
        with TempDir() as d:
            ldf = write(d, "bus.ldf", text)
            warnings = generate([ldf], DUAL_TOML, os.path.join(d, "out")).warnings
        orphan = [w for w in warnings if "Orphan" in w]
        self.assertEqual(len(orphan), 1)
        self.assertRegex(orphan[0], r"bus\.ldf:%d: signal 'Orphan' is not mapped to any frame" % line_of(text, "Orphan"))

    def test_response_error_is_informational(self):
        # V-16: accepted deviation G-1: printed only with --verbose, so it is an info, not a warning
        with TempDir() as d:
            res = generate([BUS_LDF], DUAL_TOML, os.path.join(d, "out"))
            self.assertEqual([w for w in res.warnings if "response_error" in w], [])
            infos = [i for i in res.infos if "V-16" in i]
            self.assertEqual(len(infos), 1)
            self.assertRegex(infos[0], r"bus\.ldf:%d: V-16: LI1: response_error signal 'RespError' of node Resp is not wired"
                             % line_of(BASE, "response_error = RespError"))
            self.assertTrue(infos[0].endswith("(accepted deviation G-1)"), infos[0])   # the message states the rule and the deviation only
            self.assertEqual(infos[0].partition("V-16:")[2].count("("), 1, infos[0])    # and no further remark in parentheses (the path before "V-16:" is not part of the message)
            # a commander-only build has no responder, so nothing to report
            res = generate([BUS_LDF], SINGLE_TOML, os.path.join(d, "out2"))
            self.assertEqual(res.infos, [])
            # and the tables carry no response-error data at all (all-zero node attributes)
            text = read(os.path.join(d, "out", "lin_cfg.c"))
            self.assertIn("{ LIN_CFG_NULL, 0U, { 0U, 0U, 0U }, { 0U, 0U, 0U, 0U }, LIN_CFG_NULL, 0U, 0U, LIN_CFG_NULL, "
                          "LIN_CFG_NULL, 0U, LIN_CFG_NULL, 0U, 0U, 0U, 0U, 0U, LIN_CFG_NULL, LIN_CFG_NULL }", text)

    def test_responder_without_response_error_is_informational(self):
        text = BASE.replace("    response_error = RespError;\n", "")
        with TempDir() as d:
            res = generate([write(d, "bus.ldf", text)], DUAL_TOML, os.path.join(d, "out"))
        self.assertTrue([i for i in res.infos if "V-23" in i and "has no response_error" in i], res.infos)


class ConfigErrors(unittest.TestCase):
    def expect(self, toml_text, needle, message, nth=1, ldf_text=None):
        exc = run_case(ldf_text=ldf_text, toml_text=toml_text)
        self.assertIsNotNone(exc, "no error for: " + message)
        self.assertTrue(exc.file.endswith("gen.toml"), exc.file)
        self.assertEqual(exc.line, line_of(toml_text, needle, nth), str(exc))
        self.assertIn(message, str(exc))

    def test_commander_must_be_the_ldf_master(self):
        text = DUAL.replace('node     = "Resp"\nrole     = "responder"', 'node     = "Resp"\nrole     = "commander"')
        self.expect(text, 'role     = "commander"', "node 'Resp' is a slave", nth=2)

    def test_responder_must_not_be_the_master(self):
        text = DUAL.replace('role     = "commander"', 'role     = "responder"')
        self.expect(text, 'role     = "responder"', "node 'Cmdr' is the master", nth=1)

    def test_unknown_node(self):
        text = DUAL.replace('node     = "Resp"', 'node     = "Nobody"')
        self.expect(text, 'node     = "Nobody"', "node 'Nobody' is not declared")

    def test_unknown_key_table_and_role(self):
        self.expect(DUAL + "colour = 3\n", "colour = 3", "unknown key 'colour'")
        self.expect(DUAL.replace("[interface.LI1]", "[interface.LI2]"), "[interface.LI2]", "unknown interface 'LI2'")
        self.expect(DUAL.replace('"responder"', '"slave"'), 'role     = "slave"', "role must be")

    def test_interface_tables(self):
        text = DUAL.replace("[interface.LI0]", "[interface.LIX]")
        self.assertIn("LIX", str(run_case(toml_text=text)))
        # LI1 alone is a real interface (config.md section 1); none at all is an error
        self.assertIsNone(run_case(toml_text="[interface.LI1]\nnode = \"Resp\"\nrole = \"responder\"\nhardware = 0\n"))
        exc = run_case(toml_text="[core]\nstate_in_cfg = true\n")
        self.assertIn("no [interface.LI0] or [interface.LI1] table", str(exc))

    def test_same_hardware_instance(self):
        text = DUAL.replace("hardware = 2", "hardware = 0")
        self.expect(text, "hardware = 0", "same hardware instance 0 (line %d)" % line_of(DUAL, "hardware = 0"), nth=2)

    def test_baud(self):
        text = DUAL.replace('hardware = 0', 'hardware = 0\nbaud     = 9600', 1)
        self.expect(text, "baud     = 9600", "does not match the LDF's LIN_speed")

    def test_time_base_only_for_commanders(self):
        text = DUAL.replace('hardware = 2', 'hardware = 2\ntime_base_ms = 1')
        self.expect(text, "time_base_ms = 1", "only applies to a commander")

    def test_missing_required_key(self):
        text = DUAL.replace('hardware = 2\n', '')
        exc = run_case(toml_text=text)
        self.assertEqual(exc.line, line_of(text, "[interface.LI1]"))
        self.assertIn("missing required key 'hardware'", str(exc))

    def test_invalid_toml(self):
        exc = run_case(toml_text='[interface.LI0\nnode = "Cmdr"\n')
        self.assertIsNotNone(exc)
        self.assertRegex(str(exc), r"gen\.toml:\d+: invalid TOML")

    def test_value_types(self):
        self.expect(DUAL.replace("hardware = 0", 'hardware = "zero"'), 'hardware = "zero"', "hardware must be an integer")
        self.expect(DUAL.replace('role     = "commander"', 'role     = "commander"\nconst_tables = 1'),
                    "const_tables = 1", "const_tables must be true or false")
        self.expect(DUAL.replace('role     = "commander"', 'role     = "commander"\nsignal_flags = "some"'), 'signal_flags = "some"',
                    "signal_flags must be")
        self.expect(DUAL.replace('role     = "commander"', 'role     = "commander"\ndata_section = "a b"'),
                    'data_section = "a b"', "characters not allowed")
        self.expect(DUAL.replace("state_in_cfg = true", "state_in_cfg = true\ntimeout_unit_us = 0"), "timeout_unit_us = 0",
                    "timeout_unit_us must be")

    def test_idle_timeout_per_role(self):
        text = DUAL.replace('role     = "commander"', 'role     = "commander"\nidle_timeout_ms = 40000')
        self.expect(text, "idle_timeout_ms = 40000", "idle_timeout_ms must be 0 (disabled)")
        text = DUAL.replace('role     = "responder"', 'role     = "responder"\nidle_timeout_ms = 3999')
        self.expect(text, "idle_timeout_ms = 3999", "V-19: a responder goes to sleep after 4000..10000 ms")

    def test_split_placement_is_rejected(self):
        text = DUAL.replace('role     = "commander"', 'role     = "commander"\ndata_section = "A"')
        exc = run_case(toml_text=text)
        self.assertIn("data_section differs between LI0", str(exc))
        self.assertIn("cannot be split between sections", str(exc))

    def test_two_commanders_need_one_time_base(self):
        text = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\ntime_base_ms = 2\n'
                '[interface.LI1]\nnode = "Cmdr"\nrole = "commander"\nhardware = 1\ntime_base_ms = 4\n')
        exc = run_case(toml_text=text)
        self.assertIn("different time bases", str(exc))
        self.assertEqual(exc.line, line_of(text, "time_base_ms = 4"))

    def test_ldf_selection(self):
        text = DUAL.replace("[interface.LI0]", '[interface.LI0]\nldf = "other.ldf"')
        exc = run_case(toml_text=text)
        self.assertIn("'other.ldf' is not among the --ldf files", str(exc))
        self.assertEqual(exc.line, line_of(text, 'ldf = "other.ldf"'))
        # without --ldf the path is taken relative to the configuration file
        with TempDir() as d:
            write(d, "bus.ldf", BASE)
            cfg = write(d, "gen.toml", DUAL.replace("[interface.LI0]", '[interface.LI0]\nldf = "bus.ldf"')
                        .replace("[interface.LI1]", '[interface.LI1]\nldf = "bus.ldf"'))
            files = generate([], cfg, os.path.join(d, "out")).files
            self.assertIn("lin_cfg.c", files)


if __name__ == "__main__":
    unittest.main()
