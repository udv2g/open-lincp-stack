# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1, part 1: seeded property test of the generator against an independent oracle.

For each seeded random case (own model: rmodel.py) the harness renders LDF and TOML text itself, runs
lingen.generate.generate, and compares frames.json, lin_cfg.h, lin_cfg.c and lin_app_names.h with the expectation of
oracle_gen.py (spec rules, exact arithmetic, tests/review/oracle.py). It also derives *invalid* variants of valid cases
and requires a refusal, and (for a sample) compiles the generated accessors with the C compiler and drives them
(cacc.py).

    python3 -I tests/review/c1/prop_generator.py [--seeds 1,2,3] [--cases 1700] [--c-every 8] [--jobs N] [--quiet]

Exit status 0: no unexpected mismatch. The spec (revision 3) says the slot count is delay / T_decl and the wire
time n * T_act; a generator may still implement the older rule (delay / T_act, T_act a whole number of microseconds).
Cases where the two rules differ are
reported as KNOWN_STATE (not as defects) when the generator agrees with the older rule, and as FAIL otherwise. Use
--strict-r35 to count them as failures (for a generator that implements the spec rule).
"""
import argparse
import json
import multiprocessing
import os
import random
import re
import shutil
import sys
import tempfile
import time
import traceback
from collections import Counter
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("C1_LINGEN_SRC") or os.path.join(ROOT, "src")      # a mutated copy of src/ for the kill-rate check
sys.path.insert(0, SRC)
sys.path.insert(0, HERE)

from lingen.diag import GenError  # noqa: E402
from lingen.generate import generate  # noqa: E402

import rmodel  # noqa: E402
import oracle_gen  # noqa: E402
from rmodel import D, dtext, tfm_ms  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------
# running the generator
def write_case(case, d):
    """Render and write the case files into directory d; return (ldf_paths, toml_path)."""
    rng = random.Random(case.seed + ":render")
    names = ["a.ldf", "b.ldf"][:len(case.clusters)]
    case.ldf_names = names
    paths = []
    for cl, nm in zip(case.clusters, names):
        txt = rmodel.render_ldf(cl, rng)
        p = os.path.join(d, nm)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(txt)
        paths.append(p)
    toml = rmodel.render_toml(case, names, rng)
    tp = os.path.join(d, "gen.toml")
    with open(tp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(toml)
    return paths, tp


def run_generator(case, d):
    """-> ("ok", Result, outdir) | ("reject", GenError) | ("crash", traceback text)"""
    paths, tp = write_case(case, d)
    out = os.path.join(d, "out")
    shutil.rmtree(out, ignore_errors=True)
    try:
        res = generate(paths, tp, out)
        return ("ok", res, out)
    except GenError as exc:
        if os.path.exists(os.path.join(out, "lin_cfg.c")):
            return ("crash", "GenError but files were written: %s" % exc)
        return ("reject", exc, out)
    except Exception:
        return ("crash", traceback.format_exc(), out)


# ---------------------------------------------------------------------------------------------------------------
# reading the generator output
def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def parse_header(text):
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^#define (\w+) (\d+)UL?$", text, re.M)}


def _ints(s):
    return [int(x) for x in re.findall(r"(\d+)UL?", s)]


ATTR = r'(?: __attribute__\(\(section\("[^"]*"\)\)\))?'


def parse_cfg_c(text):
    r = {}
    m = re.search(r"g_lin_frame_data_buffer\[LIN_FRAME_BUF_SIZE\]" + ATTR + r" =\n\{(.*?)\n\};", text, re.S)
    r["buf"] = [int(x, 16) for x in re.findall(r"0x([0-9A-F]{2})U", m.group(1))] if m else []
    r["ids"] = {mm.group(1): _ints(mm.group(3)) for mm in
                re.finditer(r"static l_u8 s_lin_ids_(LI\d)\[(\d+)\]" + ATTR + r" =\n\{ (.*?) \};", text)}
    # frame table
    tbl = re.search(r"s_lin_frames\[LIN_NUM_OF_FRMS\]" + ATTR + r" =\n\{(.*?)\n\};", text, re.S)
    rows = []
    if tbl:
        for mm in re.finditer(r"/\* (LI\d) handle (\d+): (.*?) pid 0x([0-9A-F]{2})\)? \*/\n\s*\{ (LIN_FRM_\w+), (\d+)U, "
                              r"(LIN_RES_\w+), (\d+)UL?, (\d+)UL?, (\d+)UL?, LIN_CFG_NULL \}", tbl.group(1)):
            comment = mm.group(3)
            idm = re.findall(r"\bid (\d+)", comment)
            fid = int(idm[-1]) if idm else 60
            rows.append({"if": mm.group(1), "handle": int(mm.group(2)), "id": fid, "pid": int(mm.group(4), 16),
                         "kind": "UNCD" if mm.group(5) == "LIN_FRM_UNCD" else "DIAG", "len": int(mm.group(6)),
                         "resp": "PUB" if mm.group(7) == "LIN_RES_PUB" else "SUB", "off": int(mm.group(8)),
                         "foff": int(mm.group(9)), "fcnt": int(mm.group(10))})
    r["frame_rows"] = rows
    r["frame_rows_n"] = len(re.findall(r"LIN_FRM_(?:UNCD|DIAG),", tbl.group(1))) if tbl else 0
    # protocol config rows
    cfg = re.search(r"g_lin_protocol_user_cfg_array\[LIN_NUM_OF_IFCS\]" + ATTR + r" =\n\{(.*?)\n\};", text, re.S)
    prow = {}
    if cfg:
        for mm in re.finditer(r"/\* (LI\d) \*/\n\s*\{ (.*?) \}(?:,|\s*$)", cfg.group(1)):
            f = [x.strip() for x in mm.group(2).split(",")]
            prow[mm.group(1)] = {"nframes": int(f[4].rstrip("U")), "frame_start": int(f[5].rstrip("U")),
                                 "idle": int(f[9].rstrip("U")), "nsched": int(f[10].rstrip("U")),
                                 "sched_start": int(f[11].rstrip("U")), "slave_idx": int(f[13].rstrip("U")),
                                 "master_idx": int(f[14].rstrip("U")), "function": f[3]}
    r["rows"] = prow
    # schedule table
    st = re.search(r"s_lin_schedules\[LIN_NUM_OF_SCHD_TBL\]" + ATTR + r" =\n\{(.*?)\n\};", text, re.S)
    srows = []
    if st:
        for mm in re.finditer(r"\{ (\d+)U, (LIN_SCH_TBL_\w+), ([\w]+) \}", st.group(1)):
            srows.append((int(mm.group(1)), mm.group(2), mm.group(3)))
    r["sched_rows"] = srows
    # schedule data
    sd = {}
    for mm in re.finditer(r"lin_schedule_data_t s_lin_sch_(LI\d)_(\w+)\[(\d+)\]" + ATTR + r" =\n\{(.*?)\n\};", text, re.S):
        items = re.findall(r"\{ (\d+)U, (\d+)U, \{ ([\d U,]*) \} \}", mm.group(4))
        sd[(mm.group(1), mm.group(2))] = [(int(a), int(b), [int(x) for x in re.findall(r"(\d+)U", c)])
                                          for (a, b, c) in items]
    r["sched_data"] = sd
    vi = re.search(r"g_lin_virtual_ifc\[LIN_NUM_OF_IFCS\]" + ATTR + r" =\n\{ (.*?) \};", text)
    r["virtual_ifc"] = _ints(vi.group(1)) if vi else []
    hi = re.search(r"g_lin_hardware_ifc\[HARDWARE_INSTANCE_COUNT\]" + ATTR + r" =\n\{ (.*?) \};", text)
    r["hardware_ifc"] = _ints(hi.group(1)) if hi else []
    return r


OBJ_RE = re.compile(r"^(?:static |const |volatile )*[A-Za-z_0-9 ]*?\b((?:g|s)_[A-Za-z0-9_]+|timerGetTimeIntervalCallbackArr)\b(?:\[[^\]]*\])?"
                    r"(?: __attribute__\(\(section\(\"([^\"]*)\"\)\)\))?( =)?$")
PRAG_RE = re.compile(r"^#pragma (DATA_SEG|CONST_SEG) (\S+)$")


def object_sections(text):
    """name -> (kind, section) for every top-level object of lin_cfg.c, kind 'DATA_SEG'/'CONST_SEG' or None for the gnu style."""
    out = {}
    cur = None
    for line in text.split("\n"):
        m = PRAG_RE.match(line)
        if m:
            cur = None if m.group(2) == "DEFAULT" else (m.group(1), m.group(2))
            continue
        m = OBJ_RE.match(line)
        if m and not line.startswith((" ", "\t", "/", "#")) and ("=" in line or line.endswith(";")):
            if m.group(2):
                out[m.group(1)] = (None, m.group(2))
            else:
                out[m.group(1)] = cur
    return out


def expected_section(name, case, real):
    """(kind, section) the placement keys of the interface that owns the object call for, or None; spec/config.md section 2."""
    if not real:
        return None
    it = real[0]
    for r in real:
        if name.endswith("_" + r.name) or ("_" + r.name + "_") in name:
            it = r
    const_tables = it.const_tables is None or it.const_tables
    always_const = name in ("g_lin_protocol_user_cfg_array", "g_lin_node_attribute_array", "g_lin_virtual_ifc", "g_lin_hardware_ifc",
                            "timerGetTimeIntervalCallbackArr")
    tables = name in ("s_lin_frames", "s_lin_schedules") or name.startswith("s_lin_sch_")
    if always_const or (tables and const_tables):
        return ("CONST_SEG", it.const_section) if it.const_section else None
    return ("DATA_SEG", it.data_section) if it.data_section else None


def check_sections(case, text):
    real = [i for i in case.ifs if not i.inert]
    style = case.core.section_style or "gnu"
    got = object_sections(text)
    mm = []
    for name, cur in got.items():
        want = expected_section(name, case, real)
        if want is None:
            if cur is not None:
                mm.append("section: %s placed in %r, no section configured" % (name, cur))
            continue
        if cur is None or cur[1] != want[1] or (style == "pragma" and cur[0] != want[0]):
            mm.append("section: %s expected %s %s, found %r" % (name, want[0] if style == "pragma" else "attribute", want[1], cur))
    if real and not got:
        mm.append("section: no top-level object found by the scanner")
    return mm


def parse_names(text):
    h = {}
    for mm in re.finditer(r"^#define (LI\d) \(\(l_ifc_handle\)(\d+)U\)$", text, re.M):
        h[mm.group(1)] = int(mm.group(2))
    sch = {}
    for mm in re.finditer(r"^#define (LI\d)_(\w+) \(\(l_schedule_handle\)(\d+)U\)$", text, re.M):
        sch[(mm.group(1), mm.group(2))] = int(mm.group(3))
    fl = {}
    for mm in re.finditer(r"^#define l_flg_(tst|clr)_(LI\d)_(\w+)_flag\(\) (.*)$", text, re.M):
        fl[(mm.group(1), mm.group(2), mm.group(3))] = mm.group(4)
    return h, sch, fl


# ---------------------------------------------------------------------------------------------------------------
def diff(exp, got, path, out, limit=12):
    """Compare only the keys present in exp; append mismatch strings to out."""
    if len(out) >= limit:
        return
    if isinstance(exp, dict):
        if not isinstance(got, dict):
            out.append("%s: expected dict got %r" % (path, type(got).__name__))
            return
        for k, v in exp.items():
            if k not in got:
                out.append("%s.%s: missing" % (path, k))
            else:
                diff(v, got[k], "%s.%s" % (path, k), out, limit)
    elif isinstance(exp, list):
        if not isinstance(got, list) or len(exp) != len(got):
            out.append("%s: expected list of %d got %s" % (path, len(exp), len(got) if isinstance(got, list) else got))
            return
        for i, (e, g) in enumerate(zip(exp, got)):
            diff(e, g, "%s[%d]" % (path, i), out, limit)
    else:
        if exp != got:
            out.append("%s: expected %r got %r" % (path, exp, got))


def compare_outputs(case, ex, outdir, res):
    """All comparisons of an accepted case against expectation ex. Returns a list of mismatch strings."""
    mm = []
    doc = json.loads(read(os.path.join(outdir, "frames.json")))
    # --- frames.json
    ifs = doc["interfaces"]
    if len(ifs) != len(ex.design["interfaces"]):
        mm.append("frames.json: %d interfaces expected %d" % (len(ifs), len(ex.design["interfaces"])))
    else:
        diff(ex.design, doc, "json", mm)
    # --- every id/pid against the oracle's own table, independent of the structure comparison
    import oracle
    for itf in ifs:
        for f in itf["frames"]:
            if f["pid"] != oracle.pid(f["id"]):
                mm.append("json pid of id %d: %02X expected %02X" % (f["id"], f["pid"], oracle.pid(f["id"])))
    # --- lin_cfg.h
    hdr = parse_header(read(os.path.join(outdir, "lin_cfg.h")))
    for k, v in ex.hdr.items():
        if hdr.get(k) != v:
            mm.append("lin_cfg.h %s: expected %r got %r" % (k, v, hdr.get(k)))
    for it in case.ifs:
        if it.inert:
            continue
        if it.role != "commander" and ("LIN_%s_TIME_BASE_US" % it.name) in hdr:
            mm.append("lin_cfg.h: TIME_BASE_US defined for responder %s" % it.name)
    # --- lin_cfg.c
    c = parse_cfg_c(read(os.path.join(outdir, "lin_cfg.c")))
    if ex.buf and c["buf"] != ex.buf:
        for i, (a, b) in enumerate(zip(ex.buf, c["buf"])):
            if a != b:
                mm.append("lin_cfg.c initial buffer byte %d: expected 0x%02X got 0x%02X" % (i, a, b))
                break
        else:
            mm.append("lin_cfg.c initial buffer length %d expected %d" % (len(c["buf"]), len(ex.buf)))
    if not ex.buf and c["buf"] and any(c["buf"]):
        mm.append("lin_cfg.c initial buffer should be absent")
    for nm, ids in ex.ids.items():
        if c["ids"].get(nm) != ids:
            mm.append("lin_cfg.c s_lin_ids_%s: expected %r got %r" % (nm, ids, c["ids"].get(nm)))
    if len(c["frame_rows"]) != len(ex.frame_rows) or c["frame_rows_n"] != len(ex.frame_rows):
        mm.append("lin_cfg.c frame table has %d rows expected %d" % (c["frame_rows_n"], len(ex.frame_rows)))
    else:
        for got, want in zip(c["frame_rows"], ex.frame_rows):
            h, fid, pid, ln, resp, off, foff, fcnt, kind = want
            have = (got["handle"], got["id"], got["pid"], got["len"], got["resp"], got["off"], got["foff"], got["fcnt"],
                    got["kind"])
            if have != want:
                mm.append("lin_cfg.c frame row handle %d: expected %r got %r" % (h, want, have))
                break
    for nm, row in ex.rows.items():
        g = c["rows"].get(nm)
        if g is None:
            mm.append("lin_cfg.c protocol row %s missing" % nm)
            continue
        for k in ("nframes", "frame_start", "idle", "nsched", "sched_start", "slave_idx", "master_idx"):
            if g[k] != row[k]:
                mm.append("lin_cfg.c protocol row %s %s: expected %r got %r" % (nm, k, row[k], g[k]))
    mm.extend(check_sections(case, read(os.path.join(outdir, "lin_cfg.c"))))
    # schedule table
    exp_srows = [(n, "LIN_SCH_TBL_" + {"NULL": "NULL", "GOTO_SLEEP": "GO_TO_SLEEP", "NORM": "NORM"}[k])
                 for (_h, n, k) in ex.sched_rows]
    if not exp_srows:
        exp_srows = [(0, "LIN_SCH_TBL_NULL")]
    got_srows = [(n, k) for (n, k, _p) in c["sched_rows"]]
    if got_srows != exp_srows:
        mm.append("lin_cfg.c schedule table rows: expected %r got %r" % (exp_srows[:6], got_srows[:6]))
    for key, rows in ex.sched_data.items():
        g = c["sched_data"].get(key)
        if g is None:
            mm.append("lin_cfg.c schedule data %s missing" % (key,))
            continue
        if [(a, b) for (a, b, _x) in g] != rows:
            mm.append("lin_cfg.c schedule data %s: expected %r got %r" % (key, rows, [(a, b) for (a, b, _x) in g]))
        if key[1] == "GOTO_SLEEP_SCHEDULE":
            if g[0][2] != [0] + [255] * 7:
                mm.append("lin_cfg.c go-to-sleep data %r (expected 00 FF*7)" % (g[0][2],))
    extra = set(c["sched_data"]) - set(ex.sched_data)
    if extra:
        mm.append("lin_cfg.c unexpected schedule data tables %r" % sorted(extra))
    real = [i for i in case.ifs if not i.inert]
    if c["virtual_ifc"] != [i.hardware for i in real]:
        mm.append("lin_cfg.c g_lin_virtual_ifc %r expected %r" % (c["virtual_ifc"], [i.hardware for i in real]))
    if real:
        want = [255] * (max(i.hardware for i in real) + 1)
        for k, i in enumerate(real):
            want[i.hardware] = k
        if c["hardware_ifc"] != want:
            mm.append("lin_cfg.c g_lin_hardware_ifc %r expected %r" % (c["hardware_ifc"], want))
    # --- lin_app_names.h: handles, schedule ids, frame flag macros
    h, sch, fl = parse_names(read(os.path.join(outdir, "lin_app_names.h")))
    real_i = 0
    for it, d in zip(case.ifs, ex.design["interfaces"]):
        if it.inert:
            want_h = 255
        else:
            want_h = real_i
            real_i += 1
        if h.get(it.name) != want_h:
            mm.append("lin_app_names.h handle %s: expected %r got %r" % (it.name, want_h, h.get(it.name)))
        cl = case.clusters[it.cluster]
        if it.inert:
            for nm in ["LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"] + [s.name for s in cl.scheds]:
                if sch.get((it.name, nm)) != 255:
                    mm.append("lin_app_names.h %s_%s: expected 255 got %r" % (it.name, nm, sch.get((it.name, nm))))
        elif it.role == "commander":
            for s in d["schedules"]:
                if sch.get((it.name, s["name"])) != s["handle"]:
                    mm.append("lin_app_names.h %s_%s: expected %r got %r" % (it.name, s["name"], s["handle"],
                                                                         sch.get((it.name, s["name"]))))
        else:
            for nm in ["LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"] + [s.name for s in cl.scheds]:
                if sch.get((it.name, nm)) != 0:
                    mm.append("lin_app_names.h responder %s_%s: expected 0 got %r" % (it.name, nm, sch.get((it.name, nm))))
        for f in d["frames"]:
            if f["diagnostic"]:
                continue
            tst = fl.get(("tst", it.name, f["name"]))
            clr = fl.get(("clr", it.name, f["name"]))
            if tst is None or clr is None:
                mm.append("lin_app_names.h flag macros of %s %s missing" % (it.name, f["name"]))
            elif it.inert:
                if tst != "((l_bool)0)" or clr != "((void)0)":
                    mm.append("lin_app_names.h inert flag macros %s %s: %s %s" % (it.name, f["name"], tst, clr))
            else:
                if "[%d]" % f["handle"] not in tst or "[%d]" % f["handle"] not in clr:
                    mm.append("lin_app_names.h flag macros of %s %s do not use handle %d: %s" %
                              (it.name, f["name"], f["handle"], tst))
    return mm


# ---------------------------------------------------------------------------------------------------------------
WARN_RE = re.compile(r"^(?:.*?/)?([^/:]+):(\d+): (.*)$")


def warn_tags(case, res):
    """Reduce the generator's warning strings to (tag, a, b) tuples shaped like oracle_gen.Exp.warns."""
    out = set()
    names = case.ldf_names
    for text in res.warnings:
        m = WARN_RE.match(text)
        base, msg = m.group(1), m.group(3)
        idx = names.index(base) if base in names else -1
        if msg.startswith("V-13"):
            for nm in re.match(r"V-13: (LI\d(?:, LI\d)*):", msg).group(1).split(", "):
                out.add(("V-13", nm, ""))
        elif msg.startswith("V-19"):
            out.add(("V-19", "build", ""))
        elif msg.startswith("V-17"):
            out.add(("V-17", idx, re.match(r"V-17: schedule '([^']*)'", msg).group(1)))
        elif msg.startswith("V-18"):
            out.add(("V-18", idx, re.match(r"V-18: in schedule 'Op' frame '([^']*)'", msg).group(1)))
        elif msg.startswith("signal '"):
            out.add(("V-22", idx, re.match(r"signal '([^']*)'", msg).group(1)))
        else:
            out.add(("UNKNOWN", msg[:60], ""))
    return out


def relevant_r35(case):
    for it in case.ifs:
        if it.role == "commander" and not it.inert:
            cl = case.clusters[it.cluster]
            t = it.tact if it.tact is not None else cl.tdecl
            if t != cl.tdecl or (t * 1000).denominator != 1:
                return True
    return False


def check_valid_case(case, d, strict_r35=False):
    """Run one unmutated case and classify. -> dict(status, detail list, accepted)"""
    kind = run_generator(case, d)
    ex_spec = oracle_gen.expect(case, "spec")
    ex_leg = oracle_gen.expect(case, "legacy")
    rel = relevant_r35(case)
    r = {"seed": case.seed, "relevant_r35": rel, "accepted": kind[0] == "ok", "spec_ok": not ex_spec.errors,
         "legacy_ok": not ex_leg.errors}
    if kind[0] == "crash":
        r.update(status="FAIL", detail=["CRASH: " + kind[1][-600:]])
        return r
    if kind[0] == "reject":
        exc = kind[1]
        r["message"] = str(exc)
        if not exc.line >= 1:
            r.update(status="FAIL", detail=["rejection without a line: %s" % exc])
            return r
        if not rel:
            if ex_spec.errors:
                r["status"] = "PASS"
                r["detail"] = []
            else:
                r.update(status="FAIL", detail=["generator rejected a valid case: %s" % exc])
            return r
        if ex_spec.errors:
            r.update(status="PASS", detail=[])
        elif ex_leg.errors:
            r.update(status="KNOWN_STATE", detail=["spec accepts, generator rejects: %s" % str(exc).split(":", 2)[-1][:100]])
        else:
            r.update(status="FAIL", detail=["generator rejected a case that both the spec and the older rule accept: %s" % exc])
        return r
    # accepted
    res, out = kind[1], kind[2]
    if not rel:
        if ex_spec.errors:
            r.update(status="FAIL", detail=["generator accepted a case the oracle refuses (%s)" % ",".join(sorted(set(ex_spec.errors)))])
            return r
        mm = compare_outputs(case, ex_spec, out, res)
        want_w = ex_spec.warns
        got_w = warn_tags(case, res)
        if want_w != got_w:
            mm.append("warnings: expected %r got %r" % (sorted(want_w, key=str), sorted(got_w, key=str)))
        r.update(status="PASS" if not mm else "FAIL", detail=mm)
        return r
    # the two rules differ (relevant_r35): the generator accepted
    got_w = warn_tags(case, res)
    if not ex_spec.errors:
        mm = compare_outputs(case, ex_spec, out, res)
        if got_w != ex_spec.warns:
            mm.append("warnings: expected %r got %r" % (sorted(ex_spec.warns, key=str), sorted(got_w, key=str)))
        if not mm:
            r.update(status="PASS", detail=["spec rule satisfied"])
            return r
        if ex_leg.errors:
            r.update(status="FAIL", detail=["spec-rule expectation not met:"] + mm)
            return r
    else:
        mm = ["the oracle refuses this case under the spec rule (%s)" % ",".join(sorted(set(ex_spec.errors)))]
    if not ex_leg.errors:
        lm = compare_outputs(case, ex_leg, out, res)
        if got_w != ex_leg.warns:
            lm.append("warnings (older rule): expected %r got %r" % (sorted(ex_leg.warns, key=str), sorted(got_w, key=str)))
        if not lm:
            r.update(status="KNOWN_STATE", detail=["generator agrees with the older rule, not with the spec"])
            return r
        r.update(status="FAIL", detail=["matches neither rule; spec rule:"] + mm[:6] + ["older rule:"] + lm[:6])
        return r
    r.update(status="FAIL", detail=mm)
    return r


# ---------------------------------------------------------------------------------------------------------------
# invalid variants
def deep_copy_case(case):
    import copy
    return copy.deepcopy(case)


def mutate(case, rng):
    """Return (mutated case, tag, expected message regex) or None. Works on a deep copy of a valid case."""
    m = deep_copy_case(case)
    real = [i for i in m.ifs if not i.inert]
    cmdrs = [i for i in real if i.role == "commander"]
    opts = []
    # schedule related, only meaningful if a real commander uses the cluster
    sched_owner = [i for i in cmdrs]
    if sched_owner:
        opts += ["delay_off_multiple", "delay_off_multiple", "slot_at_boundary", "slot_256", "slot_zero",
                 "delay_ps_off"]
    opts += ["id60", "id64", "id_dup", "overlap", "signal_outside", "size0", "size9", "unknown_sched_frame",
             "dup_signal_name", "dup_frame_name", "array_unaligned", "scalar17", "init_too_big", "role_swap",
             "bad_hw_same", "responder_tact", "idle_low", "idle_high", "unknown_node", "pub_mismatch", "cmdrs_differ", "placement_differ"]
    rng.shuffle(opts)
    if sched_owner:
        opts.insert(0, "slot_equal")          # the exact-equality case (n * T_act == jitter + T_Frame_Maximum), when the case has one
    for kind in opts:
        r = _apply(m, kind, rng)
        if r:
            return r
    return None


def _first_cluster_of_commander(m):
    for i in m.ifs:
        if i.role == "commander" and not i.inert:
            return m.clusters[i.cluster], i
    return None, None


def _tact_of(m, it):
    cl = m.clusters[it.cluster]
    return it.tact if it.tact is not None else cl.tdecl


def _apply(m, kind, rng):
    cls = m.clusters
    real = [i for i in m.ifs if not i.inert]
    if kind == "slot_equal":
        cl, it = _first_cluster_of_commander(m)
        if cl is None:
            return None
        t = _tact_of(m, it)
        spots = []
        for sc in cl.scheds:
            for k, (fn, dl, dt) in enumerate(sc.slots):
                q = (cl.jitter + tfm_ms(cl.frame(fn).size)) / t
                if q.denominator == 1 and 1 <= q <= 255:
                    spots.append((sc, k, fn, int(q)))
        if not spots:
            return None
        sc, k, fn, q = rng.choice(spots)
        newd = q * cl.tdecl
        sc.slots[k] = (fn, newd, dtext(newd))
        return m, "V-12b", r"V-12|longer than|maximum frame time"
    if kind in ("delay_off_multiple", "delay_ps_off", "slot_at_boundary", "slot_256", "slot_zero"):
        cl, it = _first_cluster_of_commander(m)
        if cl is None or not cl.scheds:
            return None
        sc = rng.choice(cl.scheds)
        k = rng.randrange(len(sc.slots))
        fn, dl, dt = sc.slots[k]
        fr = cl.frame(fn)
        t = _tact_of(m, it)
        if kind == "delay_off_multiple":
            step = rng.choice(["0.0001", "0.001", "0.01"])
            newd = dl + D(step) * rng.choice([1, 1, 2]) * (1 if dl > 1 else 1)
            if (newd / cl.tdecl).denominator == 1:
                return None
            sc.slots[k] = (fn, newd, dtext(newd))
            return m, "V-12a", r"not a multiple|V-12|not a whole"
        if kind == "delay_ps_off":
            newd = dl + D("0.000000001")        # one nanosecond: the picosecond-class case
            sc.slots[k] = (fn, newd, dtext(newd))
            return m, "V-12a", r"not a multiple"
        if kind == "slot_256":
            newd = 256 * cl.tdecl
            sc.slots[k] = (fn, newd, dtext(newd))
            return m, "V-12a", r"1\.\.255"
        if kind == "slot_zero":
            sc.slots[k] = (fn, Fraction(0), "0")
            return m, "V-12", r"positive|1\.\.255"
        # at or below the strict boundary: n = nmin - 1 is invalid; and exactly equal when it happens to be equal
        nmin = rmodel.min_ticks(t, cl.jitter, fr.size)
        n = nmin - 1
        if n < 1:
            return None
        newd = n * cl.tdecl
        sc.slots[k] = (fn, newd, dtext(newd))
        return m, "V-12b", r"V-12|longer than|maximum frame time"
    if kind == "id60" or kind == "id64":
        cl = rng.choice(cls)
        if not cl.frames:
            return None
        fr = rng.choice(cl.frames)
        fr.fid = 60 if kind == "id60" else rng.choice([61, 63, 64, 100])
        return m, "V-05", r"outside 0\.\.59"
    if kind == "id_dup":
        cl = rng.choice(cls)
        if len(cl.frames) < 2:
            return None
        a, b = rng.sample(cl.frames, 2)
        b.fid = a.fid
        return m, "V-05", r"already used by frame"
    if kind == "overlap":
        cl = rng.choice(cls)
        cands = [f for f in cl.frames if len(f.places) >= 2]
        if not cands:
            return None
        f = rng.choice(cands)
        f.places.sort(key=lambda p: p[1])
        (n0, o0), (n1, o1) = f.places[0], f.places[1]
        s0, s1 = cl.signals[n0], cl.signals[n1]
        if s1.arr or s0.arr:
            return None
        # place the second signal so that its LSB sits inside the first one
        f.places[1] = (n1, o0 + s0.size - 1)
        if o0 + s0.size - 1 + s1.size > 8 * f.size:
            f.places[1] = (n1, o0)
            if o0 + s1.size > 8 * f.size:
                return None
        return m, "V-06", r"overlaps"
    if kind == "signal_outside":
        cl = rng.choice(cls)
        cands = [f for f in cl.frames if f.places]
        if not cands:
            return None
        f = rng.choice(cands)
        n, o = f.places[0]
        s = cl.signals[n]
        f.places[0] = (n, 8 * f.size - s.size + 1 + (7 if s.arr else 0))
        return m, "V-06", r"does not fit|byte boundary"
    if kind == "size0" or kind == "size9":
        cl = rng.choice(cls)
        if not cl.frames:
            return None
        f = rng.choice(cl.frames)
        f.size = 0 if kind == "size0" else 9
        return m, "V-05", r"size"
    if kind == "unknown_sched_frame":
        cl = rng.choice(cls)
        if not cl.scheds:
            return None
        sc = rng.choice(cl.scheds)
        fn, dl, dt = sc.slots[0]
        sc.slots[0] = ("NoSuchFrame", dl, dt)
        return m, "V-07", r"unknown frame"
    if kind == "dup_signal_name":
        cl = rng.choice(cls)
        if len(cl.signals) < 2:
            return None
        names = list(cl.signals)
        a, b = rng.sample(names, 2)
        # redeclare b under a's name: duplicate declaration (rebuild in order with an extra entry)
        import copy
        cl.signals["__dup__"] = copy.copy(cl.signals[a])      # rendered as a second declaration of the same name
        return m, "V-01", r"declared more than once"
    if kind == "dup_frame_name":
        cl = rng.choice(cls)
        if len(cl.frames) < 2:
            return None
        a, b = rng.sample(cl.frames, 2)
        b.name = a.name
        return m, "V-01", r"declared more than once"
    if kind == "array_unaligned":
        cl = rng.choice(cls)
        for f in cl.frames:
            for k, (n, o) in enumerate(f.places):
                if cl.signals[n].arr and f.size * 8 - cl.signals[n].size >= 1:
                    return None if o + 1 + cl.signals[n].size > 8 * f.size else _set_place(m, f, k, n, o + 1)
        return None
    if kind == "scalar17":
        cl = rng.choice(cls)
        cands = [s for s in cl.signals.values() if not s.arr]
        if not cands:
            return None
        s = rng.choice(cands)
        s.size = 17
        return m, "V-02", r"1\.\.16|size"
    if kind == "init_too_big":
        cl = rng.choice(cls)
        cands = [s for s in cl.signals.values() if not s.arr and s.size < 16]
        if not cands:
            return None
        s = rng.choice(cands)
        s.init = 1 << s.size
        return m, "V-03", r"does not fit"
    if kind == "role_swap":
        it = rng.choice(m.ifs)
        cl = m.clusters[it.cluster]
        it.idle_ms = None
        it.tact_s = None
        if it.role == "commander":
            it.role = "responder"       # node is the master: cannot be a responder
        else:
            it.role = "commander"
        return m, "V-10", r"cannot be a (commander|responder)"
    if kind == "bad_hw_same":
        if len(real) != 2:
            return None
        real[1].hardware = real[0].hardware
        return m, "V-20", r"same hardware"
    if kind == "responder_tact":
        rs = [i for i in real if i.role == "responder"]
        if not rs:
            return None
        rs[0].tact_s = "1"
        return m, "V-13", r"time_base_ms only applies"
    if kind == "idle_low" or kind == "idle_high":
        rs = [i for i in real if i.role == "responder"]
        if not rs:
            return None
        rs[0].idle_ms = rng.choice([3999, 0, 1000]) if kind == "idle_low" else rng.choice([10001, 20000])
        return m, "V-19", r"V-19"
    if kind == "cmdrs_differ":
        cm = [i for i in real if i.role == "commander"]
        if len(cm) != 2:
            return None
        cm[1].tact_s = dtext(_tact_of(m, cm[0]) * 2)
        return m, "V-13", r"both commanders with different time bases"
    if kind == "placement_differ":
        if len(real) != 2:
            return None
        real[1].data_section = (real[0].data_section or "A") + "x"
        return m, "V-14", r"V-14: data_section differs"
    if kind == "unknown_node":
        it = rng.choice(m.ifs)
        it.node = "NoSuchNode"
        return m, "V-10", r"not declared"
    if kind == "pub_mismatch":
        cl = rng.choice(cls)
        cands = [(f, n) for f in cl.frames for (n, _o) in f.places]
        if not cands:
            return None
        f, n = rng.choice(cands)
        others = [x for x in cl.nodes if x != cl.signals[n].pub]
        cl.signals[n].pub = rng.choice(others)
        return m, "V-06", r"is published by"
    return None


def _set_place(m, f, k, n, o):
    f.places[k] = (n, o)
    return m, "V-06", r"byte boundary"


def check_invalid_case(case, rng, d):
    r = mutate(case, rng)
    if r is None:
        return None
    m, tag, rx = r
    m.seed = case.seed + "!" + tag
    kind = run_generator(m, d)
    res = {"seed": m.seed, "mutation": tag, "accepted": kind[0] == "ok"}
    if kind[0] == "crash":
        res.update(status="FAIL", detail=["CRASH on invalid variant: " + kind[1][-500:]])
        return res
    if kind[0] == "ok":
        # a mutation can be legal for the case (e.g. a delay that is a multiple in the other base): ask the oracle
        ex_spec = oracle_gen.expect(m, "spec")
        ex_leg = oracle_gen.expect(m, "legacy")
        if tag in ("V-12a", "V-12b") and not ex_spec.errors and not ex_leg.errors:
            res.update(status="SKIP", detail=["mutation did not make the case invalid under the oracle"])
            return res
        if tag in ("V-12a", "V-12b") and (not ex_spec.errors or not ex_leg.errors) and relevant_r35(m):
            res.update(status="KNOWN_STATE", detail=["accepted; oracle spec-rule errors %s, older-rule errors %s" %
                                                     (sorted(set(ex_spec.errors)), sorted(set(ex_leg.errors)))])
            return res
        res.update(status="FAIL", detail=["accepted an invalid variant (%s): mutation %s" % (tag, m.seed)])
        return res
    exc = kind[1]
    msg = str(exc)
    if not re.search(rx, msg) and relevant_r35(m) and tag in ("V-12a", "V-12b"):
        res.update(status="PASS", detail=[])            # the older rule refuses the time base first (known state)
        return res
    if not re.search(rx, msg):
        res.update(status="MSG", detail=["refused, but the message does not look like %s (%s): %s" % (tag, rx, msg)])
        return res
    if tag == "V-12b" and not relevant_r35(m):
        mm = re.search(r"smallest valid slot at \S+ ms is (\d+) time bases", msg)
        cl, it = _first_cluster_of_commander(m)
        fnames = {fn for sc in cl.scheds for (fn, _d, _t) in sc.slots}
        # the slot that fired is the first invalid one in schedule (name) order; accept any frame size of the schedules
        want = {rmodel.min_ticks(_tact_of(m, it), cl.jitter, cl.frame(fn).size) for fn in fnames}
        if not mm or int(mm.group(1)) not in want:
            res.update(status="FAIL", detail=["V-12b message names %s as the smallest valid slot; oracle values %s: %s" %
                                              (mm.group(1) if mm else None, sorted(want), msg)])
            return res
    res.update(status="PASS", detail=[])
    return res


# ---------------------------------------------------------------------------------------------------------------
def worker(args):
    seed, idx, c_every, strict, keep_dir = args
    from cacc import c_check              # imported lazily: needs the C compiler
    d = tempfile.mkdtemp(prefix="c1prop-")
    out = []
    try:
        case = rmodel.make_case(seed, idx)
        r = check_valid_case(case, d, strict)
        r["kind"] = "valid"
        out.append(r)
        rng = random.Random(case.seed + ":mut")
        if r["status"] in ("PASS",) and r["accepted"]:
            if c_every and idx % c_every == 0:
                cr = c_check(case, d, ROOT)
                cr["kind"] = "c"
                out.append(cr)
        if rng.random() < 0.7:
            # derive an invalid variant of a valid case (only from cases the oracle calls valid)
            if not oracle_gen.expect(case, "spec").errors or not oracle_gen.expect(case, "legacy").errors:
                ir = check_invalid_case(case, rng, d)
                if ir is not None:
                    ir["kind"] = "invalid"
                    out.append(ir)
        for r in out:
            if r["status"] in ("FAIL",) and keep_dir:
                dst = os.path.join(keep_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", r["seed"]))
                shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(d, dst)
                r["kept"] = dst
    except Exception:
        out.append({"seed": "%s:%d" % (seed, idx), "kind": "harness", "status": "HARNESS_ERROR",
                    "detail": [traceback.format_exc()[-800:]]})
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1,2,3", help="comma separated master seeds")
    ap.add_argument("--cases", type=int, default=1700, help="cases per seed")
    ap.add_argument("--c-every", type=int, default=8, help="compile and drive the accessors of every Nth case (0: never)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--strict-r35", action="store_true", help="KNOWN_STATE results count as failures")
    ap.add_argument("--keep", default="", help="directory to keep the files of failing cases in")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--summary-json", default="")
    args = ap.parse_args(argv)
    seeds = [s for s in args.seeds.split(",") if s]
    jobs = [(s, i, args.c_every, args.strict_r35, args.keep) for s in seeds for i in range(args.cases)]
    t0 = time.time()
    results = []
    with multiprocessing.Pool(args.jobs) as pool:
        for k, out in enumerate(pool.imap_unordered(worker, jobs, chunksize=8)):
            results.extend(out)
            if not args.quiet and (k + 1) % 500 == 0:
                print("  ... %d/%d cases, %.0f s" % (k + 1, len(jobs), time.time() - t0), flush=True)
    by = Counter((r["kind"], r["status"]) for r in results)
    print("seeds %s, %d cases per seed, %d valid-case runs, %.0f s" % (",".join(seeds), args.cases,
                                                                       sum(v for (k, s), v in by.items() if k == "valid"),
                                                                       time.time() - t0))
    for (k, s), v in sorted(by.items()):
        print("  %-8s %-14s %6d" % (k, s, v))
    acc = Counter((r["kind"], r.get("accepted")) for r in results if r["kind"] in ("valid", "invalid"))
    print("  valid-case outcomes: generator accepted %d, rejected %d; oracle(spec) accepts %d" %
          (acc[("valid", True)], acc[("valid", False)], sum(1 for r in results if r["kind"] == "valid" and r.get("spec_ok"))))
    cres = [r for r in results if r["kind"] == "c"]
    if cres:
        print("  C accessor programs: %d run, %d random writes through the generated macros, %d warnings from generated files" %
              (len(cres), sum(r.get("writes", 0) for r in cres), sum(len(r.get("warnings", [])) for r in cres)))
    rel = sum(1 for r in results if r["kind"] == "valid" and r.get("relevant_r35"))
    print("  cases where the spec's two-time-base rule differs from the older rule: %d" % rel)
    bad = [r for r in results if r["status"] in ("FAIL", "HARNESS_ERROR") or (args.strict_r35 and r["status"] == "KNOWN_STATE")]
    msg = [r for r in results if r["status"] == "MSG"]
    for r in bad[:40]:
        print("FAIL %s (%s): %s" % (r["seed"], r["kind"], " | ".join(r["detail"])[:900]))
    for r in msg[:15]:
        print("MSG  %s: %s" % (r["seed"], " | ".join(r["detail"])[:400]))
    if args.summary_json:
        with open(args.summary_json, "w") as fh:
            json.dump({"counts": {"%s/%s" % k: v for k, v in by.items()}, "fails": bad[:200], "msgs": msg[:200]}, fh, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
