# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The generator's rules under spec revision 4: LDF syntax, the slot checks for every role, V-15, V-17 near misses, the V-19 realised window, the command line contract, staged output,
line numbers of every configuration key form, warning-free generated C, unused bits recessive.
Names follow the T:<name> index of spec/lincp-profile.md section 14; RV-ids name the defect (docs/reviews/DEFECTS.md) each test pins."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import support
from support import TempDir, compilers, generate, line_of, read, write
import lingen.generate as gen_module
from lingen.__main__ import main as lingen_main
from lingen.config import parse_config_text
from lingen.diag import GenError

from test_config_and_slot_rules import cfg_text, gen, gen_err, small_ldf

SIG = "  a: 8, 0, M, S;\n  b: 8, 0, S, M;\n"
FRM = "  FA: 1, M, 8 {\n    a, 0;\n  }\n  FB: 2, S, 8 {\n    b, 0;\n  }\n"
SCH = "  Norm {\n    FA delay 10 ms;\n    FB delay 10 ms;\n  }\n"


def ldf_text(nodes="  Master: M, 1 ms, 0 ms;\n  Slaves: S;\n", signals=SIG, frames=FRM, schedules=SCH, attrs="Node_attributes {\n}\n", extra_after="",
             before_nodes="", order=None):
    parts = {
        "head": 'LIN_description_file;\nLIN_protocol_version = "2.1";\nLIN_language_version = "2.1";\nLIN_speed = 19.2 kbps;\n',
        "Nodes": "Nodes {\n" + nodes + "}\n",
        "Signals": "Signals {\n" + signals + "}\n",
        "Frames": "Frames {\n" + frames + "}\n",
        "Node_attributes": attrs,
        "Schedule_tables": "Schedule_tables {\n" + schedules + "}\n",
    }
    seq = order or ["head", "Nodes", "Signals", "Frames", "Node_attributes", "Schedule_tables"]
    return "".join(parts[k] for k in seq) + extra_after


def run_cli(args, cwd=None):
    env = dict(os.environ, PYTHONPATH=support.SRC if hasattr(support, "SRC") else os.path.join(support.ROOT, "src"), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "lingen"] + args, capture_output=True, text=True, env=env, cwd=cwd)


class LdfSyntaxRules(unittest.TestCase):
    """spec/ldf-subset.md section 7: every row is an error at the offending line, worded 'syntax error: ...'"""

    def expect(self, ldf, needle, word, nth=1):
        """the error is at the nth line holding needle"""
        exc = gen_err(ldf, cfg_text())
        self.assertIsNotNone(exc, "accepted")
        self.assertRegex(str(exc), r"c\.ldf:%d: syntax error: .*%s" % (line_of(ldf, needle, nth), word))

    def test_ldf_repeated_nodes_line_error(self):
        """T:ldf_repeated_nodes_line_error (RV-C1-08): a second Master: or Slaves: line is an error, not a silent replacement"""
        self.expect(ldf_text(nodes="  Master: M, 1 ms, 0 ms;\n  Master: M, 2 ms, 0 ms;\n  Slaves: S;\n"), "Master: M, 2 ms", "second 'Master:'")
        self.expect(ldf_text(nodes="  Master: M, 1 ms, 0 ms;\n  Slaves: S;\n  Slaves: T;\n"), "Slaves: T", "second 'Slaves:'")

    def test_ldf_section_order_and_mandatory(self):
        """T:ldf_section_order_and_mandatory (RV-C1-09, RV-C2-07): LIN 9.2 order, no repeats, mandatory sections present"""
        self.expect(ldf_text(order=["head", "Nodes", "Frames", "Signals", "Node_attributes", "Schedule_tables"]), "Signals {", "section 'Signals' is out of order")
        self.expect(ldf_text(order=["head", "Nodes", "Signals", "Frames", "Schedule_tables", "Node_attributes"]), "Node_attributes {", "out of order")
        self.expect(ldf_text(extra_after="Schedule_tables {\n}\n"), "Schedule_tables {", "section 'Schedule_tables' is repeated", nth=2)
        for missing in ("Nodes", "Signals", "Frames", "Node_attributes", "Schedule_tables"):
            order = [k for k in ["head", "Nodes", "Signals", "Frames", "Node_attributes", "Schedule_tables"] if k != missing]
            exc = gen_err(ldf_text(order=order), cfg_text())
            self.assertIsNotNone(exc, missing)
            self.assertRegex(str(exc), r"c\.ldf:\d+: syntax error: the mandatory section '%s' is missing" % missing)
        text = ldf_text().replace('LIN_language_version = "2.1";\n', "")
        self.assertRegex(str(gen_err(text, cfg_text())), r"syntax error: the mandatory section 'LIN_language_version' is missing")

    def test_ldf_unknown_attribute_error(self):
        """T:ldf_unknown_attribute_error (RV-C1-07): a typo of response_error is an error"""
        attrs = "Node_attributes {\n  S {\n    respons_error = b;\n  }\n}\n"
        self.expect(ldf_text(attrs=attrs), "respons_error", "unknown node attribute 'respons_error'")
        ok = "Node_attributes {\n  S {\n    LIN_protocol = \"2.1\";\n    configured_NAD = 0x20;\n    P2_min = 50 ms;\n  }\n}\n"
        self.assertIsNone(gen_err(ldf_text(attrs=ok), cfg_text()))

    def test_ldf_duplicate_node_attributes_error(self):
        """T:ldf_duplicate_node_attributes_error (RV-C2-06): a second entry for a node, or a repeated attribute, is an error"""
        attrs = "Node_attributes {\n  S {\n    response_error = b;\n  }\n  S {\n    response_error = a;\n  }\n}\n"
        self.expect(ldf_text(attrs=attrs), "  S {", "second Node_attributes entry for node 'S'", nth=2)
        attrs = "Node_attributes {\n  S {\n    response_error = b;\n    response_error = a;\n  }\n}\n"
        self.expect(ldf_text(attrs=attrs), "response_error = a", "node attribute 'response_error' is repeated")
        attrs = "Node_attributes {\n  S {\n    configured_NAD = 1;\n    configured_NAD = 2;\n  }\n}\n"
        self.expect(ldf_text(attrs=attrs), "configured_NAD = 2", "node attribute 'configured_NAD' is repeated")

    def test_ldf_ignored_sections_syntax(self):
        """T:ldf_ignored_sections_syntax (RV-C2-07): an ignored section is parsed with its LIN 9.2 production; garbage is an error"""
        good = ("Diagnostic_signals {\n  MasterReqB0: 8, 0 ;\n}\nDiagnostic_frames {\n  MasterReq: 0x3c {\n    MasterReqB0, 0 ;\n  }\n}\n")
        encodings = ("Signal_encoding_types {\n  E1 {\n    logical_value, 0, \"off\" ;\n    logical_value, 1 ;\n"
                     "    physical_value, 0, 250, 1, -40, \"Amps\" ;\n    bcd_value ;\n    ascii_value ;\n  }\n}\n"
                     "Signal_representation {\n  E1: a, b ;\n}\n")
        base = ldf_text()
        text = base.replace("Frames {", good.split("Diagnostic_frames")[0] + "Frames {", 1)
        text = text.replace("Node_attributes {", "Diagnostic_frames" + good.split("Diagnostic_frames")[1] + "Node_attributes {", 1) + encodings
        self.assertIsNone(gen_err(text, cfg_text()))
        for what, bad in (("Diagnostic_signals { this is not a signal ; }\n", "Frames {"), ("Diagnostic_frames { X : 1 { 7 ; } }\n", "Node_attributes {")):
            exc = gen_err(base.replace(bad, what + bad, 1), cfg_text())
            self.assertRegex(str(exc), r"c\.ldf:\d+: ", what)
        for tail in ("Signal_encoding_types {\n  E1 {\n    garbage, 1 ;\n  }\n}\n", "Signal_representation {\n  E1 a ;\n}\n",
                     "Signal_encoding_types {\n  E1 {\n    logical_value, x ;\n  }\n}\n"):
            exc = gen_err(base + tail, cfg_text())
            self.assertIsNotNone(exc, tail)
            self.assertRegex(str(exc), r"c\.ldf:\d+: ")
        exc = gen_err(base + "Signal_encoding_types {\n  E1 {\n    garbage, 1 ;\n  }\n}\n", cfg_text())
        self.assertIn("syntax error", str(exc))

    def test_ascii_only_outside_comments_and_strings(self):
        """RV-C1-04: a non-ASCII digit or space is 'unexpected character' at its line, not a crash; comments and strings are not interpreted"""
        for ch in ("\u00b2", "\u0663", "\u2467", "\u00a0", "\u2028"):
            text = ldf_text().replace("Master: M, 1 ms", "Master: M, 1%s ms" % ch)
            exc = gen_err(text, cfg_text())
            self.assertRegex(str(exc), r"c\.ldf:6: unexpected character", repr(ch))
        text = ldf_text().replace("Nodes {", "// \u00b2 \u2028 comment\n/* \u0663 */\nNodes {", 1).replace("Slaves: S;", 'Slaves: S;\n  // \u2467\n', 1)
        self.assertIsNone(gen_err(text, cfg_text()))


class LdfLevelSlotChecks(unittest.TestCase):
    def test_ldf_level_slot_checks_all_roles(self):
        """T:ldf_level_slot_checks_all_roles: V-12a and V-12c are errors for the LDF of every interface, responder-only and inert included"""
        for sched, rx in (("  Norm {\n    FA delay 10.5 ms;\n  }\n", r"V-12: schedule 'Norm': delay 10\.5 ms of frame 'FA' is not a multiple of the 1 ms time base declared"),
                          ("  Norm {\n    FA delay 9 ms;\n  }\n", r"V-12: schedule 'Norm': delay 9 ms of frame 'FA' is not longer than its maximum frame time")):
            ldf = ldf_text(schedules=sched)
            inert = ('[interface.LI0]\nnode = "M"\nrole = "commander"\ninert = true\n'
                     '[interface.LI1]\nnode = "S"\nrole = "responder"\nhardware = 0\n')
            for label, cfg in (("commander", cfg_text()), ("responder", cfg_text(role0="responder", node0="S")), ("inert", inert)):
                exc = gen_err(ldf, cfg)
                self.assertIsNotNone(exc, label)
                self.assertRegex(str(exc), r"c\.ldf:\d+: " + rx, label)
        self.assertIsNone(gen_err(ldf_text(), cfg_text(role0="responder", node0="S")))

    def test_message_prints_the_delay_as_written(self):
        """RV-C1-01: a delay of 10.000001 ms is reported as 10.000001, not rounded to 10"""
        exc = gen_err(ldf_text(schedules="  Norm {\n    FA delay 10.000001 ms;\n  }\n"), cfg_text())
        self.assertIn("delay 10.000001 ms of frame 'FA' is not a multiple of the 1 ms time base", str(exc))


class V15AndFriends(unittest.TestCase):
    def test_schedule_tables_count_the_two_built_ins(self):
        """252 LDF schedules fit one commander (254 with the two built-in ones), 253 do not; the error is at the LDF's Schedule_tables"""
        def build(n):
            sched = "".join("  S%03d {\n    FA delay 10 ms;\n  }\n" % i for i in range(n))
            return ldf_text(schedules=sched)
        self.assertIsNone(gen_err(build(252), cfg_text()))
        exc = gen_err(build(253), cfg_text())
        self.assertRegex(str(exc), r"c\.ldf:\d+: V-15: 255 schedule tables \(at most 254; the two built-in ones")
        self.assertEqual(exc.line, line_of(build(253), "Schedule_tables {"))

    def test_frame_and_buffer_limits_are_not_validators(self):
        """at most 122 frame table entries and 960 buffer bytes can exist: no V-15 message for them is reachable"""
        frames = "".join("  F%d: %d, M, 8 {\n  }\n" % (i, i) for i in range(60))
        res, _d = gen(ldf_text(frames=frames, signals="", schedules="  Run {\n    F0 delay 10 ms;\n  }\n"), cfg_text())
        self.assertIn("lin_cfg.c", res.files)

    def test_signal_flag_overflow_names_the_key_that_asked_for_them(self):
        """RV-C1-06 (a): V-15 signal flags at the line of signal_flags, in the configuration"""
        sigs = "".join("  B%d: 1, 0, M, S;\n" % k for k in range(255))
        frames = "".join("  Fr%d: %d, M, 8 {\n%s  }\n" % (f, f + 1, "".join("    B%d, %d;\n" % (f * 64 + j, j) for j in range(64) if f * 64 + j < 255)) for f in range(4))
        toml = '# top comment\n[core]\ntimeout_unit_us = 500\n\n[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\nsignal_flags = "all"\n'
        exc = gen_err(ldf_text(signals=sigs, frames=frames, schedules="  Norm {\n    Fr0 delay 10 ms;\n  }\n"), toml)
        self.assertRegex(str(exc), r"c\.toml:9: V-15: 255 signal flags exceed the core's 8-bit flag offsets")

    def test_go_to_sleep_slot_error_blames_the_file_that_holds_the_time_base(self):
        """RV-C1-06 (b): the LDF's Master line when the base comes from the LDF, the configuration's key when it comes from there"""
        ldf = ldf_text(nodes="  Master: M, 0.03 ms, 0 ms;\n  Slaves: S;\n", frames="  FA: 1, M, 1 {\n    a, 0;\n  }\n  FB: 2, S, 8 {\n    b, 0;\n  }\n",
                       schedules="  Norm {\n    FA delay 3.96 ms;\n  }\n")
        exc = gen_err(ldf, cfg_text())
        self.assertRegex(str(exc), r"c\.ldf:6: time base 0\.03 ms needs 302 time bases for the go-to-sleep slot")
        ldf2 = ldf_text(nodes="  Master: M, 0.04 ms, 0 ms;\n  Slaves: S;\n", frames="  FA: 1, M, 1 {\n    a, 0;\n  }\n  FB: 2, S, 8 {\n    b, 0;\n  }\n",
                        schedules="  Norm {\n    FA delay 5.6 ms;\n  }\n")
        exc = gen_err(ldf2, cfg_text(li0_extra="time_base_ms = 0.0354\n"))
        self.assertRegex(str(exc), r"c\.toml:\d+: time base 0\.0354 ms needs 256 time bases for the go-to-sleep slot")


class IdleWindow(unittest.TestCase):
    """Revision 7 (RV-B-09): n = ceil(T_cfg / U) ticks; the realised interval (n*U, (n+1)*U] must have n*U >= 4 s (closed) and (n+1)*U < 10 s
    (open); less than 1 ms to either end is a warning"""

    def idle(self, ms, unit):
        toml = ('[core]\ntimeout_unit_us = %d\n[interface.LI0]\nnode = "S"\nrole = "responder"\nhardware = 0\nidle_timeout_ms = %d\n' % (unit, ms))
        return gen_err(ldf_text(), toml)

    def idle_res(self, ms, unit, d=None):
        toml = ('[core]\ntimeout_unit_us = %d\n[interface.LI0]\nnode = "S"\nrole = "responder"\nhardware = 0\nidle_timeout_ms = %d\n' % (unit, ms))
        return gen(ldf_text(), toml, d)[0]

    def test_idle_window_realised(self):
        """T:idle_window_realised (spec/config.md section 5: the table, revision 7)"""
        for ms, unit, ok in ((9999, 500, True), (10000, 500, False), (4000, 500, True), (5000, 500, True), (10000, 3000, False), (9990, 3000, True),
                             (9997, 3000, False), (9996, 3000, True), (4000, 3000, True), (10000, 1, False), (10000, 1000, False),
                             (9999, 2000, False),
                             (9999, 1000, False), (9998, 2000, False),        # accepted by revision 6 (a realised upper end of exactly 10.000 s): refused now
                             (9998, 1000, True), (9996, 2000, True), (9997, 2000, False)):
            with self.subTest(ms=ms, unit=unit):
                exc = self.idle(ms, unit)
                self.assertEqual(exc is None, ok, exc)
        exc = self.idle(10000, 3000)
        self.assertRegex(str(exc), r"c\.toml:\d+: V-19: idle_timeout_ms 10000 at timeout_unit_us 3000 is 3334 ticks and realises the interval "
                                   r"\(10002 ms, 10005 ms\]")
        exc = self.idle(10000, 500)
        self.assertIn("(10000 ms, 10000.5 ms]", str(exc))

    def test_open_upper_end_names_interval_and_end(self):
        """T:idle_window_realised, revision 7: n*U >= 4 s and (n+1)*U < 10 s. An interval that ends at exactly 10.000 s is refused (9999 ms at 1000 us,
        n = 9999, (9999, 10000]; 9997 and 9998 ms at 2000 us, n = 4999, (9998, 10000]); the message names the interval and the end that failed"""
        for ms, unit, n, low, high in ((9999, 1000, 9999, "9999", "10000"), (9997, 2000, 4999, "9998", "10000"), (9998, 2000, 4999, "9998", "10000"),
                                       (10000, 1000, 10000, "10000", "10001"), (9999, 2000, 5000, "10000", "10002")):
            with self.subTest(ms=ms, unit=unit):
                exc = self.idle(ms, unit)
                self.assertIsNotNone(exc, "accepted")
                self.assertEqual(-(-ms * 1000 // unit), n)
                self.assertEqual((n + 1) * unit, int(high) * 1000)
                self.assertRegex(str(exc), r"c\.toml:\d+: V-19: idle_timeout_ms %d at timeout_unit_us %d is %d ticks and realises the interval "
                                           r"\(%s ms, %s ms\]" % (ms, unit, n, low, high))
                self.assertRegex(str(exc), r"its upper end %s ms is not below 10000 ms" % high)         # the end that failed
                self.assertNotIn("lower end", str(exc))
        exc = self.idle(10000, 1)                                          # V-15 comes first
        self.assertRegex(str(exc), r"V-15")

    def test_largest_accepted_values_and_their_tick_counts(self):
        """T:idle_window_realised, revision 7: the largest whole-millisecond values accepted are 9999, 9998, 9996, 9996 ms at 500, 1000, 2000,
        3000 us; each emits n = ceil(T/U) ticks into lin_cfg.c"""
        for ms, unit, n in ((9999, 500, 19998), (9998, 1000, 9998), (9996, 2000, 4998), (9996, 3000, 3332)):
            with self.subTest(ms=ms, unit=unit):
                self.assertEqual(-(-ms * 1000 // unit), n)
                self.assertLess((n + 1) * unit, 10000000)                    # the realised upper end is below 10 s
                self.assertIsNotNone(self.idle(ms + 1, unit))                # and one more millisecond is refused
                with TempDir() as d:
                    self.idle_res(ms, unit, d)
                    with open(os.path.join(d, "out", "lin_cfg.c"), encoding="utf-8") as fh:
                        self.assertRegex(fh.read(), r"\b%dU\b" % n)           # the emitted idle tick count

    def test_idle_margin_warning(self):
        """T:idle_margin_warning (revision 7): an accepted configuration with less than 1 ms to either end draws one V-19 warning per interface that
        names both margins; never an error; nothing for a configuration with 1 ms or more (the default 5000 ms at 500 us included)"""
        warned = ((4000, 500, "0", "5999\\.5"), (4000, 1000, "0", "5999"), (4000, 2000, "0", "5998"), (9999, 500, "5999", "0\\.5"))
        for ms, unit, m_lo, m_hi in warned:
            with self.subTest(ms=ms, unit=unit, warned=True):
                res = self.idle_res(ms, unit)
                w = [x for x in res.warnings if "V-19" in x]
                self.assertEqual(len(w), 1, res.warnings)
                self.assertIn("margin", w[0])
                self.assertRegex(w[0], r"c\.toml:\d+: V-19: LI0: idle_timeout_ms %d at timeout_unit_us %d " % (ms, unit))
                self.assertRegex(w[0], r"a margin of %s ms to the 4000 ms end and a margin of %s ms to the 10000 ms end" % (m_lo, m_hi))
        for ms, unit in ((5000, 500), (4001, 500), (9998, 500), (9998, 1000), (9996, 2000), (9996, 3000), (4000, 3000)):
            with self.subTest(ms=ms, unit=unit, warned=False):
                res = self.idle_res(ms, unit)
                self.assertEqual([x for x in res.warnings if "V-19" in x or "margin" in x], [], res.warnings)

    def test_idle_margin_warning_per_interface_and_exit_status(self):
        """T:idle_margin_warning: one warning per responder interface, and the exit status stays 0 (the command line prints it as a warning)"""
        ldf = ldf_text()
        toml = ('[core]\ntimeout_unit_us = 500\n[interface.LI0]\nnode = "S"\nrole = "responder"\nhardware = 0\nidle_timeout_ms = 4000\n'
                '[interface.LI1]\nnode = "S"\nrole = "responder"\nhardware = 1\nidle_timeout_ms = 9999\n')
        res = gen(ldf, toml)[0]
        w = [x for x in res.warnings if "V-19" in x]
        self.assertEqual(len(w), 2, res.warnings)
        self.assertRegex(w[0], r"V-19: LI0: .*4000 ms")
        self.assertRegex(w[1], r"V-19: LI1: .*9999 ms")
        with TempDir() as d:
            write(d, "c.ldf", ldf)
            write(d, "c.toml", toml)
            r = run_cli(["--ldf", os.path.join(d, "c.ldf"), "--config", os.path.join(d, "c.toml"), "--out", os.path.join(d, "out")])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(re.findall(r"^warning: .*V-19: .*margin", r.stderr, re.M)), 2, r.stderr)

    def test_realised_interval_of_every_accepted_value_is_inside_the_window(self):
        for unit in (100, 500, 750, 1000, 2500, 3000, 4999, 65535):
            for ms in (4000, 4001, 5000, 7777, 9000, 9998, 9999, 10000):
                exc = self.idle(ms, unit)
                n = -(-ms * 1000 // unit)
                inside = n * unit >= 4000000 and (n + 1) * unit < 10000000
                if exc is None:
                    self.assertTrue(inside, (ms, unit))
                elif "V-19: idle_timeout_ms" in str(exc):
                    self.assertFalse(inside, (ms, unit))


class NearMains(unittest.TestCase):
    """V-17 is formal (exact), and a period within one T_act of a multiple of 20 ms or of 1/60 s is a warning that profile_checks does not touch"""

    FRM2 = ("  SeStatus: 1, M, 1 {\n    s1, 0;\n  }\n  EvStatus: 2, S, 1 {\n    s2, 0;\n  }\n")
    SIG2 = "  s1: 8, 0, M, S;\n  s2: 8, 0, S, M;\n"

    def ops(self, *delays, tb="1", extra=""):
        slots = "".join("    %s delay %s ms;\n" % ("SeStatus" if i % 2 == 0 else "EvStatus", d) for i, d in enumerate(delays))
        return gen(ldf_text(nodes="  Master: M, %s ms, 0 ms;\n  Slaves: S;\n" % tb, signals=self.SIG2, frames=self.FRM2, schedules="  Op {\n%s  }\n" % slots),
                   cfg_text(core='profile_checks = "error"' if not extra else extra))[0]

    def test_j3068_period_near_mains_warns(self):
        """T:j3068_period_near_mains_warns"""
        res = self.ops(10, 11, 10, 11, 10)                       # 52 ms: 2 ms from 50 ms = 3 x 1/60 s, 8 ms from 60 ms: neither within a tick
        self.assertEqual([w for w in res.warnings if "V-17" in w], [])
        res = self.ops(11, 11, 11, 11, 7)                        # 51 ms: within 1 ms of 50 ms = 3 x (1/60 s)
        w = [x for x in res.warnings if "V-17" in x]
        self.assertEqual(len(w), 1, res.warnings)
        self.assertRegex(w[0], r"c\.ldf:\d+: V-17: schedule 'Op' repeats every 51 ms, within one time base \(1 ms\) of 3 x 16\.6667 ms")
        res = self.ops(11, 11, 11, 11, 12)                       # 56 ms: 4 ms from 3 x 1/60 s and 4 ms from 60 ms: not near
        self.assertEqual([x for x in res.warnings if "V-17" in x], [], res.warnings)
        res = self.ops(10, 10, 10, 11)                           # 41 ms: 1 ms from 40 ms = 2 x 20 ms
        w = [x for x in res.warnings if "V-17" in x]
        self.assertEqual(len(w), 1, res.warnings)
        self.assertIn("within one time base (1 ms) of 2 x 20 ms", w[0])
        exc = gen_err(ldf_text(nodes="  Master: M, 1 ms, 0 ms;\n  Slaves: S;\n", signals=self.SIG2, frames=self.FRM2,
                               schedules="  Op {\n    SeStatus delay 10 ms;\n    EvStatus delay 10 ms;\n  }\n"), cfg_text())
        self.assertRegex(str(exc), r"V-17: schedule 'Op' repeats every 20 ms, an integer multiple of 20 ms")        # the formal check is still an error

    def test_near_miss_warns_even_when_profile_checks_is_warn(self):
        res = self.ops(11, 11, 11, 11, 7, extra='profile_checks = "warn"')
        self.assertEqual(len([w for w in res.warnings if "V-17" in w]), 1)


class CliContract(unittest.TestCase):
    """spec/config.md section 6: exit 0, 1 (file:line, never a traceback), 2 usage, 70 internal error; staged output; --ldf rules"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lingen-r5-")
        self.d = self.tmp.name
        self.ldf = write(self.d, "bus.ldf", ldf_text())
        self.cfg = write(self.d, "c.toml", cfg_text())

    def tearDown(self):
        self.tmp.cleanup()

    def test_exit_status_internal_error(self):
        """T:exit_status_internal_error: a failing hook is one 'internal error:' line, exit 70, nothing left behind"""
        out = os.path.join(self.d, "out")
        def boom(files):
            raise RuntimeError("deliberate\nfailure")
        gen_module._HOOK_BEFORE_WRITE = boom
        try:
            import io
            err = io.StringIO()
            old = sys.stderr
            sys.stderr = err
            try:
                rc = lingen_main(["--ldf", self.ldf, "--config", self.cfg, "--out", out])
            finally:
                sys.stderr = old
        finally:
            gen_module._HOOK_BEFORE_WRITE = None
        self.assertEqual(rc, 70)
        self.assertEqual(err.getvalue().strip(), "internal error: RuntimeError: deliberate failure")
        self.assertFalse(os.path.exists(out) and os.listdir(out))

    def test_exit_status_0_1_2(self):
        out = os.path.join(self.d, "out")
        self.assertEqual(run_cli(["--ldf", self.ldf, "--config", self.cfg, "--out", out]).returncode, 0)
        r = run_cli(["--ldf", self.ldf, "--config", os.path.join(self.d, "nope.toml"), "--out", out])
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stderr, r"nope\.toml:1: cannot read the configuration: No such file")
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(run_cli(["--config"]).returncode, 2)

    def test_output_errors_are_diagnostics(self):
        """RV-C1-03: an --out that is a file, and a target that is a directory"""
        blocker = write(self.d, "blocker", "x")
        r = run_cli(["--ldf", self.ldf, "--config", self.cfg, "--out", blocker])
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stderr, r"blocker:1: cannot create the output directory")
        self.assertNotIn("Traceback", r.stderr)

    def test_output_staged_no_partial(self):
        """T:output_staged_no_partial (RV-C2-02): a failed run leaves the earlier generation untouched and no new file"""
        out = os.path.join(self.d, "out")
        self.assertEqual(run_cli(["--ldf", self.ldf, "--config", self.cfg, "--out", out]).returncode, 0)
        os.remove(os.path.join(out, "frames.json"))
        os.makedirs(os.path.join(out, "frames.json"))
        # the directory in the way of frames.json must make the whole run fail without touching the three others
        write(self.d, "bus.ldf", ldf_text(schedules="  Norm {\n    FA delay 10 ms;\n    FB delay 10 ms;\n    FA delay 12 ms;\n  }\n"))
        before = {n: read(os.path.join(out, n)) for n in ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h")}
        r = run_cli(["--ldf", self.ldf, "--config", self.cfg, "--out", out])
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stderr, r"frames\.json:1: cannot write the output: it is a directory")
        self.assertEqual({n: read(os.path.join(out, n)) for n in before}, before)
        self.assertEqual(sorted(n for n in os.listdir(out) if n.endswith(".tmp") or n.startswith(".")), [])

    def test_no_temporary_files_remain_after_success_or_failure(self):
        out = os.path.join(self.d, "out")
        run_cli(["--ldf", self.ldf, "--config", self.cfg, "--out", out])
        self.assertEqual(sorted(os.listdir(out)), ["frames.json", "lin_app_names.h", "lin_cfg.c", "lin_cfg.h"])

    def test_ldf_selection_rules(self):
        """RV-C1-12: two --ldf with one base name are an error, an --ldf nothing selects is a warning"""
        os.makedirs(os.path.join(self.d, "a"))
        os.makedirs(os.path.join(self.d, "b"))
        a = write(os.path.join(self.d, "a"), "bus.ldf", ldf_text())
        b = write(os.path.join(self.d, "b"), "bus.ldf", ldf_text(schedules="  Norm {\n    FA delay 12 ms;\n  }\n"))
        two = write(self.d, "two.toml", '[interface.LI0]\nldf = "bus.ldf"\nnode = "M"\nrole = "commander"\nhardware = 0\n')
        r = run_cli(["--ldf", a, "--ldf", b, "--config", two, "--out", os.path.join(self.d, "o1")])
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stderr, r"bus\.ldf:1: two --ldf files have the base name 'bus\.ldf'")
        other = write(self.d, "other.ldf", ldf_text())
        r = run_cli(["--ldf", a, "--ldf", other, "--config", two, "--out", os.path.join(self.d, "o2")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stderr, r"warning: .*other\.ldf:1: this --ldf file is not selected by any interface")

    def test_nul_in_an_ldf_path_and_hostile_toml(self):
        """RV-C2-01 and RV-C2-03: no traceback"""
        cases = (('[interface.LI0]\nldf = "a\\u0000b"\nnode = "M"\nrole = "commander"\nhardware = 0\n', None),
                 ("x = " + "[" * 100000 + "]" * 100000 + "\n", None), ("[core]\ntimeout_unit_us = " + "9" * 5000 + "\n", None))
        for text, _ in cases:
            cfg = write(self.d, "h.toml", text)
            r = run_cli(["--config", cfg, "--out", os.path.join(self.d, "ho")] + ([] if "ldf =" in text else ["--ldf", self.ldf]))
            self.assertEqual(r.returncode, 1, r.stderr[:300])
            self.assertNotIn("Traceback", r.stderr)
            self.assertTrue(r.stderr.startswith(cfg + ":"), r.stderr[:200])


class ConfigLineNumbers(unittest.TestCase):
    """RV-C1-05 and RV-C2-08: every error names the line of the key, however it is written; only LF and CRLF end a line"""

    def line_of_error(self, text):
        try:
            parse_config_text(text.encode(), "c.toml")
        except GenError as exc:
            return exc.line
        self.fail("accepted")

    def test_keys_written_in_every_way(self):
        plain = '[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 999\n'
        self.assertEqual(self.line_of_error(plain), 4)
        dotted = 'interface.LI0.node = "M"\ninterface.LI0.role = "commander"\ninterface.LI0.hardware = 999\n'
        self.assertEqual(self.line_of_error(dotted), 3)
        under = '[interface]\nLI0.node = "M"\nLI0.role = "commander"\nLI0.hardware = 999\n'
        self.assertEqual(self.line_of_error(under), 4)
        inline = '# comment\n\ninterface = { LI0 = { node = "M", role = "commander", hardware = 999 } }\n'
        self.assertEqual(self.line_of_error(inline), 3)          # an inline table: the line it is written on, not line 1
        quoted = '[interface.LI0]\nnode = "M"\n"role" = "commander"\n"hardware" = 999\n'
        self.assertEqual(self.line_of_error(quoted), 4)
        spaced = '[ interface . "LI0" ]\nnode = "M"\nrole = "commander"\n  hardware   =   999\n'
        self.assertEqual(self.line_of_error(spaced), 4)
        multiline = '[core]\npatches = [\n  "commander-no-idle-sleep",\n  "nope",\n]\n[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n'
        self.assertEqual(self.line_of_error(multiline), 2)

    def test_unicode_line_separators_do_not_shift_the_lines(self):
        for sep in ("\u2028", "\u2029", "\u0085"):
            text = '# a comment with a separator%s inside\n[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 999\n' % sep
            self.assertEqual(self.line_of_error(text), 5, repr(sep))
        crlf = '[interface.LI0]\r\nnode = "M"\r\nrole = "commander"\r\nhardware = 999\r\n'
        self.assertEqual(self.line_of_error(crlf), 4)

    def test_section_names_allow_nothing_but_the_listed_characters(self):
        """RV-C2-05: not even a trailing newline"""
        base = '[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n%s'
        for name in ("X\\n", "X Y", "X\\t", "X\\u0000", "", "A;B", 'X"Y', "X\\u00e9"):
            with self.subTest(name=name):
                exc = None
                try:
                    parse_config_text((base % ('data_section = "%s"\n' % name)).encode(), "c.toml")
                except GenError as e:
                    exc = e
                self.assertIsNotNone(exc)
                self.assertEqual(exc.line, 5)
        for name in ("XGATE_DATA", "A-b.c,d$1", "_x"):
            parse_config_text((base % ('data_section = "%s"\n' % name)).encode(), "c.toml")


class Performance(unittest.TestCase):
    def test_a_hundred_thousand_unmapped_signals_take_seconds(self):
        """RV-C2-04: the warning list is a set, not a list scanned for every warning"""
        import time
        sigs = "".join("  U%d: 1, 0, M, S;\n" % i for i in range(100000))
        text = ldf_text(signals=SIG + sigs)
        t0 = time.time()
        res, _d = gen(text, cfg_text())
        self.assertLess(time.time() - t0, 60)
        self.assertEqual(len([w for w in res.warnings if "V-22" in w or "not mapped" in w]), 100000)


@unittest.skipUnless(compilers(), "no C compiler found")
class GeneratedCIsWarningFree(unittest.TestCase):
    """RV-C2-09 and RV-C2-10: lin_cfg.c under -Wconversion (clang) and GCC -O2 -Warray-bounds, including designs with a one-byte frame buffer"""

    CASES = {
        "dual": None,
        "no_signals": (ldf_text(signals="", frames="  FA: 1, M, 1 {\n  }\n", schedules="  Norm {\n    FA delay 5 ms;\n  }\n"), cfg_text()),
        "one_byte": (ldf_text(signals="  a: 8, 0, M, S;\n", frames="  FA: 1, M, 1 {\n    a, 0;\n  }\n", schedules="  Norm {\n    FA delay 5 ms;\n  }\n"), cfg_text()),
        "two_byte": (ldf_text(signals="  a: 12, 0, M, S;\n  b: 4, 0, M, S;\n", frames="  FA: 1, M, 2 {\n    a, 0;\n    b, 12;\n  }\n",
                              schedules="  Norm {\n    FA delay 5 ms;\n  }\n"), cfg_text()),
        "three_byte": (ldf_text(signals="  a: 16, 0, M, S;\n  b: 3, 0, M, S;\n", frames="  FA: 1, M, 4 {\n    a, 5;\n    b, 21;\n  }\n",
                                schedules="  Norm {\n    FA delay 7 ms;\n  }\n"), cfg_text()),
    }

    @staticmethod
    def real_gcc():
        for name in ("gcc-15", "gcc-14", "gcc-13", "gcc-12", "gcc"):
            path = shutil.which(name) or (os.path.join("/opt/homebrew/bin", name) if os.path.exists(os.path.join("/opt/homebrew/bin", name)) else None)
            if path:
                out = subprocess.run([path, "--version"], capture_output=True, text=True).stdout
                if "clang" not in out and "Apple" not in out:
                    return path
        return None

    def check(self, cc, flags, label):
        for name, case in self.CASES.items():
            with self.subTest(case=name, cc=os.path.basename(cc), flags=label), TempDir() as d:
                if case is None:
                    support.generate_into(support.BUS_LDF, support.DUAL_TOML, os.path.join(d, "g"))
                else:
                    ldf, toml = case
                    support.generate_into(write(d, "x.ldf", ldf), write(d, "x.toml", toml), os.path.join(d, "g"))
                g = os.path.join(d, "g")
                cmd = [cc, "-std=c90", "-pedantic", "-Wall", "-Wextra", "-Dinline="] + flags + ["-c", "-o", os.devnull, "-I" + g, "-I" + support.STUBS] + \
                      ["-isystem" + os.path.join(support.CORE, s) for s in ("include", "coreapi", "transport")] + [os.path.join(g, "lin_cfg.c")]
                r = support.run(cmd)
                mine = [l for l in r.stderr.splitlines() if re.search(r"lin_cfg\.c:\d+:\d+: (warning|error)", l)]
                self.assertEqual(mine, [], "\n".join(mine))

    def test_clang_wconversion(self):
        cc = shutil.which("clang")
        if not cc:
            self.skipTest("no clang")
        for opt in ("-O0", "-O2"):
            self.check(cc, ["-Wconversion", "-Wsign-conversion", "-Wshadow", "-Wdeclaration-after-statement", opt], "wconversion " + opt)

    def test_gcc_array_bounds_and_conversion(self):
        cc = self.real_gcc()
        if not cc:
            self.skipTest("no GNU GCC (the gcc of macOS is clang)")
        for opt in ("-O0", "-O2", "-Os"):
            self.check(cc, ["-Wconversion", "-Warray-bounds", opt], "gcc " + opt)


class UnusedBitsAreRecessive(unittest.TestCase):
    """LP-5.7: bits no signal covers are 1 in the initial buffer, after every write, and on the wire"""

    LDF = ldf_text(signals="  a: 4, 5, M, S;\n  r: 3, 2, M, S;\n  w: 5, 0, S, M;\n",
                   frames="  FA: 1, M, 2 {\n    a, 0;\n    r, 8;\n  }\n  FB: 2, S, 3 {\n    w, 16;\n  }\n",
                   schedules="  Norm {\n    FA delay 10 ms;\n    FB delay 10 ms;\n  }\n")

    def test_initial_buffer_is_all_ones_under_the_signal_values(self):
        """T:unused_bits_recessive (initial buffer)"""
        with TempDir() as d:
            generate([write(d, "c.ldf", self.LDF)], write(d, "c.toml", cfg_text()), os.path.join(d, "o"))
            doc = json.loads(read(os.path.join(d, "o", "frames.json")))
            text = read(os.path.join(d, "o", "lin_cfg.c"))
        # FA: a = 5 in bits 0..3, bits 4..7 uncovered; r = 2 in bits 8..10, bits 11..15 uncovered -> F5 FA... : 0xF5, then 0xFA (bits 0-2 = 010)
        self.assertIn("/* LI0 id 1 FA, bytes 0..1 */\n    0xF5U, 0xFAU,", text)
        # FB (published by S, subscribed by the commander): w = 0 in bits 16..20 of a 3-byte frame, everything else 1
        self.assertIn("0xFFU, 0xFFU, 0xE0U", text)

    @unittest.skipUnless(compilers(), "no C compiler found")
    def test_after_random_writes_the_uncovered_bits_stay_one(self):
        """T:unused_bits_recessive (after writes), T:reserved_signal_declared: a declared Reserved signal is an ordinary signal with its own value"""
        ldf = ldf_text(signals="  a: 4, 5, M, S;\n  Reserved: 3, 0, M, S;\n", frames="  FA: 1, M, 2 {\n    a, 0;\n    Reserved, 8;\n  }\n",
                       schedules="  Norm {\n    FA delay 10 ms;\n  }\n")
        cc = compilers()[0]
        with TempDir() as d:
            generate([write(d, "c.ldf", ldf)], write(d, "c.toml", cfg_text(core="state_in_cfg = true")), os.path.join(d, "g"))
            main = write(d, "t.c", '#include <stdio.h>\n#include "lin.h"\n#include "lin_app_names.h"\n'
                         "int main(void)\n{\n    unsigned i;\n    unsigned bad = 0U;\n"
                         "    if ((g_lin_frame_data_buffer[0] != 0xF5U) || (g_lin_frame_data_buffer[1] != 0xF8U)) { bad++; }\n"
                         "    for (i = 0U; i < 16U; i++)\n    {\n        l_u8_wr_LI0_a((l_u8)(i & 15U));\n        l_u8_wr_LI0_Reserved((l_u8)(i & 7U));\n"
                         "        if (((g_lin_frame_data_buffer[0] & 0xF0U) != 0xF0U) || ((g_lin_frame_data_buffer[1] & 0xF8U) != 0xF8U)) { bad++; }\n"
                         "        if (((g_lin_frame_data_buffer[0] & 0x0FU) != (i & 15U)) || ((g_lin_frame_data_buffer[1] & 0x07U) != (i & 7U))) { bad++; }\n    }\n"
                         '    printf("%u\\n", bad);\n    return (int)bad;\n}\n')
            core = [os.path.join(support.CORE, s, f) for s in ("coreapi", "transport", "diagnostic") for f in os.listdir(os.path.join(support.CORE, s)) if f.endswith(".c")]
            exe = os.path.join(d, "t")
            r = support.run([cc, "-std=c99", "-Wall", "-Wextra", "-I" + os.path.join(d, "g"), "-I" + support.STUBS] +
                            ["-I" + os.path.join(support.CORE, s) for s in ("include", "coreapi", "transport")] +
                            core + [os.path.join(d, "g", "lin_cfg.c"), os.path.join(support.STUBS, "lin_lld_stub.c"), main, "-o", exe])
            self.assertEqual(r.returncode, 0, r.stderr[:2000])
            out = support.run([exe])
            self.assertEqual(out.stdout.strip(), "0", out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
