# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""What the lite build's two-commander classes (tests/ports/s12-sci/sci_lite_tests.py) see of the state the two interfaces share: the shared lite adapter's binding
table (ports/common/engine/src/linp_adapt_lite.c with LINP_LITE_INTERFACES 2), its one tick, its per-interface event routing, and the tick timer. Each mutant breaks
one of them in a scratch copy of ports/s12-sci/lite/src, into which the shared adapter is copied beside the build's wrapper (the wrapper's quoted #include finds the
copy first); the suite's classes are then run on the copy (the suite's LITE_SRC is pointed at it). A mutant the classes do not kill is printed as SURVIVED.

    python3 -I tests/review/s12-sci-lite/seam_mutants.py [--all] [NAME ...]    (--all: every two- and one-commander class, scenarios and sweeps)

Scratch copies go under build/review-s12-sci-lite/ of this checkout; the real tree is never edited."""
import io
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _p in (os.path.join(ROOT, "tests", "ports", "s12-sci"), os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sci_lite_tests as T  # noqa: E402

WORK = os.path.join(ROOT, "build", "review-s12-sci-lite")
ADAPTER_SRC = os.path.join(ROOT, "ports", "common", "engine", "src", "linp_adapt_lite.c")
A = "linp_adapt_lite.c"                 # the copy of the shared adapter, beside the wrapper
W = "linp_adapt_lite_s12l.c"            # the lite build's wrapper of it
HAL = "linp_hal_s12l.c"
DUAL = ("LiteTwoCommandersOnThePort", "LiteTwoCommandersOnThePortTimTick")
TICK = DUAL + ("LiteCommanderOnThePortTimTick",)

# (name, what it breaks, [(file, old, new)], the classes that should kill it)
MUTANTS = [
    ("timeout_before_activity", "the core's timeout service runs before the interfaces' activity events in the tick (lite-core section 5 orders them)",
     [(A, "void linp_adapt_lite_tick(void)\n{\n    l_u8 i;\n", "void linp_adapt_lite_tick(void)\n{\n    l_u8 i;\n    lite_timeout_tick();\n"),
      (A, "            linp_lite_tick_ifc(i, p);\n        }\n    }\n    lite_timeout_tick();\n", "            linp_lite_tick_ifc(i, p);\n        }\n    }\n")], DUAL),
    ("ifc1_tick_missing", "the tick serves interface 0's activity only (interface 1 never gets its activity event)",
     [(A, "    for (i = 0U; i < LINP_LITE_NIFC; i++)\n    {\n        p = linp_lite_p_of(i);", "    for (i = 0U; i < 1U; i++)\n    {\n        p = linp_lite_p_of(i);")], DUAL),
    ("events_under_ifc0", "every engine event goes up under interface 0 (interface 1's events reach interface 0)",
     [(A, "    lite_event(ifc, ev, id, n, data);", "    lite_event(0U, ev, id, n, data);")], DUAL),
    ("ifc_of_first_only", "a block bound to interface 1 is never found (events of interface 1 dropped)",
     [(A, "    for (i = 0U; i < LINP_LITE_NIFC; i++)\n    {\n        if (linp_lite_bound[i]", "    for (i = 0U; i < 1U; i++)\n    {\n        if (linp_lite_bound[i]")], DUAL),
    ("ops_to_other_ifc", "an operation goes to the other interface's block",
     [(A, "    return linp_lite_blk((linp_u8)(linp_lite_bound[ifc] - 1U));", "    return linp_lite_blk((linp_u8)(linp_lite_bound[1U - ifc] - 1U));")], DUAL),
    ("second_bind_allowed", "an SCI already bound to the other interface is not refused at init",
     [(A, "        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)) || ", "        ")], DUAL),
    ("rebind_to_another_sci", "an interface already bound to one SCI is not refused an init that names another (LITE.md section 3 says it is)",
     [(A, " ||\n        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)) || ((linp_lite_bound[ifc] != 0U) && (linp_lite_bound[ifc] != (linp_u8)(hw + 1U))))",
       " ||\n        (linp_lite_bound[1U - ifc] == (linp_u8)(hw + 1U)))")], DUAL),
    ("deinit_keeps_binding", "a deinit leaves the interface bound (its SCI stays refused to the other interface)",
     [(A, "    linp_engine_op(p, LINP_OP_DEINIT, 0U, 0U, 0);\n    linp_lite_bound[ifc] = 0U;\n", "    linp_engine_op(p, LINP_OP_DEINIT, 0U, 0U, 0);\n")], DUAL),
    ("tick_start_ram_flag", "the tick is started once, by a RAM flag (the form the TIM-tick class is said to kill)",
     [(W, "#define LINP_LITE_TICK_START() linp_hal_tick_start(0U)",
       "#define LINP_LITE_TICK_START() do { static linp_u8 st_; if (st_ == 0U) { st_ = 1U; linp_hal_tick_start(0U); } } while (0)")], TICK),
    ("tick_restarted_at_each_init", "every accepted init restarts the tick (its phase moves at the second interface's init)",
     [(HAL, "    if ((LINP_S12L_RD8(TIE) & LINP_S12L_TICK_MASK) != 0U)\n    {\n        return;\n    }\n", "")], TICK),
    ("tick_no_catch_up", "a late tick interrupt does not move the compare on by whole periods",
     [(HAL, "for (n = 0U; (n < 5U)", "for (n = 5U; (n < 5U)")], TICK),
]


def scratch_src(d):
    """a scratch copy of the lite build's sources with the shared adapter beside its wrapper: the path of the copy"""
    src = os.path.join(d, "src")
    shutil.copytree(T.LITE_SRC, src)
    shutil.copy(ADAPTER_SRC, os.path.join(src, A))
    return src


def mutate(src_dir, edits):
    for name, old, new in edits:
        p = os.path.join(src_dir, name)
        with open(p, encoding="utf-8") as fh:
            t = fh.read()
        assert t.count(old) == 1, "the text a mutant edits is not in %s once: %r" % (name, old)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(t.replace(old, new))


ALL = DUAL + ("LiteCommanderOnThePort", "LiteCommanderOnThePortTimTick")
METHODS = ["test_scenarios"]


def run_classes(src_dir, classes):
    """the suite's test_scenarios (and with --all its test_sweeps) of each class on the lite sources of src_dir: {class: (ran, failures + errors)}"""
    saved = T.LITE_SRC
    T.LITE_SRC = src_dir
    out = {}
    try:
        for c in classes:
            suite = unittest.TestSuite([getattr(T, c)(m) for m in METHODS])
            r = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
            out[c] = (r.testsRun, len(r.failures) + len(r.errors))
    finally:
        T.LITE_SRC = saved
    return out


def main(names):
    os.makedirs(WORK, exist_ok=True)
    rows = []
    for name, what, edits, classes in MUTANTS:
        if names and name not in names:
            continue
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            src = scratch_src(d)
            mutate(src, edits)
            res = run_classes(src, ALL if "--all" in sys.argv else classes)
        killed = [c for c, (_, bad) in res.items() if bad]
        rows.append((name, "killed by " + ", ".join(killed) if killed else "SURVIVED", what))
        print("%-28s %-70s %s" % rows[-1], flush=True)
    return rows


if __name__ == "__main__":
    if "--all" in sys.argv:
        METHODS.append("test_sweeps")
    main([a for a in sys.argv[1:] if not a.startswith("--")])
