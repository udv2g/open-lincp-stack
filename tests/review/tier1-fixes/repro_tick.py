# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review of the Tier 1 fixes: the LPC55 tick catch-up (linp_hal_tick_ack).

Builds the LPC55 port's own scenario program (tests/ports/lpc55-flexcomm/c/port_bench_fc.c, this tree's) against a copy of
ports/lpc55-flexcomm/ whose linp_hal_flexcomm.c is taken from a given commit (REV, default HEAD), and runs:
  - the two scenarios added for the fix (past the bound: must come back one period later; within the bound: keeps its place);
  - TR-01, a scenario added here: after a 6.5-period hold-off, does the engine count the skipped periods as merged, as the
    fixed routine's comment says ("the periods it skipped are merged ticks as well")?

Usage: python3 -I tests/review/tier1-fixes/repro_tick.py [REV]
Exit 0 when the fix scenarios pass; TR-01's result is printed (it is a finding, not a gate): it fails while fewer than six of the six skipped periods are counted, and it
also checks that no merged tick is counted in the 200 ms after the re-anchored tick (none is: the re-anchor leaves no spurious count)."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FC = os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm")
sys.path.insert(0, FC)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fc_build  # noqa: E402
from support import compilers, run  # noqa: E402

TR01 = r'''
static int tr01_skipped_periods_are_counted_as_merged(void)
{
    unsigned long n04;
    unsigned long n07;
    uint32_t moved;
    linp_diag_t d0;
    linp_diag_t d1;

    setup();
    start_normal();
    d0 = diag(HW1);
    CHECK_EQ(tick_held_off_from_a_match(13U, &n04, &n07, &moved), 0);
    d1 = diag(HW1);
    printf("  TR-01: tick_merged %u -> %u, tick_lost %u -> %u (6.5 periods held off: 6 skipped)\n", (unsigned)d0.tick_merged, (unsigned)d1.tick_merged,
           (unsigned)d0.tick_lost, (unsigned)d1.tick_lost);
    vb_run_for_us(MS(200));
    d0 = diag(HW1);
    printf("  TR-01: 200 ms later tick_merged %u (no change expected: the tick is on its new grid)\n", (unsigned)d0.tick_merged);
    CHECK_EQ((unsigned long)d0.tick_merged, (unsigned long)d1.tick_merged);
    CHECK((unsigned long)d1.tick_merged >= 6UL);
    return 0;
}

'''


def main():
    rev = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    cc = compilers()[0]
    hal = subprocess.run(["git", "-C", ROOT, "show", "%s:ports/lpc55-flexcomm/src/linp_hal_flexcomm.c" % rev], capture_output=True, text=True, check=True).stdout
    d = tempfile.mkdtemp(prefix="t1r-tick-", dir=os.path.join(ROOT, "build"))
    try:
        port = os.path.join(d, "port")
        shutil.copytree(fc_build.PORT, port)
        with open(os.path.join(port, "src", "linp_hal_flexcomm.c"), "w", encoding="utf-8") as fh:
            fh.write(hal)
        with open(os.path.join(FC, "c", "port_bench_fc.c"), encoding="utf-8") as fh:
            src = fh.read()
        anchor = "static const scenario_t scenarios[] = {"
        assert src.count(anchor) == 1
        src = src.replace(anchor, TR01 + anchor + '\n    { "tr01_skipped_periods_are_counted_as_merged", tr01_skipped_periods_are_counted_as_merged, 0U },')
        bench = os.path.join(d, "port_bench_fc.c")
        with open(bench, "w", encoding="utf-8") as fh:
            fh.write(src)
        bd = os.path.join(d, "b")
        os.mkdir(bd)
        exe = fc_build.build(cc, bd, os.path.join(ROOT, "tests", "fixtures", "bench_pair.toml"), bench, ["-I" + os.path.join(FC, "c")], port=port)
        env = dict(os.environ, VB_FIRST_HEADER="processed")
        rc = 0
        for name in ("a_tick_held_off_past_the_catch_up_bound_comes_back_one_period_later", "a_tick_held_off_within_the_catch_up_bound_keeps_its_place",
                     "a_held_off_tick_is_counted_and_the_rate_comes_back", "tr01_skipped_periods_are_counted_as_merged"):
            r = run([exe, name], env=env)
            print("%-75s %s" % (name, "PASS" if r.returncode == 0 else "FAIL"))
            for line in r.stdout.splitlines():
                if line.startswith("  "):
                    print("    " + line.strip())
            if r.returncode != 0 and not name.startswith("tr01"):
                rc = 1
        print("rev %s: fix scenarios %s" % (rev, "pass" if rc == 0 else "FAIL"))
        return rc
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
