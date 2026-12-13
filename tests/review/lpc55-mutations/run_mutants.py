#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Independent pass on the mutations of the LPC55 FLEXCOMM port (ports/lpc55-flexcomm/).

    python3 -I tests/review/lpc55-mutations/run_mutants.py check                       every mutant applies exactly once; the random sites are listed
    python3 -I tests/review/lpc55-mutations/run_mutants.py catalogue [--jobs N]        the port's own catalogue (fc_port_mutations.MUTATIONS), each with its control
    python3 -I tests/review/lpc55-mutations/run_mutants.py seeded [--jobs N] [--ids S01,R03]   the seeded mutants (mutants.py: family S and family R)
    python3 -I tests/review/lpc55-mutations/run_mutants.py control                     the unmutated copy through tier 1 and tier 2 (must pass)
    python3 -I tests/review/lpc55-mutations/run_mutants.py report OUT.json             a Markdown table of a result file
    python3 -I tests/review/lpc55-mutations/run_mutants.py floor OUT.json              the kill rates of a seeded result; exit 1 while the raw rate is below 85 % (RV-LPCM-01)

Options: --work DIR (copies, builds and TMPDIR; default $TMPDIR/lin-lpcm-work), --out FILE (the result JSON).

Catalogue entry: the mutation is applied to a copy of the port (or of the models) by the catalogue's own text, the program it names is built from the copy (with the entry's
`port_defines`, when it has them: the build choice its code exists in), and the runs it names are run on it (killed = one of them exits non-zero or prints SIM VIOLATION, the catalogue's own rule); the same runs on the unmutated copy built the same way must all pass (the control). Each is
also run through tier 1 below (the default build), to say what else catches it.

Seeded mutant (family S and R), judged by the port's host suites:
    DISCARDED   the copy does not build (a compile error, or a warning in a port file: the suite's build gate)
    KILLED      tier 1: some scenario of the port's own program (c/port_bench_fc.c) or of bench_pair, every one in both first-header modes, fails; or else
                tier 2: fc_port_own.py and fc_port_tests.py, every class (the readings, the build choices, the sanitizers, the sweeps), run against the copy, fail (first failure named)
    SURVIVED    both tiers pass
`objsame` is recorded for each: the five port objects of the default build compile to the same assembly as the unmutated copy's (a hint of an equivalent mutant, not a verdict: a site
compiled only in another build choice also compiles the same here). Target-only runs (fc_port_target.py, arm-none-eabi-gcc) are not part of any tier.
Nothing in the repository is modified; temporary copies only."""
import argparse
import concurrent.futures
import datetime
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FC = os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm")
sys.path.insert(0, HERE)
sys.path.insert(0, FC)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fc_build  # noqa: E402
import fc_port_mutations as FM  # noqa: E402
import mutants as MU  # noqa: E402
from support import compilers  # noqa: E402

PORT_SRC = fc_build.PORT
SIM_SRC = fc_build.SIM
TIER2_TIMEOUT = 3600
_lock = threading.Lock()


def utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def helper():
    return FM.FcMutations("test_each_mutation_is_caught")


# ---- copies and edits -------------------------------------------------------------------------------------------------------------------------
def fresh_copy(d):
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    port, sim = os.path.join(d, "port"), os.path.join(d, "sim")
    FM.copy_tree(PORT_SRC, port)
    FM.copy_tree(SIM_SRC, sim)
    return port, sim


def target_path(port, sim, rel):
    return os.path.join(sim, rel[4:]) if rel.startswith("sim/") else os.path.join(port, rel)


def apply(port, sim, m):
    """apply mutant `m` to the copy; raises ValueError if its text is not there exactly `count` times"""
    path = target_path(port, sim, m["file"])
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if "line" in m:                                                     # family R: a token at a line and column
        lines = text.split("\n")
        ln = lines[m["line"] - 1]
        if ln[m["col"]:m["col"] + len(m["op"])] != m["op"]:
            raise ValueError("site moved: %s" % m["id"])
        lines[m["line"] - 1] = ln[:m["col"]] + m["rep"] + ln[m["col"] + len(m["op"]):]
        text = "\n".join(lines)
    else:
        n = text.count(m["old"])
        if n != m.get("count", 1):
            raise ValueError("%s: text found %d times in %s" % (m.get("id", m.get("name")), n, m["file"]))
        text = text.replace(m["old"], m["new"])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build(d, port, sim, program, port_defines=()):
    bench = FM.OWN if program == "own" else program
    tag = "b_" + os.path.basename(bench).replace(".", "_") + "".join("_" + re.sub(r"[^A-Za-z0-9]", "_", x) for x in port_defines)
    return fc_build.build(compilers()[0], os.path.join(d, tag), FM.PAIR, bench, port=port, sim=sim, port_defines=list(port_defines))


# ---- runs ---------------------------------------------------------------------------------------------------------------------------------------
def evidence(out):
    keys = ("FAIL", "fail", "VIOLATION", "ssert", "expected", "mismatch", "rror")
    hits = [l.strip() for l in out.splitlines() if any(k in l for k in keys)]
    return " | ".join(h[:200] for h in hits[:2]) if hits else (out.strip().splitlines() or [""])[-1][:200]


def run_spec(h, exe, spec, env_all):
    """(bad, what, evidence) for one run spec of the catalogue's form"""
    if spec in ("all", "all-with-env"):
        env = env_all if spec == "all-with-env" else {}
        for name in h.scenario_names(exe):
            if h.does_not_apply(name, env):
                continue
            for mode in ("lost", "processed"):
                bad, out = h.exec(exe, name, (), mode, dict(env, **h.scenario_env(name)))
                if bad:
                    return True, "%s %s (%s)" % (spec, name, mode), evidence(out)
        return False, spec, ""
    scenario, args, mode, env = spec
    bad, out = h.exec(exe, scenario, args, mode, dict(env, **h.scenario_env(scenario)))
    tag = scenario + ("" if not env else " " + ",".join("%s=%s" % kv for kv in sorted(env.items()))) + ("" if not args else " " + " ".join(map(str, args)))
    return bad, tag, evidence(out) if bad else ""


def tier1(h, exes):
    """every scenario of the own program and of bench_pair, both modes: (killed, what, evidence)"""
    for prog in ("own", "bench_pair.c"):
        bad, what, ev = run_spec(h, exes[prog], "all", {})
        if bad:
            return True, "%s: %s" % (prog, what), ev
    return False, "", ""


def tier2(port, sim, work, failfast=True, only=()):
    env = dict(os.environ, TMPDIR=work)
    cmd = [sys.executable, "-I", os.path.join(HERE, "suite_on_copy.py"), port, sim] + (["--failfast"] if failfast else []) + ["--only=" + o for o in only]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=TIER2_TIMEOUT)
    except subprocess.TimeoutExpired:
        return True, "tier2 timeout %ds" % TIER2_TIMEOUT, "", time.time() - t0
    first = (r.stdout.splitlines() or [""])[0]
    return r.returncode != 0, first if r.returncode != 0 else "", r.stdout[-3000:], time.time() - t0


# ---- the default build's compile commands, for the random sites and the object comparison ----------------------------------------------------
_flags = {}


def capture_flags(work):
    """compile flags of the five port sources in the default own build (recorded from fc_build.compile_one during a control build)"""
    if _flags:
        return _flags
    orig = fc_build.compile_one
    port, sim = fresh_copy(os.path.join(work, "flags"))

    def rec(cc, src, obj, flags, incs, ours_dirs):
        if os.path.dirname(src) == os.path.join(port, "src"):
            _flags[os.path.basename(src)] = (cc, list(flags), list(incs), port, sim)
        return orig(cc, src, obj, flags, incs, ours_dirs)
    fc_build.compile_one = rec
    try:
        build(os.path.join(work, "flags"), port, sim, "own")
    finally:
        fc_build.compile_one = orig
    return _flags


def asm_of(port, sim):
    """the assembly of the five port sources of copy (port, sim) under the default build's flags, without debug information, paths normalised"""
    out = {}
    for name, (cc, flags, incs, p0, s0) in sorted(_flags.items()):
        incs2 = [i.replace(p0, port).replace(s0, sim) for i in incs]
        fl = [f for f in flags if f != "-g"]
        r = subprocess.run([cc] + fl + incs2 + ["-S", "-o", "-", os.path.join(port, "src", name)], capture_output=True, text=True)
        text = "\n".join(l for l in r.stdout.splitlines() if not l.lstrip().startswith((".file", ".ident", ".build_version")))
        out[name] = text.replace(port, "PORT").replace(sim, "SIM") if r.returncode == 0 else "ERR"
    return out


def host_lines(work, rel):
    """line numbers of ports/lpc55-flexcomm/<rel> that the default host build compiles (from the preprocessor's line markers)"""
    cc, flags, incs, p0, s0 = _flags[os.path.basename(rel)]
    src = os.path.join(p0, rel)
    r = subprocess.run([cc] + [f for f in flags if f.startswith("-D") or f.startswith("-std")] + incs + ["-E", src], capture_output=True, text=True)
    lines, cur, inside = set(), 0, False
    for l in r.stdout.splitlines():
        mk = re.match(r'#\s*(\d+)\s+"([^"]*)"', l)
        if mk:
            cur, inside = int(mk.group(1)), (os.path.abspath(mk.group(2)) == src)
            continue
        if inside and l.strip():
            lines.add(cur)
        cur += 1
    return lines


SWAP = {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">", "&&": "||", "||": "&&", "+": "-", "-": "+"}
TOK = re.compile(r"<<=|>>=|<<|>>|->|\+\+|--|<=|>=|==|!=|&&|\|\||[<>+\-]")


def random_mutants(work):
    """family R: operator sites of the HAL and the ISR file in code the default host build compiles (no comment, no preprocessor line), drawn with random.Random(SEED)"""
    capture_flags(work)
    sites = []
    for rel in (MU.HAL, MU.ISR):
        keep = host_lines(work, rel)
        with open(os.path.join(PORT_SRC, rel), encoding="utf-8") as fh:
            src = fh.read().split("\n")
        in_comment = False
        for i, line in enumerate(src, 1):
            code = list(line)
            j = 0
            while j < len(line):                                          # blank out comments, keep columns
                if in_comment:
                    end = line.find("*/", j)
                    stop = len(line) if end < 0 else end + 2
                    for k in range(j, stop):
                        code[k] = " "
                    in_comment = end < 0
                    j = stop
                elif line.startswith("/*", j):
                    in_comment = True
                elif line.startswith("//", j):
                    for k in range(j, len(line)):
                        code[k] = " "
                    break
                else:
                    j += 1
            code = "".join(code)
            if i not in keep or code.lstrip().startswith("#") or not code.strip():
                continue
            for mt in TOK.finditer(code):
                op = mt.group(0)
                if op in SWAP:
                    if op == "-" and re.match(r"\s*[(\w]", code[:mt.start()][::-1] or " ") is None:
                        continue                                          # a unary minus
                    sites.append((rel, i, mt.start(), op))
    rnd = random.Random(MU.SEED)
    pick = sorted(rnd.sample(sites, MU.RANDOM_N), key=lambda s: (s[0], s[1], s[2]))
    out = []
    for n, (rel, i, col, op) in enumerate(pick, 1):
        with open(os.path.join(PORT_SRC, rel), encoding="utf-8") as fh:
            text = fh.read().split("\n")[i - 1]
        out.append(dict(id="R%02d" % n, area="random", file=rel, line=i, col=col, op=op, rep=SWAP[op],
                        name="%s:%d `%s` -> `%s` in `%s`" % (os.path.basename(rel), i, op, SWAP[op], text.strip()[:90])))
    return out, len(sites)


# ---- the commands -------------------------------------------------------------------------------------------------------------------------
def log(path, row):
    with _lock:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print("%s %s %s" % (row.get("id", ""), row.get("status", ""), row.get("what", "")[:120]), flush=True)


def do_catalogue_one(work, k, m, ctl_exes, logf):
    h = helper()
    d = os.path.join(work, "cat%02d" % k)
    pdefs = tuple(m.get("port_defines", ()))
    row = dict(id="C%02d" % k, name=m["name"], file=m["file"], program=m["program"], runs=[s if isinstance(s, str) else s[0] for s in m["runs"]], port_defines=list(pdefs))
    try:
        port, sim = fresh_copy(d)
        apply(port, sim, m)
        exes = {"own": build(d, port, sim, "own"), "bench_pair.c": build(d, port, sim, "bench_pair.c")}
        named = build(d, port, sim, m["program"], pdefs) if pdefs else exes[m["program"]]      # the runs it names, in the build its code exists in
        ctl = control_exe(work, m["program"], pdefs) if pdefs else ctl_exes[m["program"]]
    except Exception as e:                                                 # noqa: BLE001
        row.update(status="DISCARDED", what=str(e)[:300])
        log(logf, row)
        return row
    row["objsame"] = asm_of(port, sim) == _ctl_asm
    caught = []
    for spec in m["runs"]:
        bad, what, ev = run_spec(h, named, spec, m.get("env_all", {}))
        if bad:
            caught.append(dict(run=what, evidence=ev))
            break
    control = []
    for spec in m["runs"]:
        bad, what, ev = run_spec(h, ctl, spec, m.get("env_all", {}))
        control.append(dict(run=what, passed=not bad, evidence=ev))
    t1 = tier1(h, exes)
    row.update(status="KILLED" if caught else "SURVIVED", caught=caught, what=caught[0]["run"] if caught else "", control=control,
               control_ok=all(c["passed"] for c in control), tier1=dict(killed=t1[0], what=t1[1], evidence=t1[2]))
    shutil.rmtree(d, ignore_errors=True)
    log(logf, row)
    return row


_ctl_asm = {}
_ctl_pd = {}


def control_exe(work, program, pdefs):
    """the unmutated copy built with an entry's port_defines (once for each choice)"""
    with _lock:
        key = (program,) + tuple(pdefs)
        if key not in _ctl_pd:
            d = os.path.join(work, "control_pd%d" % len(_ctl_pd))
            port, sim = fresh_copy(d)
            _ctl_pd[key] = build(d, port, sim, program, pdefs)
        return _ctl_pd[key]


def control_exes(work):
    port, sim = fresh_copy(os.path.join(work, "control"))
    d = os.path.join(work, "control")
    return port, sim, {"own": build(d, port, sim, "own"), "bench_pair.c": build(d, port, sim, "bench_pair.c")}


def cmd_catalogue(a):
    global _ctl_asm
    capture_flags(a.work)
    port, sim, ctl = control_exes(a.work)
    _ctl_asm = asm_of(port, sim)
    logf = a.out + ".jsonl"
    open(logf, "w").close()
    t0 = utc()
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(lambda km: do_catalogue_one(a.work, km[0], km[1], ctl, logf), enumerate(FM.MUTATIONS, 1)))
    res = dict(kind="catalogue", started=t0, ended=utc(), base=git_head(), cc=compilers()[0], rows=rows)
    write_json(a.out, res)
    return res


def do_seeded_one(work, m, logf):
    h = helper()
    d = os.path.join(work, m["id"])
    row = dict(id=m["id"], area=m["area"], name=m["name"], file=m["file"])
    try:
        port, sim = fresh_copy(d)
        apply(port, sim, m)
        exes = {"own": build(d, port, sim, "own"), "bench_pair.c": build(d, port, sim, "bench_pair.c")}
    except Exception as e:                                                 # noqa: BLE001
        row.update(status="DISCARDED", what=str(e).splitlines()[0][:300] if str(e) else repr(e))
        log(logf, row)
        shutil.rmtree(d, ignore_errors=True)
        return row
    row["objsame"] = asm_of(port, sim) == _ctl_asm
    k1, what, ev = tier1(h, exes)
    if k1:
        row.update(status="KILLED", tier=1, what=what, evidence=ev)
    else:
        os.makedirs(os.path.join(d, "tmp2"), exist_ok=True)
        k2, what2, out2, secs = tier2(port, sim, os.path.join(d, "tmp2"), failfast=True)
        row.update(status="KILLED" if k2 else "SURVIVED", tier=2, what=what2, tier2_secs=round(secs), evidence=out2.splitlines()[0] if (k2 and out2) else "",
                   tier2_tail=out2.splitlines()[-1][:200] if out2 else "")
    shutil.rmtree(d, ignore_errors=True)
    log(logf, row)
    return row


def all_seeded(work):
    rs, nsites = random_mutants(work)
    return MU.SEEDED + rs, nsites


def cmd_seeded(a):
    global _ctl_asm
    capture_flags(a.work)
    port, sim, _ = control_exes(a.work)
    _ctl_asm = asm_of(port, sim)
    ms, nsites = all_seeded(a.work)
    if a.ids:
        want = set(a.ids.split(","))
        ms = [m for m in ms if m["id"] in want]
    logf = a.out + ".jsonl"
    open(logf, "w").close()
    t0 = utc()
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(lambda m: do_seeded_one(a.work, m, logf), ms))
    res = dict(kind="seeded", started=t0, ended=utc(), base=git_head(), cc=compilers()[0], seed=MU.SEED, random_sites=nsites, rows=rows)
    write_json(a.out, res)
    return res


def cmd_control(a):
    h = helper()
    port, sim, exes = control_exes(a.work)
    k1 = tier1(h, exes)
    os.makedirs(os.path.join(a.work, "tmp2"), exist_ok=True)
    k2 = tier2(port, sim, os.path.join(a.work, "tmp2"), failfast=False)
    res = dict(kind="control", started=utc(), base=git_head(), tier1=dict(failed=k1[0], what=k1[1], evidence=k1[2]),
               tier2=dict(failed=k2[0], what=k2[1], secs=round(k2[3]), out=k2[2]))
    write_json(a.out, res)
    print(json.dumps({k: v for k, v in res.items() if k != "tier2"}), res["tier2"]["failed"], res["tier2"]["out"][-600:])
    return res


def cmd_check(a):
    bad = 0
    capture_flags(a.work)
    for k, m in enumerate(FM.MUTATIONS, 1):
        port, sim = fresh_copy(os.path.join(a.work, "chk"))
        try:
            apply(port, sim, m)
        except ValueError as e:
            print("C%02d" % k, e)
            bad += 1
    ms, nsites = all_seeded(a.work)
    for m in ms:
        port, sim = fresh_copy(os.path.join(a.work, "chk"))
        try:
            apply(port, sim, m)
        except ValueError as e:
            print(m["id"], e)
            bad += 1
    print("catalogue %d, seeded S %d, random R %d of %d sites; %d do not apply" % (len(FM.MUTATIONS), len(MU.SEEDED), len(ms) - len(MU.SEEDED), nsites, bad))
    for m in ms:
        if m["id"].startswith("R"):
            print(m["id"], m["name"])
    return dict(bad=bad)


FLOOR = 0.85
# the triage of the survivors (this review, rows RV-LPCM-01 to -07): EQUIVALENT = no behaviour of the port changes; MODEL = the models cannot
# produce the condition (a part or a model change is needed); every other survivor is a gap of the host suite. Raw kill counts all three as not killed. A triage set leaves the
# denominator only for a mutant that SURVIVED; a mutant of either set that is killed counts as judged and killed, and is listed under "triage_killed" (its triage is out of date).
# MODEL was S08, S44, S45, S46 and R07 on the first run; the CTIMER readings CT_MATCH_LEVEL and CT_MR_LATE made S44, S45 and R07 showable. S08 and S46 moved from MODEL to EQUIVALENT
# after observations on a part (no published record) that it does what the models do, so neither mutant changes the port's behaviour on it:
#   S46 (a one-shot's stale flag not cleared when it is armed): a CTIMER match was not seen to set IR.MRn while MCR.MRnI = 0;
#   S08 (the receive FIFO not emptied after the divisor is written): the receiver was not seen to take in an entry at the reset divisor before BRG is written.
# A family-R mutant is named here by what it changes (file, operator, the source line), not by its number: the draw numbers the sites the port has, so an edit of the HAL or the ISR file
# that adds or removes an operator site draws other mutants under the same numbers. The five below were R11, R12, R13, R23 and R24 of the draw from 130 sites (the port before its check of STAT.START).
EQUIVALENT = {"S08", "S18", "S32", "S46", "S50",
              "linp_hal_flexcomm.c `<` -> `<=` in `for (i = 0U; i < ((unsigned)LINP_FC_POLL_MAX * 32U); i++)`",
              "linp_hal_flexcomm.c `>` -> `>=` in `if (dt > (uint32_t)diagc[slot].brk_wait_max)`",
              "linp_hal_flexcomm.c `>` -> `>=` in `diagc[slot].brk_wait_max = (dt > 65535UL) ? (linp_u16)65535U : (linp_u16)dt;`",
              "linp_hal_flexcomm.c `<` -> `<=` in `if ((fc_clock(fc) == 0UL) && (slot < LINP_NSLOTS))                             /* source, `",
              "linp_hal_flexcomm.c `>=` -> `>` in `if (slot >= LINP_NSLOTS)`",
              # R23 and R25 of the 131-site draw (2026-12-04), ruled by the review of the Tier 1 fixes (RV-T1R; not drawn at 133 sites): the divisor the shared CPU side
              # posts is 1 to 0x1FFF (LIN_DRV_Init refuses 0, linp_cpu.c), so `sbr > 0` and `sbr >= 0` choose the same arm; linp_hal_irq_route_sci is called only with
              # channel_of(instance), 0 to 2 (linp_cpu.c LINP_IRQ_ROUTE_SCI), so `slot < 3` and `slot <= 3` agree.
              "linp_hal_flexcomm.c `>` -> `>=` in `FCW(base, LINP_FC_BRG, (sbr > 0UL) ? (sbr - 1UL) : 0UL);`",
              "linp_hal_flexcomm.c `<` -> `<=` in `if (slot < LINP_NSLOTS)`"}
MODEL = set()
# NOT_A_KILL = mutants the suite kills only outside the port's contract, which the floor does not count as killed (the reason of each follows). S28 (DEINIT keeps a pending bit
# error) is killed only by reading the virtual ASR1 of a switched-off slot: after DEINIT the engine reads nothing until the next INIT, and INIT clears the pending bit error itself.
NOT_A_KILL = {"S28"}


def triage_key(r):
    """a family-S mutant by its id; a family-R mutant by its name without the line number (file, operator, source line), which a redraw does not change"""
    return re.sub(r"^(\S+):\d+ ", r"\1 ", r["name"]) if r["id"].startswith("R") else r["id"]


def rates(rows):
    judged = [r for r in rows if r["status"] != "DISCARDED"]
    killed = [r for r in judged if r["status"] == "KILLED"]
    noneq = [r for r in judged if not (triage_key(r) in EQUIVALENT and r["status"] == "SURVIVED")]
    showable = [r for r in noneq if not (triage_key(r) in MODEL and r["status"] == "SURVIVED")]
    return dict(judged=len(judged), killed=len(killed), discarded=len(rows) - len(judged), raw=len(killed) / len(judged),
                without_equivalent=len(killed) / len(noneq), host_showable=len(killed) / len(showable),
                triage_killed=sorted(r["id"] for r in killed if triage_key(r) in EQUIVALENT | MODEL),
                equivalent_survived=sorted(r["id"] for r in judged if triage_key(r) in EQUIVALENT and r["status"] == "SURVIVED"),
                ruled=(len(killed) - sum(1 for r in killed if r["id"] in NOT_A_KILL)) / len(judged), not_a_kill=sorted(r["id"] for r in killed if r["id"] in NOT_A_KILL),
                S=sum(1 for r in killed if r["id"][0] == "S") / sum(1 for r in judged if r["id"][0] == "S"),
                R=sum(1 for r in killed if r["id"][0] == "R") / sum(1 for r in judged if r["id"][0] == "R"))


def cmd_floor(a):
    """exit 1 while the kill rate of a seeded result file, with the NOT_A_KILL mutants counted as not killed, is below the floor (RV-LPCM-01)"""
    with open(a.file, encoding="utf-8") as fh:
        res = json.load(fh)
    r = rates(res["rows"])
    print(json.dumps(r))
    print("raw kill %.1f %%, %.1f %% without the kills outside the contract (%s), against the floor of %d %%: %s" % (100 * r["raw"], 100 * r["ruled"], ", ".join(r["not_a_kill"]) or "none",
                                                                                                         int(100 * FLOOR), "MET" if r["ruled"] >= FLOOR else "NOT MET"))
    sys.exit(0 if r["ruled"] >= FLOOR else 1)


def cmd_report(a):
    with open(a.file, encoding="utf-8") as fh:
        res = json.load(fh)
    for r in res["rows"]:
        print("| %s | %s | %s | %s | %s |" % (r["id"], r["name"], r["status"], r.get("what", ""), "objsame" if r.get("objsame") else ""))


def git_head():
    return subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("check", "catalogue", "seeded", "control", "report", "floor"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--ids")
    ap.add_argument("--work", default=os.path.join(os.environ.get("TMPDIR", "/tmp"), "lin-lpcm-work"))
    ap.add_argument("--out")
    a = ap.parse_args()
    a.work = os.path.abspath(a.work)
    os.makedirs(a.work, exist_ok=True)
    os.environ["TMPDIR"] = os.path.join(a.work, "tmp")
    os.makedirs(os.environ["TMPDIR"], exist_ok=True)
    a.out = os.path.abspath(a.out or os.path.join(a.work, a.cmd + ".json"))
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
