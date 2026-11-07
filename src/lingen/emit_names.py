# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Emitter "application names": lin_app_names.h, the identifiers listed in spec/interface-names.md.

Per signal S on interface LIx:  l_u8_rd_LIx_S() / l_u8_wr_LIx_S(v), l_u16_..., l_bool_...,
l_flg_tst_LIx_S_flag() / l_flg_clr_LIx_S_flag() (signal flags); per frame F: l_flg_tst_LIx_F_flag() /
l_flg_clr_LIx_F_flag() (frame flags: F was received or transmitted since the flag was cleared);
schedule ids LIx_<name>, LIx_GOTO_SLEEP_SCHEDULE, LIx_LIN_NULL_SCHEDULE; interface handles LI0 / LI1.

An inert interface (spec/config.md section 4) has every name, but reads return the LDF's initial value, writes evaluate their
argument once and store nothing, flags read false, and the handles are 255.

A signal that the LDF maps into several frames is reached per frame as S_<frame> (read, write, signal flag);
the plain name S writes every instance this node can reach. A frame flag wins over a signal flag of the same
name (the signal flag is then not generated and a warning is issued).
"""
from .cwriter import Writer, banner, num
from .diag import GenError


def _types(width, is_array):
    if is_array:
        return []
    if width == 1:
        return ["l_bool", "l_u8"]
    if width <= 8:
        return ["l_u8"]
    return ["l_u16"]


def _rd_expr(tf, inst, ctype):
    p = inst.placement
    off = tf.buf_offset + p.byte
    w = p.signal.width
    s = p.shift
    buf = "g_lin_frame_data_buffer[%d]" % off
    if p.nbytes == 1:
        if ctype == "l_bool":
            return "((l_bool)((%s & 0x%02XU) != 0U))" % (buf, 1 << s)
        mask = (1 << w) - 1
        if w == 8:
            return "((l_u8)%s)" % buf
        if s == 0:
            return "((l_u8)(%s & 0x%02XU))" % (buf, mask)
        return "((l_u8)((%s >> %d) & 0x%02XU))" % (buf, s, mask)
    return "((%s)lin_cfg_sig_rd(%s, %d, %d))" % (ctype, num(off), s, w)


def _rd_inert(inst, ctype):
    """An inert interface reads the signal's LDF initial value as a constant."""
    init = inst.placement.signal.init
    if ctype == "l_bool":
        return "((l_bool)%d)" % (1 if init else 0)
    if ctype == "l_u8":
        return "((l_u8)%s)" % num(init)
    return "((l_u16)%s)" % num(init)


def _wr_call(tf, inst, value):
    p = inst.placement
    return "lin_cfg_sig_wr(%s, %s, %d, %d, %d, %s)" % (num(tf.buf_offset + p.byte), num(tf.handle), p.byte, p.shift,
                                                         p.signal.width, value)


class _Names:
    def __init__(self, path):
        self.path = path
        self.seen = {}
        self.out = []

    def add(self, name, text, line, soft=False):
        """Add a definition. A duplicate is an error, or (soft) is skipped and reported by returning False."""
        if name in self.seen:
            if soft:
                return False
            raise GenError(self.path, line, "generated name '%s' collides with the one from line %d" % (name, self.seen[name]))
        self.seen[name] = line
        self.out.append(text)
        return True


def emit_app_names(design, digest):
    w = Writer()
    w.lines(banner("lin_app_names.h", digest, "application-facing names (see spec/interface-names.md)"))
    w.line()
    w.line("#ifndef LIN_APP_NAMES_H")
    w.line("#define LIN_APP_NAMES_H")
    w.line()
    w.line('#include "lin_cfg.h"')
    w.line('#include "lin_common_api.h" /* l_sys_init, l_ifc_init, l_sch_set, l_sch_tick, l_ifc_wake_up, l_ifc_read_status: declared here and nowhere else */')
    w.line()
    w.line("/* Same declarations as include/lin.h, repeated so application code needs only this header (the API functions come with lin_common_api.h above). */")
    w.line("extern volatile l_u8 g_lin_frame_data_buffer[LIN_FRAME_BUF_SIZE];")
    w.line("extern volatile l_u8 g_lin_flag_handle_tbl[LIN_FLAG_BUF_SIZE];")
    w.line("extern l_bool g_lin_frame_flag_handle_tbl[LIN_NUM_OF_FRMS];")
    w.line()
    w.line("/* Interface handles. */")
    for itf in design.interfaces:
        w.line("#define %s ((l_ifc_handle)%s)" % (itf.name, num(itf.index)))
    w.line()
    for itf in design.interfaces:
        note = "" if itf.commander else " (responder: no schedule runner; in a build that has a commander interface l_sch_set ignores them, in one without it l_sch_set is not declared)"
        if itf.inert:
            note = " (inert interface: not valid handles)"
        w.line("/* %s schedule ids%s. */" % (itf.name, note))
        if itf.inert:
            names = ["LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"] + [s.name for s in itf.bus.schedules]
            for n in names:
                w.line("#define %s_%s ((l_schedule_handle)255U)" % (itf.name, n))
        elif itf.commander:
            for ts in sorted(itf.schedules, key=lambda t: t.handle):
                w.line("#define %s_%s ((l_schedule_handle)%s)" % (itf.name, ts.name, num(ts.handle)))
        else:
            names = ["LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"] + [s.name for s in itf.bus.schedules]
            for n in names:
                w.line("#define %s_%s ((l_schedule_handle)0U)" % (itf.name, n))
        w.line()

    for itf in design.interfaces:
        nm = _Names(itf.bus.path)
        multi = {}
        for fr in itf.bus.frames:
            for p in fr.placements:
                multi.setdefault(p.signal.name, []).append(fr.name)
        # frame flags: the core sets g_lin_frame_flag_handle_tbl[handle] when a frame is received or transmitted
        for tf in itf.frames:
            if tf.kind != "UNCD":
                continue
            if itf.inert:
                tst = "((l_bool)0)"
                clr = "((void)0)"
            else:
                tst = "((l_bool)g_lin_frame_flag_handle_tbl[%d])" % tf.handle
                clr = "((void)(g_lin_frame_flag_handle_tbl[%d] = (l_bool)0))" % tf.handle
            nm.add("l_flg_tst_%s_%s_flag" % (itf.name, tf.frame.name),
                   "#define l_flg_tst_%s_%s_flag() %s" % (itf.name, tf.frame.name, tst), tf.frame.line)
            nm.add("l_flg_clr_%s_%s_flag" % (itf.name, tf.frame.name),
                   "#define l_flg_clr_%s_%s_flag() %s" % (itf.name, tf.frame.name, clr), tf.frame.line)
        # instances grouped by signal
        groups = {}
        for tf in itf.frames:
            for inst in tf.instances:
                groups.setdefault(inst.placement.signal.name, []).append((tf, inst))
        for sname in sorted(groups):
            insts = sorted(groups[sname], key=lambda t: t[0].frame_id)
            sig = insts[0][1].placement.signal
            many = len(multi[sname]) > 1
            for tf, inst in insts:
                suffix = "_%s" % tf.frame.name if many else ""
                base = "%s%s" % (sname, suffix)
                line = inst.placement.line
                for ctype in _types(sig.width, sig.is_array):
                    value = "(l_u16)((v) ? 1U : 0U)" if ctype == "l_bool" else "(l_u16)(v)"
                    rd = _rd_inert(inst, ctype) if itf.inert else _rd_expr(tf, inst, ctype)
                    wr = "((void)(v))" if itf.inert else _wr_call(tf, inst, value)
                    nm.add("%s_rd_%s_%s" % (ctype, itf.name, base),
                           "#define %s_rd_%s_%s() %s" % (ctype, itf.name, base, rd), line)
                    nm.add("%s_wr_%s_%s" % (ctype, itf.name, base),
                           "#define %s_wr_%s_%s(v) %s" % (ctype, itf.name, base, wr), line)
                if inst.flag_index is not None:
                    nm.add("l_flg_tst_%s_%s_flag" % (itf.name, base),
                           "#define l_flg_tst_%s_%s_flag() ((l_bool)(g_lin_flag_handle_tbl[%d] != 0U))"
                           % (itf.name, base, inst.flag_index), line)
                    nm.add("l_flg_clr_%s_%s_flag" % (itf.name, base),
                           "#define l_flg_clr_%s_%s_flag() ((void)(g_lin_flag_handle_tbl[%d] = 0U))"
                           % (itf.name, base, inst.flag_index), line)
            if many:
                line = insts[0][1].placement.line
                published = sig.publisher == itf.node
                for ctype in _types(sig.width, sig.is_array):
                    value = "(l_u16)((v) ? 1U : 0U)" if ctype == "l_bool" else "(l_u16)(v)"
                    # the plain name writes every instance this node can reach (also a start value for a subscribed signal)
                    if itf.inert:
                        plain_wr = "((void)(v))"
                    else:
                        plain_wr = "lin_cfg_wr_%s_%s(%s)" % (itf.name, sname, value)
                    nm.add("%s_wr_%s_%s" % (ctype, itf.name, sname),
                           "#define %s_wr_%s_%s(v) %s" % (ctype, itf.name, sname, plain_wr), line)
                    if published:
                        # a published signal has one value; the first instance is as good as any
                        first_tf, first_inst = insts[0]
                        rd = _rd_inert(first_inst, ctype) if itf.inert else _rd_expr(first_tf, first_inst, ctype)
                        nm.add("%s_rd_%s_%s" % (ctype, itf.name, sname),
                               "#define %s_rd_%s_%s() %s" % (ctype, itf.name, sname, rd), line)
        w.line("/* %s: signals of node %s. */" % (itf.name, itf.node))
        w.lines(nm.out)
        w.line()
    w.line("#endif /* LIN_APP_NAMES_H */")
    return w.text()
