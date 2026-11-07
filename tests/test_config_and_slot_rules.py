# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Spec revision 1: configuration defaults per role, the strict slot rule with exact arithmetic, the go-to-sleep
slot, the J3068 schedule checks V-17 and V-18, V-13's 1 % note, capacity limits, inert interfaces, byte-array order and the
multi-frame plain read. Test names follow the T:<name> index of spec/lincp-profile.md section 14."""
import json
import os
import re
import subprocess
import unittest
from fractions import Fraction

import support
from support import BUS_LDF, CORE, DUAL_TOML, STUBS, TempDir, compilers, generate, line_of, read, run, with_signal_flags, write
from lingen.config import parse_config_text
from lingen.diag import GenError
from lingen.model import min_slots, frame_max_time_ms

BASE = read(BUS_LDF)
INCLUDES = [os.path.join(CORE, d) for d in ("include", "coreapi", "transport")]

HEAD = '''LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;
Nodes {
  Master: M, %(tb)s ms, %(jit)s ms;
  Slaves: S;
}
'''


def small_ldf(tb="1", jit="0", signals="", frames="", schedules=""):
    return (HEAD % {"tb": tb, "jit": jit} + "Signals {\n" + signals + "}\nFrames {\n" + frames + "}\nNode_attributes {\n}\nSchedule_tables {\n"
            + schedules + "}\n")


def cfg_text(body="", core="", li0_extra="", role0="commander", node0="M", li1=""):
    return ((("[core]\n" + core + "\n") if core else "") + '[interface.LI0]\nnode = "%s"\nrole = "%s"\nhardware = 0\n%s\n%s'
            % (node0, role0, li0_extra, li1))


def gen(ldf_text, toml_text, d=None):
    own = d is None
    ctx = TempDir() if own else None
    d = ctx.__enter__() if own else d
    try:
        ldf = write(d, "c.ldf", ldf_text)
        cfg = write(d, "c.toml", toml_text)
        return generate([ldf], cfg, os.path.join(d, "out")), d
    finally:
        if own:
            ctx.__exit__(None, None, None)


def gen_err(ldf_text, toml_text):
    with TempDir() as d:
        try:
            generate([write(d, "c.ldf", ldf_text)], write(d, "c.toml", toml_text), os.path.join(d, "out"))
        except GenError as exc:
            return exc
    return None


class ConfigDefaults(unittest.TestCase):
    def test_config_defaults_per_role(self):
        """T:config_defaults_per_role (config.md sections 1-2, 5)"""
        cfg = parse_config_text(b'[interface.LI0]\nnode = "S"\nrole = "responder"\nhardware = 0\n'
                                b'[interface.LI1]\nnode = "M"\nrole = "commander"\nhardware = 1\n', "c.toml")
        self.assertEqual((cfg.kind, cfg.timeout_unit_us, cfg.section_style, cfg.state_in_cfg, cfg.profile_checks),
                         ("open", 500, "gnu", False, "error"))
        resp, cmdr = cfg.interfaces
        self.assertEqual((resp.idle_timeout_ms, resp.signal_flags, resp.inert, resp.const_tables), (5000, "none", False, True))
        self.assertEqual((cmdr.idle_timeout_ms, cmdr.signal_flags, cmdr.inert), (0, "none", False))

    def test_core_kind_and_profile_checks(self):
        base = b'[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n'
        self.assertEqual(parse_config_text(b'[core]\nkind = "open"\nprofile_checks = "warn"\n' + base, "c.toml").profile_checks, "warn")
        for key, val, msg in (("kind", "bogus", "core.kind must be"), ("profile_checks", "off", "profile_checks must be")):
            with self.assertRaises(GenError) as cm:
                parse_config_text(('[core]\n%s = "%s"\n' % (key, val)).encode() + base, "c.toml")
            self.assertRegex(str(cm.exception), r"^c\.toml:2: ")
            self.assertIn(msg, str(cm.exception))

    def test_idle_ticks_in_the_tables(self):
        """responder default 5 s = 10000 ticks of 500 us; a commander gets the open core's maximum (G-9) and a warning (V-19)"""
        res, d = gen(BASE, read(DUAL_TOML))
        # re-generate to read the file (gen() cleans up): do it once more in a directory we keep for this block
        with TempDir() as d:
            res = generate([BUS_LDF], DUAL_TOML, d)
            text = read(os.path.join(d, "lin_cfg.c"))
        self.assertRegex(text, r"LIN_MASTER, 7U, 0U, s_lin_frames, LIN_CFG_NULL, \(l_u8 \*\)s_lin_ids_LI0, 65535U,")
        self.assertRegex(text, r"LIN_SLAVE, 6U, 7U, s_lin_frames, LIN_CFG_NULL, \(l_u8 \*\)s_lin_ids_LI1, 10000U,")
        self.assertEqual(len([w for w in res.warnings if "V-19" in w]), 1)
        self.assertIn("32.7675 s", [w for w in res.warnings if "V-19" in w][0])

    def test_responder_idle_range(self):
        """4000..10000 ms configured; 10000 ms is refused all the same at the default 500 us tick: its realised interval reaches 10.0005 s;
        4000 and 9999 ms are accepted at 500 us with the V-19 margin warning (less than 1 ms to an end, revision 7), 5000 ms without"""
        for ms, ok, rx in ((3999, False, r"V-19: a responder goes to sleep after 4000\.\.10000 ms"), (4000, True, None), (5000, True, None), (9999, True, None),
                           (10000, False, r"V-19: idle_timeout_ms 10000 at timeout_unit_us 500 is 20000 ticks and realises the interval "
                                          r"\(10000 ms, 10000\.5 ms\]"),
                           (10001, False, r"V-19: a responder goes to sleep after 4000\.\.10000 ms")):
            with self.subTest(ms=ms):
                toml = BASE and read(DUAL_TOML).replace('role     = "responder"', 'role     = "responder"\nidle_timeout_ms = %d' % ms)
                exc = gen_err(BASE, toml)
                self.assertEqual(exc is None, ok, exc)
                if exc:
                    self.assertRegex(str(exc), r"c\.toml:\d+: " + rx)
                else:
                    res = gen(BASE, toml)[0]
                    margin = [w for w in res.warnings if "V-19" in w and "margin" in w]
                    self.assertEqual(len(margin), 1 if ms in (4000, 9999) else 0, res.warnings)

    def test_idle_ticks_limit(self):
        """V-15: 5 s needs 5 000 000 ticks at a 1 us tick"""
        toml = read(DUAL_TOML).replace("state_in_cfg = true", "state_in_cfg = true\ntimeout_unit_us = 1")
        exc = gen_err(BASE, toml)
        self.assertRegex(str(exc), r"V-15: idle_timeout_ms 5000 needs 5000000 ticks of 1 us \(at most 65535\)")


class SlotRule(unittest.TestCase):
    """LP-3.2 with exact arithmetic (model.md section 2)."""

    def test_table_of_smallest_slots(self):
        self.assertEqual([min_slots(n, Fraction(1), Fraction(0)) for n in range(1, 9)], [4, 5, 6, 7, 7, 8, 9, 10])
        self.assertEqual(frame_max_time_ms(4), Fraction(6125, 1000))
        self.assertEqual(frame_max_time_ms(1), Fraction(393750, 100000))     # 3937.50 us

    def frame4(self, delay_ms, tb="0.125"):
        ldf = small_ldf(tb=tb, signals="  a: 8, 0, M, S;\n",
                        frames="  F: 5, M, 4 {\n    a, 0;\n  }\n", schedules="  Run {\n    F delay %s ms;\n  }\n" % delay_ms)
        return gen_err(ldf, cfg_text())

    def test_slot_strict_boundary(self):
        """T:slot_strict_boundary: T_base 0.125 ms, N = 4: T_Frame_Maximum = 6.125 ms = 49 bases exactly: 49 invalid, 50 valid"""
        exc = self.frame4("6.125")                       # n = 49
        self.assertIsNotNone(exc)
        self.assertRegex(str(exc), r"c\.ldf:\d+: V-12: schedule 'Run': delay 6\.125 ms of frame 'F' is not longer than its "
                                   r"maximum frame time plus jitter \(6\.125 ms at 19200 bit/s\); the smallest valid slot at "
                                   r"0\.125 ms is 50 time bases")
        self.assertIsNone(self.frame4("6.25"))           # n = 50
        self.assertIsNotNone(self.frame4("6"))           # n = 48

    def test_jitter_counts(self):
        ldf = small_ldf(tb="1", jit="1", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 8 {\n    a, 0;\n  }\n",
                        schedules="  Run {\n    F delay 10 ms;\n  }\n")
        self.assertIsNotNone(gen_err(ldf, cfg_text()))           # 10 ms is not longer than 9.04 + 1
        self.assertIsNone(gen_err(ldf.replace("delay 10 ms", "delay 11 ms"), cfg_text()))

    def test_go_to_sleep_slot_is_the_smallest_valid_one(self):
        """LP-8.2 / B3: not a ceiling: at jitter 0 and 1 ms the slot is 10 bases; a boundary case makes the difference"""
        ldf = small_ldf(tb="1", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 8 {\n    a, 0;\n  }\n",
                        schedules="  Run {\n    F delay 10 ms;\n  }\n")
        with TempDir() as d:
            generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text()), os.path.join(d, "out"))
            text = read(os.path.join(d, "out", "lin_cfg.c"))
        self.assertRegex(text, r"static const lin_schedule_data_t s_lin_sch_LI0_GOTO_SLEEP_SCHEDULE\[1\] =\n\{\n"
                               r"    /\* go-to-sleep command \(10 ms\) \*/\n    \{ 1U, 10U, \{ 0U, 255U,")
        # at a 0.125 ms base: 9.0417 ms needs 73 bases (72 * 0.125 = 9.0 ms is not enough)
        self.assertEqual(min_slots(8, Fraction(1, 8), Fraction(0)), 73)
        # exact integer need: jitter chosen so that need / T_base is an integer, e.g. T_base = need: n = 2, not 1
        need = frame_max_time_ms(8)
        self.assertEqual(min_slots(8, need, Fraction(0)), 2)
        self.assertEqual(min_slots(8, need / 2, Fraction(0)), 3)

    def test_go_to_sleep_slot_at_a_fine_time_base(self):
        ldf = small_ldf(tb="0.125", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 8 {\n    a, 0;\n  }\n",
                        schedules="  Run {\n    F delay 10 ms;\n  }\n")
        with TempDir() as d:
            generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text()), os.path.join(d, "out"))
            text = read(os.path.join(d, "out", "lin_cfg.c"))
        self.assertRegex(text, r"/\* go-to-sleep command \(9\.125 ms\) \*/\n    \{ 1U, 73U,")

    def test_time_base_note_v13(self):
        """T:time_base_mismatch_warning: an actual time base more than 1 % from the LDF's is a warning, within 1 % none (the
        slots are counted in declared bases, so 10 ms stays n = 10 whatever the actual period)"""
        ldf = small_ldf(tb="1", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 8 {\n    a, 0;\n  }\n",
                        schedules="  Run {\n    F delay 10 ms;\n  }\n")
        res, _d = gen(ldf, cfg_text(li0_extra="time_base_ms = 1.08\n"))
        w = [x for x in res.warnings if "V-13" in x]
        self.assertEqual(len(w), 1, res.warnings)
        self.assertRegex(w[0], r"c\.toml:\d+: V-13: LI0: the actual time base 1\.08 ms differs from the 1 ms the LDF declares "
                               r"\(\S*c\.ldf line \d+\) by more than 1 %")
        res, _d = gen(ldf, cfg_text(li0_extra="time_base_ms = 1.005\n"))
        self.assertEqual([x for x in res.warnings if "V-13" in x], [])
        res, _d = gen(ldf, cfg_text(li0_extra="time_base_ms = 1.01\n"))             # exactly 1 %: not "more than"
        self.assertEqual([x for x in res.warnings if "V-13" in x], [])


class J3068Checks(unittest.TestCase):
    """V-17 and V-18 (LP-3.5): applied to LDFs with a schedule named Ver, Init or Op."""

    SIG = "  s1: 8, 0, M, S;\n  s2: 8, 0, S, M;\n"
    FRM = ("  SeStatus: 1, M, 8 {\n    s1, 0;\n  }\n  EvStatus: 2, S, 8 {\n    s2, 0;\n  }\n"
           "  Other: 3, M, 8 {\n  }\n")

    def ldf(self, op, extra=""):
        return small_ldf(tb="1", signals=self.SIG, frames=self.FRM, schedules="  Op {\n%s  }\n%s" % (op, extra))

    @staticmethod
    def slots(*pairs):
        return "".join("    %s delay %s ms;\n" % p for p in pairs)

    def test_period_multiple_of_20_ms(self):
        """T:j3068_period_not_mains_multiple"""
        ldf = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 10)))            # 20 ms
        exc = gen_err(ldf, cfg_text())
        self.assertRegex(str(exc), r"c\.ldf:%d: V-17: schedule 'Op' repeats every 20 ms, an integer multiple of 20 ms" % line_of(ldf, "Op {"))

    def test_period_multiple_of_a_sixtieth_of_a_second(self):
        ldf = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 10), ("SeStatus", 10), ("EvStatus", 10), ("SeStatus", 10)))   # 50 ms
        exc = gen_err(ldf, cfg_text())
        self.assertRegex(str(exc), r"V-17: schedule 'Op' repeats every 50 ms, an integer multiple of 16\.6667 ms")

    def test_ok_and_warn_mode(self):
        ok = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 11), ("SeStatus", 10), ("EvStatus", 10), ("Other", 11)))    # 52 ms
        self.assertIsNone(gen_err(ok, cfg_text()))
        bad = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 10)))
        res, _d = gen(bad, cfg_text(core='profile_checks = "warn"'))
        self.assertTrue([w for w in res.warnings if "V-17" in w], res.warnings)

    def test_not_applied_without_a_j3068_schedule(self):
        ldf = small_ldf(tb="1", signals=self.SIG, frames=self.FRM,
                        schedules="  Mine {\n%s  }\n" % self.slots(("SeStatus", 10), ("EvStatus", 10)))
        self.assertIsNone(gen_err(ldf, cfg_text()))

    def test_op_status_rate(self):
        """T:j3068_op_status_rate: SeStatus and EvStatus at least nine times per second: gap at most 1000/9 ms, wrap-around included"""
        ldf = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 10), ("Other", 11), ("Other", 11), ("Other", 11), ("Other", 11),
                                  ("Other", 11), ("Other", 11), ("Other", 11), ("Other", 11), ("Other", 11), ("Other", 11)))
        exc = gen_err(ldf, cfg_text())                    # period 130 ms: one SeStatus per cycle
        self.assertRegex(str(exc), r"V-18: in schedule 'Op' frame 'SeStatus' has a gap of 130 ms between starts, more than 111\.111 ms")
        # twice per cycle, 61 and 80 ms apart (wrap-around included): fine
        ok = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 11), ("Other", 10), ("Other", 10), ("Other", 10), ("Other", 10),
                                 ("SeStatus", 11), ("EvStatus", 10), ("Other", 11), ("Other", 11), ("Other", 11)))
        self.assertIsNone(gen_err(ok, cfg_text()))
        # a gap that only shows up across the wrap-around: starts at 0 and 10 ms, period 141 ms, so 131 ms from the second to the first
        wrap = self.ldf(self.slots(("SeStatus", 10), ("SeStatus", 10), *[("Other", 11)] * 11))
        exc = gen_err(wrap, cfg_text())
        self.assertIsNotNone(exc)
        self.assertRegex(str(exc), r"V-18: in schedule 'Op' frame 'SeStatus' has a gap of 131 ms")

    def test_checked_against_the_actual_time_base(self):
        """The count n comes from the declared base, the period is n * T_act: 10 + 10 declared ms is 20 ms (V-17) at 1 ms ticks
        and 21.6 ms at 1.08 ms ticks, which is allowed"""
        ldf = self.ldf(self.slots(("SeStatus", 10), ("EvStatus", 10)))
        exc = gen_err(ldf, cfg_text())
        self.assertIn("V-17", str(exc))
        res, _d = gen(ldf, cfg_text(li0_extra="time_base_ms = 1.08\n"))
        self.assertEqual(res.files, ["frames.json", "lin_app_names.h", "lin_cfg.c", "lin_cfg.h"])


class Limits(unittest.TestCase):
    def test_limits_reject_beyond_core(self):
        """T:limits_reject_beyond_core"""
        # 255 slots in one schedule
        ldf = small_ldf(tb="1", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 8 {\n    a, 0;\n  }\n",
                        schedules="  Big {\n" + "    F delay 10 ms;\n" * 255 + "  }\n")
        self.assertRegex(str(gen_err(ldf, cfg_text())), r"schedule table 'Big' has 255 slots \(at most 254\)")
        # more signal flags than the core's 8-bit flag offsets
        sigs = "".join("  s%d_%d: 1, 0, M, S;\n" % (f, k) for f in range(60) for k in range(8))
        frames = "".join("  F%d: %d, M, 1 {\n%s  }\n" % (f, f, "".join("    s%d_%d, %d;\n" % (f, k, k) for k in range(8))) for f in range(60))
        ldf = small_ldf(tb="1", signals=sigs, frames=frames, schedules="  Run {\n    F0 delay 10 ms;\n  }\n")
        self.assertIsNone(gen_err(ldf, cfg_text()))                                          # frame flags: fine
        exc = gen_err(ldf, cfg_text(li0_extra='signal_flags = "all"\n'))
        self.assertRegex(str(exc), r"V-15: 480 signal flags exceed the core's 8-bit flag offsets \(at most 254\)")
        # a frame buffer and 61 frame entries are fine
        res, _d = gen(ldf, cfg_text())
        self.assertIn("lin_cfg.c", res.files)


class Names(unittest.TestCase):
    def test_bytearray_init_order(self):
        """T:bytearray_init_order (LP-5.6): element 0 is the lowest-numbered frame byte"""
        ldf = small_ldf(tb="1", signals="  b: 24, {0x11, 0x22, 0x33}, M, S;\n  c: 8, 0x44, M, S;\n",
                        frames="  F: 5, M, 6 {\n    c, 0;\n    b, 16;\n  }\n", schedules="  Run {\n    F delay 10 ms;\n  }\n")
        with TempDir() as d:
            generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text()), os.path.join(d, "out"))
            text = read(os.path.join(d, "out", "lin_cfg.c"))
        self.assertIn("0x44U, 0xFFU, 0x11U, 0x22U, 0x33U, 0xFFU", text)          # bytes no signal covers are all ones (LP-5.7)

    @unittest.skipUnless(compilers(), "no C compiler")
    def test_multiframe_plain_read_rejected(self):
        """T:multiframe_plain_read_rejected: a plain read of a received multi-frame signal does not compile; per-frame reads do"""
        cc = compilers()[0]
        with TempDir() as d:
            gdir = os.path.join(d, "g")
            generate([BUS_LDF], DUAL_TOML, gdir)
            def build(body):
                src = write(d, "t.c", '#include "lin_app_names.h"\nvoid f(void)\n{\n    volatile unsigned v;\n    %s\n}\n' % body)
                return run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror=implicit-function-declaration", "-I" + gdir,
                            "-I" + STUBS] + ["-I" + p for p in INCLUDES] + ["-c", src, "-o", os.path.join(d, "t.o")])
            self.assertEqual(build("v = l_u8_rd_LI1_CmdByte_CmdA(); v = l_u8_rd_LI1_CmdByte_CmdC(); l_u8_wr_LI1_CmdByte(3);").returncode, 0)
            r = build("v = l_u8_rd_LI1_CmdByte();")           # LI1's node only subscribes to CmdByte
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stderr, r"l_u8_rd_LI1_CmdByte")
            self.assertEqual(build("v = l_u8_rd_LI0_CmdByte();").returncode, 0)          # a published one is fine


if __name__ == "__main__":
    unittest.main()
