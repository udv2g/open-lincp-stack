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


# ---- the full rule set of spec/lite-core.md section 8 (added for the run of the lite core's review) -------------------------------------
# compare() above is the review's pre-built form (one sleep per interface, frames merged across buses), kept for its self-test. compare_full() is what
# diffrun.py uses: frames compared per bus, sleeps compared in order (a node may sleep and wake several times), the go-to-sleep command's sleep kept
# out of the idle-window rule, the first slot after a schedule change allowed one T_act, and the rule names split finely enough to count per rule.
# Logs as above, except that "flags" are bitmaps and "sig" lists (diffexec.c), and "ret" is -1 on an interface with no schedule tick.

def _gts_sleep(log, bus_of, ifc, t):
    for f in log["wire"]:
        if f["bus"] == bus_of[ifc] and f["id"] == 60 and len(f["bytes"]) == 9 and f["bytes"][0] == 0 and t - 15000 <= f["t"] <= t:
            return True
    return False


def _exempt(log, bus_of):
    """Indices (per bus) of the first frame after each sleep of a node on that bus: the header of a wake-up break (rule 7)."""
    out = set()
    for s in log["sleep"]:
        b = bus_of[s["ifc"]]
        for i, f in enumerate(x for x in log["wire"] if x["bus"] == b):
            if f["t"] > s["t"]:
                out.add((b, i))
                break
    return out


def compare_full(a, b, cfg):
    d = []
    U = cfg.get("U_us", 500)
    mask = cfg.get("status_mask", 0x0018)
    carriers = cfg.get("carrier_bits", {})
    tact = cfg.get("tact_us", 0)
    switches = cfg.get("switch_times", [])
    bus_of = cfg.get("bus_of", [0, 1])
    ex = _exempt(a, bus_of) | _exempt(b, bus_of)
    for bus in range(cfg.get("nbus", 2)):
        wa = [f for i, f in enumerate(x for x in a["wire"] if x["bus"] == bus) if (bus, i) not in ex]
        wb = [f for i, f in enumerate(x for x in b["wire"] if x["bus"] == bus) if (bus, i) not in ex]
        if len(wa) != len(wb):
            d.append(("wire-count", "bus %d: %d frames against %d" % (bus, len(wa), len(wb))))
        for i, (x, y) in enumerate(zip(wa, wb)):
            if x["id"] != y["id"]:
                d.append(("wire-id", "bus %d slot %d at %d/%d us: id %d against %d" % (bus, i, x["t"], y["t"], x["id"], y["id"])))
                break                                   # misaligned from here: one difference, not one per later frame
            bx, by = list(x["bytes"]), list(y["bytes"])
            if x["id"] in carriers and len(bx) > carriers[x["id"]][0] and len(by) > carriers[x["id"]][0]:
                byte, bit = carriers[x["id"]]
                bx[byte] |= 1 << bit
                by[byte] |= 1 << bit
                bx[-1] = by[-1] = 0
            if bx != by:
                d.append(("wire-bytes", "bus %d slot %d (id %d) at %d us: %s against %s" % (bus, i, x["id"], x["t"], x["bytes"], y["bytes"])))
            if x["t"] != y["t"]:
                first = any(0 <= min(x["t"], y["t"]) - s <= 2 * tact for s in switches)
                if not (first and abs(x["t"] - y["t"]) <= tact):
                    d.append(("slot-start", "bus %d slot %d (id %d): %d us against %d us" % (bus, i, x["id"], x["t"], y["t"])))
    ta = {(r["n"], r["ifc"]): r for r in a["ticks"]}
    tb = {(r["n"], r["ifc"]): r for r in b["ticks"]}
    if set(ta) != set(tb):
        d.append(("tick-rows", "%d against %d" % (len(ta), len(tb))))
    for k in sorted(set(ta) & set(tb)):
        x, y = ta[k], tb[k]
        for f in ("flags", "sig", "ret", "state"):
            if x[f] != y[f]:
                d.append(("tick-" + f, "tick %d ifc %d: %s against %s" % (k[0], k[1], x[f], y[f])))
        role = "" if "is_cmd" not in cfg else ("-cmd" if cfg["is_cmd"][k[1]] else "-rsp")
        for bit, name in ((0x08, "status-b3"), (0x10, "status-b4")):
            if (bit & mask) and ((x["status"] & bit) != (y["status"] & bit)):
                d.append((name + role, "tick %d ifc %d: 0x%02X against 0x%02X" % (k[0], k[1], x["status"], y["status"])))
    pa = {(r["n"], r["ifc"]): r for r in a.get("pre", [])}
    pb = {(r["n"], r["ifc"]): r for r in b.get("pre", [])}
    for k in sorted(set(pa) & set(pb)):
        if pa[k]["flags"] & ~pb[k]["flags"]:
            d.append(("pre-flag", "tick %d ifc %d: open 0x%X, lite 0x%X" % (k[0], k[1], pa[k]["flags"], pb[k]["flags"])))
    for ifc in range(2):
        sa = [s for s in a["sleep"] if s["ifc"] == ifc]
        sb = [s for s in b["sleep"] if s["ifc"] == ifc]
        if len(sa) != len(sb):
            d.append(("sleep-count", "ifc %d: %d sleeps against %d" % (ifc, len(sa), len(sb))))
        for x, y in zip(sa, sb):
            if abs(x["t"] - y["t"]) > U:
                d.append(("sleep-time", "ifc %d: %d us against %d us" % (ifc, x["t"], y["t"])))
        n = cfg.get("idle_ticks", {}).get(ifc)
        if n is not None:
            for name, log, ss in (("open", a, sa), ("lite", b, sb)):
                for s in ss:
                    if _gts_sleep(log, bus_of, ifc, s["t"]):
                        continue
                    dt = s["t"] - s["last_event_t"]
                    if not (n * U < dt <= (n + 1) * U):
                        d.append(("sleep-window-" + name, "ifc %d at %d us: %d us after the last transition, outside (%d, %d]" % (ifc, s["t"], dt, n * U, (n + 1) * U)))
        wa_ = [w for w in a["wake"] if w["ifc"] == ifc]
        wb_ = [w for w in b["wake"] if w["ifc"] == ifc]
        if len(wa_) != len(wb_):
            d.append(("wake-count", "ifc %d: %d against %d" % (ifc, len(wa_), len(wb_))))
    return d


def report_only(a, b):
    """Status bits 0 and 1 (report-only, spec section 8): how often each side has a bit the other has not, per bit and interface."""
    out = {}
    tb = {(r["n"], r["ifc"]): r for r in b["ticks"]}
    for r in a["ticks"]:
        y = tb.get((r["n"], r["ifc"]))
        if y is None:
            continue
        for bit in (1, 2):
            if (r["status"] & bit) and not (y["status"] & bit):
                k = "b%d_open_only_ifc%d" % (bit - 1, r["ifc"])
                out[k] = out.get(k, 0) + 1
            if (y["status"] & bit) and not (r["status"] & bit):
                k = "b%d_lite_only_ifc%d" % (bit - 1, r["ifc"])
                out[k] = out.get(k, 0) + 1
    return out
