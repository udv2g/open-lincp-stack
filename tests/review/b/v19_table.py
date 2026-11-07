#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Review check of the V-19 idle-window table (spec revisions 5 to 7): the table, redone with exact rational arithmetic and compared with
what the generator really accepts and refuses. Updated for revision 7: the upper end is OPEN ((n+1)*U < 10 s) and a margin warning
(less than 1 ms to either end) is added; while the generator does not apply it this script exits 1 (RV-B-09), by design.

    python3 -I tests/review/b/v19_table.py          (from the repository root; about 5 seconds, 140 generator runs)

The rule under test is the one of spec/model.md V-19 and spec/config.md section 5: a responder's configured idle time T (integer ms,
4000..10000) becomes n = ceil(T / U) driver ticks of U microseconds; the core puts the node to sleep after more than n*U and by (n+1)*U of
bus inactivity (a counter that starts at n and expires on tick n+1); the generator refuses a build unless n*U >= 4 s and (n+1)*U <= 10 s
(closed window, revision 6), and refuses n > 65535 (V-15). This script re-derives n, the interval and the verdict from the formulas alone
(fractions.Fraction, no float), for U = 500, 1000, 2000 and 3000 us, for the values the spec and tests/test_generator_rules.py name and for a sweep
around both ends, and runs the generator on each case through its command line (`python3 -I`, a throwaway LDF and configuration in a
temporary directory; nothing is written into the repository). It then prints the table and exits 1 on any disagreement between

  * the exact arithmetic and the generator (accept or refuse, the reason class, the tick count n, the interval it prints, the tick count it
    emits into lin_cfg.c), or
  * the exact arithmetic and a verdict that spec/config.md section 5 or tests/test_generator_rules.py states for a named case.

It also lists, as information only (never a disagreement), where the closed/open decision matters and which accepted values would exceed 10 s
if the restart of the idle count came late by the callback latency measured on the bench (0.23 to 0.26 ms).

Note: `python3 -I -m lingen` run from src/ does not find the package (isolated mode ignores PYTHONPATH and the current directory), so the
command line is run as `python3 -I -c` with src/ put on sys.path first and `lingen.__main__.main` called, which is what `-m lingen` runs."""
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
SRC = os.path.join(ROOT, "src")
BOOT = ("import sys; sys.path.insert(0, %r); sys.dont_write_bytecode = True; "
        "from lingen.__main__ import main; sys.exit(main(sys.argv[1:]))" % SRC)

LDF = """LIN_description_file;
LIN_protocol_version = "2.1";
LIN_language_version = "2.1";
LIN_speed = 19.2 kbps;
Nodes {
  Master: M, 1 ms, 0 ms;
  Slaves: S;
}
Signals {
  a: 8, 0, M, S;
  b: 8, 0, S, M;
}
Frames {
  FA: 1, M, 8 {
    a, 0;
  }
  FB: 2, S, 8 {
    b, 0;
  }
}
Node_attributes {
}
Schedule_tables {
  Norm {
    FA delay 10 ms;
    FB delay 10 ms;
  }
}
"""

UNITS = (500, 1000, 2000, 3000)
WINDOW_LO_MS, WINDOW_HI_MS = Fraction(4000), Fraction(10000)
MAX_TICKS = 65535                      # V-15, the core's 16-bit counter
LATENCY_US = 260                       # the upper figure measured for transition-to-callback on the bench: information only

# verdicts the spec and the tests state for named cases: (T ms, U us) -> accepted?  (config.md section 5; test_generator_rules.py)
STATED = {      # spec/config.md section 5, revision 7 (True = accepted)
    (5000, 500): True, (4000, 500): True, (4000, 1000): True, (4000, 2000): True, (4000, 3000): True, (4001, 500): True, (9998, 500): True,
    (9999, 500): True, (10000, 500): False, (9998, 1000): True, (9999, 1000): False, (10000, 1000): False, (9996, 2000): True, (9997, 2000): False,
    (9998, 2000): False, (9999, 2000): False, (9990, 3000): True, (9996, 3000): True, (9997, 3000): False, (10000, 3000): False,
}
# the margin warning of revision 7 (V-19): an accepted configuration with less than 1 ms to either end draws one warning that names 'V-19' and 'margin'
WARNED = {(4000, 500), (4000, 1000), (4000, 2000), (9999, 500)}
NOT_WARNED = {(5000, 500), (4000, 3000), (4001, 500), (9998, 500), (9998, 1000), (9996, 2000), (9996, 3000)}


def exact(t_ms, u_us):
    """(class, n, low_ms, high_ms, accepted) from the formulas alone. class: range | v15 | v19 | ok"""
    if not 4000 <= t_ms <= 10000:
        return ("range", None, None, None, False)
    n = math.ceil(Fraction(t_ms * 1000, u_us))
    low, high = Fraction(n * u_us, 1000), Fraction((n + 1) * u_us, 1000)
    if n > MAX_TICKS:
        return ("v15", n, low, high, False)
    ok = low >= WINDOW_LO_MS and high < WINDOW_HI_MS            # revision 7 (RV-B-09): the upper end is OPEN; revision 6 had `high <= WINDOW_HI_MS`
    return ("ok" if ok else "v19", n, low, high, ok)


def variants(t_ms, u_us):
    """the closed window of revision 6 and the two alternatives with one open end, for the 'where does it matter' list"""
    cls, n, low, high, _ok = exact(t_ms, u_us)
    if cls == "range":                                          # refused before the realised interval is looked at
        return (False, False, False)
    return (low >= WINDOW_LO_MS and high <= WINDOW_HI_MS,       # revision 6: closed at both ends
            low >= WINDOW_LO_MS and high < WINDOW_HI_MS,        # open upper end
            low > WINDOW_LO_MS and high <= WINDOW_HI_MS)        # open lower end


def run_generator(work, t_ms, u_us):
    tag = "%d_%d" % (u_us, t_ms)
    toml = os.path.join(work, "c_%s.toml" % tag)
    out = os.path.join(work, "out_%s" % tag)
    with open(toml, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('[core]\ntimeout_unit_us = %d\n[interface.LI0]\nnode = "S"\nrole = "responder"\nhardware = 0\nidle_timeout_ms = %d\n' % (u_us, t_ms))
    res = subprocess.run([sys.executable, "-I", "-c", BOOT, "--ldf", os.path.join(work, "c.ldf"), "--config", toml, "--out", out],
                         capture_output=True, text=True, env={"PATH": os.environ.get("PATH", "")})
    emitted = None
    if res.returncode == 0:
        with open(os.path.join(out, "lin_cfg.c"), encoding="utf-8") as fh:
            m = re.search(r"s_lin_ids_LI0, (\d+)U,", fh.read())
        emitted = int(m.group(1)) if m else None
    err = res.stderr
    if res.returncode == 0:
        return ("ok", None, None, None, emitted, res.returncode, err)
    m = re.search(r"V-19: idle_timeout_ms (\d+) at timeout_unit_us (\d+) is (\d+) ticks and realises the interval \(([0-9.]+) ms, ([0-9.]+) ms\]", err)
    if m:
        return ("v19", int(m.group(3)), Fraction(m.group(4)), Fraction(m.group(5)), None, res.returncode, err)
    if "V-19: a responder goes to sleep after 4000..10000 ms" in err:
        return ("range", None, None, None, None, res.returncode, err)
    if "V-15" in err:
        return ("v15", None, None, None, None, res.returncode, err)
    return ("other", None, None, None, None, res.returncode, err)


def case_list():
    cases = set()
    for u in UNITS:
        for t in list(range(3999, 4004)) + [4500, 5000, 6000, 7000, 8000, 9000, 9500] + list(range(9980, 10002)):
            cases.add((t, u))
        # every T in 4000..10000 where a one-ended variant of the rule would decide differently (computed exactly, then run for real)
        for t in range(4000, 10001):
            v = variants(t, u)
            if v[0] != v[1] or v[0] != v[2]:
                cases.add((t, u))
    cases.update(STATED)
    cases.update(WARNED)
    cases.update(NOT_WARNED)
    cases.add((9997, 2000))              # same n as 9998 at 2000 us: also ends exactly at 10.000 s
    cases.update({(10000, 1), (4000, 1), (6553, 100), (6554, 100)})     # V-15 (n > 65535) comes before V-19; test_generator_rules.py names (10000, 1)
    return sorted(cases, key=lambda c: (c[1], c[0]))


def main():
    cases = case_list()
    bad = []
    with tempfile.TemporaryDirectory(prefix="v19_table_") as work:
        with open(os.path.join(work, "c.ldf"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(LDF)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda c: run_generator(work, c[0], c[1]), cases))

    print("V-19 idle window, exact arithmetic against the generator (T = idle_timeout_ms, U = core.timeout_unit_us)")
    print("rule of revision 6: n = ceil(T/U);  n*U >= 4 s  and  (n+1)*U <= 10 s;  realised interval (n*U, (n+1)*U];  n <= 65535 (V-15)")
    print("columns: closed = revision 6 (both ends closed); open-hi = (n+1)*U < 10 s; open-lo = n*U > 4 s; gen = what the generator did\n")
    last_u = None
    matters = {}
    late = {}
    for (t, u), got in zip(cases, results):
        cls, n, low, high, ok = exact(t, u)
        v_closed, v_openhi, v_openlo = variants(t, u)
        gcls, gn, glow, ghigh, gemit, rc, err = got
        problems = []
        if (rc == 0) != ok:
            problems.append("generator %s, exact arithmetic says %s" % ("accepts" if rc == 0 else "refuses", "accept" if ok else "refuse"))
        if gcls != cls:
            problems.append("reason class: generator %s, exact %s" % (gcls, cls))
        if cls == "v19" and (gn, glow, ghigh) != (n, low, high):
            problems.append("interval: generator n=%s (%s, %s] ms, exact n=%s (%s, %s] ms" % (gn, glow, ghigh, n, low, high))
        if cls == "ok" and gemit != n:
            problems.append("emitted tick count %s, exact n=%s" % (gemit, n))
        margin_expected = ok and (low - WINDOW_LO_MS < 1 or WINDOW_HI_MS - high < 1)
        warned = rc == 0 and ("V-19" in err and "margin" in err.lower())
        if rc == 0 and warned != margin_expected:
            problems.append("margin warning: generator %s, exact arithmetic says %s" % ("warns" if warned else "is silent", "warn" if margin_expected else "no warning"))
        if (t, u) in WARNED and not margin_expected or (t, u) in NOT_WARNED and margin_expected:
            problems.append("the spec's own table disagrees with exact arithmetic about the margin warning of this case")
        if (t, u) in STATED and STATED[(t, u)] != ok:
            problems.append("the spec/test states %s for this case, exact arithmetic says %s" % (STATED[(t, u)], ok))
        if problems:
            bad.append(((t, u), problems))
        if cls == "ok" and (n + 1) * u + LATENCY_US > 10000 * 1000:
            late.setdefault(u, []).append(t)
        if v_closed != v_openhi or v_closed != v_openlo:
            matters.setdefault(u, []).append((t, "hi" if v_closed != v_openhi else "lo"))
        if u != last_u:
            print("--- U = %d us ---" % u)
            print("  %6s %6s  %-22s %-7s %-7s %-7s %-7s %s" % ("T ms", "n", "interval (ms]", "closed", "open-hi", "open-lo", "gen", "agree"))
            last_u = u
        if t >= 9990 or t <= 4001 or (t, u) in STATED or u not in UNITS or any(w[0] == t for w in matters.get(u, [])):
            interval = "(%s, %s]" % (float(low), float(high)) if low is not None else "-"
            if cls == "v15":                      # V-15 refuses before the window is looked at: the three rule columns do not apply
                v_cols = ("-", "-", "-")
            else:
                v_cols = tuple("accept" if v else "refuse" for v in (v_closed, v_openhi, v_openlo))
            print("  %6d %6s  %-22s %-7s %-7s %-7s %-7s %s" % (
                t, n if n is not None else "-", interval, v_cols[0], v_cols[1], v_cols[2],
                "accept" if rc == 0 else "refuse(%s)" % gcls, "yes" if not problems else "NO"))

    print("\nwhere the closed/open decision matters (T in 4000..10000 ms; accepted by revision 6, refused by a rule with that end open):")
    for u in UNITS:
        hi = [t for t, w in matters.get(u, []) if w == "hi"]
        lo = [t for t, w in matters.get(u, []) if w == "lo"]
        top = max((t for t in range(4000, 10001) if exact(t, u)[4]), default=None)
        print("  U=%4d us: upper end exactly 10.000 s for T = %s; lower end exactly 4.000 s for T = %s; largest accepted T = %s ms"
              % (u, hi or "none", lo or "none", top))
    print("\ninformation only: accepted values whose worst case would pass 10 s if the idle count restarted %d us after the last transition" % LATENCY_US)
    print("(0.23 to 0.26 ms measured from the transition to the callback; (n+1)*U + latency > 10 s):")
    for u in UNITS:
        print("  U=%4d us: T = %s" % (u, late.get(u) or "none"))
    c3000 = exact(10000, 3000)
    print("\nprose check, not a disagreement: lincp-profile.md LP-8.3 says 10000 ms at U = 3000 us gives 3334 ticks, '10.002 s at the latest'; exact: n = %d, the node"
          " sleeps after more than %s ms and by %s ms, so 10.002 s is the earliest, 10.005 s the latest" % (c3000[1], float(c3000[2]), float(c3000[3])))

    print("\ncases run: %d generator runs; disagreements: %d" % (len(cases), len(bad)))
    for (t, u), problems in bad:
        print("DISAGREE T=%d ms U=%d us: %s" % (t, u, "; ".join(problems)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
