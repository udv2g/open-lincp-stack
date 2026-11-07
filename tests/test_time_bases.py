# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Spec revision 2: two time bases. The slot count is n = delay / T_decl (the LDF's declared base), the slot lasts
n * T_act on the wire (T_act = the period of l_sch_tick, `time_base_ms`, read exactly); V-12a checks the integer, V-12b the fit
with T_act; the go-to-sleep slot, V-17 and V-18 use T_act; LIN_LIx_TIME_BASE_US is T_act rounded to the nearest microsecond;
V-13 stays a warning. Test names follow the T:<name> index of spec/lincp-profile.md section 14."""
import json
import os
import re
import unittest
from fractions import Fraction

from support import TempDir, generate, read, write
from lingen.config import parse_config_text
from lingen.diag import GenError
from lingen.model import frame_max_time_ms, min_slots

from test_config_and_slot_rules import cfg_text, gen, gen_err, small_ldf

# The shape of the J3068/2 LDF that matters here: status frames and the schedule `Op` of 52 declared ms (10, 11, 10, 11, 10).
SIG = "  s1: 8, 0, M, S;\n  s2: 8, 0, S, M;\n  s3: 8, 0, S, M;\n"
FRM = ("  SeStatus: 1, M, 8 {\n    s1, 0;\n  }\n  EvStatus: 2, S, 8 {\n    s2, 0;\n  }\n"
       "  EvPresentCurrents: 3, S, 8 {\n    s3, 0;\n  }\n")
OP = ("  Op {\n    SeStatus delay 10 ms;\n    EvStatus delay 11 ms;\n    SeStatus delay 10 ms;\n    EvStatus delay 11 ms;\n"
      "    EvPresentCurrents delay 10 ms;\n  }\n")
DUAL_LEGACY = "time_base_ms = 1.0833\n"
LI1 = '[interface.LI1]\nnode = "M"\nrole = "commander"\nhardware = 1\ntime_base_ms = %s\n'

def op_ldf(tb="1", schedules=OP, jit="0"):
    return small_ldf(tb=tb, jit=jit, signals=SIG, frames=FRM, schedules=schedules)


def json_of(d):
    return json.loads(read(os.path.join(d, "out", "frames.json")))


def schedule(doc, itf, name):
    return [s for s in doc["interfaces"][itf]["schedules"] if s["name"] == name][0]


class LegacyTick(unittest.TestCase):
    """T:legacy_tick_accepted and T:go_to_sleep_slot_actual_tick: an application whose tick is not the declared one, a 1.0833 ms tick against a declared 1 ms."""

    def check_legacy(self, ldf, cfg):
        res, d = gen(ldf, cfg)
        v13 = [w for w in res.warnings if "V-13" in w]
        self.assertEqual(len(v13), 1, res.warnings)                 # once per build, not once per interface
        self.assertRegex(v13[0], r"V-13: LI0, LI1: the actual time base 1\.0833 ms differs from the 1 ms the LDF declares")
        return res

    def dual_cfg(self, tb):
        return cfg_text(li0_extra="time_base_ms = %s\n" % tb, li1=LI1 % tb)

    def test_legacy_tick_accepted(self):
        with TempDir() as d:
            res = self.check_legacy(op_ldf(), self.dual_cfg("1.0833"))
            ldf = write(d, "c.ldf", op_ldf())
            generate([ldf], write(d, "c.toml", self.dual_cfg("1.0833")), os.path.join(d, "out"))
            doc = json_of(d)
            header = read(os.path.join(d, "out", "lin_cfg.h"))
            for k in (0, 1):
                itf = doc["interfaces"][k]
                self.assertEqual((itf["time_base_us"], itf["declared_time_base_ms"]), (1083, 1.0))
                self.assertEqual(itf["time_base_ms"], 1.0833)
                op = schedule(doc, k, "Op")
                self.assertEqual([s["ticks"] for s in op["slots"]], [10, 11, 10, 11, 10])         # counted in declared bases
                self.assertAlmostEqual(sum(s["delay_ms"] for s in op["slots"]), 56.3316, places=9)   # 52 * 1.0833 on the wire
                self.assertRegex(header, r"#define LIN_LI%d_TIME_BASE_US 1083U" % k)
        # V-17 and V-18 passed with the default profile_checks = "error": 56.3316 ms is no multiple of 20 ms or 1/60 s,
        # and the status frames start 21.666 / 22.7493 ms apart.

    def test_legacy_slots_all_ten_ticks(self):
        """the spec's wording: a schedule of `delay 10 ms` slots is n = 10, 10, ... and each lasts 10.833 ms"""
        ldf = op_ldf(schedules="  Run {\n" + "    SeStatus delay 10 ms;\n" * 6 + "  }\n")
        res, d = gen(ldf, cfg_text(li0_extra=DUAL_LEGACY))
        with TempDir() as d2:
            generate([write(d2, "c.ldf", ldf)], write(d2, "c.toml", cfg_text(li0_extra=DUAL_LEGACY)), os.path.join(d2, "out"))
            run = schedule(json_of(d2), 0, "Run")
        self.assertEqual([s["ticks"] for s in run["slots"]], [10] * 6)
        for s in run["slots"]:
            self.assertAlmostEqual(s["delay_ms"], 10.833, places=9)
        self.assertEqual(len([w for w in res.warnings if "V-13" in w]), 1)

    def test_legacy_tick_slot_fit_uses_the_actual_tick(self):
        """V-12c is the LDF's own check (declared base): 9 declared ms of an 8-byte frame (9.0417 ms) is refused whatever T_act is, even one
        at which it would fit on the wire (9 * 1.0833 = 9.7497 ms). V-12b then judges what is left on the actual base."""
        ldf = op_ldf(schedules="  Run {\n    SeStatus delay 9 ms;\n  }\n")
        for extra in ("", DUAL_LEGACY):
            self.assertRegex(str(gen_err(ldf, cfg_text(li0_extra=extra))),
                             r"V-12: schedule 'Run': delay 9 ms of frame 'SeStatus' is not longer than its maximum frame time plus jitter "
                             r"\(9\.04167 ms at 19200 bit/s\); the smallest valid slot at 1 ms is 10 time bases")
        # ...and the other way: a slot that is long enough at 1 ms is too short at a faster tick
        ldf = op_ldf(schedules="  Run {\n    SeStatus delay 10 ms;\n  }\n")
        exc = gen_err(ldf, cfg_text(li0_extra="time_base_ms = 0.9\n"))              # 10 * 0.9 = 9 ms
        self.assertRegex(str(exc), r"V-12: schedule 'Run': delay 10 ms of frame 'SeStatus' \(10 time bases of 0\.9 ms: 9 ms on the wire\) "
                                   r"is not longer than its maximum frame time plus jitter \(9\.04167 ms at 19200 bit/s\); "
                                   r"the smallest valid slot at 0\.9 ms is 11 time bases")

    def test_go_to_sleep_slot_actual_tick(self):
        """T:go_to_sleep_slot_actual_tick: the smallest n with n * T_act > jitter + T_Frame_Maximum(8): 9 ticks at 1.0833 ms, 10 at 1 ms"""
        self.assertEqual(min_slots(8, Fraction("1.0833"), Fraction(0)), 9)           # 9.7497 ms; 8 ticks = 8.6664 ms is too short
        self.assertEqual(min_slots(8, Fraction(1), Fraction(0)), 10)
        for tb, n in (("1.0833", 9), ("1", 10)):
            ldf = op_ldf()
            with TempDir() as d:
                generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text(li0_extra="time_base_ms = %s\n" % tb)),
                         os.path.join(d, "out"))
                gts = schedule(json_of(d), 0, "GOTO_SLEEP_SCHEDULE")
                text = read(os.path.join(d, "out", "lin_cfg.c"))
            self.assertEqual([s["ticks"] for s in gts["slots"]], [n])
            self.assertRegex(text, r"\{ \d+U, %dU, \{ 0U, 255U," % n)
        self.assertTrue(8 * Fraction("1.0833") < frame_max_time_ms(8) < 9 * Fraction("1.0833"))


class J3068OnTheActualTick(unittest.TestCase):
    """V-17 and V-18 are computed on the wire time n * T_act, not on the declared delays."""

    def test_v17_period_on_the_actual_tick(self):
        ldf = op_ldf(schedules="  Op {\n" + "    SeStatus delay 12 ms;\n" * 4 + "  }\n")           # 48 declared ms: fine at 1 ms
        self.assertIsNone(gen_err(ldf, cfg_text()))
        exc = gen_err(ldf, cfg_text(li0_extra="time_base_ms = 1.25\n"))                            # 60 ms on the wire: a multiple of 20
        self.assertRegex(str(exc), r"V-17: schedule 'Op' repeats every 60 ms, an integer multiple of 20 ms")

    def test_v18_gap_on_the_actual_tick(self):
        ldf = op_ldf(schedules="  Op {\n    SeStatus delay 11 ms;\n" + "    EvStatus delay 11 ms;\n" * 8 + "  }\n")    # 99 declared ms
        self.assertIsNone(gen_err(ldf, cfg_text()))                      # one SeStatus per 99 ms <= 111.11 ms (EvStatus likewise)
        exc = gen_err(ldf, cfg_text(li0_extra="time_base_ms = 1.2\n"))   # 118.8 ms on the wire
        self.assertRegex(str(exc), r"V-18: in schedule 'Op' frame 'SeStatus' has a gap of 118\.8 ms between starts, more than 111\.111 ms")


class TimeBaseReading(unittest.TestCase):
    """time_base_ms is read exactly and LIN_LIx_TIME_BASE_US is T_act rounded to the nearest microsecond."""

    def us(self, tb):
        ldf = op_ldf(schedules="  Run {\n    SeStatus delay 10 ms;\n  }\n")
        with TempDir() as d:
            generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text(li0_extra="time_base_ms = %s\n" % tb)),
                     os.path.join(d, "out"))
            text = read(os.path.join(d, "out", "lin_cfg.h"))
            doc = json_of(d)
        self.assertEqual(int(re.search(r"LIN_LI0_TIME_BASE_US (\d+)U", text).group(1)), doc["interfaces"][0]["time_base_us"])
        return doc["interfaces"][0]["time_base_us"]

    def test_rounded_to_the_nearest_microsecond(self):
        for tb, expect in (("1", 1000), ("1.0833", 1083), ("1.0835", 1084), ("1.0005", 1001), ("1.0004999", 1000), ("0.9995", 1000),
                           ("0.99949", 999), ("1.004", 1004)):
            with self.subTest(tb=tb):
                self.assertEqual(self.us(tb), expect)

    def test_not_a_whole_number_of_microseconds_is_fine(self):
        self.assertIsNone(gen_err(op_ldf(), cfg_text(li0_extra="time_base_ms = 1.0000001\n")))
        self.assertIsNone(gen_err(op_ldf(tb="1.0833", schedules="  Run {\n    SeStatus delay 10.833 ms;\n  }\n"), cfg_text()))

    def test_read_exactly_not_as_a_binary_float(self):
        """1.0833 is 10833/10000, and a literal with more digits than a double holds keeps them"""
        for text, expect in (("1.0833", Fraction(10833, 10000)), ("0.1", Fraction(1, 10)),
                             ("1.00000000000000000001", Fraction(100000000000000000001, 10 ** 20)), ("1e-3", Fraction(1, 1000)),
                             ("2", Fraction(2))):
            cfg = parse_config_text(('[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\ntime_base_ms = %s\n' % text).encode(), "c.toml")
            self.assertEqual(cfg.interfaces[0].time_base_ms, expect, text)

    def test_exact_slot_rule_with_a_decimal_base(self):
        """T_decl = T_act = 0.1 ms, jitter 0.1625 ms, one data byte: T_Frame_Maximum(1) + jitter = 3.9375 + 0.1625 = 4.1 ms exactly, which
        is 41 bases exactly: n = 41 is invalid and n = 42 valid. In binary floating point 41 * 0.1 = 4.1000000000000005 > 4.1 (wrong)."""
        def run(delay):
            ldf = small_ldf(tb="0.1", jit="0.1625", signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, 1 {\n    a, 0;\n  }\n",
                            schedules="  Run {\n    F delay %s ms;\n  }\n" % delay)
            return gen_err(ldf, cfg_text())
        self.assertGreater(41 * 0.1, 4.1)                                      # the trap this vector sets for float arithmetic
        exc = run("4.1")
        self.assertRegex(str(exc), r"V-12: schedule 'Run': delay 4\.1 ms of frame 'F' is not longer than its maximum frame time plus "
                                   r"jitter \(4\.1 ms at 19200 bit/s\); the smallest valid slot at 0\.1 ms is 42 time bases")
        self.assertIsNone(run("4.2"))
        self.assertEqual(min_slots(1, Fraction("0.1"), Fraction("0.1625")), 42)


class OnePercentLimit(unittest.TestCase):
    """V-13: more than 1 % apart (either way) is a warning, never an error; exactly 1 % is silent."""

    def v13(self, tb):
        res, _d = gen(op_ldf(), cfg_text(li0_extra="time_base_ms = %s\n" % tb))
        return [w for w in res.warnings if "V-13" in w]

    def test_boundaries(self):
        for tb, warns in (("1", False), ("1.01", False), ("1.0100001", True), ("0.99", False), ("0.9899999", True), ("1.5", True),
                          ("1.0833", True)):
            with self.subTest(tb=tb):
                self.assertEqual(len(self.v13(tb)), 1 if warns else 0)

    def test_message_names_both_bases_and_the_ratio(self):
        w = self.v13("1.0833")[0]
        self.assertRegex(w, r"c\.toml:\d+: V-13: LI0: the actual time base 1\.0833 ms differs from the 1 ms the LDF declares "
                            r"\(\S*c\.ldf line \d+\) by more than 1 %; slots will last 1\.0833 times as long as the LDF says")

    def test_still_an_error_for_a_responder_and_for_commanders_that_disagree(self):
        exc = gen_err(op_ldf(), cfg_text(role0="responder", node0="S", li0_extra="time_base_ms = 1.0833\n"))
        self.assertRegex(str(exc), r"c\.toml:\d+: V-13: time_base_ms only applies to a commander")
        exc = gen_err(op_ldf(), cfg_text(li0_extra="time_base_ms = 1.0833\n", li1=LI1 % "1.0834"))
        self.assertRegex(str(exc), r"V-13: LI0 and LI1 are both commanders with different time bases \(1\.0833 ms, 1\.0834 ms\)")

    def test_two_commanders_with_different_pairs_warn_once_each(self):
        """one warning per pair of bases: LI0 off by 8 %, LI1 matching its LDF"""
        res, _d = gen(op_ldf(), cfg_text(li0_extra="time_base_ms = 1.0833\n", li1=LI1 % "1.0833"))
        self.assertEqual(len([w for w in res.warnings if "V-13" in w]), 1)


class SlotCountLimit(unittest.TestCase):
    """n = delay / T_decl is an 8-bit field: 1..255 (V-12a), and the go-to-sleep slot must fit it as well (checked on T_act)."""

    @staticmethod
    def run_tb(tb, delay, length=8, act=None):
        ldf = small_ldf(tb=tb, signals="  a: 8, 0, M, S;\n", frames="  F: 5, M, %d {\n    a, 0;\n  }\n" % length,
                        schedules="  Run {\n    F delay %s ms;\n  }\n" % delay)
        return gen_err(ldf, cfg_text(li0_extra="" if act is None else "time_base_ms = %s\n" % act))

    def test_n_255_is_valid_and_256_is_not(self):
        self.assertIsNone(self.run_tb("0.0355", "9.0525"))                                # n = 255: 9.0525 ms > 9.04167 ms
        self.assertRegex(str(self.run_tb("0.0355", "9.088")), r"schedule 'Run': delay of 'F' is 256 time bases \(1\.\.255\)")
        self.assertRegex(str(self.run_tb("0.0355", "9.017")), r"V-12: schedule 'Run': delay 9\.017 ms of frame 'F' is not longer")   # n = 254

    def test_go_to_sleep_slot_at_the_8_bit_limit(self):
        """T_Frame_Maximum(8) = 9.041666... ms: 255 * 0.035458 = 9.04179 ms is just long enough, 255 * 0.035457 = 9.041535 ms is not"""
        self.assertEqual(min_slots(8, Fraction("0.035458"), Fraction(0)), 255)
        self.assertEqual(min_slots(8, Fraction("0.035457"), Fraction(0)), 256)
        self.assertIsNone(self.run_tb("0.035458", "3.971296", length=1))                  # 112 bases of a 1-byte frame; GTS slot n = 255
        exc = self.run_tb("0.035457", "3.971184", length=1)                                # 112 bases: fine for the frame, GTS needs 256
        self.assertRegex(str(exc), r"c\.ldf:6: time base 0\.035457 ms needs 256 time bases for the go-to-sleep slot \(at most 255\)")   # the LDF holds the base
        exc = self.run_tb("0.04", "4.48", length=1, act="0.035457")                       # the configuration holds it: its line
        self.assertRegex(str(exc), r"c\.toml:\d+: time base 0\.035457 ms needs 256 time bases for the go-to-sleep slot \(at most 255\)")

    def test_go_to_sleep_slot_checked_on_the_actual_tick(self):
        """declared 0.04 ms (go-to-sleep n would be 227), actual 0.0354 ms (needs 256): the limit is checked on T_act, not on T_decl"""
        self.assertIsNone(self.run_tb("0.04", "4", length=1))
        exc = self.run_tb("0.04", "4.48", length=1, act="0.0354")      # n = 112: 3.9648 ms on the wire, still a valid slot
        self.assertRegex(str(exc), r"c\.toml:\d+: time base 0\.0354 ms needs 256 time bases for the go-to-sleep slot \(at most 255\)")


if __name__ == "__main__":
    unittest.main()
