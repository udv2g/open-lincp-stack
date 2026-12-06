# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Judge mutants of the S12 SCI lite catalogue by running them with the port's own runner (tests/ports/s12-sci/sci_lite_mutants.py), for the grade-steps review.

    python3 -I tests/review/grade-steps/g96_judge.py r24 <tree>
        R24 (lite_port_ignore's `!=` to `==`): the shared rules test, with one more check (an ignore the engine takes returns 0, as lite_seam.h says every
        operation does on success; tests/review/grade-steps/c/lite_two_rules.c), on the control and on R24. Exit 1 while the check passes on the control and
        fails on R24: the mutant changes the seam's result, so it is not equivalent at the seam (only for the one caller, which discards the value).

    python3 -I tests/review/grade-steps/g96_judge.py rules <tree> ID [ID ...]
        The same rules test with the review's checks (also: init refuses an interface the build lacks, an SCI it lacks and a rate other than 19200 bit/s,
        each on its own) on the control and on the named mutants, from the catalogue or from g96_discard_variants.toml (R12v, H07v). Prints each result.

    python3 -I tests/review/grade-steps/g96_judge.py discards <tree> [--jobs 1] [--out F] [ID ...]
        The catalogue's mutants that its run discards for a warning, made to build without changing what they do (g96_discard_variants.toml beside this file:
        the operator mutants with the parentheses C's precedence already gives, H07 with its unused parameter voided), each judged by the runner's own judge()
        (the build gate, tier 1, tier 2). Prints the verdicts; the out file holds them.
"""
import importlib.util
import json
import os
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))


def runner(tree):
    path = os.path.join(tree, "tests/ports/s12-sci/sci_lite_mutants.py")
    spec = importlib.util.spec_from_file_location("sci_lite_mutants", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def r24(tree):
    return rules(tree, ["R24"], want=("R24",))


def rules(tree, ids, want=()):
    run = runner(tree)
    import tempfile
    import lite_two
    import shutil
    mirror = os.path.join(run.WORK, "review-rules-c")             # the suite's folder of the rules test (its own headers), with the review's copy of the test
    shutil.rmtree(mirror, True)
    shutil.copytree(lite_two.LITE_C, mirror)
    shutil.copy(os.path.join(HERE, "c", "lite_two_rules.c"), os.path.join(mirror, "lite_two_rules.c"))
    lite_two.LITE_C = mirror
    cat = {m["id"]: m for m in run.load()["mutant"]}
    with open(os.path.join(HERE, "g96_discard_variants.toml"), "rb") as fh:
        cat.update({m["id"]: m for m in tomllib.load(fh)["mutant"]})
    out = {}
    for mid in ["control"] + list(ids):
        os.makedirs(run.WORK, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=run.WORK) as d:
            src = run.scratch(d)
            if mid != "control":
                run.apply(src, cat[mid])
            res = run.run_tests(src, [("rules", "test_rules")])
        out[mid] = res[0]
        print("%-8s rules test with the review's check: %s %s" % (mid, "FAILS" if res[0][2] else "passes", res[0][3][:200]))
    return 1 if (not out["control"][2] and all(out[w][2] for w in want)) else 0


def discards(tree, jobs, out, only=()):
    run = runner(tree)
    with open(os.path.join(HERE, "g96_discard_variants.toml"), "rb") as fh:
        variants = tomllib.load(fh)["mutant"]
    if only:
        variants = [m for m in variants if m["id"] in only]
    for m in variants:
        if "edit" not in m:
            raise SystemExit("%s: no edit" % m["id"])

    def one(m):
        v = run.judge(m)
        v["of"] = m["of"]
        v["what"] = m["what"]
        print("%-8s (of %s) %-16s %s" % (m["id"], m["of"], v["verdict"], v.get("by", v.get("why", ""))[:160]), flush=True)
        return v
    if jobs != 1:
        raise SystemExit("--jobs must be 1: the runner's judge() swaps module globals (sci_lite_tests.LITE_SRC), so two judges in one process race")
    res = [one(m) for m in variants]
    if out:
        with open(out, "w") as fh:
            json.dump(res, fh, indent=1)
    return 0


def main(argv):
    tree = os.path.abspath(argv[1])
    runner(tree)                                                 # the runner puts the suite's folders on sys.path in its own order
    if argv[0] == "r24":
        return r24(tree)
    if argv[0] == "rules":
        return rules(tree, argv[2:], want=tuple(argv[2:]))
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    ids = [a for i, a in enumerate(argv[2:], 2) if not a.startswith("--") and argv[i - 1] not in ("--jobs", "--out")]
    return discards(tree, int(opt("--jobs", "1")), opt("--out", None), ids)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
