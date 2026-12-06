# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The lite core's review: differential run of the lite core against the open core (spec/lite-core.md section 8).

Independent of tests/lite: own stimuli (trace_gen.py), own executor (exec/diffexec.c, one source built against each core), own seam adapter
(exec/seam_vbus.c), own comparison (diffcmp.compare_full). Shared with the implementer's run: the bus model tests/bench/vbus.c and the generator.

    python3 -I tests/review/lite/diffrun.py run --work DIR [--short 2000] [--long 100] [--jobs N] [--seed S] [--open open8|open7|lite] [--out JSON]
    python3 -I tests/review/lite/diffrun.py check --work DIR      the harness check: three wrong lite adapters must each make the run fail
    python3 -I tests/review/lite/diffrun.py one --work DIR CELL SEED      one trace, both logs and every difference

Cells: topology (pair = commander + responder on one bus, dualcmd = two commanders on two buses, dualresp = two responders on two buses),
U (500 or 1000 us), first-header model (lost, processed), tick phase of l_sch_tick against the driver tick (0, 250, 499 us), LDF (bus.ldf, and
this review's wide.ldf of 22 frames). The open core is built through the suite's own helpers (tests/support.py: the vendored core is copied and
patched in the work directory); nothing of it is read here.
"""
import argparse
import hashlib
import json
import multiprocessing
import os
import random
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
TESTS = os.path.join(ROOT, "tests")
EXEC = os.path.join(HERE, "exec")
for _p in (HERE, TESTS, os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import support  # noqa: E402
import lite_support  # noqa: E402  (lite_config only: the configuration text for core.kind = "lite")
import trace_gen  # noqa: E402
import diffcmp  # noqa: E402

CC = (support.compilers() or ["cc"])[0]
BENCH = os.path.join(TESTS, "bench")
FIX = support.FIXTURES
TOPOS = {"pair": "bench_pair.toml", "dualcmd": "bench_dualcmd.toml", "dualresp": "bench_dualresp.toml"}
LDFS = {"bus": support.BUS_LDF, "wide": os.path.join(HERE, "fixtures", "wide.ldf")}
PHASES = (0, 250, 499)
MODES = ("lost", "processed")
CARRIER = {16: (0, 1)}          # response_error of the fixtures' responder: RespA (id 16) byte 0 bit 1 (both LDFs)
IDLE_MS = 5000
SHORT_US = 3000000
LONG_US = 12000000


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


# ---- builds -----------------------------------------------------------------------------------------------------------------------
def cfg_text(topo, U, lite, open_patches):
    text = read(os.path.join(FIX, TOPOS[topo]))
    if lite:
        text = lite_support.lite_config(os.path.join(FIX, TOPOS[topo]))
    elif open_patches != "all":
        names = [re.sub(r"^\d+-", "", os.path.basename(p))[: -len(".patch")] for p in support.patch_files() if os.path.basename(p)[:4] in open_patches]
        text = re.sub(r"(?m)^patches\s*=.*$", "patches = [%s]" % ", ".join('"%s"' % n for n in names), text)
    if U != 500:
        text = text.replace("[core]\n", "[core]\ntimeout_unit_us = %d\n" % U, 1)
    return text


def gen_dir(work, topo, U, ldf, side):
    return os.path.join(work, "build", "%s_%d_%s_%s" % (topo, U, ldf, side), "gen")


def generate(work, topo, U, ldf, side, open_patches):
    d = os.path.dirname(gen_dir(work, topo, U, ldf, side))
    os.makedirs(d, exist_ok=True)
    toml = write(os.path.join(d, "cfg.toml"), cfg_text(topo, U, side == "lite", open_patches))
    g = gen_dir(work, topo, U, ldf, side)
    shutil.rmtree(g, ignore_errors=True)
    support.generate_into(LDFS[ldf], toml, g)
    return g


def compile_all(jobs, objdir, withhold=False):
    """withhold: the open-core build. The compiler's messages are never printed for it (they can quote the generated configuration sources of the open core,
    which this harness does not print); a failure reports only which build failed."""
    objs = []
    for k, (src, flags) in enumerate(jobs):
        obj = os.path.join(objdir, "o%03d.o" % k)
        r = run([CC] + flags + ["-c", src, "-o", obj])
        if r.returncode != 0:
            if withhold:
                raise SystemExit("open-core build in %s failed at compile step %d (compiler output withheld)" % (os.path.basename(os.path.dirname(objdir)), k))
            raise SystemExit("compile %s failed:\n%s" % (src, r.stderr[:3000]))
        if not withhold:
            warn = [l for l in r.stderr.splitlines() if "warning" in l and (EXEC in l or "/gen/" in l or "lite_core" in l)]
            if warn:
                raise SystemExit("warnings in %s:\n%s" % (src, "\n".join(warn)))
        objs.append(obj)
    return objs


def build_side(work, topo, U, ldf, side, extra=(), tag=""):
    """side: 'lite', 'open8' (patches 0001..0008) or 'open7' (0001..0007). Returns the executable."""
    patches = {"open8": "all", "open7": ["0001", "0002", "0003", "0004", "0005", "0006", "0007"], "lite": None}[side]
    d = os.path.join(work, "build", "%s_%d_%s_%s%s" % (topo, U, ldf, side, tag))
    exe = os.path.join(d, "diffexec")
    if os.path.exists(exe):
        return exe
    g = generate(work, topo, U, ldf, side, patches) if not tag else gen_dir(work, topo, U, ldf, side)
    if tag and not os.path.isdir(g):
        g = generate(work, topo, U, ldf, side, patches)
    other = gen_dir(work, topo, U, ldf, "open8" if side == "lite" else "lite")
    if not os.path.isdir(other):
        generate(work, topo, U, ldf, "open8" if side == "lite" else "lite", "all")     # generator output only: its names header (nothing compiled)
    app = os.path.join(d, "app")
    os.makedirs(app, exist_ok=True)
    r = run([sys.executable, "-I", os.path.join(EXEC, "mkapp.py"), os.path.join(g, "frames.json"), os.path.join(g, "lin_app_names.h"),
             os.path.join(other, "lin_app_names.h"), topo, os.path.join(app, "diffapp.h")])
    if r.returncode != 0:
        raise SystemExit("mkapp failed: " + r.stderr)
    objdir = os.path.join(d, "obj")
    os.makedirs(objdir, exist_ok=True)
    if side == "lite":
        inc = ["-I" + p for p in (os.path.join(EXEC, "shim"), os.path.join(ROOT, "lite", "include"), g, BENCH, app)]
        strict = ["-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Werror", "-O1", "-I" + os.path.join(ROOT, "lite", "include"), "-I" + g] + list(extra)
        loose = ["-std=c99", "-Wall", "-Wextra", "-O1", "-DVB_EXTERNAL_DRIVER", "-DLITE_SIDE"] + inc + list(extra)
        jobs = [(os.path.join(ROOT, "lite", "src", "lite_core.c"), strict), (os.path.join(g, "lite_cfg.c"), strict),
                (os.path.join(BENCH, "vbus.c"), loose), (os.path.join(EXEC, "seam_vbus.c"), loose), (os.path.join(EXEC, "diffexec.c"), loose)]
    else:
        core = support.core_copy(os.path.join(d, "core"), patches=True if patches == "all" else patches)
        write(os.path.join(app, "open_state.h"), "/* the open core's node-state query (spec/interface-names.md section 1: lin.h, LIN_NODE_STATE_SLEEP_MODE) */\n"
              "#include \"lin.h\"\n#define APP_ASLEEP(i) (lin_lld_get_state((l_ifc_handle)(i)) == LIN_NODE_STATE_SLEEP_MODE)\n")
        incs = ["-I" + p for p in [g, support.STUBS, BENCH, app] + [os.path.join(core, s) for s in ("include", "coreapi", "transport")]]
        names = [os.path.basename(p) for p in support.patch_files()]
        if patches != "all":
            names = [n for n in names if n[:4] in patches]
        macros = ["-DLIN_CORE_PATCH_%s=1" % re.sub(r"^\d+-", "", n)[: -len(".patch")].upper().replace("-", "_") for n in names]
        flags = ["-std=c99", "-Wall", "-Wextra", "-O1"] + macros + incs + list(extra)
        srcs = []
        for sub in ("coreapi", "transport", "diagnostic"):
            p = os.path.join(core, sub)
            srcs += sorted(os.path.join(p, f) for f in os.listdir(p) if f.endswith(".c"))
        srcs.append(os.path.join(core, "lowlevel", "lin.c"))
        gen_c = [os.path.join(g, f) for f in sorted(os.listdir(g)) if f.endswith(".c")]
        jobs = [(s, flags) for s in srcs + gen_c + [os.path.join(BENCH, "vbus.c"), os.path.join(EXEC, "diffexec.c")]]
    objs = compile_all(jobs, objdir, withhold=(side != "lite"))
    r = run([CC] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise SystemExit("link failed in %s%s" % (os.path.basename(d), "" if side != "lite" else ": " + r.stderr[:2000]))
    return exe


# ---- traces -----------------------------------------------------------------------------------------------------------------------
def app_info(work, topo, U, ldf):
    g = gen_dir(work, topo, U, ldf, "lite")
    doc = json.loads(read(os.path.join(g, "frames.json")))
    app = json.loads(read(os.path.join(work, "build", "%s_%d_%s_lite" % (topo, U, ldf), "app", "diffapp.h.json")))
    return doc, app


def ldf_schedules(work, U, ldf):
    """The LDF's schedules as its commander runs them (from the pair's frames.json): for the scripted commander of the responder-only buses."""
    g = gen_dir(work, "pair", U, ldf, "lite")
    doc = json.loads(read(os.path.join(g, "frames.json")))
    cmd = [i for i in doc["interfaces"] if i["role"] == "commander"][0]
    frames = {f["id"]: f for f in cmd["frames"]}
    out = []
    for s in cmd["schedules"]:
        if s["kind"] != "NORM":
            continue
        slots = []
        for sl in s["slots"]:
            fr = frames[sl["id"]]
            pub = 1 if fr["publisher"] == cmd["node"] else 0
            data = [(0x29 * (sl["id"] + 3) + 5 * k) & 0xFF for k in range(fr["length"])]
            slots.append((sl["id"], fr["length"], int(round(sl["delay_ms"] * 1000)), pub, data))
        out.append(slots)
    return out


def convert(stimuli, topo, doc, nsched_ldf):
    """trace_gen stimuli -> executor lines for one topology."""
    ifcs = [i for i in doc["interfaces"] if not i["inert"]]
    is_cmd = [i["role"] == "commander" for i in ifcs]
    nbus = 1 if topo == "pair" else 2
    out = []

    def sched_handle(name):
        idx = trace_gen.SCHEDULES.index(name)
        return 0 if name == "NULL" else 2 + (idx % nsched_ldf)

    def master_idx(name):
        idx = trace_gen.SCHEDULES.index(name)
        return -1 if name == "NULL" else idx % nsched_ldf

    for s in stimuli:
        t, k = s["t"], s["k"]
        if k == "first_header":
            out.append("%d F %d" % (t, 1 if s["v"] == "processed" else 0))
        elif k == "init":
            out.append("%d I %d" % (t, s["ifc"]))
        elif k == "sch_set":
            if topo == "dualresp":
                out.append("%d M %d %d" % (t, s["ifc"], master_idx(s["sched"])))
            else:
                out.append("%d S %d %d %d" % (t, s["ifc"], sched_handle(s["sched"]), s["entry"]))
        elif k == "app_write":
            out.append("%d W %d %d %d" % (t, s["ifc"], int(s["signal"][1:]), s["value"]))
        elif k in ("flag_clear", "flag_take"):
            out.append("%d %s %d %d" % (t, "C" if k == "flag_clear" else "T", s["ifc"], s["frame"]))
        elif k == "goto_sleep":
            if topo == "dualresp":
                out.append("%d R %d 60 8 0 255 255 255 255 255 255 255" % (t, s["ifc"]))
            else:
                out.append("%d S %d 1 0" % (t, s["ifc"]))
        elif k == "wake_up":
            out.append("%d U %d" % (t, s["ifc"]))
        elif k == "fault":
            op = trace_gen.FAULT_OPS.index(s["op"])
            out.append("%d X %d %d %d %d %d" % (t, s["bus"] % nbus, s["nth_frame"], s["byte"], op, s["mask"]))
        elif k == "foreign_header":
            out.append("%d H %d %d" % (t, s["bus"] % nbus, s["id"]))
        elif k == "foreign_frame":
            out.append("%d R %d %d %d %s" % (t, s["bus"] % nbus, s["id"], len(s["data"]), " ".join(str(x) for x in s["data"])))
        elif k == "pulse":
            out.append("%d P %d %d" % (t, s["bus"] % nbus, s["us"]))
        elif k == "silence":
            # the bus goes quiet: every schedule stops (NULL) and the scripted commanders stop; nothing more until the silence is over
            for x in range(2):
                if topo == "dualresp":
                    out.append("%d M %d -1" % (t, x))
                elif is_cmd[x]:
                    out.append("%d S %d 0 0" % (t, x))
        elif k == "mute":
            out.append("%d Z %d %d" % (t, s["bus"], 1 if s["on"] else 0))
    return out


def master_lines(work, U, ldf):
    lines = []
    for q, slots in enumerate(ldf_schedules(work, U, ldf)):
        for (fid, n, delay, pub, data) in slots:
            lines.append("0 Y %d %d %d %d %d %s" % (q, fid, n, delay, pub, " ".join(str(x) for x in data)))
    return lines


def long_trace(seed, topo, mode):
    """The idle-window kinds of T:idle_window_from_transition (12 s): the last event before the silence is a complete frame, a cut-off frame (3 of 8
    data bytes), a wake pulse on an awake bus, a 10 s dominant, or a break with no sync."""
    rnd = random.Random(seed)
    kind = ("complete", "cut", "pulse", "dominant", "break_no_sync")[seed % 5]
    t0 = rnd.randrange(200, 1500) * 1000 + rnd.choice((0, 300, 1083))
    st = [{"t": 0, "k": "first_header", "v": mode}]
    for ifc in range(2):
        st.append({"t": 0, "k": "init", "ifc": ifc})
        st.append({"t": 0, "k": "sch_set", "ifc": ifc, "sched": rnd.choice(("Ver", "Init")), "entry": 0})
    st.append({"t": t0, "k": "silence", "us": 0})
    bus = rnd.randrange(2)
    t1 = t0 + 30000 + rnd.randrange(0, 2000)
    if kind == "cut":
        st.append({"t": t1, "k": "foreign_frame", "bus": bus, "id": 1, "data": [rnd.randrange(256) for _ in range(3)]})
    elif kind == "pulse":
        st.append({"t": t1, "k": "pulse", "bus": bus, "us": rnd.choice((250, 400, 5000))})
    elif kind == "dominant":
        st.append({"t": t1, "k": "pulse", "bus": bus, "us": 10000000})
    elif kind == "break_no_sync":
        st.append({"t": t1, "k": "fault", "bus": bus, "nth_frame": 1, "byte": 0, "op": "drop", "mask": 1})
        st.append({"t": t1, "k": "fault", "bus": bus, "nth_frame": 1, "byte": 1, "op": "drop", "mask": 1})
        st.append({"t": t1, "k": "foreign_header", "bus": bus, "id": 1})
    return {"seed": seed, "kind": kind, "stimuli": st}


def cells(n_short, n_long, seed):
    out = []
    for i in range(n_short):
        topo = ("pair", "dualcmd", "dualresp")[i % 3]
        out.append({"id": "s%05d" % i, "topo": topo, "phase": PHASES[(i // 3) % 3], "mode": MODES[(i // 9) % 2], "U": (500, 1000)[(i // 18) % 2],
                    "ldf": ("bus", "wide")[(i // 36) % 2], "seed": seed + i, "long": False})
    for i in range(n_long):
        topo = ("pair", "dualresp")[i % 2]
        out.append({"id": "l%03d" % i, "topo": topo, "phase": PHASES[(i // 2) % 3], "mode": MODES[(i // 6) % 2], "U": (500, 1000)[(i // 12) % 2],
                    "ldf": ("bus", "wide")[(i // 24) % 2], "seed": seed + 100000 + i, "long": True})
    return out


def trace_for(cell, work):
    doc, app = app_info(work, cell["topo"], cell["U"], cell["ldf"])
    nsched = len(ldf_schedules(work, cell["U"], cell["ldf"]))
    if cell["long"]:
        tr = long_trace(cell["seed"], cell["topo"], cell["mode"])
        end = LONG_US
    else:
        tr = trace_gen.trace(cell["seed"], ifcs=2, length_ms=SHORT_US // 1000)
        tr["stimuli"][0]["v"] = cell["mode"]
        end = max([SHORT_US] + [s["t"] + s.get("us", 0) for s in tr["stimuli"] if s["k"] == "silence"]) + 200000
    lines = convert(tr["stimuli"], cell["topo"], doc, nsched)
    if cell["topo"] == "dualresp":
        lines = master_lines(work, cell["U"], cell["ldf"]) + lines
    return tr, lines, end


# ---- logs -----------------------------------------------------------------------------------------------------------------------
def parse(text):
    log = {"wire": [], "ticks": [], "pre": [], "sleep": [], "wake": [], "fail": []}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "E":
            log["wire"].append({"bus": int(p[1]), "t": int(p[2]), "id": int(p[3]), "bytes": [int(x) for x in p[5:5 + int(p[4])]]})
        elif p[0] == "K":
            log["ticks"].append({"n": int(p[1]), "ifc": int(p[2]), "ret": int(p[3]), "status": int(p[4]), "state": "SLEEP" if p[5] == "1" else "AWAKE",
                                 "flags": int(p[6]), "sig": [int(x) for x in p[7:]]})
        elif p[0] == "B":
            log["pre"].append({"n": int(p[1]), "ifc": int(p[2]), "flags": int(p[3])})
        elif p[0] == "L":
            log["sleep"].append({"t": int(p[1]), "ifc": int(p[2]), "last_event_t": int(p[3])})
        elif p[0] == "A":
            log["wake"].append({"t": int(p[1]), "ifc": int(p[2])})
        elif p[0].startswith("FAIL"):
            log["fail"].append(line)
    return log


def execute(exe, lines, end, phase, work, tag):
    path = os.path.join(work, "traces", tag + ".txt")
    write(path, "\n".join(lines) + "\n")
    r = run([exe, path, str(end), str(phase)], timeout=300)
    if r.returncode != 0:
        return None, "rc=%d %s" % (r.returncode, (r.stdout[-300:] + r.stderr[-300:]).replace("\n", " "))
    return parse(r.stdout), ""


def one_cell(job):
    cell, work, open_side, lite_tag = job
    try:
        tr, lines, end = trace_for(cell, work)
        exo = os.path.join(work, "build", "%s_%d_%s_%s" % (cell["topo"], cell["U"], cell["ldf"], open_side), "diffexec")
        exl = os.path.join(work, "build", "%s_%d_%s_lite%s" % (cell["topo"], cell["U"], cell["ldf"], lite_tag), "diffexec")
        lo, eo = execute(exo, lines, end, cell["phase"], work, cell["id"] + "_" + open_side)
        ll, el = execute(exl, lines, end, cell["phase"], work, cell["id"] + "_lite" + lite_tag)
        if lo is None or ll is None:
            return {"cell": cell, "error": eo or el}
        for lg in (lo, ll):
            origin_fix(lg, tr, cell)
        doc, app = app_info(work, cell["topo"], cell["U"], cell["ldf"])
        cfg = compare_cfg(cell, doc, tr["stimuli"])
        diffs = diffcmp.compare_full(lo, ll, cfg)
        return {"cell": cell, "diffs": diffs, "frames": len(lo["wire"]), "ticks": len(lo["ticks"]), "sleeps": [len(lo["sleep"]), len(ll["sleep"])],
                "report_only": diffcmp.report_only(lo, ll)}
    except Exception as exc:  # noqa: BLE001
        return {"cell": cell, "error": "harness exception %r" % exc}


BIT_US = 52.083


def origin_fix(log, tr, cell):
    """Two of the constructed idle-window kinds need the window's origin set by hand (bus-model limits, found in the lite core's review):
    break_no_sync drops the sync and PID at every listener, but vb_last_transition_ns() still counts the dropped bytes, so the origin is the break's end;
    dominant (10 s) reaches the nodes only at its rising edge, so a sleep during it is measured from the last transition before the pulse began."""
    kind = tr.get("kind")
    if kind not in ("break_no_sync", "dominant"):
        return
    st = [s for s in tr["stimuli"] if s["k"] in ("foreign_header", "pulse")]
    if not st:
        return
    t1, bus = st[-1]["t"], st[-1]["bus"] % (1 if cell["topo"] == "pair" else 2)
    for s in log["sleep"]:
        if kind == "break_no_sync" and t1 <= s["last_event_t"] <= t1 + int(34 * BIT_US) + 1:
            s["last_event_t"] = t1 + int(round(14 * BIT_US))
        if kind == "dominant" and s["t"] < t1 + 10000000 and s["last_event_t"] > s["t"]:
            ends = [f["t"] + int((34 + 4 + 10 * len(f["bytes"])) * BIT_US) for f in log["wire"] if f["bus"] == bus and f["t"] < t1]
            s["last_event_t"] = max(ends) if ends else 0


def compare_cfg(cell, doc, stimuli):
    ifcs = [i for i in doc["interfaces"] if not i["inert"]]
    U = cell["U"]
    n = -(-IDLE_MS * 1000 // U)
    tact = max([i["time_base_us"] or 0 for i in ifcs] + [0]) or 2000
    starts = []
    for s in stimuli:
        if s["k"] in ("sch_set", "init", "goto_sleep", "silence"):
            starts.append(s["t"])
    return {"U_us": U, "idle_ticks": {x: n for x, i in enumerate(ifcs) if i["role"] == "responder"}, "carrier_bits": CARRIER, "status_mask": 0x0018,
            "tact_us": tact, "switch_times": sorted(set(starts)), "nbus": 1 if cell["topo"] == "pair" else 2,
            "bus_of": [0, 0] if cell["topo"] == "pair" else [0, 1], "is_cmd": [i["role"] == "commander" for i in ifcs]}


# ---- commands -----------------------------------------------------------------------------------------------------------------------
def build_matrix(work, open_side, sides=("lite",), extra=(), tag=""):
    for topo in TOPOS:
        for U in (500, 1000):
            for ldf in LDFS:
                if not os.path.exists(LDFS[ldf]):
                    continue
                for side in sides:
                    build_side(work, topo, U, ldf, side, extra=extra, tag=tag if side == "lite" else "")
                if open_side and open_side != "lite":
                    build_side(work, topo, U, ldf, open_side)


def run_set(work, cl, open_side, jobs, lite_tag=""):
    ctx = multiprocessing.get_context("fork")
    res = []
    with ctx.Pool(processes=jobs) as pool:
        for r in pool.imap_unordered(one_cell, [(c, work, open_side, lite_tag) for c in cl], chunksize=4):
            res.append(r)
    res.sort(key=lambda r: r["cell"]["id"])
    return res


def summarise(res):
    per_rule = {}
    traces_with = {}
    errors = [r for r in res if "error" in r]
    ro = {}
    frames = sum(r.get("frames", 0) for r in res)
    ticks = sum(r.get("ticks", 0) for r in res)
    for r in res:
        if "error" in r:
            continue
        seen = set()
        for rule, msg in r["diffs"]:
            per_rule[rule] = per_rule.get(rule, 0) + 1
            seen.add(rule)
        for rule in seen:
            traces_with.setdefault(rule, []).append(r["cell"]["id"])
        for k, v in r["report_only"].items():
            ro[k] = ro.get(k, 0) + v
    return {"traces": len(res), "errors": len(errors), "error_list": [(e["cell"]["id"], e["error"]) for e in errors][:20], "frames": frames, "tick_rows": ticks,
            "items_per_rule": per_rule, "traces_per_rule": {k: len(v) for k, v in traces_with.items()},
            "examples": {k: v[:12] for k, v in traces_with.items()}, "report_only": ro}


def cmd_run(args):
    work = os.path.abspath(args.work)
    t0 = time.time()
    build_matrix(work, args.open)
    cl = cells(args.short, args.long, args.seed)
    res = run_set(work, cl, args.open, args.jobs)
    s = summarise(res)
    s.update({"open_side": args.open, "seed": args.seed, "secs": round(time.time() - t0, 1)})
    write(os.path.join(work, "results_%s.jsonl" % args.open), "".join(json.dumps(r, sort_keys=True) + "\n" for r in res))
    out = args.out or os.path.join(work, "summary_%s.json" % args.open)
    write(out, json.dumps(s, indent=1, sort_keys=True))
    print(json.dumps({k: s[k] for k in ("traces", "errors", "frames", "tick_rows", "traces_per_rule", "items_per_rule", "report_only", "secs")}, indent=1, sort_keys=True))
    return 0


def cmd_check(args):
    """The harness check of the lite core's review: each wrong lite adapter must make the run report differences it does not report for the right one."""
    work = os.path.abspath(args.work)
    build_matrix(work, args.open)
    cl = cells(args.short, 0, args.seed)
    base = summarise(run_set(work, cl, args.open, args.jobs))
    out = {"base": base["traces_per_rule"]}
    ok = True
    for macro in ("HC_FLIP", "HC_FLAG_LATE", "HC_TICK_EARLY"):
        build_matrix(work, None, extra=["-D" + macro], tag="_" + macro.lower())
        s = summarise(run_set(work, cl, args.open, args.jobs, lite_tag="_" + macro.lower()))
        more = {k: v for k, v in s["traces_per_rule"].items() if v > base["traces_per_rule"].get(k, 0)}
        out[macro] = {"traces_per_rule": s["traces_per_rule"], "beyond_the_right_adapter": more, "detected": bool(more)}
        ok = ok and bool(more)
    out["accepted"] = ok
    write(os.path.join(work, "harness_check_%s.json" % args.open), json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0 if ok else 1


def cmd_one(args):
    work = os.path.abspath(args.work)
    cl = {c["id"]: c for c in cells(args.short, args.long, args.seed)}
    c = cl[args.rest[0]]
    r = one_cell((c, work, args.open, ""))
    print(json.dumps(r, indent=1, sort_keys=True)[:20000])
    return 0


def run_lines(cell, work, open_side, lines, end, tr):
    exo = os.path.join(work, "build", "%s_%d_%s_%s" % (cell["topo"], cell["U"], cell["ldf"], open_side), "diffexec")
    exl = os.path.join(work, "build", "%s_%d_%s_lite" % (cell["topo"], cell["U"], cell["ldf"]), "diffexec")
    lo, _ = execute(exo, lines, end, cell["phase"], work, "min_" + cell["id"] + "_o")
    ll, _ = execute(exl, lines, end, cell["phase"], work, "min_" + cell["id"] + "_l")
    for lg in (lo, ll):
        origin_fix(lg, tr, cell)
    doc, app = app_info(work, cell["topo"], cell["U"], cell["ldf"])
    return diffcmp.compare_full(lo, ll, compare_cfg(cell, doc, tr["stimuli"])), lo, ll


def cmd_minimise(args):
    """Drop stimuli while the difference under RULE persists (every difference is minimised); print the minimal trace and its first differences."""
    work = os.path.abspath(args.work)
    cl = {c["id"]: c for c in cells(args.short, args.long, args.seed)}
    c = cl[args.rest[0]]
    rule = args.rest[1]
    tr, lines, end = trace_for(c, work)
    fixed = [l for l in lines if l.split()[1] in ("Y", "F") or (l.split()[0] == "0" and l.split()[1] in ("I",))]
    var = [l for l in lines if l not in fixed]

    def has(v):
        d, _, _ = run_lines(c, work, args.open, fixed + v, end, tr)
        return any(r == rule for r, _ in d)
    if not has(var):
        print("rule %s not present" % rule)
        return 1
    chunk = max(1, len(var) // 2)
    while chunk >= 1:
        i = 0
        changed = False
        while i < len(var):
            trial = var[:i] + var[i + chunk:]
            if has(trial):
                var = trial
                changed = True
            else:
                i += chunk
        if not changed:
            chunk //= 2
    d, lo, ll = run_lines(c, work, args.open, fixed + var, end, tr)
    print("minimal trace (%d stimuli beyond the fixed ones):" % len(var))
    for l in fixed + var:
        print("  " + l)
    for r, m in d[:12]:
        print("  %-16s %s" % (r, m))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "check", "one", "minimise"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--work", required=True)
    ap.add_argument("--short", type=int, default=2000)
    ap.add_argument("--long", type=int, default=100)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument("--seed", type=int, default=20261124)
    ap.add_argument("--open", default="open8", choices=["open8", "open7", "lite"])     # lite: the lite build against itself (the harness's determinism check)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    return {"run": cmd_run, "check": cmd_check, "one": cmd_one, "minimise": cmd_minimise}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
