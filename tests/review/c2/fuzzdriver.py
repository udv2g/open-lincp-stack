# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Generic driver of the C2 fuzzers: run cases through the real command line in a process pool, classify the outcome
(traceback, timeout, missing file:line, output written on error, non-determinism, bad output text, generated C that does not
compile), de-duplicate failures by signature and minimise one input per signature (delta debugging, in-process).

A case is fully determined by (seed, index): `fuzz_ldf.py --seed S --replay I` rebuilds the files of case I.
"""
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

import c2common as C

_RE_LOC = re.compile(r"^(.+?):(\d+): ")


class Case:
    __slots__ = ("idx", "base", "muts", "ldf", "config", "ldf_arg", "timeout", "big", "extra_args")

    def __init__(self, idx, base, muts, ldf=None, config=b"", ldf_arg=None, timeout=20.0, big=False, extra_args=()):
        self.idx = idx
        self.base = base
        self.muts = muts          # list of short strings describing the mutations (for the log)
        self.ldf = ldf            # bytes written as <case>/fuzz.ldf, or None when ldf_arg names an existing file
        self.config = config      # bytes written as <case>/fuzz.toml
        self.ldf_arg = ldf_arg    # path of an LDF used as it is (config fuzzing)
        self.timeout = timeout
        self.big = big
        self.extra_args = extra_args


def _nlines(raw):
    return raw.decode("utf-8", "replace").count("\n") + 1


def fail_key(cat, detail):
    detail = re.sub(r"\d+", "N", detail)[:90]
    return "%s:%s" % (cat, detail)


def classify(res, ldf_path, cfg_path, out, ldf_raw, cfg_raw):
    """Return a list of (category, detail) for one finished CLI run (empty list: all good)."""
    found = []
    se = res["stderr"]
    if res["timed_out"]:
        return [("TIMEOUT", "no result after %.0f s" % res["elapsed"])]
    if "Traceback (most recent call last)" in se:
        found.append(("TRACEBACK", C.traceback_signature(se)))
    if res["status"] not in (0, 1):
        found.append(("BAD_EXIT", "exit status %r" % res["status"]))
    present = [n for n in C.OUT_FILES if os.path.exists(os.path.join(out, n))]
    if res["status"] == 1 and not found:
        first = se.splitlines()[0] if se.strip() else ""
        m = _RE_LOC.match(first)
        if not m:
            found.append(("NO_LOCATION", first[:120] or "(no message)"))
        else:
            line = int(m.group(2))
            raws = {ldf_path: ldf_raw, cfg_path: cfg_raw}
            if m.group(1) not in raws:
                found.append(("WRONG_FILE_NAME", m.group(1)))
            else:
                raw = raws[m.group(1)]
                if raw is not None and line > _nlines(raw) or line < 1:
                    found.append(("LINE_BEYOND_EOF", "line %d of a %d-line file: %s" % (line, _nlines(raw or b""), first[:100])))
    if res["status"] != 0 and (os.path.exists(out) or present):
        found.append(("WROTE_ON_ERROR", "output directory exists after exit %r (%s)" % (res["status"], ",".join(present) or "empty")))
    if res["status"] == 0:
        if len(present) != len(C.OUT_FILES):
            found.append(("MISSING_OUTPUT", "only %s written" % ",".join(present)))
    return found


def _exec(case, ldf_path, cfg_path, out, work, opts, mode=None):
    """Run the generator command line for one case: as a subprocess (`python3 -m lingen`) or, much faster, through the very same
    `lingen.__main__.main(argv)` in this process (same exception handling as the command line; a SIGALRM stands in for the timeout)."""
    mode = mode or opts.get("mode", "cli")
    if mode == "cli":
        return C.run_cli([ldf_path], cfg_path, out, work, timeout=case.timeout, extra_args=case.extra_args)
    import contextlib
    import io
    import signal
    if C.SRC not in sys.path:
        sys.path.insert(0, C.SRC)
    from lingen.__main__ import main

    def handler(_s, _f):
        raise TimeoutError()
    signal.signal(signal.SIGALRM, handler)
    err, so = io.StringIO(), io.StringIO()
    status, tb, timed_out = None, "", False
    t0 = time.time()
    signal.alarm(int(case.timeout))
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(so):
            status = main(["--ldf", ldf_path, "--config", cfg_path, "--out", out] + list(case.extra_args))
    except SystemExit as exc:
        status = exc.code
    except TimeoutError:
        timed_out = True
    except BaseException:
        tb = traceback.format_exc()
        status = 1
    finally:
        signal.alarm(0)
    return {"status": status, "stdout": so.getvalue(), "stderr": err.getvalue() + tb, "timed_out": timed_out, "elapsed": time.time() - t0}


def run_case(args):
    case, work, opts = args
    d = os.path.join(work, "cases", str(case.idx))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    cfg_path = os.path.join(d, "fuzz.toml")
    with open(cfg_path, "wb") as fh:
        fh.write(case.config)
    if case.ldf is not None:
        ldf_path = os.path.join(d, "fuzz.ldf")
        with open(ldf_path, "wb") as fh:
            fh.write(case.ldf)
        ldf_raw = case.ldf
    else:
        ldf_path = case.ldf_arg
        with open(ldf_path, "rb") as fh:
            ldf_raw = fh.read()
    out = os.path.join(d, "out")
    res = _exec(case, ldf_path, cfg_path, out, work, opts)
    found = classify(res, ldf_path, cfg_path, out, ldf_raw, case.config)
    extra = {}
    if res["status"] == 0 and not found:
        probs, stats = C.scan_text(out)
        extra["max_ident"] = stats["max_ident"]
        extra["max_line"] = stats["max_line"]
        for p in probs:
            found.append(("BAD_OUTPUT_TEXT", p))
        d1 = C.outputs(out)
        out2 = os.path.join(d, "out2")
        res2 = _exec(case, ldf_path, cfg_path, out2, work, opts, mode=("cli" if opts.get("cli_every") and case.idx % opts["cli_every"] == 0 else None))
        if res2["status"] != 0 or C.outputs(out2) != d1:
            found.append(("NONDETERMINISTIC", "second run: exit %r, outputs %s" % (
                res2["status"], "differ" if res2["status"] == 0 else "n/a")))
        if opts.get("compile_every") and case.idx % opts["compile_every"] == 0 and not found:
            for cc in opts.get("compilers", ("clang",)):
                ee, ew, oe = C.cc_syntax_only(out, cc=cc)
                for line in ee[:2]:
                    if "apply it or drop the claim" in line or "core.patches claims" in line:
                        continue        # a configuration that claims a patch does not build against the stock core, on purpose (RV-D1-09)
                    found.append(("COMPILE_ERROR", cc + ": " + re.sub(r"^.*/", "", line)[:140]))
                for line in ew[:2]:
                    found.append(("COMPILE_WARNING", cc + ": " + re.sub(r"^.*/", "", line)[:140]))
    elif res["status"] == 1 and not found and opts.get("rerun_fail_every") and case.idx % opts["rerun_fail_every"] == 0:
        res2 = _exec(case, ldf_path, cfg_path, os.path.join(d, "out2"), work, opts)
        if res2["stderr"] != res["stderr"] or res2["status"] != res["status"]:
            found.append(("NONDETERMINISTIC", "the diagnostic differs between two runs"))
    rec = {"idx": case.idx, "base": case.base, "muts": case.muts, "mode": opts.get("mode", "cli"), "status": res["status"], "elapsed": round(res["elapsed"], 3),
           "found": found, "first_stderr": res["stderr"].splitlines()[0][:160] if res["stderr"].strip() else "", **extra}
    if found:
        fd = os.path.join(work, "failures", str(case.idx))
        shutil.rmtree(fd, ignore_errors=True)
        os.makedirs(os.path.dirname(fd), exist_ok=True)
        shutil.move(d, fd)
        with open(os.path.join(fd, "stderr.txt"), "w") as fh:
            fh.write(res["stderr"][-6000:])
    else:
        shutil.rmtree(d, ignore_errors=True)
    return rec


# -- minimisation (in-process, same classification where it matters) ---------------------------------------------
def _inproc_key(ldf, cfg, tmp, ldf_name="m.ldf"):
    """Same failure key the CLI run would produce for tracebacks and for diagnostics without a location."""
    sys.path.insert(0, C.SRC)
    from lingen.generate import generate
    from lingen.diag import GenError
    ldf_path = os.path.join(tmp, ldf_name)
    cfg_path = os.path.join(tmp, "m.toml")
    with open(ldf_path, "wb") as fh:
        fh.write(ldf)
    with open(cfg_path, "wb") as fh:
        fh.write(cfg)
    out = os.path.join(tmp, "out")
    shutil.rmtree(out, ignore_errors=True)
    try:
        generate([ldf_path], cfg_path, out)
    except GenError as exc:
        if exc.line < 1 or exc.line > _nlines(ldf if exc.file == ldf_path else cfg) or exc.file not in (ldf_path, cfg_path):
            return fail_key("LINE_BEYOND_EOF", "line %d of file" % exc.line)
        return None
    except BaseException as exc:                      # a traceback on the command line
        tb = traceback.extract_tb(exc.__traceback__)
        mine = [f for f in tb if os.sep + "lingen" + os.sep in f.filename] or tb
        f = mine[-1]
        return "TRACEBACK:%s" % ("%s@%s:%s:%d" % (type(exc).__name__, os.path.basename(f.filename), f.name, f.lineno))
    return None


def ddmin(items, test, limit=1500):
    """Zeller's ddmin over a list; test(list) is True when the failure is still there."""
    n = 2
    calls = 0
    while len(items) >= 2 and calls < limit:
        chunk = max(1, len(items) // n)
        subsets = [items[i:i + chunk] for i in range(0, len(items), chunk)]
        reduced = False
        for i in range(len(subsets)):
            comp = [x for j, s in enumerate(subsets) if j != i for x in s]
            calls += 1
            if comp and test(comp):
                items = comp
                n = max(n - 1, 2)
                reduced = True
                break
            if calls >= limit:
                break
        if not reduced:
            if n >= len(items):
                break
            n = min(len(items), n * 2)
    return items


_TOK = re.compile(rb'/\*.*?\*/|//[^\n]*|"[^"\n]*"|[A-Za-z_][A-Za-z0-9_]*|[0-9]+|\s+|.', re.S)


def minimise(key, ldf, cfg, which, work, ldf_name="m.ldf"):
    """Shrink the input named by `which` ('ldf' or 'config') while the in-process failure key stays `key`."""
    tmp = tempfile.mkdtemp(prefix="min-", dir=work)
    try:
        def test_bytes(b):
            try:
                return _inproc_key(b if which == "ldf" else ldf, b if which == "config" else cfg, tmp, ldf_name) == key
            except Exception:
                return False
        cur = ldf if which == "ldf" else cfg
        if not test_bytes(cur):
            return None
        lines = cur.split(b"\n")
        lines = ddmin(lines, lambda ls: test_bytes(b"\n".join(ls)))
        cur = b"\n".join(lines)
        toks = _TOK.findall(cur)
        toks = ddmin(toks, lambda ts: test_bytes(b"".join(ts)))
        cur = b"".join(toks)
        if len(cur) < 400:
            chars = [cur[i:i + 1] for i in range(len(cur))]
            chars = ddmin(chars, lambda cs: test_bytes(b"".join(cs)), limit=800)
            cur = b"".join(chars)
        return cur
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# -- driver ---------------------------------------------------------------------------------------------------------
def drive(make_case, n_total, work, opts, jobs, seed, label, big_indexes=(), first=0):
    t0 = time.time()
    small = [i for i in range(first, n_total) if i not in set(big_indexes)]
    results = []
    ctx = multiprocessing.get_context("spawn")
    done = 0
    with ctx.Pool(jobs) as pool:
        for rec in pool.imap_unordered(_work, [(make_case, seed, i, work, opts) for i in small], chunksize=8):
            results.append(rec)
            done += 1
            if done % 1000 == 0:
                print("  %d/%d cases, %d failing, %.0f s" % (done, len(small), sum(1 for r in results if r["found"]),
                                                          time.time() - t0), file=sys.stderr, flush=True)
    cli_summary = None
    if opts.get("mode") == "inproc":
        # every failing case (up to cli_per_key per failure key) and every cli_every-th case again through the real subprocess command line
        by_key = {}
        for r in results:
            for c, dtl in r["found"]:
                by_key.setdefault(fail_key(c, dtl), []).append(r["idx"])
        pick = set(i for v in by_key.values() for i in sorted(v)[:opts.get("cli_per_key", 25)])
        pick |= {r["idx"] for r in results if r["idx"] % opts.get("cli_every", 11) == 0}
        by_idx = {r["idx"]: r for r in results}
        cli_opts = dict(opts, mode="cli", compile_every=0, rerun_fail_every=0)
        agree, disagree = 0, []
        with ctx.Pool(jobs) as pool:
            for rec2 in pool.imap_unordered(_work, [(make_case, seed, i, work, cli_opts) for i in sorted(pick)], chunksize=4):
                r1 = by_idx[rec2["idx"]]
                cats1 = sorted(set(c for c, _d in r1["found"] if c not in ("COMPILE_ERROR", "COMPILE_WARNING", "NONDETERMINISTIC")))
                cats2 = sorted(set(c for c, _d in rec2["found"] if c not in ("COMPILE_ERROR", "COMPILE_WARNING", "NONDETERMINISTIC")))
                r1["cli"] = {"status": rec2["status"], "found": rec2["found"], "elapsed": rec2["elapsed"]}
                if cats1 == cats2 and r1["status"] == rec2["status"]:
                    agree += 1
                else:
                    disagree.append({"idx": rec2["idx"], "inproc": [r1["status"], cats1], "cli": [rec2["status"], cats2]})
                    # the CLI result is the truth for the report
                    for c, dtl in rec2["found"]:
                        if (c, dtl) not in r1["found"]:
                            r1["found"].append((c, dtl))
        cli_summary = {"cases_rerun_through_the_cli": len(pick), "agree": agree, "disagree": disagree[:20], "n_disagree": len(disagree)}
        print("  CLI pass: %d cases, %d agree, %d disagree" % (len(pick), agree, len(disagree)), file=sys.stderr, flush=True)
    # a timeout seen while many cases ran in parallel (and other jobs shared the machine) is re-run alone before it is believed
    for rec in results:
        if any(c == "TIMEOUT" for c, _d in rec["found"]):
            case = make_case(seed, rec["idx"])
            again = run_case((case, work, dict(opts, compile_every=0)))
            rec["timeout_rerun_alone"] = {"elapsed": again["elapsed"], "found": again["found"]}
            if not any(c == "TIMEOUT" for c, _d in again["found"]):
                rec["found"] = [(c, d) for c, d in rec["found"] if c != "TIMEOUT"] + [("SLOW_UNDER_LOAD", "%.1f s alone (timed out at 20 s under load)" % again["elapsed"])]
                rec["found"] = [f for f in rec["found"] if f[0] != "SLOW_UNDER_LOAD"] if again["elapsed"] < 10 else rec["found"]
    for i in big_indexes:                                       # large inputs one at a time: timing is only meaningful then
        results.append(_work((make_case, seed, i, work, opts)))
        print("  big case %d: %s %.1f s %s" % (i, results[-1]["found"], results[-1]["elapsed"], results[-1]["muts"]),
              file=sys.stderr, flush=True)
    drive.cli_summary = cli_summary
    return results, time.time() - t0


def _work(args):
    make_case, seed, idx, work, opts = args
    try:
        case = make_case(seed, idx)
    except Exception as exc:                                  # a bug of the harness itself, not of the generator
        return {"idx": idx, "base": "?", "muts": [], "status": None, "elapsed": 0.0, "first_stderr": "",
                "found": [("HARNESS", "%s: %s" % (type(exc).__name__, exc))]}
    return run_case((case, work, opts))


def summarise(results, elapsed, make_case, seed, work, label, out_json):
    by_key = {}
    for r in results:
        for cat, detail in r["found"]:
            by_key.setdefault(fail_key(cat, detail), []).append((r["idx"], cat, detail, r))
    status = {}
    for r in results:
        status[r["status"]] = status.get(r["status"], 0) + 1
    ok = sum(1 for r in results if r["status"] == 0)
    summary = {"label": label, "seed": seed, "cases": len(results), "elapsed_s": round(elapsed, 1),
               "exit_status_counts": {str(k): v for k, v in sorted(status.items(), key=lambda kv: str(kv[0]))},
               "accepted": ok, "rejected": status.get(1, 0),
               "slowest_s": max((r["elapsed"] for r in results), default=0),
               "max_generated_identifier": max((r.get("max_ident", 0) for r in results), default=0),
               "mode_counts": {m: sum(1 for r in results if r.get("mode") == m) for m in ("inproc", "cli")},
               "cli_pass": getattr(drive, "cli_summary", None),
               "failures": []}
    for key, hits in sorted(by_key.items(), key=lambda kv: -len(kv[1])):
        hits.sort(key=lambda h: h[0])
        idx, cat, detail, rec = hits[0]
        fdir = os.path.join(work, "failures", str(idx))
        entry = {"key": key, "category": cat, "count": len(hits), "first_case": idx, "indexes": [h[0] for h in hits[:20]],
                 "detail": detail, "first_stderr": rec["first_stderr"], "muts": rec["muts"], "base": rec["base"]}
        # smallest failing input among the first few hits, then minimised
        cands = []
        for h in hits[:12]:
            p = os.path.join(work, "failures", str(h[0]))
            sz = sum(os.path.getsize(os.path.join(p, n)) for n in ("fuzz.ldf", "fuzz.toml") if os.path.exists(os.path.join(p, n)))
            cands.append((sz, h[0]))
        cands.sort()
        best = cands[0][1]
        entry["smallest_case"] = best
        entry["minimised"] = None
        if cat in ("TRACEBACK",) and cands[0][0] < 3_000_000:
            bd = os.path.join(work, "failures", str(best))
            ldf = open(os.path.join(bd, "fuzz.ldf"), "rb").read() if os.path.exists(os.path.join(bd, "fuzz.ldf")) else None
            cfg = open(os.path.join(bd, "fuzz.toml"), "rb").read()
            if ldf is None:
                ldf = open(opts_ldf_default(make_case, seed, best), "rb").read()
            which = "ldf" if label.startswith("ldf") else "config"
            mkey = key if key.startswith("TRACEBACK:") else None
            tkey = "TRACEBACK:" + detail
            try:
                m = minimise(tkey, ldf, cfg, which, work, os.path.basename(opts_ldf_default(make_case, seed, best) or "m.ldf"))
            except Exception as exc:                        # pragma: no cover
                m = None
                entry["minimise_error"] = repr(exc)
            if m is not None:
                entry["minimised"] = m.decode("utf-8", "backslashreplace")[:600]
                entry["minimised_bytes"] = len(m)
        summary["failures"].append(entry)
    with open(out_json, "w") as fh:
        json.dump(summary, fh, indent=1, default=str)
    return summary


def opts_ldf_default(make_case, seed, idx):
    return make_case(seed, idx).ldf_arg
