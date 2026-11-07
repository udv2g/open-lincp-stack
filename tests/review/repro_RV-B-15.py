#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-B-15 (MINOR, bench): the bench's virtual driver model raises no event for the data bytes of a response that the node receives, although LP-11.9 says a port MUST raise an event for
every byte it receives. tests/bench/vbus.c, listener_byte(), phase PH_RXRESP: bytes before the checksum are stored and counted (rx_total), and only the last one emits an event
(LIN_RX_COMPLETED or LIN_CHECKSUM_ERROR). (The same file's PH_IDLE branch does raise one per byte, since RV-F-29: the rule was applied to the bytes of an ignored response and not to the
bytes of a received one.) The core's own response timeout used to hide it, because it restarted the idle count 5.5 to 5.7 ms after the last byte (2.8 to 3.1 ms in the first version of this note: the model's vb_last_transition_ns() was 2.6 ms late); with core patch 0008 (a timeout no longer restarts
the count) a bench responder configured for 4000 ms sleeps 3.9985 to 3.9987 s after the last data byte of a frame cut off after its third data byte (3.9958 to 3.9961 s in the first version: late origin), short of PT-CT 64.6's 4 s < t by 1.3 to 1.5 ms, while the
S12X port and the lite core, which raise the events, sleep 4.0006 to 4.0010 s (tests/review/d2/idle_cut.c, idle_cut_response at 4000 ms). The model was left unchanged, so the bench's own cut-response scenario takes its lower end from the node's last event instead of the last byte: it cannot fail on this.
This script does not depend on patch 0008: it logs the responder's driver callbacks for a complete frame (id 1; on the bench model the node receives an eight-byte response, the commander's own publication, which the log of the bus shows) and counts those between LIN_PID_OK and LIN_RX_COMPLETED.
Expected: exactly one per data byte of the response on the wire (8 here, LP-11.9); actual on the model: 0 (it logs the break, the sync byte, the PID and the end of the response, four calls). Model only: the S12X port's engine is
not a control here, because its callback log is by timer tick and this scenario's wrapper does not see every call it makes (it logged no call between the response's first byte and its end); the port's
behaviour is shown by tests/review/d2/idle_cut.c at 4000 ms instead (the port sleeps 4.0006 to 4.0010 s after a cut frame, the model 3.9985 to 3.9987 s). Exits 1 while the model raises a different number than the data bytes of the response;
0 when it raises exactly one per data byte; 2 if the build fails or the scenario cannot find the PID and the end of the response."""
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "b"))
for p in (os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")):
    sys.path.insert(0, p)
import support  # noqa: E402
import test_bench as tb  # noqa: E402

SRC = os.path.join(HERE, "d2", "rx_events.c")
TOML = os.path.join(support.FIXTURES, "bench_pair.toml")
cc = support.compilers()[0]
results = {}
with tempfile.TemporaryDirectory(prefix="rvb15_") as work:
    try:
        exes = {"bench model": tb.build(cc, os.path.join(work, "m"), TOML, SRC)}
    except AssertionError as exc:
        print("harness error: cannot build: %s" % str(exc)[:300])
        sys.exit(2)
    for who, exe in exes.items():
        r = subprocess.run([exe, "rx_bytes_are_events"], capture_output=True, text=True, timeout=600, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER="lost"))
        lines = [l.strip() for l in (r.stdout + r.stderr).splitlines() if "events between" in l or "FAIL" in l]
        if any("done_at > pid_at" in l or "pid_at >= 0" in l for l in lines):
            print("harness error: the scenario found no PID or no end of response: %s" % lines)
            sys.exit(2)
        results[who] = r.returncode
        print("%-11s exit %d  %s" % (who, r.returncode, " | ".join(lines)[:260]))
if results["bench model"] != 0:
    print("DEFECT PRESENT: the bench model raises no event for the data bytes of a received response (LP-11.9)")
    sys.exit(1)
print("fixed: the bench model raises an event for every received data byte")
sys.exit(0)
