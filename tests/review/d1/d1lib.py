# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helper for the audit scenarios (tests/review/d1/*.c).

It builds a bench program the way tests/test_bench.py does (generated configuration, the vendored core in a throw-away copy
with or without patches/, tests/bench/vbus.c as the driver model) but takes the C file from anywhere, so the review
scenarios can live in tests/review/d1/. Nothing here writes into the repository: every build goes into a scratch directory.

    python3 -I tests/review/d1/d1lib.py            # self test: builds d1_pair.c and runs its 'list'
"""
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
# LINTOOLS_PAIR_SNAPSHOT=DIR builds against a checked-out copy of the repository (for example `git archive HEAD | tar -x -C DIR`) instead of the
# working tree, so a run is not disturbed by uncommitted work in progress; the scenario files stay in this directory.
ROOT = os.environ.get("LINTOOLS_PAIR_SNAPSHOT") or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import support  # noqa: E402
import bench_scenario  # noqa: E402
from support import (BUS_LDF, FIXTURES, STUBS, core_copy, generate_into, patch_macros, read,  # noqa: E402
                     run, write)

BENCH = os.path.join(ROOT, "tests", "bench")


def claim_name(patch_file):
    """The generator's claim name of a patch file: 0006-commander-bus-activity.patch -> commander-bus-activity (derived from the
    patches/ directory, so a new patch does not make every review build refuse its configuration)."""
    return re.sub(r"^\d+-", "", os.path.basename(patch_file))[:-len(".patch")]


def all_claims():
    return ", ".join('"%s"' % claim_name(pf) for pf in support.patch_files())


PAIR_TOML = os.path.join(FIXTURES, "bench_pair.toml")
DUALCMD_TOML = os.path.join(FIXTURES, "bench_dualcmd.toml")
DUALRESP_TOML = os.path.join(FIXTURES, "bench_dualresp.toml")

# the same pair with the roles the other way round: responder on LI0, commander on LI1 (not in tests/fixtures)
REVERSED_TOML = """\
[core]
state_in_cfg = false
patches = [@CLAIMS@]

[interface.LI0]
node     = "Resp"
role     = "responder"
hardware = 0

[interface.LI1]
node     = "Cmdr"
role     = "commander"
hardware = 1
""".replace("@CLAIMS@", all_claims())


def pair_toml_with(extra_li1="", extra_li0=""):
    """bench_pair.toml with extra keys on the interfaces (for example idle_timeout_ms = 4000 on the responder)."""
    text = read(PAIR_TOML)
    text = text.replace('hardware = 0\n', 'hardware = 0\n' + extra_li0, 1) if extra_li0 else text
    text = text.replace('hardware = 1\n', 'hardware = 1\n' + extra_li1, 1) if extra_li1 else text
    return text


def compiler():
    for c in ("gcc", "clang"):
        r = run(["which", c])
        if r.returncode == 0:
            return c
    raise SystemExit("no C compiler")


def core_sources(core):
    out = []
    for sub in ("coreapi", "transport", "diagnostic"):
        d = os.path.join(core, sub)
        out += sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".c"))
    out.append(os.path.join(core, "lowlevel", "lin.c"))
    return out


def build(work, toml_text, c_files, patches=True, extra_flags=(), stubs=None, ldf=BUS_LDF, opt="-O1", cc=None,
          extra_sources=(), keep_toml=False, vbus=None, keep_patch_key=False, only_patches=None):
    """Build one bench executable in the scratch directory `work`. c_files: the scenario C files (full paths).
    Returns (exe_path, gen_dir, core_dir)."""
    cc = cc or compiler()
    os.makedirs(work, exist_ok=True)
    gen = os.path.join(work, "gen")
    text = toml_text
    applied_macros = None
    if only_patches is not None:
        # only the named patch files (e.g. ("0001",)): the claim in the configuration names the same patches (a core refuses a
        # configuration that does not claim exactly the patches it carries)
        core = core_copy(os.path.join(work, "core"), patches=False)
        names = dict((os.path.basename(pf)[:4], claim_name(pf)) for pf in support.patch_files())
        applied_macros = []
        for pf in support.patch_files():
            if os.path.basename(pf)[:4] in only_patches:
                r = run(["patch", "-p1", "-s", "-d", core, "-i", pf])
                if r.returncode != 0:
                    raise AssertionError("patch %s does not apply:\n%s%s" % (os.path.basename(pf), r.stdout, r.stderr))
                applied_macros.append("-DLIN_CORE_PATCH_%s=1" % re.sub(r"^\d+-", "", os.path.basename(pf))[:-len(".patch")].upper().replace("-", "_"))
        claim = "patches = [%s]" % ", ".join('"%s"' % names[k] for k in only_patches)
        text = re.sub(r"(?m)^patches\s*=.*$", claim, text)
        patches = True
    else:
        core = core_copy(os.path.join(work, "core"), patches=patches)
    if not patches and not keep_patch_key:
        text = re.sub(r"(?m)^patches\s*=.*\n", "", text)
    cfg = write(work, "cfg.toml", text)
    res = generate_into(ldf, cfg, gen)
    write(gen, "bench_expect.h", bench_scenario.bench_expect())
    with open(os.path.join(gen, "frames.json"), encoding="utf-8") as fh:
        write(gen, "bench_layout.h", bench_scenario.bench_layout(fh.read()))
    includes = [os.path.join(core, sub) for sub in ("include", "coreapi", "transport")]
    stubs = stubs or STUBS
    incs = ["-I" + p for p in [gen, stubs, BENCH, HERE] + includes]
    flags = ["-std=c99", "-Wall", "-Wextra", opt] + ((applied_macros if applied_macros is not None else patch_macros()) if patches else []) + list(extra_flags)
    srcs = core_sources(core) + [vbus or os.path.join(BENCH, "vbus.c")] + list(c_files) + list(extra_sources) + [os.path.join(gen, "lin_cfg.c")]
    objs = []
    jobs = []
    for i, src in enumerate(srcs):
        obj = os.path.join(work, "%02d_%s.o" % (i, os.path.basename(src)))
        objs.append(obj)
        jobs.append((src, obj))

    def compile_one(job):
        src, obj = job
        r = run([cc] + flags + incs + ["-c", src, "-o", obj])
        if r.returncode != 0:
            raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:3000]))
        return r.stderr

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(compile_one, jobs))
    exe = os.path.join(work, "bench")
    r = run([cc] + [f for f in extra_flags if f.startswith("-fsanitize") or f == "--coverage"] + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:3000])
    return exe, gen, core


def list_scenarios(exe):
    rows = []
    for line in run([exe, "list"]).stdout.splitlines():
        if line.strip():
            name, *flags = line.split()
            rows.append((name, flags))
    return rows


def run_scenario(exe, name, args=(), timeout=600, env=None):
    r = subprocess.run([exe, name] + [str(a) for a in args], capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", **(env or {})))
    return r.returncode, r.stdout + r.stderr


def repro(claim, cases, quiet=False):
    """Run the scenarios of a reproducer. cases: dicts with keys cfile (name in tests/review/d1 or a full path), toml (text, default the
    bench pair), ldf, patches (default True), scenario, args. Prints what each scenario printed. Returns 1 if any scenario failed (the
    defect is present), 0 if all passed, 2 if the harness itself could not run (no compiler, build error)."""
    import shutil
    print(claim)
    base = scratch()
    status = 0
    try:
        for i, c in enumerate(cases):
            cfile = c["cfile"] if os.path.isabs(c["cfile"]) else os.path.join(HERE, c["cfile"])
            try:
                exe, _, _ = build(os.path.join(base, "b%d" % i), c.get("toml") or read(PAIR_TOML), [cfile], patches=c.get("patches", True),
                                  ldf=c.get("ldf", BUS_LDF), opt=c.get("opt", "-O1"), extra_flags=c.get("flags", ()))
            except (AssertionError, SystemExit, OSError) as e:
                print("cannot build: %s" % e)
                return 2
            rc, out = run_scenario(exe, c["scenario"], c.get("args", ()))
            print("--- %s %s -> exit %d" % (c["scenario"], " ".join(str(a) for a in c.get("args", ())), rc))
            print(out.rstrip())
            if rc != 0:
                status = 1
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("DEFECT PRESENT (exit 1)" if status == 1 else ("fixed (exit 0)" if status == 0 else "could not run"))
    return status


def scratch():
    base = os.environ.get("LINTOOLS_PAIR_SCRATCH")
    if base:
        os.makedirs(base, exist_ok=True)
        return tempfile.mkdtemp(prefix="d1-", dir=base)
    return tempfile.mkdtemp(prefix="d1-")


if __name__ == "__main__":
    import shutil
    w = scratch()
    try:
        exe, _, _ = build(w, read(PAIR_TOML), [os.path.join(HERE, "d1_pair.c")])
        for n, f in list_scenarios(exe):
            print(n, f)
    finally:
        shutil.rmtree(w, ignore_errors=True)
