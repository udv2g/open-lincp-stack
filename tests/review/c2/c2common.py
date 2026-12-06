# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Shared helpers of the C2 review harnesses (generator robustness): run the real command line, classify what came out.

The command line under test is `python3 -m lingen --ldf F --config C --out DIR` with src/ on PYTHONPATH
(`python3 -I -m lingen` ignores PYTHONPATH, so that exact line cannot find the package: see the C2 report).
Everything here is standard library only.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("C2_SRC") or os.path.join(ROOT, "src")        # C2_SRC: a frozen copy of src/ (the tree is edited while reviewing)
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
STUBS = os.path.join(ROOT, "tests", "stubs")
CORE = os.path.join(ROOT, "upstream", "mcux-lin_stack")
_PATCHED = []


def patched_core():
    """A throw-away copy of the core with patches/*.patch applied (tests/support.core_copy), made once per process. A configuration
    that claims patches (core.patches) only builds against a core that carries them, and a patched core refuses a configuration that does not claim them."""
    if not _PATCHED:
        import atexit
        import shutil
        import tempfile
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        import support
        d = tempfile.mkdtemp(prefix="c2core-")
        atexit.register(shutil.rmtree, d, True)
        _PATCHED.append(support.core_copy(d))
    return _PATCHED[0]
# LINTOOLS_APP_DIR: optional directory of an application with real-world LDFs (*.ldf) and generator configurations (lingen/*.toml). Without it the harnesses use the
# repository's fixtures only (every use below checks that the file exists).
APP_DIR = os.environ.get("LINTOOLS_APP_DIR") or os.path.join(tempfile.gettempdir(), "lintools-no-application-dir")


def app_ldfs():
    """The real-world LDFs of APP_DIR, sorted by name (an empty list when there are none)."""
    return sorted(glob.glob(os.path.join(APP_DIR, "*.ldf")))


# The LDF that the application's generator configurations (APP_DIR/lingen/*.toml) are paired with: the first LDF whose name ends in LI0.ldf; "" when there is none.
APP_LDF = next((p for p in app_ldfs() if p.endswith("LI0.ldf")), "")
OUT_FILES = ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h", "frames.json")
CATEGORIES = ("TRACEBACK", "TIMEOUT", "BAD_EXIT", "NO_LOCATION", "LINE_BEYOND_EOF", "WROTE_ON_ERROR", "NONDETERMINISTIC",
              "BAD_OUTPUT_TEXT", "COMPILE_ERROR", "MISSING_OUTPUT", "WRONG_FILE_NAME")


def work_dir(arg=None):
    """Scratch directory (never inside the repository)."""
    d = arg or os.environ.get("C2_WORK") or os.path.join(tempfile.gettempdir(), "c2-work")
    os.makedirs(d, exist_ok=True)
    return d


def env_for(work, extra=None):
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC
    env["PYTHONPYCACHEPREFIX"] = os.path.join(work, "pyc")       # keep .pyc out of the repository
    env.pop("PYTHONHASHSEED", None)                                # random per process: a second run exposes hash-order leaks
    if extra:
        env.update(extra)
    return env


def run_cli(ldfs, config, out, work, timeout=20.0, extra_args=(), cwd=None, env_extra=None):
    """Run the generator command line; returns a dict(status, stdout, stderr, timed_out, elapsed)."""
    cmd = [sys.executable, "-m", "lingen"]
    for ldf in ldfs:
        cmd += ["--ldf", ldf]
    cmd += ["--config", config, "--out", out] + list(extra_args)
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env_for(work, env_extra),
                         cwd=cwd or work, start_new_session=True)
    try:
        so, se = p.communicate(timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        so, se = p.communicate()
        timed_out = True
    return {"status": p.returncode, "stdout": so.decode("utf-8", "replace"), "stderr": se.decode("utf-8", "replace"),
            "timed_out": timed_out, "elapsed": time.time() - t0}


_RE_TB_FRAME = re.compile(r'^\s*File "([^"]+)", line (\d+), in (\S+)')
_RE_LOC = re.compile(r"^(?:warning: |info: )?(.+?):(\d+): ")


def traceback_signature(stderr):
    """'ExcType@module.py:function:line' of the innermost frame inside lingen, or the innermost frame at all."""
    lines = stderr.splitlines()
    frames = [(m.group(1), int(m.group(2)), m.group(3)) for m in (_RE_TB_FRAME.match(l) for l in lines) if m]
    exc = ""
    for l in reversed(lines):
        if l and not l.startswith(" ") and not l.startswith("Traceback"):
            exc = l.split(":", 1)[0]
            break
    mine = [f for f in frames if os.sep + "lingen" + os.sep in f[0]]
    f = (mine or frames or [("?", 0, "?")])[-1]
    return "%s@%s:%s:%d" % (exc, os.path.basename(f[0]), f[2], f[1])


def file_digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def outputs(out):
    return {n: file_digest(os.path.join(out, n)) for n in OUT_FILES if os.path.exists(os.path.join(out, n))}


# -- scans of generated text ---------------------------------------------------------------------------------
_RE_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def scan_text(out):
    """Rules of LP-12.2 and the C90 dialect, checked on the text; returns (problems, stats)."""
    problems = []
    stats = {"max_ident": 0, "max_line": 0}
    for name in ("lin_cfg.h", "lin_cfg.c", "lin_app_names.h"):
        path = os.path.join(out, name)
        if not os.path.exists(path):
            problems.append("%s missing" % name)
            continue
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            problems.append("%s: non-ASCII byte" % name)
            text = raw.decode("utf-8", "replace")
        for rule, pat in (("//", "//"), ("TAB", "\t"), ("CR", "\r"), ("NUL", "\x00")):
            if pat in text:
                problems.append("%s: contains %s" % (name, rule))
        if re.search(r",\s*\n\s*\}", text) or re.search(r",\s*\}", text):
            problems.append("%s: trailing comma before }" % name)
        if re.search(r"\binline\b|\b__inline\b", text):
            problems.append("%s: inline" % name)
        if re.search(r"^(?!#)[A-Za-z_][\w ]*[ *]\w+\s*\[\s*0U?\s*\]\s*(=|;)", text, re.M):
            problems.append("%s: zero-size array" % name)
        if re.search(r"^\s*\.[A-Za-z_]+\s*=", text, re.M):
            problems.append("%s: designated initialiser" % name)
        for n, line in enumerate(text.split("\n"), 1):
            stats["max_line"] = max(stats["max_line"], len(line))
        for m in _RE_IDENT.finditer(text):
            stats["max_ident"] = max(stats["max_ident"], len(m.group()))
    jpath = os.path.join(out, "frames.json")
    if os.path.exists(jpath):
        try:
            with open(jpath, "rb") as fh:
                json.loads(fh.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            problems.append("frames.json: not valid JSON (%s)" % exc)
    return problems, stats


def cc_syntax_only(out, cc="clang", std="c99", extra=(), timeout=60):
    """-fsyntax-only compile of lin_cfg.c against the open core's headers and our stubs.
    Returns (errors_in_generated_files, warnings_in_generated_files, errors_elsewhere)."""
    incs = ["-I" + out, "-I" + STUBS] + ["-I" + os.path.join(CORE, d) for d in ("include", "coreapi", "transport")]
    # a Linux/ELF target makes `__attribute__((section("NAME")))` accept arbitrary names (Mach-O wants "segment,section")
    target = ["--target=x86_64-unknown-linux-gnu"] if cc.startswith("clang") or cc == "cc" else []
    cmd = [cc] + target + ["-std=" + std, "-Wall", "-Wextra", "-fsyntax-only", "-Wno-unknown-pragmas", "-ferror-limit=20"] + list(extra) + incs + [
        os.path.join(out, "lin_cfg.c")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    ours_e, ours_w, other_e = [], [], []
    outabs = os.path.abspath(out)
    for line in r.stderr.splitlines():
        m = re.match(r"^([^:\n]+):(\d+):(?:\d+:)? (warning|error|fatal error): (.*)$", line)
        if not m:
            continue
        f = os.path.abspath(m.group(1))
        mine = f.startswith(outabs)
        if m.group(3) == "warning":
            if mine:
                ours_w.append(line)
        elif mine:
            ours_e.append(line)
        else:
            other_e.append(line)
    return ours_e, ours_w, other_e


def cleanup(*paths):
    for p in paths:
        shutil.rmtree(p, ignore_errors=True)
