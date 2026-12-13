# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The facts ports/common/DESIGN.md (the shared port skeleton, built) relies on, checked against the sources, so that the design and the code cannot drift apart.
Each test names the section of the design it pins. Host only, no compiler: the files are read as text.

A file of the move table (section 2.2) is accepted at either its old place or its new one (exactly one of them)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESIGN = os.path.join(ROOT, "ports", "common", "DESIGN.md")
OLD_INC = "ports/s12x-xgate/include"
OLD_SRC = "ports/s12x-xgate/src"

# DESIGN.md section 2.2: (file before the move, directory after it)
MOVES = [("%s/linp_%s.h" % (OLD_INC, n), "ports/common/engine/include") for n in ("config", "diag", "engine", "proto", "shared")] + [
    ("%s/linp_sci_v5.h" % OLD_INC, "ports/common/hal")] + [
    ("%s/linp_%s.c" % (OLD_SRC, n), "ports/common/engine/src") for n in ("engine", "cpu", "seam", "data")]

# the one-line wrappers of the CPU-engine ports and the shared source each includes by base name (section 2.2)
WRAPPERS = {
    "ports/s12-sci/src/linp_engine_s12sci.c": ["linp_engine.c"],
    "ports/s12-sci/src/linp_cpu_s12sci.c": ["linp_cpu.c"],
    "ports/s12-sci/src/linp_seam_s12sci.c": ["linp_seam.c", "linp_data.c"],
    "ports/lpc55-flexcomm/src/linp_engine_flexcomm.c": ["linp_engine.c"],
    "ports/lpc55-flexcomm/src/linp_cpu_flexcomm.c": ["linp_cpu.c"],
    "ports/lpc55-flexcomm/src/linp_seam_flexcomm.c": ["linp_seam.c", "linp_data.c"],
}

# section 12.2: the identifiers the moving files test in #if/#ifdef/#ifndef/#elif/defined(); the only compiler macro is __GNUC__
CONDITION_IDS = {
    "LINP_BERRM", "LINP_BUS_HZ", "LINP_CMD_DEPTH", "LINP_CMD_SPIN", "LINP_CONFIG_H", "LINP_DIAG_H", "LINP_ENGINE_H", "LINP_ENGINE_ON_XGATE", "LINP_EVT_DEPTH",
    "LINP_FIRST_HEADER_LOST", "LINP_NEED_EVEN_BLOCKS", "LINP_PROTO_H", "LINP_SCI0_ENABLED", "LINP_SCI1_ENABLED", "LINP_SCI2_ENABLED", "LINP_SCI_V5_H", "LINP_SHARED_H",
    "LINP_TARGET_HOST", "LINP_TARGET_S12X", "LINP_TCNT_PER_TICK", "LINP_TICK_REPLAY_MAX", "LINP_TICK_US", "LINP_TRACE_DEPTH", "LINP_XG_TRACE", "__GNUC__",
    # the switches of section 3 and their constants, the hooks of section 6 with a default, the direct-call delivery hook, and the hardware layer's LINP_RAISED that the
    # interrupt model of section 9.3 is checked against (all the port's own macros)
    "LINP_COUNTERS", "LINP_CUT_DETECTOR", "LINP_CUT_FE00", "LINP_CUT_FRAME", "LINP_CUT_RELOCK", "LINP_DC_DELIVER", "LINP_DIRECT_CALL", "LINP_EDGE_ACTIVITY",
    "LINP_HAS_BIT_ERROR", "LINP_HAS_BREAK_WINDOW", "LINP_INST_DC_H", "LINP_IRQ_MODEL", "LINP_IRQ_ONE_LEVEL", "LINP_IRQ_RAISED_DOORBELL", "LINP_NO_ID",
    "LINP_ONE_INSTANCE", "LINP_RAISED", "LINP_ROLES_BOTH", "LINP_ROLES_RESPONDER", "LINP_ROLE_SET", "LINP_SCI_ACK", "LINP_SCI_SEQ_PUT",
    # the XGATE port's SCI register blocks, which its hardware layer defines from the part header in a target build (linp_cpu.c keeps the default)
    "LINP_SCI_BASE_OF",
    # the S12 SCI port's break length (linp_sci_v5.h): unset or 13 is today's text; 14 selects the 14-bit break sequences (DESIGN.md section 12.2)
    "LINP_BREAK_BITS", "LINP_SCI_BREAK_14",
    # a host build's test hook (linp_cpu.c gives it the empty default; a hardware layer defines it on the host only): the activity report noted to the bench
    "LINP_TEST_NOTE_ACTIVITY"}
# files new in the shared engine (section 2.1), scanned with the moved ones
NEW_FILES = ["ports/common/engine/include/linp_inst_dc.h"]
COMPILER_MACROS = {"__GNUC__"}

# section 9.5: the counters of today's diagnostics the common set is filled from
DIAG_CNT_FIELDS = ["brk", "fe", "ovr", "nf", "csum", "rdbk", "berr", "hdr", "shrt", "wake", "rx_ok", "tx_ok", "evdrop", "stale", "dec_max", "thr_max", "orphan"]
DIAG_FIELDS = ["node_state", "tick", "cmd_drop", "evt_stale", "tick_replayed", "tick_lost", "tick_merged", "lag_max"]
FC_DIAG_FIELDS = ["brk_late", "brk_char", "tx_drop", "wd_fire", "brk_clr", "drain_max", "clk_fail"]

# section 6.1: what the engine uses from the hardware layer today
ENGINE_HAL_NAMES = ["LINP_RD", "LINP_WR", "LINP_SCI_SR1", "LINP_SCI_ASR1", "LINP_SCI_DRL", "LINP_SR1_RDRF", "LINP_SR1_OR", "LINP_SR1_NF", "LINP_SR1_FE",
                    "LINP_ASR1_BKDIF", "LINP_ASR1_BERRIF", "LINP_ASR1_RXEDGIF", "LINP_SCI_SEQ_INIT", "LINP_SCI_SEQ_BREAK", "LINP_SCI_SEQ_DEINIT", "LINP_TIME16",
                    "LINP_XG_PIT_ACK", "LINP_XG_NOTIFY_CPU", "LINP_FHL"]

COMMENTS = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def where(old, new_dir):
    """The one place a file of the move table is at; fails if it is at both or neither."""
    new = "%s/%s" % (new_dir, os.path.basename(old))
    here = [p for p in (old, new) if os.path.isfile(os.path.join(ROOT, p))]
    if len(here) != 1:
        raise AssertionError("%s: expected at exactly one of %s, %s; found %s" % (os.path.basename(old), old, new, here))
    return here[0]


def condition_ids(text):
    ids = set()
    for line in COMMENTS.sub("", text).splitlines():
        m = re.match(r"\s*#\s*(if|ifdef|ifndef|elif)\b(.*)", line)
        if m:
            expr = re.sub(r"\b(0[xX][0-9a-fA-F]+|\d+)[uUlL]*\b", " ", m.group(2))
            ids.update(w for w in re.findall(r"[A-Za-z_]\w*", expr) if w != "defined")
    return ids


class SharedSkeletonDesignFacts(unittest.TestCase):
    def test_the_design_exists_and_ports_common_holds_nothing_else_yet_or_the_built_tree(self):
        self.assertTrue(os.path.isfile(DESIGN))
        names = set(os.listdir(os.path.join(ROOT, "ports", "common")))
        self.assertTrue(names <= {"DESIGN.md", "README.md", "engine", "hal"}, sorted(names))

    def test_every_file_of_the_move_table_is_at_exactly_one_place(self):
        for old, new_dir in MOVES:
            where(old, new_dir)

    def test_the_design_names_every_file_of_the_move_table(self):
        text = read("ports/common/DESIGN.md")
        for old, _ in MOVES:
            self.assertIn("`%s`" % old, text)

    def test_the_wrappers_include_the_shared_sources_by_base_name_only(self):
        for wrapper, names in WRAPPERS.items():
            inc = re.findall(r'^\s*#\s*include\s+"([^"]+)"', COMMENTS.sub("", read(wrapper)), re.M)
            for n in names:
                self.assertIn(n, inc, wrapper)
            for i in inc:
                self.assertNotIn("/", i, "%s includes %s by a path: the move would change it" % (wrapper, i))

    def test_no_source_of_a_port_uses_a_macro_that_carries_its_place_or_time(self):
        bad = re.compile(r"\b__(FILE|LINE|DATE|TIME|COUNTER|BASE_FILE|TIMESTAMP)__\b")
        hits = []
        for dirpath, _, files in os.walk(os.path.join(ROOT, "ports")):
            for f in files:
                if f.endswith((".c", ".h")):
                    p = os.path.join(dirpath, f)
                    with open(p, encoding="utf-8") as fh:
                        if bad.search(COMMENTS.sub("", fh.read())):
                            hits.append(os.path.relpath(p, ROOT))
        self.assertEqual(hits, [])

    def test_the_preprocessor_conditions_of_the_moving_files_are_the_listed_ones(self):
        found = set()
        for old, new_dir in MOVES:
            found |= condition_ids(read(where(old, new_dir)))
        for new in NEW_FILES:
            if os.path.isfile(os.path.join(ROOT, new)):
                found |= condition_ids(read(new))
        self.assertEqual(found, CONDITION_IDS, "a new #if identifier in a shared file: classify it in DESIGN.md section 12.2 and here")
        self.assertEqual({i for i in found if not i.startswith("LINP_")}, COMPILER_MACROS)
        self.assertIn("`__GNUC__`", read("ports/common/DESIGN.md"))

    def test_the_condition_scanner_sees_a_new_identifier(self):
        self.assertEqual(condition_ids("#if defined(FOO) && BAR > 0U\n#ifdef BAZ\n/* #if QUX */\n"), {"FOO", "BAR", "BAZ"})

    def test_the_engine_uses_the_hardware_names_section_6_1_lists(self):
        eng = COMMENTS.sub("", read(where("%s/linp_engine.c" % OLD_SRC, "ports/common/engine/src")))
        for n in ENGINE_HAL_NAMES:
            self.assertRegex(eng, r"\b%s\b" % n)

    def test_the_engine_acknowledges_the_alternate_flags_with_a_plain_write_today(self):
        # section 6.4: the reason for LINP_SCI_ACK. Until the hook exists the three acknowledgements are plain writes of the flag to LINP_SCI_ASR1.
        eng = COMMENTS.sub("", read(where("%s/linp_engine.c" % OLD_SRC, "ports/common/engine/src")))
        if "LINP_SCI_ACK" not in eng:
            for flag in ("LINP_ASR1_RXEDGIF", "LINP_ASR1_BERRIF", "LINP_ASR1_BKDIF"):
                self.assertRegex(eng, r"LINP_WR\(p,\s*LINP_SCI_ASR1,\s*%s\)" % flag)

    def test_the_s08pa_status_register_mixes_flags_and_control_bits(self):
        # section 6.4: S2 holds LBKDIF and RXEDGIF (write 1 to clear) and LBKDE and BRK13 (control): a plain flag write would clear the control bits
        # (the bit values: MC9S08PA16 Reference Manual, Rev. 3, 15.3.6, SCIx_S2)
        model = read("tests/ports/s08pa-sci/sim/s08pa_model.h")
        for name, value in (("S08M_S2_LBKDIF", "0x80"), ("S08M_S2_RXEDGIF", "0x40"), ("S08M_S2_LBKDE", "0x02"), ("S08M_S2_BRK13", "0x04")):
            self.assertRegex(model, r"#define\s+%s\s+%sU?\b" % (name, value))

    def test_the_counters_of_the_common_set_exist(self):
        diag = COMMENTS.sub("", read(where("%s/linp_diag.h" % OLD_INC, "ports/common/engine/include")))
        for f in DIAG_CNT_FIELDS + DIAG_FIELDS:
            self.assertRegex(diag, r"\b%s;" % f)
        fc = COMMENTS.sub("", read("ports/lpc55-flexcomm/include/linp_hal_flexcomm.h"))
        for f in FC_DIAG_FIELDS:
            self.assertRegex(fc, r"\b%s;" % f)
        text = read("ports/common/DESIGN.md")
        for f in FC_DIAG_FIELDS + ["evdrop", "stale", "orphan", "berr", "cmd_drop", "evt_stale", "tick_replayed", "lag_max"]:
            self.assertIn("`%s`" % f, text)

    def test_the_interrupt_model_facts_of_section_9(self):
        fc = read("ports/lpc55-flexcomm/include/linp_flexcomm_config.h")
        self.assertRegex(fc, r"#if defined\(LINP_RAISED\) && LINP_RAISED\s*\n#error")                    # LPC55: one level only
        self.assertRegex(fc, r"#if !defined\(LINP_NVIC_PRIO\)")                                         # no default level
        hal = read("ports/s12-sci/include/linp_hal_s12sciv5.h")
        self.assertRegex(hal, r"#if \(LINP_SCI_IRQ_LEVEL > LINP_RTI_IRQ_LEVEL\) \|\| \(LINP_TICK_IRQ_LEVEL > LINP_RTI_IRQ_LEVEL\)\s*\n#define LINP_RAISED 1")
        self.assertRegex(hal, r"#if LINP_RAISED && !LINP_PART_HAS_INT_LEVELS\s*\n#error")                 # G96: raised refused
        self.assertRegex(hal, r"#if \(LINP_SCI_IRQ_LEVEL < LINP_RTI_IRQ_LEVEL\) \|\| \(LINP_TICK_IRQ_LEVEL < LINP_RTI_IRQ_LEVEL\)\s*\n#error")   # never below
        cfg = read("ports/s12-sci/include/linp_s12sci_config.h")
        for m in ("LINP_SCI_IRQ_LEVEL", "LINP_TICK_IRQ_LEVEL", "LINP_RTI_IRQ_LEVEL"):
            self.assertRegex(cfg, r"#ifndef %s\s*\n#define %s 1\b" % (m, m))                              # all three default to 1: one level

    def test_the_lpc55_record_images_the_identity_check_compares_with(self):
        log = read("tests/results/lpc55-flexcomm/2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/images.log")
        for h in ("da6c66a5a3e3bcce1f2c5e48fd160b3c5d0600d16a10dfaf784689dc35d3a452", "c47d523279dae2c7bb9c78c98d06a52e07adfe434119d512fbf04322fd3582fb"):
            self.assertIn(h, log)
        self.assertEqual(len(set(re.findall(r"\b[0-9a-f]{64}\b", log))), 22, "eleven images, an .elf and a .bin each")


if __name__ == "__main__":
    unittest.main()
