# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1: how many deliberate bugs in the generator does the property harness (prop_generator.py) catch?

Copies src/lingen to a scratch directory, applies one textual mutation at a time (operators, constants, boundaries,
orderings, emitted C expressions), runs the harness against the copy (C1_LINGEN_SRC) and reports killed / survived.
Never touches src/. Usage:

    python3 -I tests/review/c1/mutate_generator.py [--cases 500] [--seed 7] [--c-every 4] [--only N]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

# (label, file, old, new)
MUTANTS = [
    ("T_Frame_Maximum factor 1.4 -> 1.3", "model.py", "Fraction(14, 10) * (34 + 10", "Fraction(13, 10) * (34 + 10"),
    ("slot rule strict -> non-strict", "model.py", "if duration <= need:", "if duration < need:"),
    ("min_slots floor+1 -> ceil", "model.py", "return int(need // time_base_ms) + 1", "return int(-(-need // time_base_ms))"),
    ("PID P1 without inversion", "model.py", "p1 = 1 ^ (bit[1]", "p1 = 0 ^ (bit[1]"),
    ("PID P0 uses bit 5", "model.py", "p0 = bit[0] ^ bit[1] ^ bit[2] ^ bit[4]", "p0 = bit[0] ^ bit[1] ^ bit[2] ^ bit[5]"),
    ("V-13 threshold > -> >=", "model.py", "abs(ic.time_base_ms - declared) * 100 > declared", "abs(ic.time_base_ms - declared) * 100 >= declared"),
    ("idle ticks ceil -> floor", "model.py", "idle_ticks = -(-(ic.idle_timeout_ms * 1000) // config.timeout_unit_us)", "idle_ticks = (ic.idle_timeout_ms * 1000) // config.timeout_unit_us"),
    ("buffer offset advance by 8", "model.py", "buf += tf.length\n", "buf += 8\n"),
    ("flag offset off by one", "model.py", "tf.flag_offset = flags\n", "tf.flag_offset = flags + 1\n"),
    ("tick range 1..255 -> 1..254", "model.py", "if not 1 <= ticks <= 255:", "if not 1 <= ticks <= 254:"),
    ("1/60 s as 16.667 ms", "model.py", "Fraction(50, 3))", "Fraction(16667, 1000))"),
    ("status gap limit 111 ms", "model.py", "STATUS_MIN_RATE_GAP_MS = Fraction(1000, 9)", "STATUS_MIN_RATE_GAP_MS = Fraction(111)"),
    ("V-18 gap > -> >=", "model.py", "if worst > STATUS_MIN_RATE_GAP_MS:", "if worst >= STATUS_MIN_RATE_GAP_MS:"),
    ("V-18 no wrap-around", "model.py", "+ (period if k + 1 == len(starts) else 0)", "+ 0"),
    ("go-to-sleep slot for 7 bytes", "model.py", "ticks = min_slots(8, itf.time_base_ms", "ticks = min_slots(7, itf.time_base_ms"),
    ("slots per schedule limit 255", "model.py", "if len(sd.slots) > 254:", "if len(sd.slots) > 255:"),
    ("hardware count = real interfaces", "model.py", "design.hardware_count = max(i.cfg.hardware for i in design.real) + 1", "design.hardware_count = len(design.real)"),
    ("frames only if publisher", "model.py", "if pub or node in p.signal.subscribers:", "if pub:"),
    ("scheduled frames ignored", "model.py", "sched = fr.name in scheduled", "sched = False"),
    ("frames sorted by name", "model.py", "frames.sort(key=lambda fr: fr.frame_id)", "frames.sort(key=lambda fr: fr.name)"),
    ("schedules in LDF order", "model.py", "bus.schedules.sort(key=lambda s: s.name)", "pass"),
    ("TIME_BASE_US floor", "model.py", "(self.time_base_ms * 1000 + Fraction(1, 2)) // 1", "(self.time_base_ms * 1000) // 1"),
    ("two commanders may differ", "model.py", "real[0].time_base_ms != real[1].time_base_ms", "False"),
    ("V-14 ignores const_tables", "model.py", 'for key in ("data_section", "const_section", "const_tables"):', 'for key in ("data_section", "const_section"):'),
    ("frame id up to 60", "model.py", "if not 0 <= fd.frame_id <= 59:", "if not 0 <= fd.frame_id <= 60:"),
    ("frame size up to 9", "model.py", "if not 1 <= fd.size <= 8:", "if not 1 <= fd.size <= 9:"),
    ("signal may end past the frame by 1 bit", "model.py", "fs.offset + sig.width > 8 * fd.size", "fs.offset + sig.width > 8 * fd.size + 1"),
    ("byte array alignment unchecked", "model.py", "if sig.is_array and fs.offset % 8:", "if False:"),
    ("overlap unchecked", "model.py", "if used & mask:", "if False:"),
    ("responder idle upper limit 10001", "config.py", "RESPONDER_IDLE_MS = (4000, 10000)", "RESPONDER_IDLE_MS = (4000, 10001)"),
    ("responder idle lower limit 3999", "config.py", "RESPONDER_IDLE_MS = (4000, 10000)", "RESPONDER_IDLE_MS = (3999, 10000)"),
    ("ids table without go-to-sleep", "emit_core.py", "ids = [0] + [tf.frame_id for tf in itf.frames]", "ids = [0] + [tf.frame_id for tf in itf.frames if tf.kind == 'UNCD']"),
    ("read shift off by one", "emit_names.py", "return \"((l_u8)((%s >> %d) & 0x%02XU))\" % (buf, s, mask)", "return \"((l_u8)((%s >> %d) & 0x%02XU))\" % (buf, s + 1, mask)"),
    ("l_bool write without normalisation", "emit_names.py", 'value = "(l_u16)((v) ? 1U : 0U)" if ctype == "l_bool" else "(l_u16)(v)"\n                    rd =', 'value = "(l_u16)(v)"\n                    rd ='),
    ("JSON bit offset", "emit_json.py", '"bit": p.shift,', '"bit": p.shift + 1,'),
    ("write helper masks one bit short", "emit_core.py", "mbits = (rem >= 8U) ? (l_u8)0xFFU : (l_u8)((1U << rem) - 1U);", "mbits = (rem >= 8U) ? (l_u8)0xFFU : (l_u8)((1U << rem) - 1U) >> 1;"),
    ("read helper third byte dropped", "emit_core.py", "if (nbytes > 2U)", "if (nbytes > 3U)"),
    ("initial buffer ignores the shift", "model.py", "v = sig.init << p.shift", "v = sig.init"),
    ("array init written in reverse order", "model.py", "for i, b in enumerate(sig.init):", "for i, b in enumerate(reversed(sig.init)):"),
    ("go-to-sleep response not PUB for commander", "model.py", '"PUB" if itf.commander else "SUB", "DIAG", 8))', '"SUB", "DIAG", 8))'),
    ("commander V-19 warning per interface", "model.py", "not design.v19_reported:", "True:"),
    ("subscribers drop publisher not discarded", "model.py", "subs.discard(self.publisher)", "pass"),
    ("schedule data delay in LDF ms not ticks", "emit_core.py", 'num(tf.handle), num(ticks)', 'num(tf.handle), num(ticks + 1)'),
]


def run_one(idx, label, fn, old, new, cases, seed, c_every, base_src):
    with tempfile.TemporaryDirectory(prefix="c1mut-") as d:
        dst = os.path.join(d, "lingen")
        shutil.copytree(os.path.join(base_src, "lingen"), dst, ignore=shutil.ignore_patterns("__pycache__"))
        p = os.path.join(dst, fn)
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
        if old not in text:
            return "NOT-APPLIED", "pattern not found"
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new, 1))
        env = dict(os.environ, C1_LINGEN_SRC=d)
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "prop_generator.py"), "--seeds", str(seed), "--cases", str(cases),
                            "--c-every", str(c_every), "--strict-r35", "--quiet"], capture_output=True, text=True, env=env)
        out = r.stdout + r.stderr
        if r.returncode != 0:
            first = [l for l in out.splitlines() if l.startswith("FAIL")][:1]
            return "KILLED", "property: " + (first[0][:140] if first else out[-140:])
        m = subprocess.run([sys.executable, "-I", os.path.join(HERE, "validator_matrix.py")], capture_output=True, text=True, env=env)
        dev = [l for l in m.stdout.splitlines() if "DEVIATION" in l and "baud written as the float" not in l]
        if dev:
            return "KILLED", "matrix: " + dev[0][:140]
        return "SURVIVED", ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--c-every", type=int, default=4)
    ap.add_argument("--only", type=int, default=0, help="run only mutant N (1-based)")
    ap.add_argument("--range", default="", help="run mutants A-B (1-based, inclusive)")
    ap.add_argument("--src", default=os.path.join(ROOT, "src"))
    args = ap.parse_args(argv)
    killed = survived = skipped = 0
    for i, (label, fn, old, new) in enumerate(MUTANTS, 1):
        if args.only and i != args.only:
            continue
        if args.range:
            lo, hi = [int(x) for x in args.range.split("-")]
            if not lo <= i <= hi:
                continue
        status, why = run_one(i, label, fn, old, new, args.cases, args.seed, args.c_every, args.src)
        print("%2d %-10s %-52s %s" % (i, status, label, why), flush=True)
        if status == "KILLED":
            killed += 1
        elif status == "SURVIVED":
            survived += 1
        else:
            skipped += 1
    print("mutants: %d killed, %d survived, %d not applied" % (killed, survived, skipped))
    return 0 if not survived and not skipped else 1


if __name__ == "__main__":
    sys.exit(main())
