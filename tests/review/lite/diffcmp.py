# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The comparison rules for the lite-core differential run.

Independent of tests/lite. A *log* is what one core (open with patches 0001 to 0007, or lite) produced on one trace, as plain data:

    {"wire":   [{"t": us, "bus": 0, "id": 16, "bytes": [..incl. checksum..]} ...],      frames as the virtual bus saw them, in start order
     "ticks":  [{"n": k, "ifc": 0, "ret": r, "flags": {"name": 0/1}, "sig": {"name": v}, "status": w, "state": "IDLE"|"SLEEP"|...} ...],   one row per l_sch_tick call, sampled AFTER it returns
     "pre":    [{"n": k, "ifc": 0, "flags": {...}} ...],          optional: flags sampled just BEFORE tick k (the application polling between ticks)
     "sleep":  [{"t": us, "ifc": 1, "last_event_t": us} ...],     a node entered bus sleep; last_event_t = the last bus transition before it
     "wake":   [{"t": us, "ifc": 1} ...]}

compare(open_log, lite_log, cfg) returns a list of (rule, message). Empty = the run agrees under the rules. cfg: U_us (timeout unit), carrier_bits {frame_id: (byte, bit)} for response_error,
first_after_wake_ids (set of wire indices exempt, rule 7), status_mask (default 0x0018).
"""


def _wire_key(f):
    return (f["bus"], f["id"])


def compare(a, b, cfg):
    d = []
    U = cfg.get("U_us", 500)
    mask = cfg.get("status_mask", 0x0018)
    carriers = cfg.get("carrier_bits", {})
    exempt = set(cfg.get("first_after_wake", ()))
    # R-wire: identical bytes for every frame slot, in order, carrier bits masked (rule 3); frames named in `first_after_wake` skipped (rule 7)
    wa = [f for i, f in enumerate(a["wire"]) if i not in exempt]
    wb = [f for i, f in enumerate(b["wire"]) if i not in exempt]
    if len(wa) != len(wb):
        d.append(("wire", "frame count %d against %d" % (len(wa), len(wb))))
    for i, (x, y) in enumerate(zip(wa, wb)):
        if _wire_key(x) != _wire_key(y):
            d.append(("wire", "slot %d: id %d on bus %d against id %d on bus %d" % (i, x["id"], x["bus"], y["id"], y["bus"])))
            continue
        bx, by = list(x["bytes"]), list(y["bytes"])
        if x["id"] in carriers:
            byte, bit = carriers[x["id"]]
            bx[byte] |= 1 << bit
            by[byte] |= 1 << bit
            bx[-1] = by[-1] = 0                       # the checksum follows the masked bit: not comparable
        if bx != by:
            d.append(("wire", "slot %d (id %d): bytes differ" % (i, x["id"])))
        if abs(x["t"] - y["t"]) > cfg.get("slot_start_tol_us", 0):    # rule 8: exactly equal in steady state unless the config grants a first-slot allowance
            d.append(("slot-start", "slot %d (id %d): %d us against %d us" % (i, x["id"], x["t"], y["t"])))
    # R-tick: rows after each l_sch_tick (rule 4): flags, signals, return value, masked status word, node state
    ta = {(r["n"], r["ifc"]): r for r in a["ticks"]}
    tb = {(r["n"], r["ifc"]): r for r in b["ticks"]}
    if set(ta) != set(tb):
        d.append(("tick", "tick rows differ: %d against %d" % (len(ta), len(tb))))
    for k in sorted(set(ta) & set(tb)):
        x, y = ta[k], tb[k]
        for f in ("flags", "sig", "ret", "state"):
            if x.get(f) != y.get(f):
                d.append(("tick", "tick %s: %s differs" % (k, f)))
        if (x["status"] & mask) != (y["status"] & mask):
            d.append(("status", "tick %s: status 0x%04X against 0x%04X under mask 0x%04X" % (k, x["status"], y["status"], mask)))
    # R-pre: the lite flags may be a superset of the open core's before the tick, never a subset (rule 4)
    pa = {(r["n"], r["ifc"]): r for r in a.get("pre", [])}
    pb = {(r["n"], r["ifc"]): r for r in b.get("pre", [])}
    for k in sorted(set(pa) & set(pb)):
        for name, v in pa[k]["flags"].items():
            if v and not pb[k]["flags"].get(name, 0):
                d.append(("pre-flag", "tick %s: flag %s set in the open core before the tick and not in the lite core" % (k, name)))
    # R-sleep: the same nodes sleep, each within U of the other and inside (n*U, (n+1)*U] of its last event (rule 1)
    sa = {s["ifc"]: s for s in a["sleep"]}
    sb = {s["ifc"]: s for s in b["sleep"]}
    if set(sa) != set(sb):
        d.append(("sleep", "nodes that slept: %s against %s" % (sorted(sa), sorted(sb))))
    for ifc in set(sa) & set(sb):
        if abs(sa[ifc]["t"] - sb[ifc]["t"]) > U:
            d.append(("sleep", "ifc %d sleeps %d us apart (tolerance %d)" % (ifc, abs(sa[ifc]["t"] - sb[ifc]["t"]), U)))
        n = cfg.get("idle_ticks", {}).get(ifc)
        if n is not None:
            for name, s in (("open", sa[ifc]), ("lite", sb[ifc])):
                dt = s["t"] - s["last_event_t"]
                if not (n * U < dt <= (n + 1) * U):
                    d.append(("sleep-window", "%s core: %d us after its last event, outside (%d, %d]" % (name, dt, n * U, (n + 1) * U)))
    wa_, wb_ = sorted((w["ifc"], w["t"]) for w in a["wake"]), sorted((w["ifc"], w["t"]) for w in b["wake"])
    if [x[0] for x in wa_] != [x[0] for x in wb_]:
        d.append(("wake", "nodes that woke differ"))
    return d
