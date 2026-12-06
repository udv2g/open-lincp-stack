# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Attribute every difference of the differential run to a cause, by counterfactual re-runs (the lite core's review).

For each trace that differs under any rule other than status-b4-rsp (counted on its own: spec section 4 states the open core's rule for a responder's bit 4 and
the open core does not follow it), the trace is re-run with one kind of stimulus neutralised at a time, cumulatively, in the order of STEPS; the first step
after which no such difference is left names the cause. A trace that still differs after every step is "residual" and is minimised by hand
(diffrun.py minimise). Nothing is masked: the per-rule counts of the run are reported as they are; this file only explains them.

    python3 -I tests/review/lite/attribute.py --work DIR --open open8|open7 [--jobs N]      writes DIR/attribution_<open>.json
"""
import argparse
import copy
import json
import multiprocessing
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import diffrun  # noqa: E402
import diffcmp  # noqa: E402

BIT_US = 52.083
IGNORED = {"status-b4-rsp"}


def _null_entry(st, ctx):
    out = []
    for s in st:
        if s["k"] == "sch_set" and s["sched"] == "NULL" and s.get("entry", 0) >= 1:
            s = dict(s, entry=0)
        out.append(s)
    return out


def _writes_in_header_window(st, ctx):
    """drop the application writes to a commander that fall between a slot's start and the end of its PID (34 bit times): DD-3"""
    wins = ctx["windows"]
    out = []
    for s in st:
        if s["k"] == "app_write" and any(a <= s["t"] <= b for a, b in wins.get(s["ifc"], ())):
            continue
        out.append(s)
    return out


def _drop(kinds, pred=None):
    def f(st, ctx):
        return [s for s in st if not (s["k"] in kinds and (pred is None or pred(s)))]
    return f


STEPS = [
    ("DD-4 NULL with entry >= 1 (G-17)", _null_entry),
    ("DD-3 write between the tick and the PID", _writes_in_header_window),
    ("faults on header bytes (sync, PID)", _drop(("fault",), lambda s: s["byte"] <= 1)),
    ("faults on response bytes", _drop(("fault",), lambda s: s["byte"] >= 2)),
    ("foreign headers and frames", _drop(("foreign_header", "foreign_frame"))),
    ("pulses", _drop(("pulse",))),
    ("flag clear and take", _drop(("flag_clear", "flag_take"))),
    ("application wake-up", _drop(("wake_up",))),
    ("go-to-sleep", _drop(("goto_sleep",))),
    ("application writes", _drop(("app_write",))),
]


def run_stimuli(cell, work, open_side, stimuli, tr):
    doc, app = diffrun.app_info(work, cell["topo"], cell["U"], cell["ldf"])
    nsched = len(diffrun.ldf_schedules(work, cell["U"], cell["ldf"]))
    lines = diffrun.convert(stimuli, cell["topo"], doc, nsched)
    if cell["topo"] == "dualresp":
        lines = diffrun.master_lines(work, cell["U"], cell["ldf"]) + lines
    end = diffrun.LONG_US if cell["long"] else max([diffrun.SHORT_US] + [s["t"] + s.get("us", 0) for s in stimuli if s["k"] == "silence"]) + 200000
    tr2 = dict(tr, stimuli=stimuli)
    d, lo, ll = diffrun.run_lines(cell, work, open_side, lines, end, tr2)
    return [x for x in d if x[0] not in IGNORED], lo, ll


def windows(cell, doc, log):
    """per commander interface: (slot start, PID end) of every frame it published, from the lite log"""
    ifcs = [i for i in doc["interfaces"] if not i["inert"]]
    bus_of = [0, 0] if cell["topo"] == "pair" else [0, 1]
    out = {}
    for x, itf in enumerate(ifcs):
        if itf["role"] != "commander":
            continue
        pub = set(f["id"] for f in itf["frames"] if f["response"] == "PUB")
        out[x] = [(f["t"], f["t"] + int(34 * BIT_US)) for f in log["wire"] if f["bus"] == bus_of[x] and f["id"] in pub]
    return out


def one(job):
    cell, work, open_side = job
    try:
        tr, lines, end = diffrun.trace_for(cell, work)
        st = copy.deepcopy(tr["stimuli"])
        d, lo, ll = run_stimuli(cell, work, open_side, st, tr)
        if not d:
            return cell["id"], {"cause": "none", "rules": []}
        rules0 = sorted(set(r for r, _ in d))
        doc, _ = diffrun.app_info(work, cell["topo"], cell["U"], cell["ldf"])
        ctx = {"windows": windows(cell, doc, ll)}
        for name, f in STEPS:
            st = f(st, ctx)
            d, lo, ll = run_stimuli(cell, work, open_side, st, tr)
            if not d:
                return cell["id"], {"cause": name, "rules": rules0}
        return cell["id"], {"cause": "residual", "rules": rules0, "left": sorted(set(r for r, _ in d))}
    except Exception as exc:  # noqa: BLE001
        return cell["id"], {"cause": "error", "error": repr(exc)[:300]}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--open", default="open8")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=20261124)
    a = ap.parse_args(argv)
    work = os.path.abspath(a.work)
    res = {}
    with open(os.path.join(work, "results_%s.jsonl" % a.open), encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            res[r["cell"]["id"]] = r
    todo = [r["cell"] for r in res.values() if any(x[0] not in IGNORED for x in r.get("diffs", []))]
    with multiprocessing.get_context("fork").Pool(a.jobs) as p:
        out = dict(p.map(one, [(c, work, a.open) for c in todo], chunksize=2))
    summary = {}
    for v in out.values():
        summary[v["cause"]] = summary.get(v["cause"], 0) + 1
    rsp = sum(1 for r in res.values() if any(x[0] == "status-b4-rsp" for x in r.get("diffs", [])))
    doc = {"open": a.open, "traces": len(res), "differing_beyond_responder_bit4": len(todo), "responder_bit4_traces": rsp, "by_cause": summary, "per_trace": out}
    with open(os.path.join(work, "attribution_%s.json" % a.open), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    print(json.dumps({k: doc[k] for k in ("open", "traces", "differing_beyond_responder_bit4", "responder_bit4_traces", "by_cause")}, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1:])
