# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Byte identity of today's port builds across a change of the shared engine (ports/common/DESIGN.md section 12.3, levels 1 and 2).

    python3 -I tests/ports/common/identity.py --base REV [--tip REV] [--work DIR] [--levels 1,2] [--self-test]

Both revisions are taken from git (`git archive`) into scratch directories under --work (default build/identity/), so uncommitted edits are not seen.

Level 1, tokens: every translation unit of every configuration. The configurations come from the build helpers and the suites themselves: in a separate
process per tree, the test classes of the three port suites (every class that names a `toml`) are built with that tree's own helper (portbuild.py,
sci_build.py, fc_build.py) and the eleven configurations of fc_port_target.CONFIGS with target_build.py, with the helpers' `run` replaced by a recorder, so
nothing is compiled and every compile command (flags, include path, source) is what that tree's helper gives. The S08PA port's host builds (S08PA_BUILDS: the
lite core's direct-call form, one instance, the break window) are its units with the flags of its field build, of its portspec's builds and of its suite. The S12
SCI port's lite build (S12L: s12l_builds, the direct-call form with the bit-error flag and the two-interface adapter) is recorded through its suite's own helper
and driver (tests/ports/s12-sci/sci_lite_tests.py), one configuration per fixture, layout and break length. The integrator builds (the XGATE port, the S12
SCI port for the XET256 at one level and raised, and for the G96) are preprocessed with `-undef` and without `__GNUC__`, with the include path of that tree's
integration guide. Each unit of the port (a port source, a wrapper, a register model) is preprocessed with the host compiler (`-E -P`) in both trees and the C
token sequences are compared. Pass: equal for every unit.

Level 2, vendored trees: for each ports/*/MANIFEST.toml of the base, the [[files]] groups flattened into their `to` directories, in both trees, file by file.
Pass: the same files with the same bytes. A file that differs is listed; `--allow-level2 NAME,...` names the shared files the change may alter inside switch blocks:
each is compared with its base copy after resolving only the macros new since the base to their defaults (unifdef) and expanding the new default macros, and its C
code must then be the base's token for token in every branch of the old switches (a change in a branch no level-1 configuration builds is caught here).

`--changed-switch NAME=VALUE,...` is for a change under an OLD switch (one the base already has): the change alters the branches of NAME other than
VALUE and keeps the VALUE branch. At level 2, each allowed file (`--allow-level2`; a shared file or a port's own file) is compared with its base copy with NAME
resolved to VALUE in both copies (and the new macros resolved as above): its C code must be the base's token for token in every combination of the other
switches. NAME must be named in the base's vendored trees (else the run fails, exit 1). At level 1 the option excuses only a unit whose tip copy does not preprocess here
(a target build that now includes the part's header) and whose configuration has NAME at another value (read from the base unit's macros; a NAME the unit
does not define is 0 when its files name it, and cannot reach the unit when they do not); a unit whose tokens differ still fails.

`--new-switch NAME=VALUE,...` is a switch the change adds whose default level 2 cannot read off one definition (a conditional default): it is resolved to VALUE,
the value of the base's builds. NAME must not be in the base (else the run fails).

A level-1 output change that is meant is listed, never inferred from a switch: `--changed-units GLOB,...` names the units ("CONFIG / UNIT", fnmatch) the change
alters as a whole (listed, not compared), and `--accept FILE` (TOML, [[hunk]] with units, before, after, why) the token hunks a unit may differ by: a unit
passes only when every differing hunk is one of its accepted ones; an accepted hunk no unit has is listed. Examples: the S08PA's wake-up change,
`--allow-level2=linp_engine.c --changed-switch LINP_HAS_BREAK_WINDOW=0 --accept <its hunks>`; a port's target build moved to the part header (docs/PORT-CONTRACT.md PH1),
`--allow-level2=linp_hal.h --changed-switch LINP_TARGET_HOST=1 --changed-units "integrator s12x-xgate *"`.

--self-test changes one statement of the tip's copy of linp_engine.c and checks that level 1 then fails. Exit status 0 = pass, 1 = a difference, 2 = could not run."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

SYSINC = os.path.join(ROOT, "build", "identity-sysinc")              # a stddef.h for the -nostdinc runs (the same file for both trees)
TOKEN = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|\.?\d(?:[eEpP][+-]|[\w.])*|[A-Za-z_]\w*|'
                   r'<<=|>>=|\.\.\.|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\*=|/=|%=|\+=|-=|&=|\^=|\|=|##|\S')
SUITES = (                                    # (suite modules, helper module, port) of tests/ports/<port>/
    ("s12x-xgate", ("port_tests", "port_own"), "portbuild"),
    ("s12-sci", ("sci_port_tests", "sci_port_own"), "sci_build"),
    ("lpc55-flexcomm", ("fc_port_tests", "fc_port_own"), "fc_build"),
)
EXTRA_PORT_DEFINES = {                        # the own suites' one-off builds that are not a class attribute (the baud-divisor tests)
    "portbuild": [["LINP_BUS_HZ=24000000UL"], ["LINP_BUS_HZ=48000000UL"]],
    "sci_build": [["LINP_BUS_HZ=24000000UL"], ["LINP_BUS_HZ=48000000UL"]],
    "fc_build": [],
}


def tokens(text):
    return TOKEN.findall(text)


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def extract(rev, dest):
    """the tracked tree of `rev` (git archive) in dest; WORKTREE: the working tree's tracked and untracked files that git does not ignore"""
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    if rev == "WORKTREE":
        files = sh(["git", "-C", ROOT, "ls-files", "-co", "--exclude-standard", "-z"]).stdout.split("\0")
        for f in files:
            if f and os.path.isfile(os.path.join(ROOT, f)):
                os.makedirs(os.path.dirname(os.path.join(dest, f)), exist_ok=True)
                shutil.copy2(os.path.join(ROOT, f), os.path.join(dest, f))
        return
    a = subprocess.Popen(["git", "-C", ROOT, "archive", rev], stdout=subprocess.PIPE)
    t = subprocess.run(["tar", "-x", "-C", dest], stdin=a.stdout)
    a.stdout.close()
    if a.wait() != 0 or t.returncode != 0:
        raise SystemExit("identity: cannot extract %s" % rev)


def new_layout(tree):
    return os.path.isdir(os.path.join(tree, "ports", "common", "engine"))


# ---- the recorder (runs inside one tree, in its own process) ------------------------------------------------------------------------
class Fake(object):
    returncode = 0
    stdout = ""
    stderr = ""


def record(tree, out_json, work):
    sys.dont_write_bytecode = True
    for p in [os.path.join(tree, "tests", "ports", port) for port, _, _ in SUITES] + [os.path.join(tree, "tests")]:
        sys.path.insert(0, p)
    import support                                                       # noqa: F401  (that tree's tests/support.py)
    rec = []
    current = {}

    def recorder(cmd, *a, **kw):
        if "-c" in cmd and ("-E" not in cmd):
            src = cmd[cmd.index("-c") + 1]
            rec.append({"config": current["name"], "cc": cmd[0], "args": [x for x in cmd[1:] if x != src], "src": src})
        return Fake()

    configs = []
    for port, mods, helper in SUITES:
        hmod = __import__(helper)
        hmod.run = recorder
        seen = set()
        for mname in mods:
            m = __import__(mname)
            for cname in sorted(dir(m)):
                cls = getattr(m, cname)
                if not (isinstance(cls, type) and hasattr(cls, "toml")):
                    continue
                extra = [x for x in list(getattr(cls, "cflags", []) or []) + list(getattr(cls, "extra", ()) or []) if isinstance(x, str)]
                kw = {"ldf": getattr(cls, "ldf", None), "defines": tuple(getattr(cls, "defines", ()) or ()), "port_defines": tuple(getattr(cls, "port_defines", ()) or ())}
                if helper == "sci_build":
                    kw["part"] = getattr(cls, "part", "XET256")
                source = getattr(cls, "source", None) or getattr(m, "SRC", "bench_pair.c")
                key = (cls.toml, kw["ldf"], kw["defines"], kw["port_defines"], kw.get("part"), tuple(extra))
                if key in seen:
                    continue
                seen.add(key)
                configs.append(("%s:%s" % (port, cname), hmod, cls.toml, source, extra, kw))
            for label, pdefs, _ in getattr(m, "MISMATCHES", ()):
                configs.append(("%s:%s" % (port, label), hmod, os.path.join(support.FIXTURES, "bench_pair.toml"), getattr(m, "SRC", "bench_pair.c"), [],
                                {"ldf": None, "defines": (), "port_defines": tuple(pdefs)}))
        for pd in EXTRA_PORT_DEFINES[helper]:
            for part in ((("XET256", "G96") if pd == ["LINP_BUS_HZ=24000000UL"] else ("XET256",)) if helper == "sci_build" else (None,)):   # the G96 runs at 25 MHz at most
                kw = {"ldf": None, "defines": (), "port_defines": tuple(pd)}
                if part:
                    kw["part"] = part
                configs.append(("%s:%s%s" % (port, ",".join(pd), (" " + part) if part else ""), hmod, os.path.join(support.FIXTURES, "bench_pair.toml"),
                                "bench_pair.c", [], kw))
    for i, (name, hmod, toml, source, extra, kw) in enumerate(configs):
        current["name"] = name
        d = os.path.join(work, "h%03d" % i)
        os.makedirs(d, exist_ok=True)
        hmod.build("cc", d, toml, source, extra, **kw)
    sys.path.insert(0, os.path.join(tree, "tests", "ports", "lpc55-flexcomm"))
    import target_build as tb
    import fc_port_target as fpt
    tb.run = lambda cmd, log=None, *a, **k: (recorder(cmd), Fake())[1]
    for i, (name, defs, opt, c90) in enumerate(fpt.CONFIGS):
        current["name"] = "lpc55-flexcomm target c%d: %s" % (i, name)
        try:
            tb.build(os.path.join(work, "t%02d" % i), port_defines=defs, opt=opt, c90_own=c90)
        except Exception:                                                # after the compiles: the link and the image readers find no files, which is expected here
            pass
    s08 = s08pa_builds(tree)
    for name, src, args in s08:
        rec.append({"config": name, "cc": "cc", "args": args, "src": src})
    s12l = s12l_builds(tree, os.path.join(work, "s12l"))
    for name, src, args in s12l:
        rec.append({"config": name, "cc": "cc", "args": args, "src": src})
    with open(out_json, "w") as fh:
        json.dump({"tree": tree, "records": rec, "configs": len(configs) + len(fpt.CONFIGS) + len({n for n, _, _ in s08}) + len({n for n, _, _ in s12l})}, fh)


def s12l_builds(tree, work=None):
    """(config, src, args) of the units of the S12 SCI port's lite build (ports/s12-sci/lite: the shared engine in direct-call form with the bit-error flag, the
    two-interface adapter; RV-PC2-05) in every build its suite's classes make, one per fixture, layout and break length: recorded through that tree's lite_support
    with the suite's own driver, as the port suites' builds are (the generator runs, nothing is compiled); none in a tree without that build. `work` is where the
    generated configurations go (a scratch directory by default, removed after)."""
    if not os.path.isfile(os.path.join(tree, "tests", "ports", "s12-sci", "sci_lite_tests.py")):
        return []
    for p in (os.path.join(tree, "tests", "ports", "s12-sci"), os.path.join(tree, "tests", "ports", "common"), os.path.join(tree, "tests")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import tempfile
    import lite_support
    import sci_lite_tests as slt
    out = []
    current = {}

    def recorder(cmd, *a, **kw):
        if "-c" in cmd and ("-E" not in cmd):
            src = cmd[cmd.index("-c") + 1]
            out.append((current["name"], src, [x for x in cmd[1:] if x != src]))
        return Fake()

    scratch = work or tempfile.mkdtemp()
    saved = lite_support.run
    lite_support.run = recorder
    try:
        seen = set()
        for cname in sorted(dir(slt)):
            cls = getattr(slt, cname)
            if not (isinstance(cls, type) and hasattr(cls, "layouts") and hasattr(cls, "base")):
                continue
            bb = getattr(cls, "break_bits", 13)
            for label, hw, scis in cls.layouts:
                key = (cls.base, cls.source, cls.adapt is not None, tuple(sorted(hw.items())), tuple(scis), bool(cls.bench_tick), bb)
                if key in seen:
                    continue
                seen.add(key)
                current["name"] = "s12-sci lite:%s %s" % (cname, label)
                d = os.path.join(scratch, "l%03d" % len(seen))
                os.makedirs(d, exist_ok=True)
                port_extra = ["-DLINP_BREAK_BITS=%d" % bb] if bb != 13 else []
                lite_support.build_bench("cc", d, slt.fixture(d, cls.base, hw), cls.source, [], adapt=cls.adapt, driver=slt.driver(scis, cls.bench_tick, port_extra))
    finally:
        lite_support.run = saved
        if work is None:
            shutil.rmtree(scratch, True)
    return out


S08PA_BUILDS = (                              # the S08PA port's host builds (direct call, ONE_INSTANCE, the break window): its field build, the builds its portspec
    ("field build", []),                      # and its suite (tests/ports/s08pa-sci/s08_port_tests.py VARIANTS) make
    ("SCI0, counters 1", ["-DLINP_S08PA_SCI=0", "-DLINP_COUNTERS=1"]),
    ("SCI1, counters 2", ["-DLINP_S08PA_SCI=1", "-DLINP_COUNTERS=2"]),
    ("16 MHz", ["-DLINP_BUS_HZ=16000000UL"]),
    ("20 MHz SCI0", ["-DLINP_BUS_HZ=20000000UL", "-DLINP_S08PA_SCI=0"]),
)


def s08pa_builds(tree):
    """(config, src, args) of the S08PA port's units in its host builds (level 1 compares the lite core's direct-call builds), or none in a tree
    without the port"""
    p = lambda *a: os.path.join(tree, *a)  # noqa: E731
    src = p("ports", "s08pa-sci", "src")
    if not os.path.isdir(src):
        return []
    incs = [p("ports", "s08pa-sci", "include"), src, p("ports", "common", "engine", "include"), p("ports", "common", "hal"), p("ports", "common", "engine", "src"),
            p("tests", "ports", "s08pa-sci", "sim"), p("lite", "include"), p("tests", "stubs")]
    out = []
    for label, defs in S08PA_BUILDS:
        hz = [] if any(d.startswith("-DLINP_BUS_HZ=") for d in defs) else ["-DLINP_BUS_HZ=8000000UL"]
        for n in sorted(os.listdir(src)):
            if n.endswith(".c"):
                out.append(("s08pa-sci:%s" % label, os.path.join(src, n), ["-DLINP_TARGET_HOST=1"] + hz + defs + ["-I" + i for i in incs]))
    return out


# ---- level 1 -------------------------------------------------------------------------------------------------------------------------
def ours(tree, src):
    rel = os.path.relpath(os.path.abspath(src), tree)
    return rel.startswith("ports" + os.sep) or (rel.startswith(os.path.join("tests", "ports")) and os.sep + "sim" + os.sep in rel)


def pp_args(rec, tree):
    """the recorded compile turned into a preprocessor run: -E -P instead of -c/-o; a target command (arm-none-eabi-gcc) is run on the host
    with -undef, the target's own __GNUC__ and the HC12 shims for <stdint.h>"""
    args = []
    skip = False
    for x in rec["args"]:
        if skip:
            skip = False
            continue
        if x == "-o":
            skip = True
            continue
        if x == "-c" or x.startswith(("-W", "-fsanitize", "-fno-sanitize", "-fstack-usage", "-fcallgraph-info", "-ffunction-sections", "-fdata-sections",
                                      "-ffile-prefix-map", "-mcpu", "-mthumb", "-mfpu", "-mfloat-abi", "-pedantic", "-g")):
            continue
        args.append(x)
    if "arm-none-eabi" in rec["cc"]:
        args = ["-undef", "-D__GNUC__=14", "-D__arm__=1", "-D__thumb__=1", "-nostdinc", "-isystem", os.path.join(tree, "ports", "shims", "hc12"), "-isystem", SYSINC] + args
    return args


def integrator_units(tree, gen, core):
    """the integrator builds of the XGATE port and the S12 SCI port: (config, src, args); the include path of that tree's integration guide"""
    p = lambda *a: os.path.join(tree, "ports", *a)  # noqa: E731
    if new_layout(tree):
        shared_inc = [p("common", "engine", "include"), p("common", "hal")]
        shared_src = p("common", "engine", "src")
        xg_src = {n: (p("s12x-xgate", "src", n) if n in ("linp_xgate_threads.c", "linp_isr_s12x.c") else os.path.join(shared_src, n))
                  for n in ("linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c", "linp_xgate_threads.c", "linp_isr_s12x.c")}
    else:
        shared_inc = [p("s12x-xgate", "include")]
        shared_src = p("s12x-xgate", "src")
        xg_src = {n: p("s12x-xgate", "src", n) for n in ("linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c", "linp_xgate_threads.c", "linp_isr_s12x.c")}
    common = ["-undef", "-nostdinc", "-isystem", p("shims", "hc12"), "-isystem", SYSINC, "-I" + gen, "-I" + os.path.join(tree, "tests", "stubs")]
    core_inc = ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport")]
    units = []
    for label, defs in (("default", []), ("no engine trace", ["-DLINP_XG_TRACE=0"]), ("SCI0 and SCI1 only", ["-DLINP_SCI2_ENABLED=0"])):
        xinc = ["-I" + p("s12x-xgate", "include")] + ["-I" + d for d in shared_inc]
        standin = os.path.join(tree, "tests", "ports", "s12x-xgate", "standin")       # the project's derivative.h, as the host stands it in (docs/PORT-CONTRACT.md PH1)
        if os.path.isdir(standin):
            xinc = xinc + ["-I" + standin]
        for n, src in sorted(xg_src.items()):
            units.append(("integrator s12x-xgate %s" % label, src, common + ["-DLINP_TARGET_S12X=1"] + defs + xinc + core_inc))
    sci_inc = ["-I" + p("s12-sci", "include")] + ["-I" + d for d in shared_inc] + ["-I" + shared_src]
    for label, defs in (("XET256 one level", ["-DLINP_PART_XET256=1"]), ("XET256 raised", ["-DLINP_PART_XET256=1", "-DLINP_SCI_IRQ_LEVEL=2", "-DLINP_TICK_IRQ_LEVEL=2"]),
                        ("G96", ["-DLINP_PART_G96=1", "-DLINP_BUS_HZ=24000000UL"])):
        for n in sorted(os.listdir(p("s12-sci", "src"))):
            units.append(("integrator s12-sci %s" % label, p("s12-sci", "src", n), common + defs + sci_inc + core_inc))
    return units


def preprocess(cc, src, args):
    r = sh([cc, "-E", "-P", "-Wno-builtin-macro-redefined"] + args + [src])
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr)


def units_of(tree, rec_json, cc):
    with open(rec_json) as fh:
        data = json.load(fh)
    out = {}
    gen = core = None
    for r in data["records"]:
        if not ours(tree, r["src"]):
            continue
        key = (r["config"], os.path.basename(r["src"]))
        out[key] = (r["src"], pp_args(r, tree))
        if gen is None:
            gen = next((a[2:] for a in r["args"] if a.startswith("-I") and a.endswith(os.sep + "gen")), None)
            core = next((a[2:-len(os.sep + "include")] for a in r["args"] if a.startswith("-I") and a.endswith(os.path.join("core", "include"))), None)
    for config, src, args in integrator_units(tree, gen, core):
        out[(config, os.path.basename(src))] = (src, args)
    return out, data["configs"]


def switch_value(cc, src, args, name):
    """the body of macro `name` at the end of a unit (cc -dM -E), or None when it is not defined there"""
    r = sh([cc, "-dM", "-E", "-Wno-builtin-macro-redefined"] + args + [src])
    if r.returncode != 0:
        return "?"
    m = re.search(r"(?m)^#define %s(?: (.*))?$" % re.escape(name), r.stdout)
    return None if not m else re.sub(r"[()\s]|[uUlL]+\b", "", m.group(1) or "1")


def references(cc, src, args, name):
    """whether `name` appears in the unit's source or in a file it includes (the compiler's dependency list)"""
    r = sh([cc, "-M", "-Wno-builtin-macro-redefined"] + args + [src])
    if r.returncode != 0:
        return True
    for f in r.stdout.replace("\\\n", " ").split()[1:]:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                if re.search(r"\b%s\b" % re.escape(name), fh.read()):
                    return True
        except OSError:
            continue
    return False


def off_branch(cc, src, args, changed):
    """the first changed switch (NAME, value) of `changed` ({NAME: VALUE}) that this unit has at another value than VALUE, or None. A NAME the unit does not
    define is 0 there (as in #if) when the unit's files name it, and no value at all when they do not: the switch cannot reach that unit"""
    for name, want in sorted(changed.items()):
        got = switch_value(cc, src, args, name)
        if got is None:
            if not references(cc, src, args, name):
                continue
            got = "0"
        if got != re.sub(r"[()\s]|[uUlL]+\b", "", str(want)):
            return name, got
    return None


def hunks(a, b):
    """the differing hunks of two token lists: [(before, after)], each a space-joined token string"""
    import difflib
    return [(" ".join(a[i1:i2]), " ".join(b[j1:j2])) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]


def load_accept(path):
    """the accepted output changes (--accept FILE): [{units: [glob of "CONFIG / UNIT"], before, after, why}]"""
    if not path:
        return []
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    out = []
    for h in data.get("hunk", []):
        if not (h.get("units") and "before" in h and "after" in h and h.get("why")):
            raise SystemExit("identity: %s: each [[hunk]] has units, before, after and why" % path)
        out.append({"units": list(h["units"]), "before": " ".join(tokens(h["before"])), "after": " ".join(tokens(h["after"])), "why": h["why"]})
    return out


def matches(globs, key):
    import fnmatch
    return any(fnmatch.fnmatchcase("%s / %s" % key, g) for g in globs)


def accepted_hunks(accept, key, a, b):
    """([index of the accepted hunk of each differing hunk], None) when --accept names every hunk of unit `key` (CONFIG, UNIT), else (the indices so far, the
    first hunk it does not name)"""
    ok = []
    for h in hunks(a, b):
        i = next((i for i, x in enumerate(accept) if matches(x["units"], key) and (x["before"], x["after"]) == h), None)
        if i is None:
            return ok, h
        ok.append(i)
    return ok, None


def level1(trees, work, cc, changed=None, accept=(), changed_units=()):
    recs = {}
    for side, tree in trees.items():
        rj = os.path.join(work, side + ".records.json")
        w = os.path.join(work, side + ".build")
        if os.path.isdir(w):
            shutil.rmtree(w)
        os.makedirs(w)
        r = sh([sys.executable, "-I", os.path.abspath(__file__), "--record", tree, rj, w])
        if r.returncode != 0:
            raise SystemExit("identity: recording %s failed:\n%s" % (side, (r.stdout + r.stderr)[-4000:]))
        recs[side] = units_of(tree, rj, cc)
    (ub, nb), (ut, nt) = recs["base"], recs["tip"]
    problems = []
    for k in [k for k in ut if k not in ub and not any(c.split(":")[0] == k[0].split(":")[0] for c, _ in ub)]:
        del ut[k]                                                  # a port the base does not have: nothing to compare its builds with
    if set(ub) != set(ut):
        problems.append("the units differ: only in base %s; only in tip %s" % (sorted(set(ub) - set(ut))[:10], sorted(set(ut) - set(ub))[:10]))
    configs = sorted({c for c, _ in ub})
    n = 0
    by_switch, by_units, accepted, used = [], [], [], set()
    for key in sorted(set(ub) & set(ut)):
        rb, tb_ = preprocess(cc, *ub[key]), preprocess(cc, *ut[key])
        if rb[0] == 0 and tb_[0] != 0 and matches(changed_units, key):
            by_units.append("%s / %s: the tip does not preprocess on the host (%s)" % (key[0], key[1], (tb_[1].strip().splitlines() or [""])[0][:200]))
            continue
        if rb[0] == 0 and tb_[0] != 0 and changed:
            off = off_branch(cc, ub[key][0], ub[key][1], changed)
            if off:
                by_switch.append("%s / %s: %s is %s here: the tip does not preprocess on the host (%s)" % (key[0], key[1], off[0], off[1],
                                 (tb_[1].strip().splitlines() or [""])[0][:200]))
                continue
        if rb[0] != 0 or tb_[0] != 0:
            problems.append("%s / %s: preprocessor failed (base %d, tip %d): %s" % (key[0], key[1], rb[0], tb_[0], (rb[1] if rb[0] else tb_[1])[:600]))
            continue
        a, b = tokens(rb[1]), tokens(tb_[1])
        n += 1
        if a != b and matches(changed_units, key):                 # --changed-units: a unit the change alters as a whole (listed, not compared)
            by_units.append("%s / %s: tokens differ" % key)
            continue
        if a != b and accept:                                      # --accept: every differing hunk must be an accepted one of this unit
            ok, h = accepted_hunks(accept, key, a, b)
            if h is None:
                used.update(ok)
                accepted.append("%s / %s: %d accepted hunk(s): %s" % (key[0], key[1], len(ok), "; ".join(accept[i]["why"] for i in sorted(set(ok)))))
            else:
                problems.append("%s / %s: a hunk no --accept entry names: base %r -> tip %r" % (key[0], key[1], h[0][:300], h[1][:300]))
            continue
        if a != b:
            i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
            problems.append("%s / %s: first differing token %d: base %r, tip %r (context: %s)" % (key[0], key[1], i, a[i] if i < len(a) else "<end>",
                            b[i] if i < len(b) else "<end>", " ".join(b[max(0, i - 8):i + 4])))
    unused = ["%s -> %s (%s)" % (x["before"][:80], x["after"][:80], x["why"]) for i, x in enumerate(accept) if i not in used]
    return problems, {"configurations": len(configs), "recorded_builds": [nb, nt], "units": n, "changed_by_switch": by_switch, "changed_units": by_units,
                      "accepted": accepted, "accept_unused": unused}


# ---- level 2 -------------------------------------------------------------------------------------------------------------------------
def vendored(tree, port):
    with open(os.path.join(tree, "ports", port, "MANIFEST.toml"), "rb") as fh:
        m = tomllib.load(fh)
    out = {}
    for g in m.get("files", []):
        for n in g["names"]:
            with open(os.path.join(tree, g["from"], n), "rb") as fh:
                out["%s/%s" % (g["to"], n)] = fh.read()
    return out


COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
ERROR_LINE = re.compile(r"(?m)^[ \t]*#[ \t]*error\b.*$")


def comment_and_error_free(data):
    """the tokens of a source with its comments and its #error lines removed: what a change of wording alone leaves unchanged"""
    return tokens(ERROR_LINE.sub("", COMMENT.sub(" ", data.decode("utf-8"))))


# An allowed shared file is not skipped: its tip copy is compared with the base copy after resolving only the macros that are NEW since the base (the switches a
# phase adds, their value names and their default hooks) to their defaults, with unifdef, and expanding the new macros that are then left with one definition.
# The C code (every line that is not a directive) must then be the base's token for token, in every branch of the old switches; the directives (the new
# definitions, the refusals) are not compared. A change outside the new switch blocks, in a branch no level-1 configuration builds, is a difference.
STRING_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|/\*.*?\*/|//[^\n]*', re.S)
DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)(\([^)]*\))?[ \t]*(.*)$", re.M)
IDENT = re.compile(r"[A-Za-z_]\w*")
SHARED_DIRS = (("ports", "common", "engine", "include"), ("ports", "common", "engine", "src"), ("ports", "common", "hal"))


def strip_c(text):
    """comments out (strings kept), continuation lines joined"""
    return STRING_OR_COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] in "\"'" else " ", text).replace("\\\n", " ")


def code_lines(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


def shared_sources(tree):
    out = {}
    for sub in SHARED_DIRS:
        d = os.path.join(tree, *sub)
        if os.path.isdir(d):
            for n in sorted(os.listdir(d)):
                if n.endswith((".c", ".h")):
                    with open(os.path.join(d, n), encoding="utf-8") as fh:
                        out[n] = strip_c(fh.read())
    return out


def base_names(trees):
    """every identifier of every vendored file of the base"""
    names = set()
    ports = [d for d in os.listdir(os.path.join(trees["base"], "ports")) if os.path.isfile(os.path.join(trees["base"], "ports", d, "MANIFEST.toml"))]
    for port in ports:
        for data in vendored(trees["base"], port).values():
            names.update(IDENT.findall(data.decode("utf-8", "replace")))
    return names


def int_value(body, values):
    toks = [values.get(t, t) for t in tokens(body)]
    text = " ".join(str(t) for t in toks).strip()
    m = re.fullmatch(r"\(?\s*(0[xX][0-9A-Fa-f]+|\d+)[uUlL]*\s*\)?", text)
    return int(m.group(1), 0) if m else None


def new_definitions(texts, new):
    """{name: set of (params, body)} of the new macros defined in texts"""
    defs = {}
    for text in texts:
        for name, params, body in DEFINE.findall(text):
            if name in new:
                defs.setdefault(name, set()).add((params, body.strip()))
    return defs


def unifdef(text, values):
    r = sh(["unifdef", "-b"] + ["-D%s=%s" % kv for kv in sorted(values.items())] + ["-UNOTHING"], input=text)
    if r.returncode not in (0, 1):
        raise RuntimeError("unifdef: " + r.stderr[:500])
    return r.stdout


def expand(toks, defs):
    """expand the macros of `defs` ({name: (params or "", body)}) in a token list, until nothing changes"""
    for _ in range(12):
        out, i, changed = [], 0, False
        while i < len(toks):
            t = toks[i]
            if t in defs:
                params, body = defs[t]
                if not params:
                    out += tokens(body)
                    i += 1
                    changed = True
                    continue
                if i + 1 < len(toks) and toks[i + 1] == "(":
                    args, cur, depth, j = [], [], 0, i + 2
                    while j < len(toks):
                        if toks[j] == "(":
                            depth += 1
                        elif toks[j] == ")":
                            if depth == 0:
                                break
                            depth -= 1
                        if toks[j] == "," and depth == 0:
                            args.append(cur)
                            cur = []
                        else:
                            cur.append(toks[j])
                        j += 1
                    args.append(cur)
                    names = [x.strip() for x in params.strip("()").split(",") if x.strip()]
                    if len(names) == len(args) or (not names and args == [[]]):
                        sub = dict(zip(names, args))
                        for bt in tokens(body):
                            out += sub.get(bt, [bt])
                        i = j + 1
                        changed = True
                        continue
            out.append(t)
            i += 1
        toks = out
        if not changed:
            break
    return toks


def resolved_shared(trees, allow, changed=None, extra=None):
    """{basename: tip code tokens} of the allowed shared files (and of `extra`, {basename: a port's own allowed file's tip text, comments out}) with only the
    new macros, and the `changed` old switches ({NAME: VALUE}), resolved and expanded, and the base names it took as new"""
    changed = dict(changed or {})
    tip = dict(shared_sources(trees["tip"]))
    tip.update(extra or {})
    new = set()
    for text in tip.values():
        new.update(n for n, _, _ in DEFINE.findall(text))
    new -= base_names(trees)
    values = dict(changed)
    body_of = {n: str(v) for n, v in changed.items()}        # the definition each resolved value came from: what the name expands to in the code
    texts = dict(tip)
    for _ in range(4):                                         # values of new macros, then again after the branches they choose are resolved
        before = dict(values)
        for name, bodies in new_definitions(texts.values(), new).items():
            ints = {int_value(b, values) for p, b in bodies if not p}
            if len(ints) == 1 and None not in ints and len(bodies) == 1:
                values[name] = ints.pop()
                body_of[name] = next(iter(bodies))[1]
        texts = {n: unifdef(t, values) for n, t in tip.items()}
        if values == before:
            break
    defs = dict((n, ("", b)) for n, b in body_of.items())
    for name, bodies in new_definitions(texts.values(), new).items():
        if len(bodies) == 1 and name not in values:
            p, b = next(iter(bodies))
            if "#" not in b:
                defs[name] = (p, b)
    out = {n: expand(tokens(code_lines(texts[n])), defs) for n in texts if n.split(":")[-1] in allow}
    return out, sorted(new)


def base_resolved(text, changed):
    """a base copy's code tokens with the `changed` old switches resolved to their kept value and expanded"""
    text = strip_c(text)
    if changed:
        text = unifdef(text, dict(changed))
    return expand(tokens(code_lines(text)), {n: ("", str(v)) for n, v in (changed or {}).items()})


def level2(trees, allow=(), switches=None):
    """the vendored trees, file by file: a shared file (one that moved) must be byte-equal; a port's own file may differ only in its comments and its #error
    text (the move rewords the include-path rules), which level 1 shows reach no build; `allow` names shared files the change alters inside switch blocks: each is
    compared with its base copy with only the new switches resolved to their defaults (resolved_shared), and must differ in directives only; `switches`
    ({NAME: VALUE}, --changed-switch) are old switches resolved to their kept value in both copies of an allowed file (a shared one or a port's own)"""
    problems = []
    changed = []
    reworded = []
    resolved = {}
    if allow:
        if not shutil.which("unifdef"):
            return ["level 2 needs unifdef to compare the allowed shared files %s" % ", ".join(allow)], {"ports": [], "changed_allowed": [],
                                                                                                         "reworded_comments_or_errors": []}
        extra = {}
        for port in sorted(d for d in os.listdir(os.path.join(trees["tip"], "ports")) if os.path.isfile(os.path.join(trees["tip"], "ports", d, "MANIFEST.toml"))):
            for f, data in vendored(trees["tip"], port).items():
                n = os.path.basename(f)
                if n in allow and n in own_names(trees["tip"], port):
                    extra["%s:%s" % (port, n)] = strip_c(data.decode("utf-8"))
        resolved, _ = resolved_shared(trees, allow, switches, extra)
    ports = sorted(d for d in os.listdir(os.path.join(trees["base"], "ports")) if os.path.isfile(os.path.join(trees["base"], "ports", d, "MANIFEST.toml")))
    for port in ports:
        b, t = vendored(trees["base"], port), vendored(trees["tip"], port)
        added = sorted(f for f in set(t) - set(b) if os.path.basename(f) in allow)
        changed.extend("%s: %s (new)" % (port, f) for f in added)
        if set(b) - set(t) or set(t) - set(b) - set(added):
            problems.append("%s: vendored files differ: only in base %s, only in tip %s" % (port, sorted(set(b) - set(t)), sorted(set(t) - set(b) - set(added))))
        own = own_names(trees["base"], port)
        for f in sorted(set(b) & set(t)):
            if b[f] == t[f]:
                continue
            if os.path.basename(f) in allow:
                a = base_resolved(b[f].decode("utf-8"), switches)
                t2 = resolved.get("%s:%s" % (port, os.path.basename(f)), resolved.get(os.path.basename(f)))
                if t2 is None:
                    problems.append("%s: %s differs and is not a shared file of the tip" % (port, f))
                elif a != t2:
                    i = next((k for k, (x, y) in enumerate(zip(a, t2)) if x != y), min(len(a), len(t2)))
                    problems.append("%s: %s differs outside the new switch blocks and the kept branches of the changed switches: first differing token %d: base %r, tip %r (context: %s)" % (
                        port, f, i, a[i] if i < len(a) else "<end>", t2[i] if i < len(t2) else "<end>", " ".join(t2[max(0, i - 8):i + 4])))
                else:
                    changed.append("%s: %s" % (port, f))
            elif os.path.basename(f) in own and f.endswith((".c", ".h")) and comment_and_error_free(b[f]) == comment_and_error_free(t[f]):
                reworded.append("%s: %s" % (port, f))
            else:
                problems.append("%s: %s differs" % (port, f))
    return problems, {"ports": ports, "changed_allowed": changed, "reworded_comments_or_errors": reworded}


def own_names(tree, port):
    with open(os.path.join(tree, "ports", port, "MANIFEST.toml"), "rb") as fh:
        m = tomllib.load(fh)
    return {n for g in m.get("files", []) if g["from"].startswith("ports/%s/" % port) for n in g["names"]}


def main(argv):
    if argv[:1] == ["--record"]:
        record(*argv[1:4])
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--tip", default="HEAD")
    ap.add_argument("--work", default=os.path.join(ROOT, "build", "identity"))
    ap.add_argument("--levels", default="1,2")
    ap.add_argument("--allow-level2", default="")
    ap.add_argument("--changed-switch", default="", help="NAME=VALUE,...: old switches whose branches other than VALUE the change alters")
    ap.add_argument("--new-switch", default="", help="NAME=VALUE,...: switches the change adds, resolved to VALUE at level 2 (the value of the base's builds)")
    ap.add_argument("--changed-units", default="", help="GLOB,...: level-1 units (CONFIG / UNIT) the change alters as a whole, listed instead of compared")
    ap.add_argument("--accept", help="a TOML file of [[hunk]] units, before, after, why: the level-1 output changes that are meant")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if not cc:
        print("identity: no C compiler")
        return 2
    os.makedirs(a.work, exist_ok=True)
    os.makedirs(SYSINC, exist_ok=True)
    with open(os.path.join(SYSINC, "stddef.h"), "w") as fh:
        fh.write("#ifndef ID_STDDEF_H\n#define ID_STDDEF_H\ntypedef unsigned int size_t;\n#define NULL ((void *)0)\n#define offsetof(t, m) ((size_t)&((t *)0)->m)\n#endif\n")
    trees = {"base": os.path.join(a.work, "base"), "tip": os.path.join(a.work, "tip")}
    extract(a.base, trees["base"])
    extract(a.tip, trees["tip"])
    result = {"base": sh(["git", "-C", ROOT, "rev-parse", a.base]).stdout.strip(), "tip": sh(["git", "-C", ROOT, "rev-parse", a.tip]).stdout.strip()}
    if a.self_test:
        eng = next(e for e in (os.path.join(trees["tip"], "ports", "common", "engine", "src", "linp_engine.c"), os.path.join(trees["tip"], "ports", "s12x-xgate", "src", "linp_engine.c"))
                   if os.path.isfile(e))
        with open(eng) as fh:
            text = fh.read()
        with open(eng, "w") as fh:
            fh.write(text.replace("p->k = 0U;", "p->k = 1U;", 1))
    bad = 0
    changed = {}
    for item in [x for x in a.changed_switch.split(",") if x]:
        if "=" not in item:
            print("identity: --changed-switch takes NAME=VALUE (the value whose branch is kept), not %r" % item)
            return 2
        k, v = item.split("=", 1)
        changed[k.strip()] = v.strip()
    new = {}
    for item in [x for x in a.new_switch.split(",") if x]:
        if "=" not in item:
            print("identity: --new-switch takes NAME=VALUE, not %r" % item)
            return 2
        k, v = item.split("=", 1)
        new[k.strip()] = v.strip()
    old = base_names(trees)
    misnamed = []                     # a switch given to the wrong option: a failure of the run (exit 1), and the run goes on with it under the right option
    for k in sorted(changed):                                      # --changed-switch is for a switch the base already has
        if k not in old:
            misnamed.append("--changed-switch %s: the base's vendored trees do not name it; a switch the change adds is --new-switch NAME=VALUE" % k)
            new[k] = changed.pop(k)
    for k in sorted(new):
        if k in old and k not in changed:
            misnamed.append("--new-switch %s: the base already names it; a change under an old switch is --changed-switch" % k)
            changed[k] = new.pop(k)
    for m in misnamed:
        print("identity: " + m)
    result["misnamed_switches"] = misnamed
    bad |= bool(misnamed)
    accept = load_accept(a.accept)
    changed_units = [g.strip() for g in a.changed_units.split(",") if g.strip()]
    result["changed_switches"] = changed
    result["new_switches"] = new
    result["changed_units_globs"] = changed_units
    result["accept"] = a.accept
    levels = [int(x) for x in a.levels.split(",") if x]
    if 1 in levels:
        problems, info = level1(trees, a.work, cc, changed, accept, changed_units)
        result["level1"] = dict(info, problems=problems, result="pass" if not problems else "fail")
        print("identity level 1: %d configurations (%d and %d recorded builds), %d translation units compared, %d difference(s)" % (
            info["configurations"], info["recorded_builds"][0], info["recorded_builds"][1], info["units"], len(problems)))
        for p in problems[:40]:
            print("  " + p)
        for c in info["changed_by_switch"][:60]:
            print("  changed by the named switch: " + c)
        if info["changed_by_switch"]:
            print("identity level 1: %d unit(s) in the changed branches of %s that do not preprocess on the host (listed, not failures)" % (
                len(info["changed_by_switch"]), ", ".join(sorted(changed))))
        for c in info["changed_units"][:60]:
            print("  changed unit (--changed-units): " + c)
        for c in info["accepted"]:
            print("  accepted: " + c)
        for c in info["accept_unused"]:
            print("  accepted hunk that no unit has: " + c)
        bad |= bool(problems)
    if 2 in levels:
        problems, info = level2(trees, [x for x in a.allow_level2.split(",") if x], dict(changed, **new))
        result["level2"] = dict(info, problems=problems, result="pass" if not problems else "fail")
        print("identity level 2: vendored trees of %s: %d difference(s); %d port file(s) reworded in comments or #error text only; %d shared file(s) changed inside switch blocks" % (
            ", ".join(info["ports"]), len(problems), len(info["reworded_comments_or_errors"]), len(info["changed_allowed"])))
        for p in problems + ["reworded: " + c for c in info["reworded_comments_or_errors"]] + ["switch blocks: " + c for c in info["changed_allowed"]]:
            print("  " + p)
        bad |= bool(problems)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(result, fh, indent=2)
    if a.self_test:
        ok = result.get("level1", {}).get("result") == "fail"
        print("identity self-test: the changed copy %s" % ("FAILS level 1, as it must" if ok else "PASSES level 1: the check is blind"))
        return 0 if ok else 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
