# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The port check: every rule of docs/PORT-CONTRACT.md that a tool can check, for one port, in one verdict.

    python3 -I tools/check_port.py PORT [--spec PORTSPEC] [--no-suite] [--json FILE]

PORT is a directory of ports/ with a portspec in tests/ports/PORT/portspec.toml (or --spec names one). Checks, in order (each is a module of tests/ports/common/):
  manifest     the port's files (P1), the manifest, schema 1 or 2, and a lite port's vendoring (M8) (manifest.py)
  layering     shared sources free of parts, registers and assembler; the port's includes by base name and its guide's include path; thin interrupt routines (layering.py)
  irq-model    the interrupt model of every build the portspec lists, and the port's declared model (irq_model.py)
  board-hook   the board hook's prototypes (board_hook.py)
  counters     the common counter set read from the port's diagnostics, with its presence mask (counters.py)
  clock        the start-up clock: the manifest's [clock], its build constant, its default and the port's baud-tolerance statement (clock.py)
  settings     the RAM-budget settings: an 8-bit port ships with the engine's trace off (settings.py)
  seam-link    the vendored tree linked with the core and each generated configuration: the seam, nothing else, nothing missing (seam_link.py)
  portspec     the portspec's scenario lists are the suite's (NOT_ON_A_PORT)
  8-bit audit  tests/review/lite/hcs08_audit.py over the engine, the adapter and the port, when the port's cpu is an 8-bit one (a list for a reviewer, never a failure)
  suite        the port's own host suite (tests/test_port_<port>.py), unless --no-suite
A problem that starts with "warning:" is printed and does not fail its check (a rule of contract version 1 that a port written before it does not meet yet).
Exit status 0 when every check passes, 1 when one fails, 2 when the port cannot be read."""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (COMMON, os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import portspec  # noqa: E402
import manifest  # noqa: E402
import layering  # noqa: E402
import irq_model  # noqa: E402
import board_hook  # noqa: E402
import counters  # noqa: E402
import seam_link  # noqa: E402
import clock  # noqa: E402
import settings  # noqa: E402

EIGHT_BIT = settings.EIGHT_BIT


def suite_lists(port):
    """the portspec's NOT_ON_A_PORT against the suite module's"""
    mod = port.spec.get("suite_module")
    if not mod:
        return []
    d = os.path.join(port.root, "tests", "ports", port.name)
    sys.path.insert(0, d)
    try:
        m = __import__(mod)
    finally:
        sys.path.remove(d)
    have = set(getattr(m, "NOT_ON_A_PORT", {}))
    want = set(port.spec.get("not_on_a_port", []))
    if have != want:
        return ["P1 %s: the portspec's not_on_a_port %s is not the suite's NOT_ON_A_PORT %s" % (port.name, sorted(want), sorted(have))]
    return []


def audit(port):
    if str(port.get("cpu", "")).lower() not in EIGHT_BIT:
        return [], "not run: cpu %s is not an 8-bit one" % port.get("cpu")
    files = [os.path.join(ROOT, "ports", "common", "engine", "src", f) for f in ("linp_engine.c", "linp_adapt_lite.c")] + [p for p in port.own_sources() if p.endswith(".c")]
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tests", "review", "lite", "hcs08_audit.py")] + files, capture_output=True, text=True)
    return [], (r.stdout.strip().splitlines() or ["(no output)"])[-1]


def suite(port):
    name = port.spec.get("suite")
    if not name:
        return ["the portspec names no suite"]
    r = subprocess.run([sys.executable, "-I", "-W", "error::ResourceWarning", "-m", "unittest", "discover", "-s", "tests", "-p", name + ".py"],
                       cwd=port.root, capture_output=True, text=True)
    tail = [l for l in r.stderr.strip().splitlines() if l.startswith(("Ran ", "OK", "FAILED"))]
    return ([] if r.returncode == 0 else ["the suite %s failed: %s" % (name, " ".join(tail))]), " ".join(tail)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("--spec")
    ap.add_argument("--no-suite", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        port = portspec.Port(a.port, spec=a.spec)
    except (OSError, KeyError) as exc:
        print("check_port: cannot read the port %s: %s" % (a.port, exc))
        return 2
    steps = [("manifest", lambda: (manifest.check(port), "")), ("layering", lambda: (layering.check(port), "")),
             ("irq-model", lambda: (irq_model.check(port), "")), ("board-hook", lambda: (board_hook.check(port), "")),
             ("counters", lambda: (counters.check(port), "presence mask 0x%05x" % counters.presence(port))),
             ("clock", lambda: (clock.check(port), "")), ("settings", lambda: (settings.check(port), "")),
             ("seam-link", lambda: (seam_link.check(port), "")), ("portspec", lambda: (suite_lists(port), "")), ("8-bit audit", lambda: audit(port))]
    if not a.no_suite:
        steps.append(("suite", lambda: suite(port)))
    out = {"port": port.name, "spec": os.path.relpath(port.spec_path, ROOT), "steps": []}
    bad = 0
    for name, fn in steps:
        t0 = time.time()
        try:
            problems, note = fn()
        except Exception as exc:                                                 # a check that cannot run is a failure of that check, not a crash of the tool
            problems, note = ["%s could not run: %s: %s" % (name, type(exc).__name__, str(exc)[:600])], ""
        warnings = [p for p in problems if p.startswith("warning:")]
        problems = [p for p in problems if not p.startswith("warning:")]
        out["steps"].append({"check": name, "result": "fail" if problems else "pass", "problems": problems, "warnings": warnings, "note": note,
                             "seconds": round(time.time() - t0, 1)})
        print("check_port %s: %-11s %s%s" % (port.name, name, "FAIL" if problems else ("pass, %d warning%s" % (len(warnings), "" if len(warnings) == 1 else "s") if warnings else "pass"),
                                             (" (%s)" % note) if note else ""))
        for p in (problems + warnings)[:30]:
            print("    " + p)
        bad |= bool(problems)
    out["result"] = "fail" if bad else "pass"
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=2)
            fh.write("\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
