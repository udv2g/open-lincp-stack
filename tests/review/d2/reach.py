#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Which lines of the core does the bench execute? (used to tell 'survived because the line is never run' from 'run but not observed')

    python3 -I tests/review/d2/reach.py --work DIR --out reach.json

Builds the three bench programs of the suite with --coverage (tests/test_bench.py build()), runs every scenario of each under both
first-header modes plus the parameter sweeps, runs gcov, and writes {core file: {"executed": [lines], "unexecuted": [lines]}} for the
core files that are compiled in this profile (lowlevel/lin.c, coreapi/*.c). Line numbers are those of the build copy (patches applied).
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for _p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402

FILES = ["lowlevel/lin.c", "coreapi/lin_common_proto.c", "coreapi/lin_common_api.c", "coreapi/lin_lin21_proto.c", "coreapi/lin_j2602_proto.c"]
MODES = tuple(getattr(tb, "FIRST_HEADER_MODES", ("lost",)))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "lin-d2-cov"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    cc = support.compilers()[0]
    merged = {f: {} for f in FILES}
    for name, toml, src in (("pair", "bench_pair.toml", "bench_pair.c"), ("dualcmd", "bench_dualcmd.toml", "bench_dualcmd.c"), ("dualresp", "bench_dualresp.toml", "bench_dualresp.c")):
        d = os.path.join(args.work, name)
        os.makedirs(d, exist_ok=True)
        exe = tb.build(cc, d, os.path.join(support.FIXTURES, toml), src, ["--coverage"])
        env = dict(os.environ)
        rows = [line.split() for line in subprocess.run([exe, "list"], capture_output=True, text=True).stdout.splitlines() if line.strip()]
        for scen, *flags in rows:
            for mode in MODES:
                e = dict(env, VB_FIRST_HEADER=mode)
                if "args" in flags:
                    if scen == "timeout_phase":
                        for p, sp in ((0, 0), (250, 4), (499, 8), (100, 8)):
                            subprocess.run([exe, scen, str(p), str(sp)], env=e, capture_output=True, cwd=d)
                    elif scen == "wake_pulse_thresholds":
                        for n in (100, 150, 250, 5000, 6000):
                            subprocess.run([exe, scen, str(n)], env=e, capture_output=True, cwd=d)
                else:
                    subprocess.run([exe, scen], env=e, capture_output=True, cwd=d)
        for rel in FILES:
            base = os.path.basename(rel)
            r = subprocess.run(["gcov", "-o", d, base + ".o"], capture_output=True, text=True, cwd=d)
            gc = os.path.join(d, base + ".gcov")
            if not os.path.exists(gc):
                continue
            with open(gc, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = re.match(r"\s*([^:]+):\s*(\d+):", line)
                    if not m or int(m.group(2)) == 0:
                        continue
                    cnt, ln = m.group(1).strip(), int(m.group(2))
                    if cnt == "-":
                        continue
                    n = 0 if cnt.startswith("#") or cnt.startswith("=") else int(cnt.rstrip("*"))
                    merged[rel][ln] = merged[rel].get(ln, 0) + n
    out = {rel: {"executed": sorted(l for l, c in m.items() if c > 0), "unexecuted": sorted(l for l, c in m.items() if c == 0)} for rel, m in merged.items()}
    for rel, v in out.items():
        tot = len(v["executed"]) + len(v["unexecuted"])
        print("%-34s %4d of %4d executable lines executed (%.0f%%)" % (rel, len(v["executed"]), tot, 100.0 * len(v["executed"]) / tot if tot else 0))
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(out, fh)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
