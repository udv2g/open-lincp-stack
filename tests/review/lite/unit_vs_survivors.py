# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""For each core mutant (target lite:) that survived the lite bench, does the implementer's unit test (tests/lite/core_unit.c against its mock port, built as
tests/test_lite.py builds it, with sanitizers) kill it? Information for the classification only: the review's oracle is the bench.

    python3 -I tests/review/lite/unit_vs_survivors.py MUTATION_WORK OUT_JSON"""
import json
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (os.path.join(os.path.dirname(HERE), "d2"), os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import support  # noqa: E402
import mutate as mt  # noqa: E402

LT = os.path.join(ROOT, "tests", "lite")
MINI = os.path.join(LT, "fixtures", "mini")


def unit(lite_dir, d):
    exe = os.path.join(d, "unit")
    cc = mt.CC
    r = subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-O1"] + support.sanitizer_flags(cc) + ["-I" + os.path.join(lite_dir, "include"), "-I" + MINI,
                        os.path.join(LT, "core_unit.c"), os.path.join(lite_dir, "src", "lite_core.c"), os.path.join(MINI, "lite_cfg.c"), "-o", exe], capture_output=True, text=True)
    if r.returncode != 0:
        return "build failed"
    r = subprocess.run([exe], capture_output=True, text=True, timeout=120, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    return "pass" if (r.returncode == 0 and "core_unit: ok" in r.stdout) else "fail"


def main(work, out):
    done = {}
    with open(os.path.join(work, "results.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                done[d["id"]] = d
    tmp = os.path.join(work, "unit")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    res = {"baseline": unit(os.path.join(ROOT, "lite"), tmp)}
    for mid, d in sorted(done.items()):
        if d["verdict"] != "SURVIVED" or not d["target"].startswith("lite:"):
            continue
        md = os.path.join(tmp, mid)
        shutil.copytree(os.path.join(ROOT, "lite"), os.path.join(md, "lite"))
        mt.apply_text(os.path.join(md, "lite", d["target"][5:]), d["old"], d["new"], d["nth"])
        res[mid] = "killed by core_unit" if unit(os.path.join(md, "lite"), md) == "fail" else "survives core_unit"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    print(json.dumps(res, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
