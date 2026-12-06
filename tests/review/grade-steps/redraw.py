# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Re-draw a port's seeded operator family from its recorded seed, with the port's own runner, and compare it with the catalogue (read-only: nothing is written
into the tree but the runner's scratch copies under its build/ folder).

    python3 -I tests/review/grade-steps/redraw.py s08pa <tree>    exit 1 if family R of tests/ports/s08pa-sci/mutants.toml is not what the seed draws
    python3 -I tests/review/grade-steps/redraw.py g96 <tree>      the same for tests/ports/s12-sci/mutants-lite.toml
"""
import contextlib
import importlib.util
import io
import os
import sys
import tomllib


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(path))
    spec.loader.exec_module(mod)
    return mod


def s08pa(tree):
    run = load(os.path.join(tree, "tests/ports/s08pa-sci/run_mutants.py"), "s08_run_mutants")
    cat = run.load()
    stats, chosen = run.draw(os.path.join(tree, "build", "review-redraw"), 4)
    want = [(s["file"], s["line"], s["old"], s["new"]) for s in chosen]
    have = [(m["file"], m["line"], m["old"], m["new"]) for m in cat["mutant"] if m["family"] == "R"]
    print("s08pa: population %s; seed %d; drawn %d, catalogue %d" % (stats, cat["meta"]["seed"], len(want), len(have)))
    return want, have


def g96(tree):
    run = load(os.path.join(tree, "tests/ports/s12-sci/sci_lite_mutants.py"), "g96_lite_mutants")
    cat = run.load()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run.draw(cat["draw"]["seed"], cat["draw"]["n"])
    drawn = tomllib.loads("\n".join(l for l in buf.getvalue().split("\n") if not l.startswith("# ")))
    head = [l for l in buf.getvalue().split("\n") if l.startswith("# ")]
    want = [(e["file"], e["line"], e["old"], e["new"]) for m in drawn["mutant"] for e in m["edit"]]
    have = [(e["file"], e["line"], e["old"], e["new"]) for m in cat["mutant"] if m["family"] == "operator" for e in m["edit"]]
    print("g96: %s; seed %d; drawn %d, catalogue %d" % (head[0] if head else "", cat["draw"]["seed"], len(want), len(have)))
    return want, have


def main(argv):
    want, have = {"s08pa": s08pa, "g96": g96}[argv[0]](os.path.abspath(argv[1]))
    if want == have:
        print("the catalogue's seeded family is exactly the seed's draw")
        return 0
    for k, (w, h) in enumerate(zip(want + [None] * len(have), have + [None] * len(want))):
        if w != h:
            print("R%02d: seed draws %r, catalogue has %r" % (k + 1, w, h))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
