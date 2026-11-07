# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Emitter "lite core": lite_cfg.h, lite_cfg.c and lin_app_names.h for lite/ (spec/lite-core.md section 6, core.kind = "lite").

What it writes, per build: const tables in flash (frame table, schedules, slots, response_error carriers, one lite_ifc_t per real interface, the
response timeouts) and the minimal mutable objects (the frame data buffer of each interface with the initial values packed over all ones, the
packed frame flags, the core's per-interface state). No identifier-list copy, no user-configuration copy, no transport descriptor, no backup
buffer. The names header has the same names as for the open core (spec/interface-names.md), plus the atomic flag take l_flg_take_LIx_F_flag().
Layout is per interface (buffer offsets and flag indexes start at 0 on each interface); frames.json keeps its content unchanged.
"""
from fractions import Fraction

from .cwriter import Writer, banner, num, hexnum, init_list
from .diag import GenError
from .emit_core import Placer, _init_lines
from .emit_names import _Names, _rd_inert, _types
from .model import multi_frame_groups

T_BIT_US = Fraction(1000000, 19200)
MAX_TICKS = 255                       # header and response timeout counts are one byte each in the core's state


def ceil_div(a, b):
    return -((-Fraction(a)) // Fraction(b))


def floor_div(a, b):
    return (Fraction(a) // Fraction(b))


def timeout_ticks(cfg):
    """The timeout counts k of spec/lite-core.md section 5: a counter armed with k expires at the k-th following driver tick, elapsed time in ((k-1)*U, k*U], so
    k = floor(T / U) + 2 is never early whatever the tick phase and at most 2 ticks late. T_Header_Maximum = 1.4 * 34 T_Bit, T_Response_Maximum(N) = 1.4 * 10 * (N + 1) T_Bit (LP-2.7)."""
    unit = Fraction(cfg.timeout_unit_us)
    hdr = floor_div(Fraction(14, 10) * 34 * T_BIT_US, unit) + 2
    resp = [0] + [floor_div(Fraction(14, 10) * 10 * (n + 1) * T_BIT_US, unit) + 2 for n in range(1, 9)]
    for what, value in [("header", hdr)] + [("response of %d bytes" % n, resp[n]) for n in range(1, 9)]:
        if value > MAX_TICKS:
            raise GenError(cfg.path, cfg.core_lines.get("timeout_unit_us", 1),
                           "V-15: the %s timeout needs %d ticks of %d us (the lite core keeps it in one byte, at most %d); use a longer timeout_unit_us"
                           % (what, value, cfg.timeout_unit_us, MAX_TICKS))
    return int(hdr), [int(x) for x in resp]


def nostart_ticks(cfg):
    """The no-start abort's count by data length (lite-core.md section 5, RV-L-22): k_nostart(N) = max(k_response(N), floor((23.6 + 4 (N + 1)) * T_Bit / U) + 3). The core sees a
    response only after its first byte has completed, and the standard lets a response start up to 13.6 + 4 (N + 1) bit times after a nominal header, so the abort of a response that
    never starts must not use k_response(N), which counts from the first byte."""
    unit = Fraction(cfg.timeout_unit_us)
    _hdr, resp = timeout_ticks(cfg)
    out = [0]
    for n in range(1, 9):
        late = floor_div((Fraction(118, 5) + 4 * (n + 1)) * T_BIT_US, unit) + 3
        out.append(max(resp[n], int(late)))
    for n in range(1, 9):
        if out[n] > MAX_TICKS:
            raise GenError(cfg.path, cfg.core_lines.get("timeout_unit_us", 1),
                           "V-15: the no-start timeout of a response of %d bytes needs %d ticks of %d us (at most %d); use a longer timeout_unit_us" % (n, out[n], cfg.timeout_unit_us, MAX_TICKS))
    return out


class LiteFrame:
    def __init__(self, tf, direction, index):
        self.tf = tf
        self.dir = direction                  # PUBLISH, SUBSCRIBE, IGNORE
        self.index = index
        self.off = 0
        self.flag = None


class LiteIfc:
    """The per-interface layout of the lite tables."""

    def __init__(self, itf):
        self.itf = itf
        self.frames = []
        node = itf.node
        for tf in itf.frames:
            if tf.kind != "UNCD":
                continue                       # the go-to-sleep command is the table's last entry, added below
            if tf.response == "PUB":
                d = "PUBLISH"
            elif node in tf.frame.subscribers:
                d = "SUBSCRIBE"
            else:
                d = "IGNORE"
            self.frames.append(LiteFrame(tf, d, len(self.frames)))
        off = 0
        flag = 0
        for lf in self.frames:
            if lf.dir != "IGNORE":
                lf.off = off
                off += lf.tf.length
                lf.flag = flag
                flag += 1
        self.gts = len(self.frames)             # the go-to-sleep entry (id 60), the last of the frame table (spec/lite-core.md section 6)
        self.buf_size = off
        self.n_flags = flag
        self.fp = max(1, (flag + 7) // 8)       # bytes of one plane of the packed flags
        self.by_name = {lf.tf.frame.name: lf for lf in self.frames}
        self.scheds = []                        # LDF schedules, handle 2 + index
        self.slots = []
        self.gts_ticks = 0
        if itf.commander:
            for ts in itf.schedules:
                if ts.kind == "GOTO_SLEEP":
                    self.gts_ticks = ts.slots[0][1]
                elif ts.kind == "NORM":
                    first = len(self.slots)
                    for (tf, ticks, _d, _l) in ts.slots:
                        self.slots.append((self.by_name[tf.frame.name].index, ticks))
                    self.scheds.append((ts.name, first, len(ts.slots)))
        self.carriers = []                      # response_error: every instance of the signal in a published frame (LP-7.2)
        if not itf.commander and itf.response_error is not None:
            for lf in self.frames:
                if lf.dir != "PUBLISH":
                    continue
                for inst in lf.tf.instances:
                    p = inst.placement
                    if p.signal.name == itf.response_error:
                        self.carriers.append((lf.off + p.byte, 1 << p.shift, lf.index))

    def id_index(self):
        """64 bytes: identifier -> frame table index, 255 if the node knows no such frame (ids 61 to 63 and the unknown ones are absent: LP-4.2); id 60 is the go-to-sleep entry"""
        idx = [255] * 64
        for lf in self.frames:
            idx[lf.tf.frame_id] = lf.index
        idx[60] = self.gts
        return idx

    def buffer_bytes(self):
        data = []
        for lf in self.frames:
            if lf.dir != "IGNORE":
                data.extend(lf.tf.frame.initial_bytes())
        return data

    def sched_handle(self, name):
        for k, (n, _f, _c) in enumerate(self.scheds):
            if n == name:
                return 2 + k
        raise KeyError(name)


def layouts(design):
    return {itf.name: LiteIfc(itf) for itf in design.real}


def emit_header(design, digest, lay):
    cfg = design.config
    hdr, resp = timeout_ticks(cfg)
    w = Writer()
    w.lines(banner("lite_cfg.h", digest, "configuration for the lin-cp-lite core: counts, timeout counts, the table declarations"))
    w.line()
    w.line("#ifndef LITE_CFG_H")
    w.line("#define LITE_CFG_H")
    w.line()
    w.line('#include "lite_core.h"')
    w.line()
    w.line("#define LITE_NIFC %s" % num(len(design.real)))
    w.line("#define LITE_NCMD %s" % num(design.n_masters))
    w.line("#define LITE_NRSP %s" % num(design.n_slaves))
    w.line("/* The timeout counts k: a counter armed with k expires at the k-th following driver tick (spec/lite-core.md section 5). */")
    w.line("#define LITE_TMO_HDR %s" % num(hdr))
    w.line("#define TIME_OUT_UNIT_US %s" % num(cfg.timeout_unit_us))
    w.line("#define HARDWARE_INSTANCE_COUNT %s" % num(design.hardware_count))
    w.line()
    w.line("/* Per interface: what the application's timer and the port need to know. An inert interface has names only. */")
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
    w.line("extern const lite_ifc_t lite_ifc[LITE_NIFC];")
    w.line("extern const l_u8 lite_tmo_resp[9];")
    w.line("extern const l_u8 lite_tmo_nostart[9];")
    groups = [(itf, multi_frame_groups(itf)) for itf in design.real]
    if any(g for _i, g in groups):
        w.line()
        w.line("/* The plain name of a signal packed into several frames writes every instance: one function per signal, so the application's macro")
        w.line("   evaluates its argument once. */")
        for itf, g in groups:
            for sname, _insts in g:
                w.line("void lite_wr_%s_%s(l_u16 value);" % (itf.name, sname))
    w.line()
    w.line("#endif /* LITE_CFG_H */")
    return w.text()


def emit_source(design, digest, lay):
    cfg = design.config
    placer = Placer(cfg.section_style)
    ifs = design.real
    first = ifs[0].cfg
    const_tables = first.const_tables
    data_sec = first.data_section
    const_sec = first.const_section
    qual = "const " if const_tables else ""
    hdr, resp = timeout_ticks(cfg)
    del hdr
    nostart = nostart_ticks(cfg)

    w = Writer()
    w.lines(banner("lite_cfg.c", digest, "tables and state for the lin-cp-lite core (generated)"))
    w.line()
    w.line('#include "lite_cfg.h"')
    w.line('#include "lite_api.h"')
    w.line('#include "lite_seam.h"')
    w.line()
    named = any(i.cfg.data_section or i.cfg.const_section for i in ifs)
    if named and cfg.section_style == "gnu":
        w.line("/* Named sections use __attribute__((section())): the name is passed through unchanged. */")
        w.line()
    if named and cfg.section_style == "pragma":
        w.line("#pragma MESSAGE DISABLE C4200")
        w.line()
    w.line("/* Response timeout counts k by data length, driver ticks of %d us: floor(1.4 * 10 * (N + 1) * T_Bit / U) + 2 (LP-2.7, LP-11.4; a counter armed with k expires at the k-th tick). */" % cfg.timeout_unit_us)
    placer.define(w, "const l_u8 lite_tmo_resp[9]", ["{ " + ", ".join(num(x) for x in resp) + " }"], True, const_sec)
    w.line("/* No-start abort counts k_nostart(N) by data length: max(k_response(N), floor((23.6 + 4 * (N + 1)) * T_Bit / U) + 3): a response may legally start up to 13.6 + 4 * (N + 1) bit times after a")
    w.line("   nominal header and the core sees its first byte only when that byte has completed (lite-core.md section 5). */")
    placer.define(w, "const l_u8 lite_tmo_nostart[9]", ["{ " + ", ".join(num(x) for x in nostart) + " }"], True, const_sec)

    for itf in ifs:
        ic = itf.cfg
        lo = lay[itf.name]
        n = itf.name
        w.line("/* ---- %s: node %s, %s, hardware instance %d ---- */" % (n, itf.node, itf.role, ic.hardware))
        data = lo.buffer_bytes()
        if data:
            items = []
            for lf in lo.frames:
                if lf.dir != "IGNORE":
                    items.append(("id %d %s, bytes %d..%d" % (lf.tf.frame_id, lf.tf.frame.name, lf.off, lf.off + lf.tf.length - 1),
                                  ", ".join(hexnum(b) for b in lf.tf.frame.initial_bytes())))
            placer.define(w, "static l_u8 lite_buf_%s[%d]" % (n, len(data)), _init_lines(items), False, ic.data_section)
        else:
            placer.define(w, "static l_u8 lite_buf_%s[1]" % n, None, False, ic.data_section)
        placer.define(w, "static l_u8 lite_flg_%s[%d]" % (n, 3 * lo.fp), None, False, ic.data_section)
        placer.define(w, "static %s lite_st_%s" % ("lite_cstate_t" if itf.commander else "lite_rstate_t", n), None, False, ic.data_section)
        items = []
        for lf in lo.frames:
            fb = (lf.flag // 8) if lf.flag is not None else 0
            fm = (1 << (lf.flag % 8)) if lf.flag is not None else 0
            items.append(("%d %s: %s" % (lf.index, lf.tf.frame.name, lf.dir.lower()),
                          "{ %s, %s, LITE_DIR_%s, %s, %s, 0U, %s }" % (num(lf.tf.frame_id), num(lf.tf.length), lf.dir, num(fb), hexnum(fm), num(lf.off))))
        items.append(("%d go-to-sleep command (id 60): %s" % (lo.gts, "sent by this commander" if itf.commander else "received by this responder"),
                      "{ 60U, 8U, LITE_DIR_GTS, 0U, 0x00U, 0U, 0U }"))
        placer.define(w, "static %slite_frame_t lite_frames_%s[%d]" % (qual, n, len(items)), _init_lines(items), const_tables,
                      ic.const_section if const_tables else ic.data_section)
        idx = lo.id_index()
        items = [("ids %d..%d" % (k, k + 7), ", ".join(num(x) for x in idx[k:k + 8])) for k in range(0, 64, 8)]
        placer.define(w, "static %sl_u8 lite_ids_%s[%d]" % (qual, n, 64), _init_lines(items), const_tables,
                      ic.const_section if const_tables else ic.data_section)
        if itf.commander:
            items = [("slot %d" % k, "{ %s, %s }" % (num(f), num(t))) for k, (f, t) in enumerate(lo.slots)]
            if not items:
                items = [("no schedule", "{ 0U, 1U }")]
            placer.define(w, "static %slite_slot_t lite_slots_%s[%d]" % (qual, n, len(items)), _init_lines(items), const_tables,
                          ic.const_section if const_tables else ic.data_section)
            items = [("handle %d: %s" % (2 + k, name), "{ %s, %s }" % (num(f), num(c))) for k, (name, f, c) in enumerate(lo.scheds)]
            if not items:
                items = [("no schedule", "{ 0U, 0U }")]
            placer.define(w, "static %slite_sched_t lite_sched_%s[%d]" % (qual, n, len(items)), _init_lines(items), const_tables,
                          ic.const_section if const_tables else ic.data_section)
        else:
            if lo.carriers:
                items = [("response_error in frame %d" % f, "{ %s, %s, %s }" % (num(off), hexnum(mask), num(f)))
                         for (off, mask, f) in lo.carriers]
                placer.define(w, "static %slite_re_t lite_re_%s[%d]" % (qual, n, len(items)), _init_lines(items), const_tables,
                              ic.const_section if const_tables else ic.data_section)
    items = []
    for itf in ifs:
        lo = lay[itf.name]
        n = itf.name
        if itf.commander:
            tail = ["LITE_ROLE_COMMANDER", num(ic_hw(itf)), num(len(lo.frames) + 1), num(len(lo.scheds)), num(lo.gts_ticks), "0U", num(lo.fp), "0U", "0U"]
            ptrs = ["lite_ids_%s" % n, "lite_frames_%s" % n, "lite_sched_%s" % n, "lite_slots_%s" % n, "(const lite_re_t *)0"]
        else:
            tail = ["LITE_ROLE_RESPONDER", num(ic_hw(itf)), num(len(lo.frames) + 1), "0U", "0U", num(len(lo.carriers)), num(lo.fp), "0U", num(itf.idle_ticks + 1)]
            ptrs = ["lite_ids_%s" % n, "lite_frames_%s" % n, "(const lite_sched_t *)0", "(const lite_slot_t *)0",
                    ("lite_re_%s" % n) if lo.carriers else "(const lite_re_t *)0"]
        ptrs += ["lite_buf_%s" % n, "lite_flg_%s" % n, "&lite_st_%s" % n]
        items.append((n, "{ %s, %s }" % (", ".join(tail), ", ".join(ptrs))))
    w.line("/* ---- The interfaces (index = interface handle). ---- */")
    placer.define(w, "const lite_ifc_t lite_ifc[LITE_NIFC]", _init_lines(items), True, const_sec)
    for itf in ifs:
        for sname, insts in multi_frame_groups(itf):
            w.line()
            w.line("void lite_wr_%s_%s(l_u16 value)" % (itf.name, sname))
            w.line("{")
            lo = lay[itf.name]
            for tf, inst in insts:
                p = inst.placement
                lf = lo.by_name[tf.frame.name]
                w.line("    lite_sig_wr(%s, %s, %s, %s, value);" % (num(itf.index), num(lf.off + p.byte), num(p.shift), num(p.signal.width)))
            w.line("}")
    return w.text()


def ic_hw(itf):
    return itf.cfg.hardware


def _rd(itf, lf, inst, ctype):
    p = inst.placement
    call = "lite_sig_rd(%s, %s, %s, %s)" % (itf.name, num(lf.off + p.byte), num(p.shift), num(p.signal.width))
    if ctype == "l_bool":
        return "((l_bool)(%s != 0U))" % call
    return "((%s)%s)" % (ctype, call)


def _wr(itf, lf, inst, value):
    p = inst.placement
    return "lite_sig_wr(%s, %s, %s, %s, %s)" % (itf.name, num(lf.off + p.byte), num(p.shift), num(p.signal.width), value)


def emit_app_names(design, digest, lay):
    w = Writer()
    w.lines(banner("lin_app_names.h", digest, "application-facing names (see spec/interface-names.md)"))
    w.line()
    w.line("#ifndef LIN_APP_NAMES_H")
    w.line("#define LIN_APP_NAMES_H")
    w.line()
    w.line('#include "lite_api.h" /* l_sys_init, l_ifc_init, l_ifc_wake_up, l_ifc_read_status (and l_sch_set, l_sch_tick with a commander interface) are declared here and nowhere else */')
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
        names = ["LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"] + [s.name for s in itf.bus.schedules]
        if itf.inert:
            for nme in names:
                w.line("#define %s_%s ((l_schedule_handle)255U)" % (itf.name, nme))
        elif itf.commander:
            w.line("#define %s_LIN_NULL_SCHEDULE ((l_schedule_handle)0U)" % itf.name)
            w.line("#define %s_GOTO_SLEEP_SCHEDULE ((l_schedule_handle)1U)" % itf.name)
            for k, (nme, _f, _c) in enumerate(lay[itf.name].scheds):
                w.line("#define %s_%s ((l_schedule_handle)%s)" % (itf.name, nme, num(2 + k)))
        else:
            for nme in names:
                w.line("#define %s_%s ((l_schedule_handle)0U)" % (itf.name, nme))
        w.line()

    for itf in design.interfaces:
        nm = _Names(itf.bus.path)
        multi = {}
        for fr in itf.bus.frames:
            for p in fr.placements:
                multi.setdefault(p.signal.name, []).append(fr.name)
        lo = lay.get(itf.name)
        # frame flags: tst (the old pair, loss-free: lite/DESIGN.md section 5), clr, and the atomic take
        for tf in itf.frames:
            if tf.kind != "UNCD":
                continue
            lf = None if itf.inert else lo.by_name[tf.frame.name]
            if itf.inert or lf.flag is None:
                tst, clr, take = "((l_bool)0)", "((void)0)", "((l_bool)0)"
            else:
                args = "%s, %s, %s" % (itf.name, num(lf.flag // 8), hexnum(1 << (lf.flag % 8)))
                tst, clr, take = "lite_flg_tst(%s)" % args, "lite_flg_clr(%s)" % args, "lite_flg_take(%s)" % args
            fname = tf.frame.name
            nm.add("l_flg_tst_%s_%s_flag" % (itf.name, fname), "#define l_flg_tst_%s_%s_flag() %s" % (itf.name, fname, tst), tf.frame.line)
            nm.add("l_flg_clr_%s_%s_flag" % (itf.name, fname), "#define l_flg_clr_%s_%s_flag() %s" % (itf.name, fname, clr), tf.frame.line)
            nm.add("l_flg_take_%s_%s_flag" % (itf.name, fname), "#define l_flg_take_%s_%s_flag() %s" % (itf.name, fname, take), tf.frame.line)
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
                lf = None if itf.inert else lo.by_name[tf.frame.name]
                for ctype in _types(sig.width, sig.is_array):
                    value = "(l_u16)((v) ? 1U : 0U)" if ctype == "l_bool" else "(l_u16)(v)"
                    rd = _rd_inert(inst, ctype) if itf.inert else _rd(itf, lf, inst, ctype)
                    wr = "((void)(v))" if itf.inert else _wr(itf, lf, inst, value)
                    nm.add("%s_rd_%s_%s" % (ctype, itf.name, base), "#define %s_rd_%s_%s() %s" % (ctype, itf.name, base, rd), line)
                    nm.add("%s_wr_%s_%s" % (ctype, itf.name, base), "#define %s_wr_%s_%s(v) %s" % (ctype, itf.name, base, wr), line)
            if many:
                line = insts[0][1].placement.line
                published = sig.publisher == itf.node
                for ctype in _types(sig.width, sig.is_array):
                    value = "(l_u16)((v) ? 1U : 0U)" if ctype == "l_bool" else "(l_u16)(v)"
                    plain_wr = "((void)(v))" if itf.inert else "lite_wr_%s_%s(%s)" % (itf.name, sname, value)
                    nm.add("%s_wr_%s_%s" % (ctype, itf.name, sname), "#define %s_wr_%s_%s(v) %s" % (ctype, itf.name, sname, plain_wr), line)
                    if published:
                        first_tf, first_inst = insts[0]
                        rd = _rd_inert(first_inst, ctype) if itf.inert else _rd(itf, lo.by_name[first_tf.frame.name], first_inst, ctype)
                        nm.add("%s_rd_%s_%s" % (ctype, itf.name, sname), "#define %s_rd_%s_%s() %s" % (ctype, itf.name, sname, rd), line)
        w.line("/* %s: signals of node %s. */" % (itf.name, itf.node))
        w.lines(nm.out)
        w.line()
    w.line("#endif /* LIN_APP_NAMES_H */")
    return w.text()
