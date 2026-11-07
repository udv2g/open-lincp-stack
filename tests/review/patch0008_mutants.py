#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Mutation check of core patch 0008 (idle-through-timeouts).  python3 -I tests/review/patch0008_mutants.py [LABEL ...]

Needs a tree that HAS patch 0008 (the anchors are lines of the patched lowlevel/lin.c; on a tree without it every mutant is reported as "anchor not found"). Builds tests/review/d2/idle_cut.c
(idle_complete, idle_cut_header, idle_cut_response, idle_lone_break; two timer phases) against the bench driver model and against the S12X port, with the responder configured for 9999 and for 4000 ms,
once on the patched core (BASE) and once per mutant (the build copy's lowlevel/lin.c edited, as tests/test_bench.py BenchHalfPatch0008 does for its own three). A mutant is KILLED when any run's exit code
differs from BASE's. BASE itself is not all zeros: idle_cut_response at 4000 ms fails on the bench model (RV-B-15: the model raises no event for received response data bytes).
Result of the first run: M1 no RECV_SYNC, M2 no RECV_PID, M3 no RECV_DATA, M5 count also decremented in IDLE (twice per tick), M7 activity does not reload, M8 flag test inverted: KILLED.
M4 (a commander counts too) and M6 (the count also runs in sleep) SURVIVE and are EQUIVALENT: a commander's count is read only in the IDLE case, which supervises LIN_SLAVE only (patch 0001), and every way
out of sleep reloads it (patch 0005: lin.c l_ifc_init line 178, the node's own wake-up line 300, CallbackHandler's reload for every event line 698), so neither is visible at the interface."""
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "b"))
for p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src"), os.path.join(ROOT, "tests", "ports", "s12x-xgate")):
    sys.path.insert(0, p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402
import portbuild  # noqa: E402

SRC = os.path.join(HERE, "d2", "idle_cut.c")
cc = support.compilers()[0]

COND = "(LIN_NODE_STATE_UNINIT != linState.currentNodeState) &&"
MUTANTS = {
 "BASE": None,
 "M1 no RECV_SYNC": (COND, COND + " (LIN_NODE_STATE_RECV_SYNC != linState.currentNodeState) &&"),
 "M2 no RECV_PID": (COND, COND + " (LIN_NODE_STATE_RECV_PID != linState.currentNodeState) &&"),
 "M3 no RECV_DATA": (COND, COND + " (LIN_NODE_STATE_RECV_DATA != linState.currentNodeState) &&"),
 "M4 commander too": ("if (((bool)LIN_SLAVE == g_lin_protocol_user_cfg_array[iii].function) && (LIN_NODE_STATE_IDLE != linState.currentNodeState) &&", "if ((LIN_NODE_STATE_IDLE != linState.currentNodeState) &&"),
 "M5 also IDLE (double)": ("(LIN_NODE_STATE_IDLE != linState.currentNodeState) &&\n        (LIN_NODE_STATE_SLEEP_MODE", "(LIN_NODE_STATE_SLEEP_MODE"),
 "M6 also in sleep": ("(LIN_NODE_STATE_SLEEP_MODE != linState.currentNodeState) && (LIN_NODE_STATE_UNINIT", "(LIN_NODE_STATE_UNINIT"),
 "M7 activity does not reload": ("if ((LIN_NO_EVENT != linCurrentState->currentEventId) || (linCurrentState->timeoutCounterFlag != (bool)1U))", "if (LIN_NO_EVENT != linCurrentState->currentEventId)"),
 "M8 flag test inverted": ("(linCurrentState->timeoutCounterFlag != (bool)1U))\n    {\n        prot_state_ptr->idle_timeout_cnt = prot_user", "(linCurrentState->timeoutCounterFlag == (bool)1U))\n    {\n        prot_state_ptr->idle_timeout_cnt = prot_user"),
}
def edit_factory(m):
    if m is None:
        return lambda core: None
    old, new = m
    def edit(core):
        path = os.path.join(core, "lowlevel", "lin.c")
        t = open(path).read()
        assert t.count(old) == 1, "anchor %r found %d times" % (old[:50], t.count(old))
        open(path, "w").write(t.replace(old, new))
    return edit

orig_core_copy = portbuild.core_copy
def run_all(mut, ms):
    TOML = os.path.join(support.FIXTURES, "bench_pair_idle%s.toml" % ms)
    res = {}
    edit = edit_factory(mut)
    with tempfile.TemporaryDirectory(prefix="mu_") as work:
        exes = {"model": tb.build(cc, os.path.join(work, "m"), TOML, SRC, mutate=edit)}
        def wrapped(d, patches=True):
            c = orig_core_copy(d, patches=patches); edit(c); return c
        portbuild.core_copy = wrapped
        try:
            exes["port"] = portbuild.build(cc, os.path.join(work, "p"), TOML, SRC)
        finally:
            portbuild.core_copy = orig_core_copy
        for who, exe in exes.items():
            for name in ("idle_complete", "idle_cut_header", "idle_cut_response", "idle_lone_break"):
                for phase in (0, 250):
                    r = subprocess.run([exe, name, str(phase)], capture_output=True, text=True, timeout=600, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER="lost"))
                    out = [l for l in (r.stdout + r.stderr).splitlines() if "asleep" in l]
                    asleep = out[0].split("asleep")[1].split("us")[0].strip() if out else "-"
                    res[(who, name, phase)] = (r.returncode, asleep)
    return res
base = {}
only = sys.argv[1:] or list(MUTANTS)
for ms in ("9999", "4000"):
    base[ms] = run_all(None, ms)
    if "BASE" in only:
        for k, v in sorted(base[ms].items()):
            print("BASE", ms, k, v)
for label, mut in MUTANTS.items():
    if label == "BASE" or label not in only:
        continue
    killed = []
    for ms in ("9999", "4000"):
        r = run_all(mut, ms)
        for k, v in r.items():
            if v[0] != base[ms][k][0]:
                killed.append((ms,) + k + (base[ms][k][0], v))
    print("%-28s %s" % (label, "KILLED by %d runs: %s" % (len(killed), ", ".join(sorted(set("%s/%s/%s" % (k[0], k[1], k[2]) for k in killed)))) if killed else "SURVIVES"))
