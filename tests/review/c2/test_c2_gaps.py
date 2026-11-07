# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Tests for the branches of src/lingen that the existing suite never reaches (found with tests/review/c2/coverage_run.py).

These pass today. (Defects found on the way have their own failing reproducers, tests/review/repro_RV-C2-*.py.)

    python3 -I -m unittest discover -s tests/review/c2 -p 'test_c2_gaps.py'      # from the repository root
"""
import json
import os
import sys
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import support                                   # noqa: E402,F401  (puts src/ on the path)
from support import BUS_LDF, TempDir, generate, read, write   # noqa: E402
from lingen import cwriter, model                # noqa: E402
from lingen.config import parse_config_text      # noqa: E402
from lingen.diag import GenError                 # noqa: E402
from lingen.ldf import parse_ldf, parse_ldf_text  # noqa: E402

BUS = read(BUS_LDF)
LI0 = '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\n'
LI1 = '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 1\n'


def cfg_error(text):
    try:
        parse_config_text(text.encode(), "c.toml")
    except GenError as exc:
        return exc
    raise AssertionError("no error for: " + text)


def gen(ldf_text, toml_text):
    """Run the whole generator on texts; returns (Result, {name: text of the output files})."""
    with TempDir() as d:
        ldf = write(d, "x.ldf", ldf_text)
        cfg = write(d, "x.toml", toml_text)
        out = os.path.join(d, "out")
        res = generate([ldf], cfg, out)
        return res, {n: read(os.path.join(out, n)) for n in os.listdir(out)}


def gen_error(ldf_text, toml_text):
    try:
        gen(ldf_text, toml_text)
    except GenError as exc:
        return exc
    raise AssertionError("no error")


class ConfigTypeErrors(unittest.TestCase):
    """The configuration type checks that no test provoked (config.py lines 139, 151, 155, 179, 184, 195, 209, 226, 266, 289)."""

    def test_messages_and_lines(self):
        cases = [
            ("core = 5\n" + LI0, "'core' must be a table", 1),
            ("[core]\ntimeout_unit_us = 0\n" + LI0, "timeout_unit_us must be an integer in 1..65535", 2),
            ("[core]\ntimeout_unit_us = true\n" + LI0, "timeout_unit_us must be an integer in 1..65535", 2),
            ("[core]\ntimeout_unit_us = 500.0\n" + LI0, "timeout_unit_us must be an integer in 1..65535", 2),
            ('[core]\nsection_style = "weird"\n' + LI0, "section_style must be one of gnu, pragma", 2),
            ("interface = 5\n", "'interface' must contain tables named LI0 and LI1", 1),
            ("[interface]\n", "no [interface.LI0] or [interface.LI1] table", 1),
            ("[[interface.LI0]]\nnode = 'x'\n", "'interface.LI0' must be a table", None),
            ('[interface.LI0]\nnode = ""\nrole = "commander"\nhardware = 0\n', "node must be a non-empty string", 2),
            ('[interface.LI0]\nnode = 5\nrole = "commander"\nhardware = 0\n', "node must be a non-empty string", 2),
            ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = "yes"\n', "inert must be true or false", 4),
            ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\nidle_timeout_ms = 5000\n', "V-19: a commander does not sleep", 5),
            ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n[interface.LI1]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n',
             "no real interface: at least one interface must not be inert", 1),     # (config.py 289-291, 'at most one inert', is unreachable)
        ]
        for text, message, line in cases:
            with self.subTest(text=text[:50]):
                exc = cfg_error(text)
                self.assertIn(message, str(exc))
                self.assertEqual(exc.file, "c.toml")
                if line is not None:
                    self.assertEqual(exc.line, line, str(exc))
                self.assertTrue(str(exc).startswith("c.toml:%d: " % exc.line))

    def test_commander_may_state_idle_timeout_zero(self):
        cfg = parse_config_text((LI0.replace("hardware = 0\n", "hardware = 0\nidle_timeout_ms = 0\n")).encode(), "c.toml")
        self.assertEqual(cfg.interfaces[0].idle_timeout_ms, 0)

    def test_patches_forms(self):
        self.assertEqual(parse_config_text(('[core]\npatches = []\n' + LI0).encode(), "c.toml").patches, ())
        self.assertIn("twice", str(cfg_error('[core]\npatches = ["commander-no-idle-sleep", "commander-no-idle-sleep"]\n' + LI0)))
        self.assertIn("unknown core patch", str(cfg_error('[core]\npatches = ["nope"]\n' + LI0)))
        self.assertIn("list of patch names", str(cfg_error('[core]\npatches = "commander-no-idle-sleep"\n' + LI0)))


class SectionNames(unittest.TestCase):
    """Section names end up inside generated C (`__attribute__((section("NAME")))` or `#pragma DATA_SEG NAME`)."""

    def test_hostile_names_are_rejected(self):
        for lit in ('"a\\"b"', '"a*/b"', '"a b"', '"a\\nb"', '""', '"a;b"', '"a(b"', "'a\\b'", '"\\u00e9"', '"a\\u0000b"', '"a\\tb"', '"a/b"',
                    '"#x"', '"a\\rb"', '"a\\u2028b"', '"a\\\\b"'):
            with self.subTest(literal=lit):
                text = LI0 + 'data_section = %s\n' % lit
                with self.assertRaises(GenError) as cm:
                    parse_config_text(text.encode(), "c.toml")
                self.assertRegex(str(cm.exception), r"^c\.toml:5: (data_section )")

    def test_legal_names_are_written_verbatim_and_compile_as_text(self):
        res, out = gen(BUS, "[core]\nstate_in_cfg = true\n" + LI0 + 'data_section = "X.Y,Z$-_0"\nconst_section = ".c-1"\n')
        self.assertIn('__attribute__((section("X.Y,Z$-_0")))', out["lin_cfg.c"])
        self.assertIn('__attribute__((section(".c-1")))', out["lin_cfg.c"])
        res, out = gen(BUS, '[core]\nsection_style = "pragma"\n' + LI0 + 'data_section = "SEC1"\n')
        self.assertIn("#pragma DATA_SEG SEC1\n", out["lin_cfg.c"])
        self.assertIn("#pragma DATA_SEG DEFAULT\n", out["lin_cfg.c"])
        for text in out.values():
            for line in text.split("\n"):
                self.assertFalse(line.count('"') % 2, "odd number of quotes: " + line)


class LdfBranches(unittest.TestCase):
    def test_speed_unit(self):
        with self.assertRaises(GenError) as cm:
            parse_ldf_text(BUS.replace("19.2 kbps", "19.2 mbps").encode(), "x.ldf")
        self.assertIn("LIN_speed unit must be 'kbps', found 'mbps'", str(cm.exception))
        self.assertEqual(cm.exception.line, 12)

    def test_parse_ldf_reads_a_file(self):
        ldf = parse_ldf(BUS_LDF)
        self.assertEqual(ldf.nodes.master, "Cmdr")
        self.assertEqual(parse_ldf(BUS_LDF, display="shown.ldf").path, "shown.ldf")

    def test_array_initial_byte_range(self):
        exc = gen_error(BUS.replace("{0x01, 0x02, 0x03}", "{0x01, 0x02, 256}"), LI0)
        self.assertIn("initial byte outside 0..255", str(exc))

    def test_schedule_without_slots(self):
        exc = gen_error(BUS.replace("  Fast {\n    CmdA delay 10 ms;\n    RespA delay 10 ms;\n  }", "  Fast {\n  }"), LI0)
        self.assertIn("schedule table 'Fast' has no slots", str(exc))

    def test_jitter_range(self):
        exc = gen_error(BUS.replace("2 ms, 0.1 ms", "2 ms, 2000000 ms"), LI0)
        self.assertIn("master jitter must be between 0 and 1000000 ms", str(exc))

    def test_crlf_and_comment_line_counting(self):
        text = BUS.replace("\n", "\r\n").replace("Master: Cmdr, 2 ms", "Master: Cmdr, 2 xx")
        with self.assertRaises(GenError) as cm:
            parse_ldf_text(text.encode(), "x.ldf")
        self.assertEqual(cm.exception.line, BUS.split("\n").index("  Master: Cmdr, 2 ms, 0.1 ms;") + 1)

    def test_bom_is_not_accepted_silently(self):
        with self.assertRaises(GenError) as cm:
            parse_ldf_text(b"\xef\xbb\xbf" + BUS.encode(), "x.ldf")
        self.assertEqual(cm.exception.line, 1)


class LimitsOfTheOpenCore(unittest.TestCase):
    """V-15 limits that the suite never crosses."""

    def test_more_than_254_schedule_tables(self):
        scheds = "".join("  S%d { CmdA delay 10 ms; }\n" % i for i in range(253))      # + LIN_NULL_SCHEDULE + GOTO_SLEEP_SCHEDULE = 255
        text = BUS[:BUS.index("Schedule_tables {")] + "Schedule_tables {\n" + scheds + "}\n"
        exc = gen_error(text, LI0)
        self.assertIn("V-15: 255 schedule tables (at most 254", str(exc))     # the built-in schedules are worded after the "at most 254"
        ok = BUS[:BUS.index("Schedule_tables {")] + "Schedule_tables {\n" + scheds[:scheds.rindex("  S252")] + "}\n"
        res, out = gen(ok, LI0)                                                       # 254 exactly
        self.assertEqual(json.loads(out["frames.json"])["interfaces"][0]["schedules"][-1]["handle"], 253)

    def test_more_than_254_signal_flags(self):
        sig, frm = [], []
        for f in range(5):
            names = ["B%d_%d" % (f, k) for k in range(64)]
            sig += ["  %s: 1, 0, Cmdr, Resp;" % n for n in names]
            frm.append("  F%d: %d, Cmdr, 8 {\n%s\n  }" % (f, f + 1, "\n".join("    %s, %d;" % (n, k) for k, n in enumerate(names))))
        text = ('LIN_description_file;\nLIN_protocol_version = "2.1";\nLIN_language_version = "2.1";\nLIN_speed = 19.2 kbps;\n'
                'Nodes {\n  Master: Cmdr, 2 ms, 0 ms;\n  Slaves: Resp;\n}\nSignals {\n' + "\n".join(sig) + '\n}\nFrames {\n' + "\n".join(frm) +
                '\n}\nNode_attributes {\n  Resp {\n  }\n}\nSchedule_tables {\n  T { F0 delay 12 ms; }\n}\n')
        toml = LI0 + 'signal_flags = "all"\n'
        exc = gen_error(text, toml)
        self.assertIn("V-15: 320 signal flags exceed the core's 8-bit flag offsets (at most 254)", str(exc))
        res, out = gen(text, LI0)                                                      # the default "none" accepts it
        self.assertIn("LIN_FLAG_BUF_SIZE", out["lin_cfg.h"])

    def test_the_frame_and_buffer_limits_cannot_be_reached(self):
        """At most 60 frame ids + the go-to-sleep entry per interface: 122 entries, 976 buffer bytes, so V-15's 254 frame entries and
        65535 buffer bytes (model.py _layout) are unreachable guards."""
        per_interface = 60 + 1
        self.assertLess(2 * per_interface, model.MAX_FRAMES)
        self.assertLess(2 * (60 * 8), 65535)


class EmitterBranches(unittest.TestCase):
    def test_design_without_signals_or_frames(self):
        text = ('LIN_description_file;\nLIN_protocol_version = "2.1";\nLIN_language_version = "2.1";\nLIN_speed = 19.2 kbps;\n'
                'Nodes {\n  Master: Cmdr, 1 ms, 0 ms;\n  Slaves: Resp;\n}\nSignals {\n}\nFrames {\n}\nNode_attributes {\n  Resp {\n  }\n}\nSchedule_tables {\n}\n')
        res, out = gen(text, "[core]\nstate_in_cfg = true\n" + LI0 + LI1)
        c = out["lin_cfg.c"]
        self.assertIn("volatile l_u8 g_lin_frame_data_buffer[LIN_FRAME_BUF_SIZE];", c)       # no initialiser: nothing to pack
        self.assertIn("#define LIN_FRAME_BUF_SIZE 1U", out["lin_cfg.h"])                    # a zero-length array is not C
        self.assertIn("#define LIN_FLAG_BUF_SIZE 1U", out["lin_cfg.h"])
        doc = json.loads(out["frames.json"])
        self.assertEqual([len(i["frames"]) for i in doc["interfaces"]], [1, 1])               # only the go-to-sleep entry

    def test_responder_only_design_has_a_placeholder_schedule_table(self):
        res, out = gen(BUS, LI1.replace("[interface.LI1]", "[interface.LI0]"))
        self.assertIn("no commander interface: inert placeholder", out["lin_cfg.c"])
        self.assertIn("#define LIN_NUM_OF_SCHD_TBL 1U", out["lin_cfg.h"])

    def test_scheduled_frame_the_node_has_no_signal_in(self):
        """A commander schedules a frame whose signals it does not subscribe to: in the table, no flags (the `involved` branch)."""
        text = BUS.replace("  SpareA: 40, Spare, 1 {\n    SpareStatus, 2;\n  }", "  SpareA: 40, Spare, 1 {\n  }")
        res, out = gen(text, LI0)
        fr = [f for f in json.loads(out["frames.json"])["interfaces"][0]["frames"] if f["name"] == "SpareA"][0]
        self.assertEqual(fr["flag_count"], 0)
        self.assertEqual(fr["signals"], [])

    def test_init_list_without_comment(self):
        w = cwriter.Writer()
        cwriter.init_list(w, [(None, "1U"), ("two", "2U")])
        self.assertEqual(w.out, ["{", "    1U,", "    /* two */", "    2U", "}"])

    def test_num_boundaries(self):
        self.assertEqual(cwriter.num(0), "0U")
        self.assertEqual(cwriter.num(32768), "32768U")          # does not fit a 16-bit int: needs the U
        self.assertEqual(cwriter.num(65535), "65535U")
        self.assertEqual(cwriter.num(65536), "65536UL")
        with self.assertRaises(ValueError):
            cwriter.num(-1)


class Messages(unittest.TestCase):
    def test_duplicate_warning_and_info_are_kept_once(self):
        d = model.Design(None, [])
        d.warn("a"); d.warn("a"); d.warn("b")
        d.info("x"); d.info("x")
        self.assertEqual(d.warnings, ["a", "b"])
        self.assertEqual(d.infos, ["x"])

    def test_ms_formatting_never_raises(self):
        self.assertEqual(model._ms(Fraction(1, 3)), "0.333333")
        self.assertEqual(model._ms(Fraction(10 ** 400)), "out of range")

    def test_compute_pid_and_frame_time_constants(self):
        self.assertEqual(model.compute_pid(0x3C), 0x3C)          # go-to-sleep id 60: parity bits 0,0
        self.assertEqual(model.compute_pid(0x3D), 0x7D)
        self.assertEqual(model.frame_max_time_ms(8), Fraction(14, 10) * 124 * Fraction(1000, 19200))


if __name__ == "__main__":
    unittest.main()
