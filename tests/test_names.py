# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""lin_app_names.h: the identifiers listed in spec/interface-names.md (and the ones real applications turned out to use)."""
import os
import re
import unittest

import support
from support import BUS_LDF, DUAL_TOML, TempDir, generate_into, generate, line_of, read, with_signal_flags, write

LDF = read(BUS_LDF)


def names(ldf_path=BUS_LDF, toml=DUAL_TOML, mode=None):
    with TempDir() as d:
        if mode is not None:
            toml = write(d, "m.toml", with_signal_flags(read(toml), mode))
        res = generate([ldf_path], toml, d)
        return read(os.path.join(d, "lin_app_names.h")), res.warnings


def defined(text):
    return set(re.findall(r"^#define (\w+)", text, re.M))


class AppNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.warnings = names()
        cls.defs = defined(cls.text)

    def test_interface_handles_and_schedule_ids(self):
        self.assertIn("#define LI0 ((l_ifc_handle)0U)", self.text)
        self.assertIn("#define LI1 ((l_ifc_handle)1U)", self.text)
        self.assertIn("#define LI0_LIN_NULL_SCHEDULE ((l_schedule_handle)0U)", self.text)
        self.assertIn("#define LI0_GOTO_SLEEP_SCHEDULE ((l_schedule_handle)1U)", self.text)
        self.assertIn("#define LI0_Fast ((l_schedule_handle)2U)", self.text)
        self.assertIn("#define LI0_Normal ((l_schedule_handle)3U)", self.text)
        # a responder has no schedule runner but the names exist so shared application code still compiles
        for n in ("LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE", "Normal", "Fast"):
            self.assertIn("#define LI1_%s ((l_schedule_handle)0U)" % n, self.text)

    def test_signal_accessors_follow_the_declared_width(self):
        d = self.defs
        for name in ("l_bool_rd_LI0_CmdFlag", "l_bool_wr_LI0_CmdFlag", "l_u8_rd_LI0_CmdFlag", "l_u8_wr_LI0_CmdFlag",
                     "l_u8_rd_LI0_CmdNibble", "l_u8_rd_LI0_SpareStatus", "l_u16_rd_LI0_CmdWord", "l_u16_wr_LI0_CmdWord",
                     "l_u16_rd_LI0_RespCount", "l_u16_wr_LI1_RespCount"):
            self.assertIn(name, d)
        for name in ("l_u8_rd_LI0_CmdWord", "l_u16_rd_LI0_CmdNibble", "l_bool_rd_LI0_CmdNibble"):
            self.assertNotIn(name, d)

    def test_byte_arrays_have_no_scalar_accessors(self):
        self.assertFalse([n for n in self.defs if "CmdBlob" in n and "_flg_" not in n])

    def test_only_reachable_signals_exist_per_interface(self):
        self.assertIn("l_u8_rd_LI0_SpareStatus", self.defs)            # the commander subscribes to it
        self.assertFalse([n for n in self.defs if "LI1_SpareStatus" in n])   # the responder neither publishes nor subscribes

    def test_multi_frame_signals(self):
        d = self.defs
        # published by the commander in two frames: per-frame names, plain write and plain read
        for name in ("l_u8_rd_LI0_CmdByte_CmdA", "l_u8_rd_LI0_CmdByte_CmdC", "l_u8_wr_LI0_CmdByte_CmdA",
                     "l_u8_wr_LI0_CmdByte", "l_u8_rd_LI0_CmdByte"):
            self.assertIn(name, d)
        # subscribed on the responder: per-frame reads, a plain write (start value) but no ambiguous plain read
        for name in ("l_u8_rd_LI1_CmdByte_CmdA", "l_u8_rd_LI1_CmdByte_CmdC", "l_u8_wr_LI1_CmdByte"):
            self.assertIn(name, d)
        self.assertNotIn("l_u8_rd_LI1_CmdByte", d)
        self.assertNotIn("l_u8_rd_LI0_RespMirror", d)
        self.assertIn("l_u8_wr_LI0_RespMirror", d)

    def test_frame_flags(self):
        d = self.defs
        for name in ("l_flg_tst_LI0_CmdA_flag", "l_flg_clr_LI0_CmdA_flag", "l_flg_tst_LI0_SpareA_flag",
                     "l_flg_tst_LI1_RespB_flag", "l_flg_clr_LI1_CmdC_flag"):
            self.assertIn(name, d)
        self.assertNotIn("l_flg_tst_LI1_SpareA_flag", d)
        self.assertIn("g_lin_frame_flag_handle_tbl[2]", [l for l in self.text.split("\n")
                                                         if "l_flg_tst_LI0_RespA_flag" in l][0])

    def test_no_signal_flags_by_default(self):
        # signal flags are not part of the profile (LP-6.3); T:no_signal_flags_by_default
        self.assertFalse([n for n in self.defs if n.startswith("l_flg_") and "_flag" in n and
                          not any(n.endswith("_%s_flag" % f) for f in ("CmdA", "CmdB", "CmdC", "RespA", "RespB", "SpareA"))])
        with TempDir() as d:
            generate_into(BUS_LDF, DUAL_TOML, d)
            self.assertIn("#define LIN_FLAG_BUF_SIZE 1U", read(os.path.join(d, "lin_cfg.h")))   # a zero-length array is not C

    def test_signal_flags_as_an_opt_in_extension(self):
        text, _w = names(mode="subscribed")
        d = defined(text)
        for name in ("l_flg_tst_LI0_RespCount_flag", "l_flg_tst_LI0_RespMirror_RespB_flag", "l_flg_tst_LI0_SpareStatus_flag",
                     "l_flg_clr_LI1_CmdWord_flag", "l_flg_tst_LI1_CmdBlob_flag"):
            self.assertIn(name, d)
        self.assertNotIn("l_flg_tst_LI0_CmdWord_flag", d)            # published by LI0's node: no signal flag in 'subscribed'
        text, _w = names(mode="all")
        self.assertIn("l_flg_tst_LI0_CmdWord_flag", defined(text))
        self.assertIn("l_flg_tst_LI0_CmdA_flag", defined(text))     # frame flags are always there

    def test_frame_flag_and_signal_flag_of_the_same_name_collide(self):
        text = LDF.replace("SpareStatus", "SpareA")          # a signal named like the frame SpareA
        with TempDir() as d:
            ldf = write(d, "bus.ldf", text)
            # signal flags off (the default): only the frame flag exists, no collision
            res = generate([ldf], DUAL_TOML, os.path.join(d, "out"))
            names_h = read(os.path.join(d, "out", "lin_app_names.h"))
            self.assertEqual(len(re.findall(r"^#define l_flg_tst_LI0_SpareA_flag\(\)", names_h, re.M)), 1)
            self.assertIn("g_lin_frame_flag_handle_tbl", [l for l in names_h.split("\n") if "l_flg_tst_LI0_SpareA_flag" in l][0])
            # signal flags on: V-09, an error naming the LDF line
            cfg = write(d, "f.toml", with_signal_flags(read(DUAL_TOML), "subscribed"))
            with self.assertRaises(Exception) as cm:
                generate([ldf], cfg, os.path.join(d, "out2"))
            self.assertRegex(str(cm.exception), r"bus\.ldf:\d+: generated name 'l_flg_tst_LI0_SpareA_flag' collides")

    def test_reserved_prefixes_are_rejected(self):
        for name, kind in (("l_speed", "signal"), ("LI0_x", "signal"), ("lin_x", "signal"), ("LIN_X", "signal")):
            with self.subTest(name=name), TempDir() as d:
                text = LDF.replace("RespError:  1,", "%s:  1," % name).replace("    RespError, 1;", "    %s, 1;" % name) \
                          .replace("response_error = RespError;", "response_error = %s;" % name)
                with self.assertRaises(Exception) as cm:
                    generate([write(d, "bus.ldf", text)], DUAL_TOML, os.path.join(d, "o"))
                self.assertRegex(str(cm.exception), r"bus\.ldf:%d: V-09: %s '%s' starts with a prefix reserved"
                                 % (line_of(text, name + ":"), kind, name))
        text = LDF.replace("CmdC: 59,", "LI1_CmdC: 59,")
        with TempDir() as d, self.assertRaises(Exception) as cm:
            generate([write(d, "bus.ldf", text)], DUAL_TOML, os.path.join(d, "o"))
        self.assertIn("V-09: frame 'LI1_CmdC'", str(cm.exception))
        text = LDF.replace("  Fast {", "  lin_fast {", 1)
        with TempDir() as d, self.assertRaises(Exception) as cm:
            generate([write(d, "bus.ldf", text)], DUAL_TOML, os.path.join(d, "o"))
        self.assertIn("V-09: schedule table 'lin_fast'", str(cm.exception))

    def test_name_collisions_are_errors(self):
        # signal 'A' in frames F1 and F2 gives A_F1 / A_F2; a signal literally named A_F1 collides with it
        text = ("LIN_description_file;\nLIN_protocol_version = \"2.1\";\nLIN_language_version = \"2.1\";\n"
                "LIN_speed = 19.2 kbps;\nNodes {\n  Master: Cmdr, 1 ms, 0 ms;\n  Slaves: Resp;\n}\n"
                "Signals {\n  A: 4, 0, Cmdr, Resp;\n  A_F1: 4, 0, Cmdr, Resp;\n}\n"
                "Frames {\n  F1: 1, Cmdr, 2 {\n    A, 0;\n    A_F1, 4;\n  }\n  F2: 2, Cmdr, 1 {\n    A, 0;\n  }\n}\nNode_attributes {\n}\nSchedule_tables {\n}\n")
        with TempDir() as d:
            ldf = write(d, "c.ldf", text)
            with self.assertRaises(Exception) as cm:
                generate([ldf], DUAL_TOML, os.path.join(d, "o"))
        self.assertRegex(str(cm.exception), r"c\.ldf:\d+: generated name 'l_u8_rd_LI0_A_F1' collides")


if __name__ == "__main__":
    unittest.main()
