# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Per-family counts of a lite mutation run (results.jsonl of tests/review/d2/mutate.py --target lite): python3 -I mut_summary.py WORK OUT_JSON"""
import json
import sys

sys.dont_write_bytecode = True


def main(work, out):
    done = {}
    with open(work + "/results.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                done[d["id"]] = d
    fams = {}
    for d in done.values():
        f = fams.setdefault(d["fam"], {"generated": 0, "KILLED": 0, "SURVIVED": 0, "DISCARDED": 0, "EQUIV_OBJ": 0, "killed_only_by_sanitizers": 0, "survivors": []})
        f["generated"] += 1
        f[d["verdict"]] += 1
        if d["verdict"] == "KILLED" and d.get("san"):
            f["killed_only_by_sanitizers"] += 1
        if d["verdict"] == "SURVIVED":
            f["survivors"].append(d["id"])
    for f in fams.values():
        n = f["KILLED"] + f["SURVIVED"]
        f["kill_rate"] = round(100.0 * f["KILLED"] / n, 1) if n else None
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"families": fams, "mutants": len(done)}, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
