# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Tier 1 of the S08PA mutation runner (every case of c/port_tests.c in its four builds) on a given tree, for the control and the named mutants of a catalogue.
Prints, per mutant, the failing 'build:case' list. Used to show a case fails on its mutant at one commit and not at its parent.

    python3 -I tests/review/grade-steps/s08_tier1.py <tree> <catalogue.toml> <runner.py> ID [ID ...]
"""
import importlib.util
import json
import os
import shutil
import sys
import tomllib


def main(argv):
    tree, cat, runner = (os.path.abspath(x) for x in argv[:3])
    spec = importlib.util.spec_from_file_location("s08_runner", runner)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    run.ROOT = tree
    with open(cat, "rb") as fh:
        muts = {m["id"]: m for m in tomllib.load(fh)["mutant"]}
    out = {}
    for mid in ["control"] + argv[3:]:
        d = os.path.join(tree, "build", "t1-" + mid)
        shutil.rmtree(d, True)
        run.copy_small(d)
        if mid != "control":
            run.apply(d, muts[mid])
        bf, fails = run.tier1(d)
        shutil.rmtree(d, True)
        out[mid] = {"build_failed": bf, "fails": fails}
        print("%-8s %s" % (mid, "BUILD FAILS " + str(fails) if bf else (", ".join(fails) or "no case fails")), flush=True)
    return out


if __name__ == "__main__":
    json.dump(main(sys.argv[1:]), sys.stdout if False else open(os.devnull, "w"))
