#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-R10-01 (NIT, generator, LP-11.12): with const_tables = true the generated lin_cfg.c passes the const identifier list and the const driver configuration to the core through two
explicit casts that drop const (`(l_u8 *)s_lin_ids_LIx`, `(lin_user_config_t *)&s_lin_user_config_LIx`). Under -Wall -Wextra -Wconversion -Wsign-conversion -Wshadow -pedantic -Wundef there is no message
from gen/ (the generator's claim holds), but gcc and clang with -Wcast-qual report both casts for every const interface. The safety is LP-11.12's statement that nothing writes through them; no static
check says so and the bench's driver model is the only run-time one. Exits 1 while -Wcast-qual draws a message from gen/ (a one-line comment at the cast naming LP-11.12, and a cast-qual suppression the
generated file documents, would close it); 3 if no compiler is found. Wider harness: tests/review/r10/const_strict_flags.py."""
import os
import re
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    sys.path.insert(0, p)
import support  # noqa: E402

ccs = support.compilers()
if not ccs:
    print("no C compiler found")
    sys.exit(3)
toml = open(os.path.join(support.FIXTURES, "bench_pair.toml"), encoding="utf-8").read()
toml = re.sub(r"(?m)^(\[interface\.LI\d\].*)$", lambda m: m.group(1) + "\nconst_tables = true", toml)
base = ["-std=c99", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Wsign-conversion", "-Wshadow", "-Wundef", "-c", "-O1"]
found = 0
with support.TempDir() as d:
    gen = os.path.join(d, "gen")
    support.generate_into(support.BUS_LDF, support.write(d, "c.toml", toml), gen)
    core = support.core_copy(os.path.join(d, "core"))
    incs = ["-I" + gen, "-I" + support.STUBS] + ["-I" + os.path.join(core, s) for s in ("include", "coreapi", "transport", "diagnostic", "lowlevel")]
    for cc in ccs:
        for extra, label in (([], "the stricter set without -Wcast-qual"), (["-Wcast-qual"], "with -Wcast-qual")):
            r = support.run([cc] + base + extra + incs + ["-o", os.path.join(d, "x.o"), os.path.join(gen, "lin_cfg.c")])
            n = len([l for l in r.stderr.splitlines() if re.search(r"(warning|error):", l) and (os.sep + "gen" + os.sep) in l.split(":")[0]])
            print("%-6s %-40s messages from gen/: %d" % (os.path.basename(cc), label, n))
            if extra:
                found += n
if found:
    print("DEFECT PRESENT: %d -Wcast-qual messages from the generated file (deliberate casts that drop const, LP-11.12)" % found)
    sys.exit(1)
print("fixed")
sys.exit(0)
