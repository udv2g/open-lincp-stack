# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Which of this review's kill scenarios (kill_lc.inc) kill each mutant that survived the repository's lite bench: a survivor that a kill scenario kills
shares that scenario's gap (its RV-LC row); one that none kills is classified by hand in tests/review/lite/classify_lc.py.

    python3 -I tests/review/lite/kill_matrix.py MUTATION_WORK OUT_JSON [--jobs N]"""
import json
import multiprocessing
import os
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lc  # noqa: E402

NAMES = re.findall(r'^/\* ROW: \{ "(\w+)"', open(repro_lc.KILL, encoding="utf-8").read(), re.M)


def one(d):
    try:
        exe = repro_lc.build_kills(d, d["id"])
    except Exception as exc:  # noqa: BLE001
        return d["id"], {"error": str(exc)[:200]}
    out = {}
    for n in NAMES:
        ok, _ = repro_lc.run_kill(exe, n)
        if not ok:
            out[n] = "kills"
    return d["id"], out


def main(argv):
    work, out = argv[0], argv[1]
    jobs = int(argv[argv.index("--jobs") + 1]) if "--jobs" in argv else 6
    surv = []
    with open(os.path.join(work, "results.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                if d["verdict"] == "SURVIVED" and d["target"].startswith(("lite:", "litemodel:")):   # generated-table survivors are classified by hand
                    surv.append(d)
    with multiprocessing.get_context("fork").Pool(jobs) as p:
        res = dict(p.map(one, surv))
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    for k in sorted(res):
        print(k, " ".join(sorted(res[k])) or "-")


if __name__ == "__main__":
    main(sys.argv[1:])
