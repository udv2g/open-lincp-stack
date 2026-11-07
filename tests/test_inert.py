# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Inert interfaces (spec/config.md section 4, LP-9.6, V-20, V-21): a single-channel product keeps the second interface's names."""
import json
import os
import re
import unittest

import support
from support import BUS_LDF, CORE, STUBS, TempDir, compilers, generate, line_of, read, run, write
from lingen.config import parse_config_text
from lingen.diag import GenError

INCLUDES = [os.path.join(CORE, d) for d in ("include", "coreapi", "transport")]
LI0 = '[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\nhardware = 0\ntime_base_ms = 2\n'
LI1_INERT = '[interface.LI1]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n'


def gen_dir(toml_text, d):
    return generate([BUS_LDF], write(d, "i.toml", toml_text), os.path.join(d, "out"))


class InertConfig(unittest.TestCase):
    def test_accepted_forms(self):
        cfg = parse_config_text((LI0 + LI1_INERT).encode(), "i.toml")
        self.assertEqual([(i.name, i.inert, i.hardware) for i in cfg.interfaces], [("LI0", False, 0), ("LI1", True, None)])
        # the inert one may be LI0 while LI1 is the real interface
        cfg = parse_config_text(('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n'
                                 '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 3\n').encode(), "i.toml")
        self.assertEqual([i.inert for i in cfg.interfaces], [True, False])

    def test_v21_role_specific_options_are_errors(self):
        for key, val in (("hardware", "1"), ("baud", "19200"), ("time_base_ms", "1"), ("idle_timeout_ms", "0"),
                         ("data_section", '"S"'), ("const_section", '"S"'), ("const_tables", "false"),
                         ("signal_flags", '"all"')):
            with self.subTest(key=key):
                text = LI0 + LI1_INERT + "%s = %s\n" % (key, val)
                with self.assertRaises(GenError) as cm:
                    parse_config_text(text.encode(), "i.toml")
                self.assertEqual(cm.exception.line, line_of(text, "%s = %s" % (key, val)))
                self.assertRegex(str(cm.exception), r"^i\.toml:\d+: V-21: an inert interface takes no '%s'" % key)

    def test_needs_node_and_role(self):
        for missing in ("node", "role"):
            text = LI0 + "[interface.LI1]\ninert = true\n" + ('role = "commander"\n' if missing == "node" else 'node = "Cmdr"\n')
            with self.assertRaises(GenError) as cm:
                parse_config_text(text.encode(), "i.toml")
            self.assertIn("missing required key '%s'" % missing, str(cm.exception))

    def test_at_most_one_inert_and_one_real(self):
        both = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n' + LI1_INERT)
        with self.assertRaises(GenError) as cm:
            parse_config_text(both.encode(), "i.toml")
        self.assertIn("no real interface", str(cm.exception))
        with self.assertRaises(GenError) as cm:
            parse_config_text(('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n').encode(), "i.toml")
        self.assertIn("no real interface", str(cm.exception))

    def test_v20_same_hardware_unless_inert(self):
        two = LI0 + '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 0\n'
        with self.assertRaises(GenError) as cm:
            parse_config_text(two.encode(), "i.toml")
        self.assertRegex(str(cm.exception), r"V-20: LI0 and LI1 use the same hardware instance 0")
        parse_config_text((LI0 + LI1_INERT).encode(), "i.toml")      # inert has no hardware: fine


class InertGeneration(unittest.TestCase):
    def test_counts_names_and_tables(self):
        with TempDir() as d:
            res = gen_dir(LI0 + LI1_INERT, d)
            hdr = read(os.path.join(d, "out", "lin_cfg.h"))
            c = read(os.path.join(d, "out", "lin_cfg.c"))
            names = read(os.path.join(d, "out", "lin_app_names.h"))
            doc = json.loads(read(os.path.join(d, "out", "frames.json")))
        # nothing is allocated or counted for LI1
        for macro, value in (("LIN_NUM_OF_IFCS", "1U"), ("LIN_NUM_OF_MASTER_IFCS", "1U"), ("LIN_NUM_OF_SLAVE_IFCS", "0U"),
                             ("HARDWARE_INSTANCE_COUNT", "1U"), ("LIN_NUM_OF_FRMS", "7U"), ("LIN_FRAME_BUF_SIZE", "26U")):
            self.assertIn("#define %s %s" % (macro, value), hdr)
        self.assertIn("#define LIN_LI1_IS_INERT 1U", hdr)
        self.assertNotIn("LIN_LI1_HARDWARE_INSTANCE", hdr)
        self.assertNotIn("_LI1", c.replace("LIN_LI1_", ""))
        self.assertNotIn("s_lin_ids_LI1", c)
        # every name exists
        self.assertIn("#define LI0 ((l_ifc_handle)0U)", names)
        self.assertIn("#define LI1 ((l_ifc_handle)255U)", names)
        for sched in ("Normal", "Fast", "LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"):
            self.assertIn("#define LI1_%s ((l_schedule_handle)255U)" % sched, names)
        self.assertIn("#define l_u16_rd_LI1_RespCount() ((l_u16)2748U)", names)              # LDF initial value 0xABC
        self.assertIn("#define l_u16_wr_LI1_RespCount(v) ((void)(v))", names)
        self.assertIn("#define l_bool_rd_LI1_RespFlag_RespB() ((l_bool)1)", names)
        self.assertIn("#define l_u8_wr_LI1_CmdByte(v) ((void)(v))", names)                   # plain write of a multi-frame signal
        self.assertIn("#define l_u8_rd_LI1_CmdByte() ((l_u8)165U)", names)                    # published by Cmdr: plain read exists
        self.assertIn("#define l_flg_tst_LI1_RespA_flag() ((l_bool)0)", names)
        self.assertIn("#define l_flg_clr_LI1_RespA_flag() ((void)0)", names)
        li1 = doc["interfaces"][1]
        self.assertEqual((li1["inert"], li1["handle"], li1["hardware_instance"], li1["frame_start"]), (True, None, None, None))
        self.assertTrue(all(f["handle"] is None and f["buffer_offset"] is None for f in li1["frames"]))
        # the real interface is exactly what it is without LI1
        with TempDir() as d2:
            gen_dir(LI0, d2)
            self.assertEqual(read(os.path.join(d2, "out", "lin_cfg.c")).split("*/", 1)[1],
                             c.split("*/", 1)[1])

    def test_inert_li0_real_li1_takes_handle_zero(self):
        text = ('[interface.LI0]\nnode = "Cmdr"\nrole = "commander"\ninert = true\n'
                '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 3\n')
        with TempDir() as d:
            gen_dir(text, d)
            hdr = read(os.path.join(d, "out", "lin_cfg.h"))
            names = read(os.path.join(d, "out", "lin_app_names.h"))
            c = read(os.path.join(d, "out", "lin_cfg.c"))
        self.assertIn("#define LI0 ((l_ifc_handle)255U)", names)
        self.assertIn("#define LI1 ((l_ifc_handle)0U)", names)                 # handle = order among the real interfaces
        self.assertIn("#define LIN_LI0_IS_INERT 1U", hdr)
        self.assertIn("#define LIN_LI1_HARDWARE_INSTANCE 3U", hdr)
        self.assertIn("#define HARDWARE_INSTANCE_COUNT 4U", hdr)
        self.assertIn("LIN_SLAVE, 6U, 0U, s_lin_frames", c)
        self.assertRegex(c, r"const l_ifc_handle g_lin_hardware_ifc\[HARDWARE_INSTANCE_COUNT\] =\n\{ 255U, 255U, 255U, 0U \}")

    def test_li1_alone_has_no_li0_names(self):
        text = '[interface.LI1]\nnode = "Resp"\nrole = "responder"\nhardware = 0\n'
        with TempDir() as d:
            gen_dir(text, d)
            names = read(os.path.join(d, "out", "lin_app_names.h"))
        self.assertIn("#define LI1 ((l_ifc_handle)0U)", names)
        self.assertNotIn("LI0", names)                                          # omitted, not inert: no names (config.md section 4)

    def test_inert_node_must_exist_in_the_ldf(self):
        with TempDir() as d:
            with self.assertRaises(GenError) as cm:
                gen_dir(LI0 + '[interface.LI1]\nnode = "Nobody"\nrole = "commander"\ninert = true\n', d)
            self.assertRegex(str(cm.exception), r"i\.toml:\d+: node 'Nobody' is not declared")


@unittest.skipUnless(compilers(), "no C compiler found")
class InertCompile(unittest.TestCase):
    PROGRAM = r'''
#include <stdio.h>
#include "lin_app_names.h"

static unsigned calls;
static unsigned next(void) { calls++; return 7U; }

int main(void)
{
    int bad = 0;

    if (LI1 != 255U) { printf("LI1 is %u\n", (unsigned)LI1); bad++; }
    if (LI0 != 0U) { bad++; }
    if (l_u16_rd_LI1_RespCount() != 0xABCU) { bad++; }
    if (l_u8_rd_LI1_CmdByte() != 0xA5U) { bad++; }
    if (l_u8_rd_LI1_CmdByte_CmdC() != 0xA5U) { bad++; }
    if (l_bool_rd_LI1_RespFlag_RespB() != 1) { bad++; }
    l_u8_wr_LI1_CmdByte(next());                      /* plain write of a multi-frame signal: argument evaluated once, nothing stored */
    l_u16_wr_LI1_CmdWord(next());
    if (calls != 2U) { printf("argument evaluated %u times for 2 writes\n", calls); bad++; }
    if (l_u16_rd_LI1_CmdWord() != 0x1234U) { bad++; }  /* unchanged */
    if (l_flg_tst_LI1_RespA_flag()) { bad++; }
    l_flg_clr_LI1_RespA_flag();
    /* the real interface is unaffected and really stores */
    l_u16_wr_LI0_CmdWord(0xBEEFU);
    if (l_u16_rd_LI0_CmdWord() != 0xBEEFU) { bad++; }
    if (l_u16_rd_LI1_CmdWord() != 0x1234U) { bad++; }
    if (g_lin_frame_data_buffer[0] == 0U && g_lin_frame_data_buffer[1] == 0U) { bad++; }
    printf(bad ? "FAIL\n" : "ok\n");
    return bad ? 1 : 0;
}
'''

    def test_inert_interface_names(self):
        """T:inert_interface_names: reads give the LDF's initial value, writes evaluate their argument once and store nothing,
        flags read false, the handle is 255; the generated C builds warning-free"""
        for cc in compilers():
            with self.subTest(cc=cc), TempDir() as d:
                gen_dir(LI0 + LI1_INERT, d)
                gdir = os.path.join(d, "out")
                src = write(d, "t.c", self.PROGRAM.replace('g_lin_frame_data_buffer[0] == 0U && g_lin_frame_data_buffer[1] == 0U',
                                                           'g_lin_frame_data_buffer[16] == 0U && g_lin_frame_data_buffer[17] == 0U'))
                exe = os.path.join(d, "t")
                incs = ["-I" + gdir, "-I" + STUBS] + ["-I" + p for p in INCLUDES]
                r = run([cc, "-std=c99", "-Wall", "-Wextra"] + incs + [src, os.path.join(gdir, "lin_cfg.c"), "-o", exe])
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual([l for l in r.stderr.splitlines() if "warning" in l], [])
                r = run([exe])
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip(), "ok")


if __name__ == "__main__":
    unittest.main()
