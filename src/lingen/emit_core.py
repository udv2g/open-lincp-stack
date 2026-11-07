# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Emitter "open core": lin_cfg.h and lin_cfg.c for upstream/mcux-lin_stack.

Defines what include/lin.h declares as generated: the switches and counts, the handle types, the tables
g_lin_* and the per-interface state. Transport layer and diagnostics are switched off, so the fields that
belong to them are zero or NULL. Output is C90-safe (no // comments, no declarations after statements, no
designated initialisers, 16-bit int safe literals) and has no timestamps.
"""
from .config import PATCH_FILES, patch_macro
from .cwriter import Writer, banner, num, hexnum, init_list
from .model import multi_frame_groups


class Placer:
    """Emits a definition, optionally inside a named linker section."""

    def __init__(self, style):
        self.style = style

    def define(self, w, decl, init_lines, const, section):
        """decl: C declarator text without 'const'/'static' handling beyond what the caller wrote."""
        pragma_kind = "CONST_SEG" if const else "DATA_SEG"
        attr = ""
        if section and self.style == "pragma":
            w.line("#pragma %s %s" % (pragma_kind, section))
        elif section:
            attr = " __attribute__((section(\"%s\")))" % section
        if init_lines is None:
            w.line("%s%s;" % (decl, attr))
        else:
            w.line("%s%s =" % (decl, attr))
            w.lines(init_lines[:-1])
            w.line(init_lines[-1] + ";")
        if section and self.style == "pragma":
            w.line("#pragma %s DEFAULT" % pragma_kind)
        w.line()


def _init_lines(items, indent="    "):
    w = Writer()
    init_list(w, items, indent)
    return w.out


def emit_header(design, digest):
    w = Writer()
    w.lines(banner("lin_cfg.h", digest, "configuration for the open LIN core: switches, sizes, handle types"))
    w.line()
    w.line("#ifndef LIN_CFG_H")
    w.line("#define LIN_CFG_H")
    w.line()
    w.line('#include "lin_types.h"')
    w.line()
    masters = design.n_masters
    slaves = design.n_slaves
    w.line("/* Feature switches: the LIN-CP profile has no transport layer and no diagnostics. */")
    w.line("#define SUPPORT_MASTER_MODE %s" % ("1U" if masters else "0U"))
    w.line("#define SUPPORT_SLAVE_MODE %s" % ("1U" if slaves else "0U"))
    w.line("#define SUPPORT_PROTOCOL_21 1U")
    w.line("#define SUPPORT_PROTOCOL_J2602 0U")
    w.line("#define SUPPORT_TRANSPORT_LAYER 0U")
    w.line("#define SUPPORT_DIAG_CLASS_II 0U")
    w.line("#define SUPPORT_DIAG_CLASS_III 0U")
    w.line("#define SUPPORT_DIAG_SERVICE 0U")
    w.line()
    if design.config.patches:
        w.line("/* Core patches this configuration claims (core.patches). A patched core refuses to compile without its claim, and lin_cfg.c")
        w.line("   refuses a claim the core does not announce (LIN_CORE_CARRIES_*): the build notices a mismatch (RV-D1-09). */")
        for name in design.config.patches:
            w.line("#define LIN_CFG_CLAIMS_%s 1U" % patch_macro(name))
        w.line()
    w.line("/* Sizes. Frame handles, schedule handles, buffer and flag offsets are global over all interfaces; */")
    w.line("/* each interface owns a contiguous range of each. */")
    w.line("#define LIN_NUM_OF_IFCS %s" % num(len(design.real)))
    w.line("#define LIN_NUM_OF_MASTER_IFCS %s" % num(masters))
    w.line("#define LIN_NUM_OF_SLAVE_IFCS %s" % num(slaves))
    w.line("#define HARDWARE_INSTANCE_COUNT %s" % num(design.hardware_count))
    w.line("#define LIN_NUM_OF_FRMS %s" % num(design.n_frames))
    w.line("#define LIN_NUM_OF_SCHD_TBL %s" % num(max(1, design.n_schedules)))
    w.line("#define LIN_FRAME_BUF_SIZE %s" % num(max(1, design.frame_buf_size)))
    w.line("#define LIN_FLAG_BUF_SIZE %s" % num(max(1, design.flag_buf_size)))
    w.line("#define MAX_LENGTH_SERVICE 8U")
    w.line("#define TIME_OUT_UNIT_US %s" % num(design.config.timeout_unit_us))
    w.line()
    w.line("/* Per interface: what the application's timer and port need to know. An inert interface has names only. */")
    for itf in design.interfaces:
        if itf.inert:
            w.line("#define LIN_%s_IS_INERT 1U" % itf.name)
            w.line("#define LIN_%s_IS_COMMANDER %s" % (itf.name, "1U" if itf.commander else "0U"))
            continue
        w.line("#define LIN_%s_HARDWARE_INSTANCE %s" % (itf.name, num(itf.cfg.hardware)))
        w.line("#define LIN_%s_IS_COMMANDER %s" % (itf.name, "1U" if itf.commander else "0U"))
        if itf.commander:
            w.line("#define LIN_%s_TIME_BASE_US %s" % (itf.name, num(itf.time_base_us)))
    w.line()
    w.line("/* A null pointer constant that compilers without an implicit cast from integer accept (CodeWarrior C4800). */")
    w.line("#define LIN_CFG_NULL ((void *)0)")
    w.line()
    w.line("/* Handle types. */")
    for t in ("l_ifc_handle", "l_ifc_master_handle", "l_ifc_slave_handle", "l_frame_handle", "l_schedule_handle",
              "l_signal_handle", "l_flag_handle"):
        w.line("typedef l_u8 %s;" % t)
    w.line()
    w.line("/* Signal access helpers used by lin_app_names.h (defined in lin_cfg.c). A multi-byte read is repeated")
    w.line("   until two consecutive reads agree; a write publishes the previous bytes to the core while it changes")
    w.line("   the frame buffer (g_lin_frame_updating_flag_tbl / g_buffer_backup_data), so a response is never torn. */")
    w.line("l_u16 lin_cfg_sig_rd(l_u16 buf_offset, l_u8 shift, l_u8 width);")
    w.line("void lin_cfg_sig_wr(l_u16 buf_offset, l_u8 frame, l_u8 byte0, l_u8 shift, l_u8 width, l_u16 value);")
    groups = [(itf, multi_frame_groups(itf)) for itf in design.real]
    if any(g for _i, g in groups):
        w.line()
        w.line("/* The plain name of a signal packed into several frames writes every instance: one function per signal, so the")
        w.line("   application's macro evaluates its argument once and needs no block of its own. */")
        for itf, g in groups:
            for sname, _insts in g:
                w.line("void lin_cfg_wr_%s_%s(l_u16 value);" % (itf.name, sname))
    w.line()
    w.line("#endif /* LIN_CFG_H */")
    return w.text()


def _frame_comment(itf, tf):
    if tf.frame is None:
        return "%s handle %d: go-to-sleep command (MasterReq, id 60, pid 0x%02X)" % (itf.name, tf.handle, tf.pid)
    return "%s handle %d: %s id %d pid 0x%02X" % (itf.name, tf.handle, tf.frame.name, tf.frame_id, tf.pid)


def emit_source(design, digest):
    cfg = design.config
    placer = Placer(cfg.section_style)
    ifs = design.real
    first = ifs[0].cfg
    const_tables = first.const_tables
    data_sec = first.data_section
    const_sec = first.const_section
    qual = "const " if const_tables else ""

    w = Writer()
    w.lines(banner("lin_cfg.c", digest, "tables for the open LIN core (generated)"))
    w.line()
    w.line('#include "lin.h"')
    w.line()
    for name in cfg.patches:
        w.line("#ifndef LIN_CORE_CARRIES_%s" % patch_macro(name))
        w.line('#error "core.patches claims %s but this core does not carry that patch (patches/%s-*.patch): apply it or drop the claim"' %
               (name, PATCH_FILES[name]))
        w.line("#endif")
        w.line()
    named = any(i.cfg.data_section or i.cfg.const_section for i in ifs)
    if named and cfg.section_style == "gnu":
        w.line("/* Named sections use __attribute__((section())): the name is passed through unchanged. */")
        w.line()
    if named and cfg.section_style == "pragma":
        w.line("/* The core's lin.h declares these objects without a segment; the definitions below are placed by #pragma. */")
        w.line("#pragma MESSAGE DISABLE C4200")
        w.line()

    # --- shared arrays ---------------------------------------------------------------------------------------
    w.line("/* ---- Frame data buffer: initial signal values packed into each frame's bytes. ---- */")
    items = []
    for itf in ifs:
        for tf in itf.frames:
            if tf.kind != "UNCD":
                continue
            data = tf.frame.initial_bytes()
            items.append(("%s id %d %s, bytes %d..%d" % (itf.name, tf.frame_id, tf.frame.name, tf.buf_offset,
                                                        tf.buf_offset + tf.length - 1),
                          ", ".join(hexnum(b) for b in data)))
    if items:
        placer.define(w, "volatile l_u8 g_lin_frame_data_buffer[LIN_FRAME_BUF_SIZE]", _init_lines(items), False, data_sec)
    else:
        placer.define(w, "volatile l_u8 g_lin_frame_data_buffer[LIN_FRAME_BUF_SIZE]", None, False, data_sec)
    placer.define(w, "volatile l_u8 g_lin_flag_handle_tbl[LIN_FLAG_BUF_SIZE]", None, False, data_sec)
    placer.define(w, "l_bool g_lin_frame_flag_handle_tbl[LIN_NUM_OF_FRMS]", None, False, data_sec)
    placer.define(w, "volatile l_u8 g_lin_frame_updating_flag_tbl[LIN_NUM_OF_FRMS]", None, False, data_sec)
    placer.define(w, "volatile l_u8 g_buffer_backup_data[8]", None, False, data_sec)

    # --- state ------------------------------------------------------------------------------------------------
    if cfg.state_in_cfg:
        w.line("/* ---- Per-interface run-time state (index = interface handle). ---- */")
        if "no-tl-descriptor" not in cfg.patches:       # patch 0007: the core has no descriptor array with the transport layer off
            placer.define(w, "lin_tl_descriptor_t g_lin_tl_descriptor_array[LIN_NUM_OF_IFCS]", None, False, data_sec)
        placer.define(w, "lin_protocol_state_t g_lin_protocol_state_array[LIN_NUM_OF_IFCS]", None, False, data_sec)
        if design.n_masters:
            placer.define(w, "lin_master_data_t g_lin_master_data_array[LIN_NUM_OF_MASTER_IFCS]", None, False, data_sec)

    # --- per-interface objects ------------------------------------------------------------------------------
    for itf in ifs:
        ic = itf.cfg
        w.line("/* ---- %s: node %s, %s, hardware instance %d ---- */" % (itf.name, itf.node, itf.role, ic.hardware))
        fn = "LIN_MASTER" if itf.commander else "LIN_SLAVE"
        # LP-11.12: on a profile node neither the driver configuration nor the identifier list is ever written, so with const_tables they
        # are const (flash); the core's pointers to them are not const-qualified, hence the casts in the protocol configuration below
        placer.define(w, "static %slin_user_config_t s_lin_user_config_%s" % (qual, itf.name),
                      ["{ %sUL, %s, false, LIN_CFG_NULL }" % (itf.baud, fn)], const_tables,
                      ic.const_section if const_tables else ic.data_section)
        ids = [0] + [tf.frame_id for tf in itf.frames]
        placer.define(w, "static %sl_u8 s_lin_ids_%s[%d]" % (qual, itf.name, len(ids)),
                      ["{ " + ", ".join(num(i) for i in ids) + " }"], const_tables,
                      ic.const_section if const_tables else ic.data_section)
        if itf.commander:
            for ts in itf.schedules:
                if ts.kind == "NULL":
                    continue
                items = []
                for (tf, ticks, delay_ms, line) in ts.slots:
                    tl = ["0U"] * 8
                    if ts.kind == "GOTO_SLEEP":
                        tl = ["0U"] + ["255U"] * 7
                    items.append(("%s (%s ms)" % (tf.frame.name if tf.frame else "go-to-sleep command",
                                                   ("%g" % float(delay_ms))),
                                  "{ %s, %s, { %s } }" % (num(tf.handle), num(ticks), ", ".join(tl))))
                placer.define(w, "static %slin_schedule_data_t s_lin_sch_%s_%s[%d]" % (qual, itf.name, ts.name, len(items)),
                              _init_lines(items), const_tables, ic.const_section if const_tables else ic.data_section)

    # --- frame table ------------------------------------------------------------------------------------------
    w.line("/* ---- Frame table: global frame handles; each interface owns frame_start .. frame_start + n - 1. ---- */")
    items = []
    for itf in ifs:
        for tf in itf.frames:
            items.append((_frame_comment(itf, tf),
                          "{ %s, %s, %s, %s, %s, %s, LIN_CFG_NULL }" % (
                              "LIN_FRM_UNCD" if tf.kind == "UNCD" else "LIN_FRM_DIAG", num(tf.length),
                              "LIN_RES_PUB" if tf.response == "PUB" else "LIN_RES_SUB", num(tf.buf_offset),
                              num(tf.flag_offset), num(tf.flag_count))))
    placer.define(w, "static %slin_frame_t s_lin_frames[LIN_NUM_OF_FRMS]" % qual, _init_lines(items), const_tables,
                  const_sec if const_tables else data_sec)

    # --- schedule table ---------------------------------------------------------------------------------------
    w.line("/* ---- Schedule table: global schedule handles; a commander owns schedule_start .. +n-1 (NULL, go-to-sleep, then the LDF's). ---- */")
    items = []
    for itf in ifs:
        for ts in itf.schedules:
            if ts.kind == "NULL":
                items.append(("%s %s" % (itf.name, ts.name), "{ 0U, LIN_SCH_TBL_NULL, LIN_CFG_NULL }"))
            else:
                items.append(("%s %s" % (itf.name, ts.name),
                              "{ %s, %s, s_lin_sch_%s_%s }" % (
                                  num(len(ts.slots)), "LIN_SCH_TBL_GO_TO_SLEEP" if ts.kind == "GOTO_SLEEP"
                                  else "LIN_SCH_TBL_NORM", itf.name, ts.name)))
    if not items:
        items = [("no commander interface: inert placeholder", "{ 0U, LIN_SCH_TBL_NULL, LIN_CFG_NULL }")]
    placer.define(w, "static %slin_schedule_t s_lin_schedules[LIN_NUM_OF_SCHD_TBL]" % qual, _init_lines(items),
                  const_tables, const_sec if const_tables else data_sec)

    # --- protocol user config ---------------------------------------------------------------------------------
    w.line("/* ---- Protocol configuration, one entry per interface. ---- */")
    ids_ref = "(l_u8 *)s_lin_ids_%s" if const_tables else "s_lin_ids_%s"
    user_ref = "(lin_user_config_t *)&s_lin_user_config_%s" if const_tables else "&s_lin_user_config_%s"
    items = []
    for itf in ifs:
        ic = itf.cfg
        nsched = len(itf.schedules)
        items.append((itf.name, "{ %s }" % ", ".join([
            "LIN_PROTOCOL_21", "LIN_PROTOCOL_21", "LIN_DIAGNOSTIC_CLASS_I",
            "LIN_MASTER" if itf.commander else "LIN_SLAVE",
            num(len(itf.frames)), num(itf.frame_start), "s_lin_frames", "LIN_CFG_NULL", ids_ref % itf.name,
            num(itf.idle_ticks), num(nsched), num(itf.schedule_start), "s_lin_schedules",
            num(itf.slave_index), num(itf.master_index), user_ref % itf.name])))
    placer.define(w, "const lin_protocol_user_config_t g_lin_protocol_user_cfg_array[LIN_NUM_OF_IFCS]",
                  _init_lines(items), True, const_sec)

    # --- node attributes (responders) ----------------------------------------------------------------------
    if design.n_slaves:
        w.line("/* ---- Slave node attributes: all diagnostic/configuration fields are zero (profile). ---- */")
        items = []
        for itf in ifs:
            if itf.commander:
                continue
            items.append((itf.name, "{ LIN_CFG_NULL, 0U, { 0U, 0U, 0U }, { 0U, 0U, 0U, 0U }, LIN_CFG_NULL, 0U, 0U, "
                                    "LIN_CFG_NULL, LIN_CFG_NULL, 0U, LIN_CFG_NULL, 0U, 0U, 0U, 0U, 0U, LIN_CFG_NULL, "
                                    "LIN_CFG_NULL }"))
        placer.define(w, "const lin_node_attribute_t g_lin_node_attribute_array[LIN_NUM_OF_SLAVE_IFCS]",
                      _init_lines(items), True, const_sec)

    # --- interface <-> hardware mapping ---------------------------------------------------------------------
    w.line("/* ---- Interface <-> hardware instance mapping and timer callbacks. ---- */")
    placer.define(w, "const l_u32 g_lin_virtual_ifc[LIN_NUM_OF_IFCS]",
                  ["{ " + ", ".join("%sUL" % i.cfg.hardware for i in ifs) + " }"], True, const_sec)
    hw = {i.cfg.hardware: i.index for i in ifs}
    entries = [num(hw[h]) if h in hw else "255U" for h in range(design.hardware_count)]
    placer.define(w, "const l_ifc_handle g_lin_hardware_ifc[HARDWARE_INSTANCE_COUNT]",
                  ["{ " + ", ".join(entries) + " }"], True, const_sec)
    placer.define(w, "const lin_timer_get_time_interval_t timerGetTimeIntervalCallbackArr[LIN_NUM_OF_IFCS]",
                  ["{ " + ", ".join("LIN_CFG_NULL" for _ in ifs) + " }"], True, const_sec)

    _emit_helpers(w, _max_span(design))
    for itf in ifs:
        for sname, insts in multi_frame_groups(itf):
            w.line()
            w.line("void lin_cfg_wr_%s_%s(l_u16 value)" % (itf.name, sname))
            w.line("{")
            for tf, inst in insts:
                p = inst.placement
                w.line("    lin_cfg_sig_wr(%s, %s, %d, %d, %d, value);" % (num(tf.buf_offset + p.byte), num(tf.handle), p.byte,
                                                                              p.shift, p.signal.width))
            w.line("}")
    return w.text()


def _max_span(design):
    """The most data bytes any signal instance of the design spans (1 for a design with no signals): the readers below are emitted for no
    more than that, so a one-byte buffer is never indexed past its end, even in dead code (GCC -Warray-bounds, RV-C2-10)."""
    span = 1
    for itf in design.real:
        for tf in itf.frames:
            for inst in tf.instances:
                p = inst.placement
                span = max(span, (p.bit_offset % 8 + p.signal.width + 7) // 8)
    return span


def _emit_helpers(w, max_span):
    head = """/* ---- Signal access helpers (see lin_cfg.h). ---- */
static l_u16 lin_cfg_raw_rd(l_u16 buf_offset, l_u8 shift, l_u8 width)
{
    l_u16 value;
    l_u16 lo;
    l_u8 nbytes;

    nbytes = (l_u8)((shift + width + 7U) / 8U);
    lo = (l_u16)g_lin_frame_data_buffer[buf_offset];"""
    second = """    if (nbytes > 1U)
    {
        lo = (l_u16)(lo | ((l_u16)g_lin_frame_data_buffer[buf_offset + 1U] << 8U));
    }"""
    third = """    if (nbytes > 2U)
    {
        value = (l_u16)(value | ((l_u16)g_lin_frame_data_buffer[buf_offset + 2U] << (l_u8)(16U - shift)));
    }"""
    lines = head.split("\n")
    if max_span > 1:
        lines += second.split("\n")
    lines.append("    value = (l_u16)(lo >> shift);")
    if max_span > 2:
        lines += third.split("\n")
    else:
        lines.append("    (void)nbytes;")
    lines += """    if (width < 16U)
    {
        value = (l_u16)(value & (l_u16)((1U << width) - 1U));
    }
    return value;
}""".split("\n")
    w.lines(lines)
    w.lines("""
l_u16 lin_cfg_sig_rd(l_u16 buf_offset, l_u8 shift, l_u8 width)
{
    l_u16 a;
    l_u16 b;
    l_u8 tries;

    tries = 0U;
    b = lin_cfg_raw_rd(buf_offset, shift, width);
    do
    {
        a = b;
        b = lin_cfg_raw_rd(buf_offset, shift, width);
        tries++;
    } while ((a != b) && (tries < 3U));
    return b;
}

void lin_cfg_sig_wr(l_u16 buf_offset, l_u8 frame, l_u8 byte0, l_u8 shift, l_u8 width, l_u16 value)
{
    l_u8 nbytes;
    l_u8 k;
    l_u8 part;
    l_u8 mbits;
    l_u8 used;
    l_u8 rem;
    l_u8 sh;

    nbytes = (l_u8)((shift + width + 7U) / 8U);
    /* Show the core the previous bytes while they change. */
    used = 0U;
    for (k = 0U; k < nbytes; k++)
    {
        g_buffer_backup_data[byte0 + k] = g_lin_frame_data_buffer[buf_offset + k];
        used = (l_u8)(used | (1U << (byte0 + k)));
    }
    g_lin_frame_updating_flag_tbl[frame] = (l_u8)(g_lin_frame_updating_flag_tbl[frame] | used);
    for (k = 0U; k < nbytes; k++)
    {
        if (k == 0U)
        {
            part = (l_u8)(((l_u32)value << shift) & 0xFFU);
            rem = (l_u8)(8U - shift);
            if (width < rem)
            {
                rem = width;
            }
            mbits = (l_u8)(((1U << rem) - 1U) << shift);
        }
        else
        {
            sh = (l_u8)((8U * k) - shift);
            part = (l_u8)(((l_u32)value >> sh) & 0xFFU);
            rem = (l_u8)(width - sh);
            mbits = (l_u8)((rem >= 8U) ? 0xFFU : ((1U << rem) - 1U));
        }
        g_lin_frame_data_buffer[buf_offset + k] =
            (l_u8)((g_lin_frame_data_buffer[buf_offset + k] & (l_u8)~mbits) | (part & mbits));
    }
    g_lin_frame_updating_flag_tbl[frame] = (l_u8)(g_lin_frame_updating_flag_tbl[frame] & (l_u8)~used);
}""".split("\n"))
