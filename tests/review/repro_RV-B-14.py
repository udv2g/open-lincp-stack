#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-14 (MINOR, spec V-19 / LP-8.3 / LP-11.9 with the core's idle counting): a responder configured within about 10 ms of 10 s sleeps AFTER 10 s from the last transition when the last event
is a header cut off after its sync byte or a frame cut off after a data byte, although V-19 accepts the configuration and warns only inside 1 ms of 10 s.

ISO 17987-6 PT-CT 64.4 to 64.7 (tables 82): after a break and sync field, or a frame cut off after its third data byte, the bus recessive or dominant, the node enters sleep 4 s < t < 10 s after the
last transition. The core's idle count (lowlevel/lin.c lin_lld_timeout_service) decrements only in the IDLE node state: while the core waits for the rest of a header or response it does not run,
and it runs again only when the core's own header or response timeout returns the node to IDLE. So the realised time from the last transition is the configured window PLUS that timeout. Measured
with independent scenarios (tests/review/d2/idle_cut.c, written from the standard and the core, not from the port's own tests): the node is back in IDLE 9.0 to 9.4 ms after the end of a cut
header's sync byte and 5.4 to 5.7 ms (bench model and S12X port) after the end of a cut frame's third data byte (the model was first measured at 2.8 to 3.1 ms from an origin 2.6 ms late); configured 9999 ms at 500 us it sleeps 10.0085 to 10.0089 s after the
cut header and 10.0049 to 10.0052 s (model and port; first measured on the model as 10.0023 to 10.0026 s, same cause) after the cut frame; 4000 ms passes every kind (4.0097 s after a cut header). The same on the bench's driver model and on the
S12X port, so it is the core's, not the port's: found while porting and reproduced here independently. The default 5000 ms and the six real-world application
configurations are not affected; V-19's rule (n*U >= 4 s and (n+1)*U < 10 s) and its 1 ms margin warning say nothing about it: 9991 to 9999 ms at 500 us (and the like at other tick units) are
accepted and fail the conformance test's upper end by up to about 9 ms.
Expected: the generator refuses (or the rule warns of) a window the core cannot hold after a cut header or response, or the core's idle count runs through a cut header or response, or the limit is documented
as accepted (then this row is closed ACCEPTED by a recorded decision, not by this script). Actual: accepted, and the scenarios fail on both. Exits 1 while the generator accepts 9999 ms at 500 us and either
cut scenario ends at or after 10 s from its origin on either model; 0 when the generator refuses 9999 ms at 500 us or all of them pass; 2 if the control (a complete frame) fails or a build fails.

Added after core patch 0008: a third cut kind, a lone break (break and delimiter, then silence: the node waits in RECV_SYNC), at the same two phases; kinds: header cut after sync, frame cut
after three data bytes, lone break. 12 scenarios in all (3 kinds x 2 phases x 2 models)."""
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
import v19_table as v  # noqa: E402
import support  # noqa: E402
import test_bench as tb  # noqa: E402
import portbuild  # noqa: E402

SRC = os.path.join(HERE, "d2", "idle_cut.c")
TOML = os.path.join(support.FIXTURES, "bench_pair_idle9999.toml")
cc = support.compilers()[0]

with tempfile.TemporaryDirectory(prefix="rvb14_") as work:
    with open(os.path.join(work, "c.ldf"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(v.LDF)
    kind = v.run_generator(work, 9999, 500)[0]
    print("idle_timeout_ms 9999 at timeout_unit_us 500: generator %s" % ("ACCEPTS" if kind == "ok" else "refuses (%s)" % kind))
    if kind != "ok":
        print("fixed: the generator refuses 9999 ms at 500 us")
        sys.exit(0)

    def run(exe, name, phase):
        r = subprocess.run([exe, name, str(phase)], capture_output=True, text=True, timeout=600, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER="lost"))
        out = [l.strip() for l in (r.stdout + r.stderr).strip().splitlines() if "asleep" in l or "FAIL" in l]
        return r.returncode, out[:2]

    try:
        exes = {"bench model": tb.build(cc, os.path.join(work, "m"), TOML, SRC), "S12X port": portbuild.build(cc, os.path.join(work, "p"), TOML, SRC)}
    except AssertionError as exc:
        print("harness error: cannot build: %s" % str(exc)[:300])
        sys.exit(2)
    failing = []
    for who, exe in exes.items():
        rc, lines = run(exe, "idle_complete", 0)
        print("%-11s idle_complete (control)  exit %d  %s" % (who, rc, lines[0] if lines else ""))
        if rc != 0:
            print("harness error: the control (a complete frame) fails on the %s" % who)
            sys.exit(2)
        for name in ("idle_cut_header", "idle_cut_response", "idle_lone_break"):
            for phase in (0, 250):
                rc, lines = run(exe, name, phase)
                print("%-11s %-18s phase %3d us  exit %d  %s" % (who, name, phase, rc, " | ".join(lines)[:200]))
                if rc != 0:
                    failing.append((who, name, phase))
if failing:
    print("DEFECT PRESENT: %d of 12 cut scenarios sleep at or after 10 s from the last transition at 9999 ms (generator accepts the configuration)" % len(failing))
    sys.exit(1)
print("fixed: no cut scenario reaches 10 s")
sys.exit(0)
