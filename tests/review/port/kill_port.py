#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Show that the review scenarios of tests/review/port/ close the test gaps found by mutation testing of the S12X port's host tests: each passes on the
unmutated port and fails on its mutant (or, for the two static checks, accepts the unmutated port and rejects the mutant).

    python3 -I tests/review/port/kill_port.py [--work DIR] [--ids E01,E13]

Builds with the repository's own tests/ports/s12x-xgate/portbuild.py build() (through mutate_port.build_suite: only portbuild.PORT is pointed at a
throw-away copy of ports/s12x-xgate/): kill_port.c against tests/fixtures/bench_pair.toml (SCI0 + SCI1), and the repository's bench_pair.c against the SCI2
configuration of tests/review/port/fixtures/ (the two mutants that no repository configuration reaches). Exit status 0 only if every scenario passes
unmutated and fails mutated; 2 if the unmutated port does not build or does not pass (never a kill).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import mutate_port as mp  # noqa: E402
import mutants  # noqa: E402
import check_hal_constants as chc  # noqa: E402
import check_publish_order as cpo  # noqa: E402
import check_glue_wiring as cgw  # noqa: E402

# mutant -> (kind, suite, scenario or checker): kind 'run' builds the suite and runs the scenario (both first-header settings), 'static' runs a checker
MAP = {
    # E01, E02 (the saturating-counter macro) were killed here by counters_saturate while the totals were 16-bit; the totals are now 32-bit (inc32), the macro serves
    # the error counters only, and the port's own tests kill both (repro_RV-F3-1 reports FIXED): the scenario now checks the 32-bit carry and is not mapped to a mutant.
    "E05": ("run", "r_kill", "rx_event_carries_all_eight_bytes"),
    "E13": ("run", "r_kill", "stale_decision_does_not_transmit"), "E33": ("run", "r_kill", "stale_decision_does_not_transmit"),
    "E16": ("run", "r_kill", "lone_byte_restarts_idle"),
    "E20": ("run", "r_kill", "break_in_rx_without_bytes_is_no_short_response"),
    "E21": ("run", "r_kill", "bit_error_without_echo_in_the_pid"),
    "E22": ("run", "r_kill", "bit_error_without_echo_in_a_response_byte"),
    "E24": ("run", "r_kill", "framing_error_in_the_pid"),
    "E39": ("run", "r_sci2_pair", "header_parity_error"), "C17": ("run", "r_sci2_pair", "readback_error_tx"),
    "C09": ("run", "r_kill", "sleep_drops_the_events_in_the_ring"),
    "C21": ("run", "r_kill", "no_short_response_after_a_timeout"), "C22": ("run", "r_kill", "node_is_idle_after_a_response_timeout"),
    "C15": ("run", "r_kill", "tick_backlog_is_counted"),
    "C24": ("run", "r_kill", "one_byte_partial_response_is_an_error"),
    "C23": ("run", "r_kill", "transmit_status_counts_down_8_bytes"),     # passes on the unmutated port since RV-F-07 was fixed; the mutant C23 (the original n < 8U) makes it fail
    # R008: the mutated line now draws a compiler warning in the port's file (-Wlogical-op-parentheses): killed by the build gate, no scenario needed

    "E43": ("run", "r_wake", "wake_pulse_uart 500"),                          # the repository's own scenario at a length its list leaves out
    "H05": ("static", None, "check_hal_constants"), "H06": ("static", None, "check_hal_constants"),
    "E07": ("static", None, "check_publish_order"), "E42": ("static", None, "check_publish_order"),
    "E45": ("static", None, "check_publish_order"), "C32": ("static", None, "check_publish_order"),
    "E37": ("static", None, "check_glue_wiring"), "H04": ("static", None, "check_glue_wiring"), "C33": ("static", None, "check_glue_wiring"),
}
CHECKERS = {"check_hal_constants": chc, "check_publish_order": cpo, "check_glue_wiring": cgw}
XFAIL = ()                                       # RV-F-07 is fixed: the 8-byte scenario now passes on the unmutated port and C23 reintroduces the defect


def specs():
    out = {}
    for m in mutants.ALL:
        d = m.spec()
        d["desc"] = m.desc
        out[m.id] = d
    for d in mp.random_mutants(12, 20261020):
        out[d["id"]] = d
    return out


def run_scenario(exe, name):
    """(passed, text) over both first-header settings; a strict expected failure 'passes' when it FAILS."""
    ok = True
    texts = []
    for mode in mp.MODES:
        r = subprocess.run([exe] + name.split(), capture_output=True, text=True, timeout=300, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=mode))
        good = (r.returncode != 0) if name in XFAIL else (r.returncode == 0)
        ok = ok and good
        if not good:
            texts.append("%s: %s" % (mode, mp.first_line(r.stdout, r.stderr) or "rc=%d" % r.returncode))
    return ok, "; ".join(texts) or "ok"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=None)
    ap.add_argument("--ids", default=None)
    args = ap.parse_args(argv)
    work = args.work or tempfile.mkdtemp(prefix="lin-f3-kill-")
    spec_by = specs()
    ids = args.ids.split(",") if args.ids else list(MAP)
    status = 0
    try:
        base_port, _ = mp.stage_port(None, os.path.join(work, "port_base"))
        exes = {}
        # the unmutated port: every scenario must pass, every checker must be quiet
        for kind in sorted(set(MAP[i][1] for i in ids if MAP[i][0] == "run")):
            suite = mp.SUITE_BY_NAME[kind]
            try:
                exes[("base", kind)] = mp.build_suite(os.path.join(work, "b_" + kind), suite, base_port, False)
            except mp.BuildFailed as exc:
                print("ERROR: the unmutated port does not build (%s): %s" % (kind, str(exc)[:300]))
                return 2
        for name, mod in CHECKERS.items():
            probs = mod.check(base_port)
            if probs:
                print("ERROR: %s rejects the unmutated port: %s" % (name, probs[0]))
                return 2
        for i in ids:
            kind, suite_name, what = MAP[i]
            if kind == "run":
                ok, text = run_scenario(exes[("base", suite_name)], what)
                if not ok:
                    print("ERROR: scenario %s fails on the UNMUTATED port (%s): %s" % (what, suite_name, text))
                    return 2 if what not in XFAIL else 2
        for i in ids:
            kind, suite_name, what = MAP[i]
            portdir, line = mp.stage_port(spec_by[i], os.path.join(work, "port_" + i))
            if kind == "static":
                probs = CHECKERS[what].check(portdir)
                killed = bool(probs)
                print("%-5s %-60s %s %s" % (i, spec_by[i]["desc"][:60], "KILLED by " + what if killed else "SURVIVES " + what, (probs[0][:90] if probs else "")))
            else:
                suite = mp.SUITE_BY_NAME[suite_name]
                try:
                    exe = mp.build_suite(os.path.join(work, "m_" + i), suite, portdir, False)
                except mp.BuildFailed as exc:
                    print("%-5s mutant does not build: %s" % (i, str(exc)[:200]))
                    status = 1
                    continue
                passed, text = run_scenario(exe, what)
                killed = not passed
                print("%-5s %-60s %s %s: %s" % (i, spec_by[i]["desc"][:60], "KILLED by" if killed else "SURVIVES", what, text[:110]))
            if not killed:
                status = 1
    finally:
        if not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print("RESULT: %s" % ("every review scenario passes on the unmutated port and fails on its mutant" if status == 0 else "a scenario did not kill its mutant"))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
