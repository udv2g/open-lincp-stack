# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build the lite version of tests/bench/bench_pair.c (and bench_last.c) from the open core's bench source, at build time: the bench stays one source of truth.

The scenarios that reach into the open core (its tables, its driver events) are replaced by the versions of lite_pair_scenarios.inc, a few names and calls
that the lite interface does not have are mapped (the substitution table), and the open-core-only expected failures become requirements. Every anchor must be
found: if tests/bench/bench_pair.c changes under this adapter the build fails and says which one.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

PAIR_SUBSTITUTIONS = [
    ("l_bool flags_before[LIN_NUM_OF_FRMS];", "l_bool flags_before[16];"),
    ("memcpy(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before));", "snap_flags(flags_before);"),
    ("memcmp(flags_before, g_lin_frame_flag_handle_tbl, sizeof(flags_before)) == 0", "flags_unchanged(flags_before)"),
    ("l_ifc_goto_sleep(", "lite_goto_sleep("),
    ("LIN_MakeChecksumByte(", "lu_checksum("),
    ("LIN_ProcessParity(", "lu_parity("),
    ("mine = g_lin_frame_data_buffer[BL_LI1_RespA_OFFSET];",
     "mine = (l_u8)(((l_u16)l_bool_rd_LI1_RespFlag_RespA()) | ((l_u16)l_bool_rd_LI1_RespError() << 1) | ((l_u16)(l_u16_rd_LI1_RespCount() & 3U) << 6));"),
    ('{ "response_error_set_clear", response_error_set_clear, SC_XFAIL }', '{ "response_error_set_clear", response_error_set_clear, 0U }'),
    # the lite core owns response_error (LP-7.2): the application does not write it, and the bit is clear on the wire unless an error set it
    ("l_bool_wr_LI1_RespError(1);", "l_bool_wr_LI1_RespError(0);"),
    ("CHECK(l_bool_rd_LI0_RespError() == 1);", "CHECK(l_bool_rd_LI0_RespError() == 0);"),
    # patch 0008's scenarios: the idle window ones run on the lite core as they are (it meets LP-8.3 as specified, lite-core.md section 5); the one that forces the open core's own idle
    # count has no counterpart (the table row goes with it, see PAIR_REPLACED), and the trace's last column, that count, is 0 here
    ('    { "idle_count_runs_out_while_waiting", idle_count_runs_out_while_waiting, SC_NEEDS_IDLE_THROUGH },\n', ""),
    ("(unsigned)g_lin_protocol_state_array[LI1].idle_timeout_cnt);", "0U);"),
    # the lite core's response timeout is its own, not a report from the driver: the model delivers none
    ("CHECK_EQ(count_of(HW1, LIN_NO_EVENT), (kind == IDLE_CUT_RESPONSE) ? 1UL : 0UL);", "CHECK_EQ(count_of(HW1, LIN_NO_EVENT), 0UL);"),
]
# (scenario, old, new): inside that scenario only
PAIR_SCOPED = [
    # after a bit error in a response the lite core has set response_error (LP-7.2): the next RespA carries it, the one after that does not
    ("readback_error_tx", "CHECK(frame_is(0U, 7UL, 16U, W_RESPA, 9U));", "CHECK(frame_is(0U, 7UL, 16U, W_RESPA_ERR, 9U));"),
    ("readback_error_tx", "    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);\n    return 0;",
     "    CHECK_EQ(count_of(HW1, LIN_READBACK_ERROR), 1UL);\n    vb_run_for_us(MS(62));\n    CHECK(frame_is(0U, 13UL, 16U, W_RESPA, 9U));   /* cleared again by the successful transmission */\n    return 0;"),
]
PAIR_SCOPED += [
    # the lite seam has no response-timeout report (its timeouts are the core's own and never restart the idle count, lite-core.md section 5): only the activity half of patch 0008's
    # timeout-report scenario applies; an injected LIN_NO_EVENT is delivered as the seam's ACTIVITY whatever its timeout flag says
    ("idle_timeout_event_is_not_activity", "for (k = 0U; k < 2U; k++)", "for (k = 1U; k < 2U; k++)"),
]
PAIR_SCOPED += [
    # the lite core keeps bits 0, 1, 3 and 4 only (lite-core.md section 4: the last-PID byte and the overrun bit are dropped)
    ("status_word_bits", "    CHECK_EQ((unsigned long)(st >> 8), 0xC1UL);          /* the last PID processed: id 1 is PID 0xC1 */\n",
     "    CHECK_EQ((unsigned long)(st >> 8), 0UL);             /* the last PID is not kept by the lite core */\n"),
    ("status_word_bits", "    CHECK_EQ((unsigned long)(st >> 8), 0x50UL);          /* id 16 is PID 0x50 */\n",
     "    CHECK_EQ((unsigned long)(st >> 8), 0UL);\n"),
    ("status_word_bits", "    CHECK((st & OVERRUN) != 0U);                         /* many frames since the previous read */\n",
     "    CHECK((st & OVERRUN) == 0U);                         /* the lite core has no overrun bit */\n"),
]
PAIR_REPLACED = ("truncated_response", "signal_write_in_progress", "commander_signal_write_in_progress", "port_return_zero", "table_properties", "driver_config_untouched",
                 "idle_count_runs_out_while_waiting")
LAST_SUBSTITUTIONS = [
    ("CHECK_EQ(BL_LI1_FAnswer_OFFSET + 3UL, (unsigned long)LIN_FRAME_BUF_SIZE);      /* the commander's frame ends the buffer */",
     "CHECK(1);                                                                      /* the open core's one shared buffer has no counterpart: the lite buffers are per interface */"),
]


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _function_span(text, name):
    m = re.search(r"^static int %s\(void\)\n\{" % re.escape(name), text, re.M)
    if m is None:
        raise AssertionError("adapt.py: scenario %s not found in the bench source" % name)
    depth = 0
    i = text.index("{", m.start())
    while True:
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return m.start(), i + 1
        i += 1


def _scoped(text, table):
    for name, old, new in table:
        a, b = _function_span(text, name)
        body = text[a:b]
        if old not in body:
            raise AssertionError("adapt.py: anchor not found in scenario %s: %r" % (name, old[:80]))
        text = text[:a] + body.replace(old, new) + text[b:]
    return text


def _subst(text, table):
    for old, new in table:
        if old not in text:
            raise AssertionError("adapt.py: anchor not found in the bench source: %r" % old[:80])
        text = text.replace(old, new)
    return text


def adapt_pair(bench_dir):
    text = _read(os.path.join(bench_dir, "bench_pair.c"))
    for name in PAIR_REPLACED:
        a, b = _function_span(text, name)
        text = text[:a] + text[b:]
    text = _scoped(text, PAIR_SCOPED)
    text = _subst(text, PAIR_SUBSTITUTIONS)
    anchor = "#define ERR_BIT 0x0001U\n"
    if anchor not in text:
        raise AssertionError("adapt.py: the ERR_BIT anchor is missing")
    text = text.replace(anchor, anchor + "\n" + _read(os.path.join(HERE, "lite_pair_prelude.inc")), 1)
    table = "static const scenario_t SCENARIOS[] = {"
    if table not in text:
        raise AssertionError("adapt.py: the scenario table is missing")
    inc = _read(os.path.join(HERE, "lite_pair_scenarios.inc"))
    text = text.replace(table, inc + "\n" + table + '\n    { "response_never_starts_goes_idle", response_never_starts_goes_idle, 0U },\n    { "no_start_timeout_never_early", no_start_timeout_never_early, SC_ARGS },'
                        + "".join("\n    " + r for r in _rows(inc)), 1)
    return text


def _rows(inc):
    """the table rows of the scenarios adopted from the lite core review: the "/* ROW: ... */" line before each of them"""
    return [l.split("ROW:", 1)[1].rsplit("*/", 1)[0].strip() for l in inc.splitlines() if l.startswith("/* ROW:")]


CARRIERS_LDF = os.path.join(HERE, "fixtures", "bus2carriers.ldf")


def carrier_scenarios():
    """the names of the scenarios of lite_carriers_scenarios.inc (the only ones the two-carrier build runs)"""
    return [r.split('"')[1] for r in _rows(_read(os.path.join(HERE, "lite_carriers_scenarios.inc")))]


def adapt_pair_two_carriers(bench_dir):
    """The lite version of bench_pair.c for fixtures/bus2carriers.ldf (a responder with two response_error carriers, RV-LC-32) with the scenario of
    lite_carriers_scenarios.inc added. The generator names the reads of a signal packed into two frames per frame; the shared bench source reads the plain name."""
    text = adapt_pair(bench_dir)
    inc = _read(os.path.join(HERE, "lite_carriers_scenarios.inc"))
    table = "static const scenario_t SCENARIOS[] = {"
    end = "\n};\n\nint main("
    if text.count(end) != 1:
        raise AssertionError("adapt.py: the end of the scenario table is missing")
    text = text.replace(table, inc + "\n" + table, 1)
    text = text.replace(end, "".join("\n    " + r for r in _rows(inc)) + end, 1)
    return "#define l_bool_rd_LI0_RespError() l_bool_rd_LI0_RespError_RespA()\n" + text


def adapt_last(bench_dir):
    return _subst(_read(os.path.join(bench_dir, "bench_last.c")), LAST_SUBSTITUTIONS)
