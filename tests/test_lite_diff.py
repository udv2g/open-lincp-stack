# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The differential run of spec/lite-core.md section 8: the same virtual bus, the same generated configuration (bench_pair: a commander and a responder of one LDF on one bus),
once on the open core with the patches of patches/ applied, 0001 to 0008 (the build of tests/test_bench.py), and once on the lin-cp-lite core, driven by the same random application and the same random bus
(tests/lite/diff_run.c: schedule changes, signal writes, flag tests and clears, wake-up requests, forced sleeps, re-initialisations, corrupted, dropped, framing-error and overrun
bytes, foreign frames, wake-up pulses, a muted commander; the phase of the driver tick, the response space and the break length drawn from the seed; both settings of the bench's
first-header-after-wake switch). After every step both print what the application sees; this module compares the traces.

COMPARED, at every sample (taken at a tick instant): every readable signal (exact; the lite core's own response_error signal masked), every frame flag (within the window below),
the node states as asleep or awake (a header sent from sleep wakes the lite core 0.7 ms later, at the end of its own break, so one sample may differ and the next must agree), the
status word's go-to-sleep bit (exact), the commander's bus-activity bit (exact), the error and transfer bits (within the window), and, for the whole run, the bytes of every frame on
the wire (exact; the lite core's response_error bit in id 16 is masked together with the frame's checksum byte, as the carrier rule of section 8 requires), the start time of every frame (exact) and the number of frames.

WINDOW: 2.1 ms = 10 bit times + 3 driver ticks (lite-core.md section 8, RV-L-08): an event the cores time by a timeout of their own, not by the bus, may show up that far apart: a
partial response ends in the open core at T_Response_Maximum after the identifier and in the lite core at T_Response_Maximum counted from the tick that saw the first byte (LP-11.4 c
allows both), and a lost byte is an error in the lite core at once (LP-7.2, "as soon as") and in the open core when the frame ends. Differences in the report-only status bits 0 and 1
are counted per side and per interface below, not failed.

STATUS: only bits 3 and 4 are mandatory (mask 0x0018: lite-core.md section 8); bits 0 and 1 (error, transfer) are report-only, the upper byte and bit 2 are not kept by the lite core and not compared.

DECLARED DIFFERENCES (reported, not hidden): the table of lite/DESIGN.md, "Declared differences from the open core", DD-1 to DD-12. The comparison above masks DD-1 (response_error: the
lite core's bit in id 16 and its checksum, and the signal), accepts DD-6 (a lite-ahead error bit after a fault: the lite core reports short and partial responses, the open core not
always) and DD-8 (the open core's bit 4 for the timeout of a partial response) where they occur, and counts them; the differences of status bits 0 and 1 that remain, among them DD-11
(an echo mismatch of the commander's own header), are counted per side; the harness does not produce DD-2 (it acts after the tick and the
identifier), DD-3, DD-4 (entry 0 for NULL and GTS), DD-5 (no overrun with sleeping or muting), DD-7, DD-9 (foreign frames only for ids nobody owns, only while the commander is parked) and DD-10
(only the commander is muted, not with wake-up calls, sleeping or lost bytes); DD-12 (no last-PID byte and no overrun bit) is not compared. Anything else is a failure of this test.
"""
import os
import re
import unittest

import support
from support import FIXTURES, TempDir, compilers, run, sanitizer_flags
import lite_support
import test_bench

WIN_NS = 2100000                      # 10 bit times (0.52 ms) + 3 ticks of 500 us, rounded up: lite-core.md section 8
SRC = os.path.join(support.HERE, "lite", "diff_run.c")

# profile bits of diff_run.c: 1 faults, 2 sleep/wake, 4 foreign frames (only while the commander is parked), 8 a muted commander, 16 re-initialisation
PROFILES = (0, 1, 2, 4, 8, 16, 23, 3, 5, 6, 17)
SEEDS = 120
STEPS = 250

SAMPLE = re.compile(r"S (\d+) t=(\d+) st=([0-9A-F]+),([0-9A-F]+) state=(\d+),(\d+) flags=([0-9A-F]+) sig=(\S+) re=(\d+),(\d+)")
FRAME = re.compile(r"F (\d+) start=(\d+) id=(\d+) n=(\d+) bytes=(\w*)")


FAULT = re.compile(r"A (\d+) fault ")


def parse(lines):
    samples, frames, fault_steps = [], [], []
    for ln in lines:
        m = FAULT.match(ln)
        if m:
            fault_steps.append(int(m[1]))
            continue
        m = SAMPLE.match(ln)
        if m:
            samples.append(dict(step=int(m[1]), t=int(m[2]), st0=int(m[3], 16), st1=int(m[4], 16), s0=int(m[5]), s1=int(m[6]), flags=int(m[7], 16), sig=m[8]))
            continue
        m = FRAME.match(ln)
        if m:
            frames.append(dict(start=int(m[2]), id=int(m[3]), bytes=m[5]))
    for s in samples:
        s["faulted"] = any(0 <= s["step"] - f <= 25 for f in fault_steps)         # a fault was injected within the last 25 steps
    return samples, frames


def near(a, i, b, key, mask):
    """every bit of a[i][key] & mask is also set at some sample of b within the window"""
    want = a[i][key] & mask
    if want == 0:
        return True
    got = 0
    for o in b:
        if abs(o["t"] - a[i]["t"]) <= WIN_NS:
            got |= o[key] & mask
    return (want & ~got) == 0


def asleep_agrees(a, i, b, key):
    here = a[i][key] == 1
    if i < len(b) and (b[i][key] == 1) == here:
        return True
    if i + 1 < len(b) and (b[i + 1][key] == 1) == here:
        return True
    return i + 1 < len(a) and i < len(b) and (a[i + 1][key] == 1) == (b[i][key] == 1)


def frame_key(f):
    data = f["bytes"]
    if f["id"] == 16 and len(data) >= 2:
        data = "%02X" % (int(data[0:2], 16) & ~2) + data[2:(14 if len(data) >= 16 else len(data) - 2)]    # DD-1
    return (f["id"], data)


def compare(so, fo, sl, fl, declared):
    """the first undeclared difference of one pair of traces, or None; the differences that are declared (DD-6, DD-8) are counted in `declared`"""
    if len(so) != len(sl):
        return "sample count %d against %d" % (len(so), len(sl))
    tend = so[-1]["t"] if so else 0
    for i, (a, b) in enumerate(zip(so, sl)):
        if a["t"] > tend - WIN_NS:
            break                                   # the last samples have no later sample of the other core to match a timed event
        problems = []
        if a["t"] != b["t"]:
            problems.append("time")
        if a["sig"] != b["sig"]:
            problems.append("signals")
        if not asleep_agrees(so, i, sl, "s0") or not asleep_agrees(sl, i, so, "s0"):
            problems.append("commander asleep/awake")
        if not asleep_agrees(so, i, sl, "s1") or not asleep_agrees(sl, i, so, "s1"):
            problems.append("responder asleep/awake")
        if (a["st0"] & 0x18) != (b["st0"] & 0x18):
            problems.append("commander status bits 3 and 4")
        if (a["st1"] & 0x08) != (b["st1"] & 0x08):
            problems.append("responder status bit 3")
        for name, key, mask in (("commander error/transfer bits", "st0", 0x03), ("responder error/transfer bits", "st1", 0x03), ("frame flags", "flags", 0xFFFF)):
            if not near(so, i, sl, key, mask) or not near(sl, i, so, key, mask):
                problems.append(name)
        # DD-6: an error in a short or partial response after a fault: the lite core reports it (LP-7.1, LP-7.2), the open core does not always. Only lite-ahead differences are declared.
        if "commander error/transfer bits" in problems and a["faulted"] and (a["st0"] & 1) == 0 and not near(sl, i, so, "st0", 0x01):
            problems.remove("commander error/transfer bits")
            declared["DD-6"] = declared.get("DD-6", 0) + 1
        if "responder error/transfer bits" in problems and a["faulted"] and (a["st1"] & 1) == 0 and not near(sl, i, so, "st1", 0x01):
            problems.remove("responder error/transfer bits")
            declared["DD-6"] = declared.get("DD-6", 0) + 1
        # status bits 0 and 1 are report-only (lite-core.md section 8; mask 0x0018 is mandatory): the differences that remain are counted, not failed. They are the
        # lite core's choices of section 5 (an error in the node's own header sets no bit; the open core sets bit 0) and the lite-ahead and timing differences above
        for name, key in (("commander error/transfer bits", "st0"), ("responder error/transfer bits", "st1")):
            if name in problems:
                problems.remove(name)
                side = ("open-only " if not near(so, i, sl, key, 0x03) else "") + ("lite-only " if not near(sl, i, so, key, 0x03) else "")
                k = "status bits 0/1 (report-only), %s%s" % (side, "commander" if key == "st0" else "responder")
                declared[k] = declared.get(k, 0) + 1
        # DD-8: the open core counts the timeout of a partial response as bus activity (the commander's bit 4); LP-7.4 e says it is not
        if "commander status bits 3 and 4" in problems and (a["st0"] & 0x18) == ((b["st0"] & 0x18) | 0x10) and a["faulted"] and (a["s0"] in (7, 18) or b["s0"] in (7, 18) or (i > 0 and so[i - 1]["s0"] in (7, 18))):
            problems.remove("commander status bits 3 and 4")
            declared["DD-8"] = declared.get("DD-8", 0) + 1
        if problems:
            return "sample %d (t = %d ms): %s\n  open: %s\n  lite: %s" % (i, a["t"] // 1000000, ", ".join(problems), a, b)
    if len(fo) != len(fl):
        return "frame count %d against %d" % (len(fo), len(fl))
    for k, (a, b) in enumerate(zip(fo, fl)):
        if a["start"] > tend - WIN_NS:
            break
        if a["start"] != b["start"] or frame_key(a) != frame_key(b):
            return "frame %d: open %s, lite %s" % (k, a, b)
    return None


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteMatchesOpenCore(unittest.TestCase):
    """T:lite_matches_open_core_on_the_wire and T:lite_matches_open_core_flags_and_status (spec/lite-core.md section 8)"""
    sanitize = False

    @classmethod
    def setUpClass(cls):
        cc = compilers()[0]
        cls.tmp = TempDir()
        d = cls.tmp.__enter__()
        os.makedirs(os.path.join(d, "o"))
        os.makedirs(os.path.join(d, "l"))
        toml = os.path.join(FIXTURES, "bench_pair.toml")
        cls.open_exe = test_bench.build(cc, os.path.join(d, "o"), toml, SRC)
        extra = sanitizer_flags(cc) if cls.sanitize else []
        cls.lite_exe = lite_support.build_bench(cc, os.path.join(d, "l"), toml, SRC, extra)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.__exit__(None, None, None)

    def trace(self, exe, seed, profile):
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", VB_FIRST_HEADER=("processed" if seed % 2 else "lost"))
        r = run([exe, str(seed), str(STEPS), str(profile)], env=env)
        self.assertEqual(r.returncode, 0, "%s seed %d profile %d\n%s%s" % (exe, seed, profile, r.stdout[-500:], r.stderr[-1500:]))
        self.assertNotIn("runtime error", r.stderr)
        return parse(r.stdout.splitlines())

    def test_random_traces_agree(self):
        samples_total = frames_total = traces = 0
        declared = {}
        for profile in PROFILES:
            for seed in range(1, SEEDS + 1):
                so, fo = self.trace(self.open_exe, seed, profile)
                sl, fl = self.trace(self.lite_exe, seed, profile)
                diff = compare(so, fo, sl, fl, declared)
                self.assertIsNone(diff, "seed %d profile %d: %s" % (seed, profile, diff))
                traces += 1
                samples_total += len(so)
                frames_total += len(fo)
        self.assertGreater(frames_total, 20 * traces)          # the traces carry traffic: a run that sent nothing would agree trivially
        print("\n  differential run: %d traces, %d samples, %d frame slots on the wire, no undeclared difference (declared differences seen: %s)"
              % (traces, samples_total, frames_total, ", ".join("%s x%d" % kv for kv in sorted(declared.items())) or "none"))


@unittest.skipUnless(compilers(), "no C compiler found")
class LiteMatchesOpenCoreSanitized(LiteMatchesOpenCore):
    sanitize = True


if __name__ == "__main__":
    unittest.main()
