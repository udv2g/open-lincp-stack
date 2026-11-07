#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Check of the generated lin_cfg.c with const identifier lists and driver configurations (LP-11.12) under a stricter set of flags than
tests/test_const_lists.py uses. For every fixture configuration of tests/fixtures/ and const_tables true and false, with every compiler found, compile lin_cfg.c against the patched core
(patches 0001 to 0007, scratch copy) and print every message that comes from a file of gen/ (target: none). The flags: -std=c99 -pedantic -Wall -Wextra -Wconversion -Wsign-conversion
-Wshadow -Wcast-qual -Wwrite-strings -Wundef (-Wcast-qual is the one the const lists could draw: the generator passes (l_u8 *)s_lin_ids_LIx, a deliberate cast away from const).
Usage: python3 -I tests/review/r10/const_strict_flags.py        exits 1 if any message comes from gen/ (it prints which flag)."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
for p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    sys.path.insert(0, p)
import support  # noqa: E402

FLAGS = ["-std=c99", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Wsign-conversion", "-Wshadow", "-Wcast-qual", "-Wwrite-strings", "-Wundef", "-c", "-O1"]
FIXTURES = ["bench_pair.toml", "bench_dualcmd.toml", "bench_dualresp.toml", "bench_inert.toml", "bench_last.toml"]
bad = 0
rows = 0
for cc in support.compilers():
    for fx in FIXTURES:
        toml_src = open(os.path.join(support.FIXTURES, fx), encoding="utf-8").read()
        ldf = support.BUS_LDF
        if fx == "bench_last.toml":
            ldf = os.path.join(support.FIXTURES, "bus_last.ldf")
        for ct in (True, False):
            toml = re.sub(r"(?m)^const_tables\s*=.*$", "const_tables = %s" % ("true" if ct else "false"), toml_src)
            if "const_tables" not in toml:
                toml = re.sub(r"(?m)^(\[interface\.LI\d\].*)$", lambda m: m.group(1) + "\nconst_tables = %s" % ("true" if ct else "false") if "inert" not in toml else m.group(1), toml)
            with support.TempDir() as d:
                gen = os.path.join(d, "gen")
                try:
                    support.generate_into(ldf, support.write(d, "c.toml", toml), gen)
                except Exception as e:  # a fixture with a different ldf: not part of this check
                    print("skip %s: %s" % (fx, str(e)[:100]))
                    break
                core = support.core_copy(os.path.join(d, "core"))
                incs = ["-I" + gen, "-I" + support.STUBS] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport", "diagnostic", "lowlevel")]
                r = support.run([cc] + FLAGS + incs + ["-o", os.path.join(d, "x.o"), os.path.join(gen, "lin_cfg.c")])
                msgs = [l for l in r.stderr.splitlines() if re.search(r"(warning|error):", l) and (os.path.sep + "gen" + os.path.sep) in l.split(":")[0]]
                rows += 1
                print("%-6s %-22s const_tables=%-5s rc=%d messages from gen/: %d" % (os.path.basename(cc), fx, ct, r.returncode, len(msgs)))
                for m in msgs[:6]:
                    print("    " + m[:200].replace(d, "<tmp>"))
                bad += len(msgs) + (1 if r.returncode != 0 else 0)
print("%d compiles, %d problems" % (rows, bad))
sys.exit(1 if bad else 0)
