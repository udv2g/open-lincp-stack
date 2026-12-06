# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Judge the S08PA catalogue's "equivalent" survivors by running them, not by reading (the grade-steps review).

For the control and each named mutant, in a scratch copy of the tree (the port runner's own copy, under <tree>/build/):
  1. objects: every unit of ports/s08pa-sci/src compiled (-c, the runner's strict flags) in the four tier-1 builds; "same" when every object is byte-equal to the
     control's (the mutant changes no instruction of the port in that build).
  2. the observable SCI: the model's s08m_run is given a trace that writes SCIx_S2 and SCIx_C2 of each SCI, with the model time, whenever model time is about to pass
     and either differs from the last line. The port's code runs in zero model time, so a write that a later write of the same pass undoes never reaches the
     trace; a difference that lasts until the model next advances does. Every case of c/port_tests.c, in the four builds, is traced; "same" when every case's
     trace equals the control's.
A mutant whose objects differ but whose traces are all the control's is equivalent on the model: no register state it leaves is ever seen by the SCI or the
bus. A trace difference is printed with the case and the first differing line.

    python3 -I tests/review/grade-steps/s08_equivalence.py <tree> ID [ID ...]      exit 1 if any named mutant leaves a different trace
    S08_REVIEW_S2_IGNORE=0x04 python3 -I ... <tree> R-05                       the same with those S2 bits masked out of both traces (R-05: BRK13 only)
"""
import filecmp
import importlib.util
import os
import shutil
import subprocess
import sys
import tomllib

TRACE = r'''
#include <stdio.h>
#include <stdlib.h>
static void review_trace(void)
{
    static FILE *f;
    static int opened;
    static unsigned last[S08M_NSCI][2];
    static int have;
    unsigned i;
    if (!opened)
    {
        const char *p = getenv("S08_REVIEW_TRACE");
        opened = 1;
        f = p ? fopen(p, "w") : 0;
    }
    if (!f)
    {
        return;
    }
    for (i = 0U; i < S08M_NSCI; i++)
    {
        if (!have || (m.sci[i].s2 != last[i][0]) || (m.sci[i].c2 != last[i][1]))
        {
            fprintf(f, "%llu sci%u S2=%02X C2=%02X\n", (unsigned long long)m.now, i, m.sci[i].s2 & 0xFFU, m.sci[i].c2 & 0xFFU);
            last[i][0] = m.sci[i].s2;
            last[i][1] = m.sci[i].c2;
        }
    }
    have = 1;
    fflush(f);
}

void s08m_run(unsigned long cycles)
{
    review_trace();
'''


def runner(tree):
    spec = importlib.util.spec_from_file_location("s08_runner_eq", os.path.join(tree, "tests/ports/s08pa-sci/run_mutants.py"))
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    run.ROOT = tree
    return run


def prepare(run, tree, m):
    d = os.path.join(tree, "build", "eq-" + (m["id"] if m else "control"))
    shutil.rmtree(d, True)
    run.copy_small(d)
    if m:
        run.apply(d, m)
    model = os.path.join(d, run.REL_TESTS, "sim", "s08pa_model.c")
    with open(model, encoding="utf-8") as fh:
        text = fh.read()
    head = "void s08m_run(unsigned long cycles)\n{\n"
    assert text.count(head) == 1, "the model's s08m_run is not where the trace expects it"
    with open(model, "w", encoding="utf-8") as fh:
        fh.write(text.replace(head, TRACE))
    return d


def objects(run, d):
    out = {}
    src = os.path.join(d, "ports/s08pa-sci/src")
    incs = ["ports/s08pa-sci/include", "ports/common/engine/include", "ports/common/engine/src", run.REL_TESTS + "/sim", "lite/include"]
    for k, (hz, sci, extra) in enumerate(run.VARIANTS):
        for n in sorted(os.listdir(src)):
            if not n.endswith(".c"):
                continue
            o = os.path.join(d, "obj%d-%s.o" % (k, n))
            r = subprocess.run([run.cc()] + run.STRICT + ["-DLINP_TARGET_HOST=1", "-DLINP_BUS_HZ=" + hz, "-DLINP_S08PA_SCI=" + sci] + list(extra) +
                               ["-I" + os.path.join(d, i) for i in incs] + ["-c", os.path.join(src, n), "-o", o], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(r.stderr[-500:])
            out[(k, n)] = o
    return out


def mask(text):
    ign = int(os.environ.get("S08_REVIEW_S2_IGNORE", "0"), 0)
    if not ign:
        return text
    import re
    lines, last = [], {}
    for line in text.split("\n"):
        m = re.match(r"(\d+) (sci\d) S2=([0-9A-F]{2}) C2=([0-9A-F]{2})$", line)
        if not m:
            continue
        v = (int(m.group(3), 16) & ~ign, m.group(4))
        if last.get(m.group(2)) != v:                                   # a line that differed only in the masked bits is no change
            lines.append("%s %s S2=%02X C2=%s" % (m.group(1), m.group(2), v[0], v[1]))
            last[m.group(2)] = v
    return "\n".join(lines)


def traces(run, d):
    out = {}
    for k, (hz, sci, extra) in enumerate(run.VARIANTS):
        exe = os.path.join(d, "pt%d" % k)
        r = run.build_variant(d, hz, sci, extra, exe)
        if r.returncode != 0:
            raise RuntimeError(r.stderr[-500:])
        for c in subprocess.run([exe, "list"], capture_output=True, text=True).stdout.split():
            f = os.path.join(d, "tr%d-%s.txt" % (k, c))
            env = dict(os.environ, S08_REVIEW_TRACE=f)
            r = subprocess.run([exe, c], capture_output=True, text=True, env=env, timeout=120)
            text = ""
            if os.path.exists(f):                                       # a case that never lets model time pass leaves no trace
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
            out[(k, c)] = (r.stdout.strip(), mask(text).split("\n"))
    return out


def main(argv):
    tree = os.path.abspath(argv[0])
    run = runner(tree)
    with open(os.path.join(tree, "tests/ports/s08pa-sci/mutants.toml"), "rb") as fh:
        cat = {m["id"]: m for m in tomllib.load(fh)["mutant"]}
    cd = prepare(run, tree, None)
    co, ct = objects(run, cd), traces(run, cd)
    assert all(v[0].startswith("PASS") for v in ct.values()), "the traced control fails a case"
    print("control: %d objects, %d traced case runs, every case passes" % (len(co), len(ct)))
    bad = 0
    for mid in argv[1:]:
        d = prepare(run, tree, cat[mid])
        mo, mt = objects(run, d), traces(run, d)
        same_obj = all(filecmp.cmp(co[k], mo[k], shallow=False) for k in co)
        diffs = []
        for k in ct:
            if ct[k][1] != mt[k][1]:
                a, b = ct[k][1], mt[k][1]
                i = next(j for j in range(max(len(a), len(b))) if (a[j] if j < len(a) else None) != (b[j] if j < len(b) else None))
                diffs.append("%s/%s line %d: control %r, mutant %r" % (run.VARIANTS[k[0]][0] + "/SCI" + run.VARIANTS[k[0]][1], k[1], i + 1,
                                                                         a[i] if i < len(a) else None, b[i] if i < len(b) else None))
        print("%s: objects %s; traces %s" % (mid, "SAME as the control" if same_obj else "differ",
                                             "SAME as the control in all %d case runs" % len(ct) if not diffs else "DIFFER in %d of %d case runs" % (len(diffs), len(ct))))
        for x in diffs[:6]:
            print("    " + x)
        bad += 1 if diffs else 0
        shutil.rmtree(d, True)
    shutil.rmtree(cd, True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
