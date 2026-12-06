# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C-05 of the S08PA catalogue (a break flag in sleep only cleared, not taken): is the clause live code? A probe case, added to a scratch copy of
c/port_tests.c, puts the node to sleep and sets LBKDIF with the model's s08m_rx_force_lbkdif (the RM's other reading of A3: the flag at 10 bit times with
LBKDE 0), with the line idle. On the control the flag is taken (a wake-up); on C-05 it is only cleared. This shows C-05 is not an equivalent mutant; it does not
show the flag can come in sleep before the node has woken on the break's edge or framing error: on the model it cannot (the S2/C2 traces of every case are the
control's, s08_equivalence.py), so whether it can on a part is a bench question.

    python3 -I tests/review/grade-steps/s08_c05_probe.py <tree>     prints the probe's result on the control and on C-05 in the four builds
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tomllib

PROBE = r'''
static int t_review_flag_in_sleep(void)
{
    fresh();
    CHECK(init_port() == 0U);
    CHECK(lite_port_sleep(0U) == 0U);
    idle_bits(12U);
    s08m_rx_force_lbkdif(SCI);
    idle_bits(12U);
    s08h_run(TICK + 10UL);
    CHECKV(count(LITE_EV_WAKEUP) == 1U, "wake-ups %u", count(LITE_EV_WAKEUP));
    CHECKV(BLOCK->mode != LINP_M_SLEEP, "mode %u", (unsigned)BLOCK->mode);
    return 0;
}

static const case_t cases[] = {
    { "review_flag_in_sleep", t_review_flag_in_sleep },'''


def main(argv):
    tree = os.path.abspath(argv[0])
    spec = importlib.util.spec_from_file_location("s08_runner_c05", os.path.join(tree, "tests/ports/s08pa-sci/run_mutants.py"))
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    run.ROOT = tree
    with open(os.path.join(tree, "tests/ports/s08pa-sci/mutants.toml"), "rb") as fh:
        c05 = next(m for m in tomllib.load(fh)["mutant"] if m["id"] == "C-05")
    res = {}
    for mid in ("control", "C-05"):
        d = os.path.join(tree, "build", "c05-" + mid)
        shutil.rmtree(d, True)
        run.copy_small(d)
        if mid != "control":
            run.apply(d, c05)
        pt = os.path.join(d, run.REL_TESTS, "c", "port_tests.c")
        with open(pt, encoding="utf-8") as fh:
            text = fh.read()
        assert text.count("static const case_t cases[] = {") == 1
        with open(pt, "w", encoding="utf-8") as fh:
            fh.write(text.replace("static const case_t cases[] = {", PROBE))
        out = []
        for k, (hz, sci, extra) in enumerate(run.VARIANTS):
            exe = os.path.join(d, "pt%d" % k)
            r = run.build_variant(d, hz, sci, extra, exe)
            if r.returncode != 0:
                raise SystemExit(r.stderr[-800:])
            r = subprocess.run([exe, "review_flag_in_sleep"], capture_output=True, text=True, timeout=120)
            out.append("%s/SCI%s: %s" % (hz, sci, (r.stdout.strip().splitlines() or ["?"])[-1][:120]))
        shutil.rmtree(d, True)
        res[mid] = out
        print("%-8s %s" % (mid, " | ".join(out)))
    ok = all(x.split(": ", 1)[1].startswith("PASS") for x in res["control"]) and not any(x.split(": ", 1)[1].startswith("PASS") for x in res["C-05"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
