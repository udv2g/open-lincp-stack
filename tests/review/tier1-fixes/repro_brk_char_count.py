# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: the LPC55 seeded survivor R15 (linp_hal_flexcomm.c `+` -> `-` in `diagc[slot].brk_char = (linp_u16)(diagc[slot].brk_char + 1U);`).

brk_char is a diagnostic the port publishes (linp_fc_diag; INTEGRATION.md's bring-up step 3 tells the reader to watch it move). The one check of it,
the_break_character_policy_is_the_parts_reading, asks `brk_char >= 20`, which the mutant's counter (0 - 1 wraps to 65535 and counts down) passes. TR-04 adds
the scenario tr04_break_characters_counted_once_each: after 300 ms of the default schedule, each node's brk_char is at least 20 and at most the frames on the
bus (one break each). Runs the existing scenario and TR-04 on the unmutated port and on R15.
Usage: python3 -I tests/review/tier1-fixes/repro_brk_char_count.py    exit 0 when TR-04 passes unmutated and kills R15 (and the existing check does not)."""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FC = os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm")
sys.path.insert(0, FC)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import fc_build  # noqa: E402
from support import compilers, run  # noqa: E402

SITE = "diagc[slot].brk_char = (linp_u16)(diagc[slot].brk_char + 1U);"
TR04 = r'''
static int tr04_break_characters_counted_once_each(void)
{
    unsigned long frames;

    setup();
    start_normal();
    vb_run_for_us(MS(300));
    frames = vb_frame_count(0U);
    printf("  TR-04: brk_char responder %u commander %u, frames on the bus %lu\n", (unsigned)linp_fc_diag((linp_u8)HW1)->brk_char,
           (unsigned)linp_fc_diag((linp_u8)HW0)->brk_char, frames);
    CHECK(linp_fc_diag((linp_u8)HW1)->brk_char >= 20U);
    CHECK(linp_fc_diag((linp_u8)HW0)->brk_char >= 20U);
    CHECK((unsigned long)linp_fc_diag((linp_u8)HW1)->brk_char <= frames + 1UL);
    CHECK((unsigned long)linp_fc_diag((linp_u8)HW0)->brk_char <= frames + 1UL);
    return 0;
}

'''


def one(cc, d, mutate):
    port = os.path.join(d, "port")
    shutil.copytree(fc_build.PORT, port)
    p = os.path.join(port, "src", "linp_hal_flexcomm.c")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    assert s.count(SITE) == 1
    if mutate:
        s = s.replace(SITE, SITE.replace("+ 1U", "- 1U"))
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    with open(os.path.join(FC, "c", "port_bench_fc.c"), encoding="utf-8") as fh:
        src = fh.read()
    anchor = "static const scenario_t scenarios[] = {"
    src = src.replace(anchor, TR04 + anchor + '\n    { "tr04_break_characters_counted_once_each", tr04_break_characters_counted_once_each, 0U },')
    bench = os.path.join(d, "port_bench_fc.c")
    with open(bench, "w", encoding="utf-8") as fh:
        fh.write(src)
    bd = os.path.join(d, "b")
    os.mkdir(bd)
    exe = fc_build.build(cc, bd, os.path.join(ROOT, "tests", "fixtures", "bench_pair.toml"), bench, ["-I" + os.path.join(FC, "c")], port=port)
    res = {}
    for name in ("the_break_character_policy_is_the_parts_reading", "tr04_break_characters_counted_once_each"):
        r = run([exe, name], env=dict(os.environ, VB_FIRST_HEADER="processed"))
        res[name] = r.returncode == 0
        print("%-9s %-50s %s  %s" % ("R15" if mutate else "unmutated", name, "PASS" if res[name] else "FAIL",
                                       " | ".join(l.strip() for l in r.stdout.splitlines() if l.startswith("  "))[:150]))
    return res


cc = compilers()[0]
out = {}
for mutate in (False, True):
    d = tempfile.mkdtemp(prefix="t1r-r15-", dir=os.path.join(ROOT, "build"))
    try:
        out[mutate] = one(cc, d, mutate)
    finally:
        shutil.rmtree(d, ignore_errors=True)
ok = out[False]["tr04_break_characters_counted_once_each"] and not out[True]["tr04_break_characters_counted_once_each"]
print("TR-04 %s; the existing check %s R15" % ("kills R15" if ok else "does NOT separate", "passes" if out[True]["the_break_character_policy_is_the_parts_reading"] else "kills"))
sys.exit(0 if ok else 1)
