# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1: expected generator output for a rmodel.Case, from the spec and tests/review/oracle.py only.

expect(case, mode): mode "spec" applies spec revision 3 (n = delay / T_decl, wire time n * T_act, T_act any real number);
mode "legacy" applies the rule the generator implements today (n = delay / T_act, T_act a whole number of
microseconds), so a generator that still implements the older rule can be checked for self-consistency.
Nothing here imports lingen.
"""
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import oracle  # noqa: E402  (tests/review/oracle.py, the independent reference arithmetic)

from rmodel import D, tfm_ms, min_ticks  # noqa: E402

MAINS = (Fraction(20), Fraction(50, 3))        # 20 ms, 1/60 s in ms
GAP_MAX = Fraction(1000, 9)


class Exp:
    def __init__(self):
        self.errors = []           # reason tags; empty means the generator must accept
        self.warns = set()         # (tag, detail) tuples
        self.design = None         # frames.json-shaped dict (subset of keys)
        self.hdr = {}              # lin_cfg.h macro -> int
        self.buf = []              # initial frame data buffer
        self.ids = {}              # LIx -> list of ids (index 0 is the unused slot, then the table order)
        self.rows = {}             # LIx -> dict of protocol-config fields
        self.sched_rows = []       # (handle, nslots, kind) global
        self.sched_data = {}       # (LIx, schedname) -> list of (frame handle, ticks)
        self.frame_rows = []       # global list of (handle, id, pid, length, resp, buf_off, flag_off, flag_cnt, kind)
        self.legacy_unrepresentable = False


def _signal_types(size, arr):
    if arr:
        return []
    return ["l_bool", "l_u8"] if size == 1 else (["l_u8"] if size <= 8 else ["l_u16"])


def expect(case, mode):
    ex = Exp()
    unit = case.core.unit_us if case.core.unit_us is not None else 500
    patches = case.core.patches or []
    profile_warn = case.core.profile_checks == "warn"
    real = [i for i in case.ifs if not i.inert]

    # ---- configuration level rules --------------------------------------------------------------------------
    if len(real) == 2:
        a, b = real
        if a.hardware == b.hardware:
            ex.errors.append("V-20")
        if (a.data_section, a.const_section, bool(a.const_tables is None or a.const_tables)) != \
                (b.data_section, b.const_section, bool(b.const_tables is None or b.const_tables)):
            ex.errors.append("V-14")
    tact_of = {}
    for it in real:
        cl = case.clusters[it.cluster]
        if it.role == "commander":
            t = it.tact if it.tact is not None else cl.tdecl
            tact_of[it.name] = t
            if mode == "legacy" and (t * 1000).denominator != 1:
                ex.errors.append("legacy-not-whole-us")
                ex.legacy_unrepresentable = True
        else:
            if it.tact_s is not None:
                ex.errors.append("V-13-responder")
    ldf_bad = set()                                   # (cluster, schedule, slot index): refused at the LDF level (V-12a/V-12c, spec revision 4)
    for it in real:
        cl = case.clusters[it.cluster]
        for sc in cl.scheds:
            for k, (fn, dl, _t) in enumerate(sc.slots):
                if (it.cluster, sc.name, k) in ldf_bad:
                    continue
                q = dl / cl.tdecl
                if q.denominator != 1 or not 1 <= int(q) <= 255:
                    ex.errors.append("V-12a"); ldf_bad.add((it.cluster, sc.name, k))
                elif not int(q) * cl.tdecl > cl.jitter + tfm_ms(cl.frame(fn).size):
                    ex.errors.append("V-12c"); ldf_bad.add((it.cluster, sc.name, k))
    cm = [it for it in real if it.role == "commander"]
    if len(cm) == 2 and tact_of[cm[0].name] != tact_of[cm[1].name]:
        ex.errors.append("V-13-two-commanders")
    for it in real:
        if it.role == "commander" and it.idle_ms not in (None, 0):
            ex.errors.append("V-19-commander")
        if it.role == "responder":
            ms = 5000 if it.idle_ms is None else it.idle_ms
            ticks = -((-ms * 1000) // unit)
            if ticks > 65535:
                ex.errors.append("V-15-idle")
            elif ticks * unit < 4000000 or (ticks + 1) * unit > 10000000:       # spec revision 4: the realised window must lie inside 4..10 s
                ex.errors.append("V-19-responder")

    # ---- warnings -------------------------------------------------------------------------------------------
    for it in cm:
        cl = case.clusters[it.cluster]
        if it.tact is not None and abs(it.tact - cl.tdecl) * 100 > cl.tdecl:
            ex.warns.add(("V-13", it.name, ""))
    if cm and "commander-no-idle-sleep" not in patches:
        ex.warns.add(("V-19", "build", ""))
    seen_clusters = set()
    for it in case.ifs:
        if it.cluster in seen_clusters:
            continue
        seen_clusters.add(it.cluster)
        cl = case.clusters[it.cluster]
        placed = {n for f in cl.frames for (n, _o) in f.places}
        for s in cl.signals:
            if s not in placed:
                ex.warns.add(("V-22", it.cluster, s))

    # ---- per-interface tables -------------------------------------------------------------------------------
    handle = 0
    buf = 0
    flags = 0
    sched_handle = 0
    n_masters = n_slaves = 0
    interfaces = []
    real_index = 0
    nbuf = []
    init_bytes = []
    frame_rows = []
    sched_rows = []
    for it in case.ifs:
        cl = case.clusters[it.cluster]
        node = it.node
        d = {"name": it.name, "node": node, "role": it.role, "inert": it.inert}
        scheduled = set()
        if it.role == "commander":
            for sc in cl.scheds:
                for (fn, _d, _t) in sc.slots:
                    scheduled.add(fn)
        tbl = []
        for fr in sorted(cl.frames, key=lambda f: f.fid):
            subs = set()
            for (sn, _o) in fr.places:
                subs.update(cl.signals[sn].subs)
            subs.discard(fr.pub)
            pub = fr.pub == node
            if not (pub or node in subs or fr.name in scheduled):
                continue
            tbl.append((fr, pub, sorted(subs)))
        if it.inert:
            d.update({"handle": None, "hardware_instance": None, "baud": None, "time_base_us": None,
                      "frame_start": None, "schedule_start": None})
            frames = []
            for (fr, pub, subs) in tbl:
                frames.append(_frame_entry(case, cl, it, fr, pub, subs, None, None, None, None, {}))
            frames.append({"id": 60, "pid": oracle.pid(60), "length": 8, "response": "PUB" if it.role == "commander" else "SUB",
                           "handle": None, "diagnostic": True})
            d["frames"] = frames
            interfaces.append(d)
            continue
        d["handle"] = real_index
        d["hardware_instance"] = it.hardware
        d["baud"] = 19200
        d["frame_start"] = handle
        if it.role == "commander":
            t = tact_of[it.name]
            d["time_base_us"] = int(t * 1000 + Fraction(1, 2))
        else:
            d["time_base_us"] = None
        frames = []
        flag_mode = it.signal_flags or "none"
        for (fr, pub, subs) in tbl:
            h = handle
            handle += 1
            off = buf
            buf += fr.size
            # flag layout (detail of this generator: contiguous, in table order)
            inst_flags = {}
            involved = pub or any(node in cl.signals[sn].subs for (sn, _o) in fr.places)
            foff = 0
            fcnt = 0
            if involved:
                start = flags
                for (sn, o) in sorted(fr.places, key=lambda p: p[1]):
                    sg = cl.signals[sn]
                    accessible = pub or node in sg.subs
                    sub = node in sg.subs
                    if accessible and (flag_mode == "all" or (flag_mode == "subscribed" and sub)):
                        inst_flags[sn] = flags
                        flags += 1
                fcnt = flags - start
                foff = start if fcnt else 0
            frames.append(_frame_entry(case, cl, it, fr, pub, subs, h, off, foff, fcnt, inst_flags))
            init_bytes.extend(_pack_frame(cl, fr))
            frame_rows.append((h, fr.fid, oracle.pid(fr.fid), fr.size, "PUB" if pub else "SUB", off, foff, fcnt, "UNCD"))
        # go-to-sleep entry
        h = handle
        handle += 1
        frames.append({"id": 60, "pid": oracle.pid(60), "length": 8,
                       "response": "PUB" if it.role == "commander" else "SUB", "handle": h, "buffer_offset": None,
                       "flag_offset": None, "signals": [], "diagnostic": True})
        frame_rows.append((h, 60, oracle.pid(60), 8, "PUB" if it.role == "commander" else "SUB", 0, 0, 0, "DIAG"))
        d["frames"] = frames
        nframes_if = len(frames)
        ids = [0] + [f["id"] for f in frames]
        ex.ids[it.name] = ids
        # schedules
        scheds = []
        if it.role == "commander":
            t = tact_of[it.name]
            handle_of = {f["name"]: f["handle"] for f in frames if not f["diagnostic"]}
            gate = any(sc.name in ("Ver", "Init", "Op") for sc in cl.scheds)
            built = []
            for sc in sorted(cl.scheds, key=lambda s: s.name):
                slots = []
                for (fn, dl, _t) in sc.slots:
                    fr = cl.frame(fn)
                    if mode == "spec":
                        q = dl / cl.tdecl
                        if q.denominator != 1 or not 1 <= int(q) <= 255:
                            ex.errors.append("V-12a")
                            continue
                        n = int(q)
                    else:
                        q = dl / t
                        if q.denominator != 1 or not 1 <= int(q) <= 255:
                            ex.errors.append("V-12a")
                            continue
                        n = int(q)
                    if not n * t > cl.jitter + tfm_ms(fr.size):
                        ex.errors.append("V-12b")
                    slots.append((fn, fr, n, n * t))
                built.append((sc, slots))
                if gate:
                    _j3068(ex, sc, slots, t, it, case, profile_warn)
            n_gts = min_ticks(t, cl.jitter, 8)
            if n_gts > 255:
                ex.errors.append("V-12-gts")
            sched_ds = [("LIN_NULL_SCHEDULE", "NULL", []),
                        ("GOTO_SLEEP_SCHEDULE", "GOTO_SLEEP", [("go-to-sleep", None, n_gts, n_gts * t)])]
            for (sc, slots) in built:
                sched_ds.append((sc.name, "NORM", slots))
            first_sched = sched_handle
            for (nm, kind, slots) in sched_ds:
                sl_out = []
                for (fn, fr, n, dly) in slots:
                    if kind == "GOTO_SLEEP":
                        sl_out.append({"id": 60, "ticks": n, "delay_ms": float(dly)})
                    else:
                        sl_out.append({"frame": fn, "id": fr.fid, "ticks": n, "delay_ms": float(dly)})
                scheds.append({"name": nm, "handle": sched_handle, "kind": kind, "slots": sl_out})
                sched_rows.append((sched_handle, len(slots), kind))
                if kind != "NULL":
                    rows = []
                    for (fn, fr, n, dly) in slots:
                        rows.append((frames[-1]["handle"] if kind == "GOTO_SLEEP" else handle_of[fn], n))
                    ex.sched_data[(it.name, nm)] = rows
                sched_handle += 1
            d["schedule_start"] = first_sched
            nsched = len(sched_ds)
            n_masters += 1
            ex.rows[it.name] = {"nframes": nframes_if, "frame_start": d["frame_start"], "idle": 65535,
                                "nsched": nsched, "sched_start": first_sched, "slave_idx": 0,
                                "master_idx": n_masters - 1}
            for sc in cl.scheds:
                if len(sc.slots) > 254:
                    ex.errors.append("V-15-slots")
        else:
            d["schedule_start"] = 0
            ms = 5000 if it.idle_ms is None else it.idle_ms
            n_slaves += 1
            ex.rows[it.name] = {"nframes": nframes_if, "frame_start": d["frame_start"],
                                "idle": -((-ms * 1000) // unit), "nsched": 0, "sched_start": 0,
                                "slave_idx": n_slaves - 1, "master_idx": 0}
        d["schedules"] = scheds
        interfaces.append(d)
        real_index += 1
    ex.sched_rows = sched_rows
    ex.frame_rows = frame_rows
    ex.buf = init_bytes
    if handle > 254:
        ex.errors.append("V-15-frames")
    if sched_handle > 254:
        ex.errors.append("V-15-schedules")
    if flags > 254:
        ex.errors.append("V-15-flags")
    # generated-name collisions (V-09), per interface
    for d, it in zip(interfaces, case.ifs):
        if _name_collision(case, it):
            ex.errors.append("V-09")
    ex.design = {"interfaces": interfaces}
    hw = [i.hardware for i in real]
    ex.hdr = {"LIN_NUM_OF_IFCS": len(real), "LIN_NUM_OF_MASTER_IFCS": n_masters, "LIN_NUM_OF_SLAVE_IFCS": n_slaves,
              "HARDWARE_INSTANCE_COUNT": (max(hw) + 1) if hw else 0, "LIN_NUM_OF_FRMS": handle,
              "LIN_NUM_OF_SCHD_TBL": max(1, sched_handle), "LIN_FRAME_BUF_SIZE": max(1, buf),
              "LIN_FLAG_BUF_SIZE": max(1, flags), "TIME_OUT_UNIT_US": unit,
              "SUPPORT_MASTER_MODE": 1 if n_masters else 0, "SUPPORT_SLAVE_MODE": 1 if n_slaves else 0}
    for it, d in zip(case.ifs, interfaces):
        if it.inert:
            ex.hdr["LIN_%s_IS_INERT" % it.name] = 1
            ex.hdr["LIN_%s_IS_COMMANDER" % it.name] = 1 if it.role == "commander" else 0
        else:
            ex.hdr["LIN_%s_HARDWARE_INSTANCE" % it.name] = it.hardware
            ex.hdr["LIN_%s_IS_COMMANDER" % it.name] = 1 if it.role == "commander" else 0
            if it.role == "commander":
                ex.hdr["LIN_%s_TIME_BASE_US" % it.name] = d["time_base_us"]
    return ex


def _pack_frame(cl, fr):
    entries = []
    for (sn, o) in fr.places:
        sg = cl.signals[sn]
        entries.append((o, sg.size, sg.init))
    return list(oracle.pack_initial(fr.size, entries))      # unused bits are 1 since spec revision 4 (LIN 2.2A 2.3.3, RV-B-08)


def _frame_entry(case, cl, it, fr, pub, subs, h, off, foff, fcnt, inst_flags):
    sigs = []
    for (sn, o) in sorted(fr.places, key=lambda p: p[1]):
        sg = cl.signals[sn]
        accessible = pub or it.node in sg.subs
        sigs.append({"name": sn, "kind": "array" if sg.arr else "scalar", "width": sg.size, "bit_offset": o,
                     "byte": o // 8, "bit": o % 8, "publisher": sg.pub, "subscribers": sorted(set(sg.subs)),
                     "buffer_offset": None if off is None else off + o // 8,
                     "flag_index": inst_flags.get(sn), "accessible": accessible})
    return {"name": fr.name, "id": fr.fid, "pid": oracle.pid(fr.fid), "length": fr.size, "publisher": fr.pub,
            "subscribers": subs, "response": "PUB" if pub else "SUB", "handle": h, "buffer_offset": off,
            "flag_offset": foff, "flag_count": fcnt, "signals": sigs, "diagnostic": False}


def _j3068(ex, sc, slots, t, it, case, profile_warn):
    period = Fraction(0)
    for (_fn, _fr, n, _d) in slots:
        period += n * t
    problem = []
    if any((period / m).denominator == 1 for m in MAINS):
        problem.append(("V-17", sc.name))
    else:
        # spec revision 4: a period within one time base of k x a mains period is always a warning (profile_checks does not touch it)
        for m in MAINS:
            k = round(period / m)
            if k >= 1 and abs(period - k * m) <= t:
                ex.warns.add(("V-17", it.cluster, sc.name))
                break
    if sc.name == "Op":
        for want in ("SeStatus", "EvStatus"):
            starts = []
            at = Fraction(0)
            for (fn, _fr, n, _d) in slots:
                if fn == want:
                    starts.append(at)
                at += n * t
            if not starts:
                continue
            worst = max([starts[i + 1] - starts[i] for i in range(len(starts) - 1)] + [period - starts[-1] + starts[0]])
            if worst > GAP_MAX:
                problem.append(("V-18", want))
    for p in problem:
        if profile_warn:
            ex.warns.add((p[0], it.cluster, p[1]))
        else:
            ex.errors.append(p[0])


def _name_collision(case, it):
    """V-09 on the accessor names of one interface (model.md section 6): a duplicate generated identifier."""
    cl = case.clusters[it.cluster]
    node = it.node
    scheduled = set()
    if it.role == "commander":
        for sc in cl.scheds:
            for (fn, _d, _t) in sc.slots:
                scheduled.add(fn)
    names = {}
    count = {}
    for fr in cl.frames:
        for (sn, _o) in fr.places:
            count[sn] = count.get(sn, 0) + 1
    flags = it.signal_flags or "none"
    frame_flag_names = set()
    seen = set()

    def add(n):
        if n in seen:
            return True
        seen.add(n)
        return False

    for fr in sorted(cl.frames, key=lambda f: f.fid):
        subs = set()
        for (sn, _o) in fr.places:
            subs.update(cl.signals[sn].subs)
        subs.discard(fr.pub)
        pub = fr.pub == node
        if not (pub or node in subs or fr.name in scheduled):
            continue
        if add("l_flg_tst_%s_%s_flag" % (it.name, fr.name)):
            return True
        add("l_flg_clr_%s_%s_flag" % (it.name, fr.name))
    groups = {}
    for fr in sorted(cl.frames, key=lambda f: f.fid):
        subs = set()
        for (sn, _o) in fr.places:
            subs.update(cl.signals[sn].subs)
        subs.discard(fr.pub)
        pub = fr.pub == node
        if not (pub or node in subs or fr.name in scheduled):
            continue
        for (sn, o) in fr.places:
            sg = cl.signals[sn]
            if pub or node in sg.subs:
                groups.setdefault(sn, []).append((fr, sg))
    for sn, insts in groups.items():
        sg = insts[0][1]
        many = count[sn] > 1
        for (fr, sg) in insts:
            base = "%s_%s" % (sn, fr.name) if many else sn
            for ct in _signal_types(sg.size, sg.arr):
                for dr in ("rd", "wr"):
                    if add("%s_%s_%s_%s" % (ct, dr, it.name, base)):
                        return True
            sub = it.node in sg.subs
            if flags == "all" or (flags == "subscribed" and sub):
                for dr in ("tst", "clr"):
                    if add("l_flg_%s_%s_%s_flag" % (dr, it.name, base)):
                        return True
        if many:
            for ct in _signal_types(sg.size, sg.arr):
                if add("%s_wr_%s_%s" % (ct, it.name, sn)):
                    return True
                if sg.pub == it.node and add("%s_rd_%s_%s" % (ct, it.name, sn)):
                    return True
    return False
