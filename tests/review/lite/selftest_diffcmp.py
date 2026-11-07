# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Self-test of diffcmp.py: tolerated differences are tolerated, the others are reported. python3 -I tests/review/lite/selftest_diffcmp.py"""
import copy
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diffcmp

base = {
    "wire": [{"t": 1000, "bus": 0, "id": 16, "bytes": [1, 2, 3, 4, 5, 6, 7, 8, 0x55]}, {"t": 12000, "bus": 0, "id": 15, "bytes": [9, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x11]}],
    "ticks": [{"n": 1, "ifc": 0, "ret": 0, "flags": {"A": 0}, "sig": {"s": 1}, "status": 0x0018, "state": "IDLE"},
              {"n": 2, "ifc": 0, "ret": 1, "flags": {"A": 1}, "sig": {"s": 2}, "status": 0x0000, "state": "IDLE"}],
    "pre": [{"n": 2, "ifc": 0, "flags": {"A": 0}}],
    "sleep": [{"t": 5000000, "ifc": 1, "last_event_t": 0}],
    "wake": [],
}
cfg = {"U_us": 500, "idle_ticks": {1: 9999}, "carrier_bits": {15: (7, 0)}}
cfg["idle_ticks"][1] = 9999
base["sleep"][0]["t"] = 9999 * 500 + 200      # inside (n*U, (n+1)*U]
ok = []


def case(name, mutate, expect_rules, c=cfg):
    other = copy.deepcopy(base)
    mutate(other)
    got = sorted(set(r for r, _ in diffcmp.compare(base, other, c)))
    status = "ok" if got == sorted(expect_rules) else "WRONG (got %s, wanted %s)" % (got, sorted(expect_rules))
    ok.append(status == "ok")
    print("%-52s %s" % (name, status))


case("identical logs", lambda o: None, [])
case("carrier bit differs on the wire (tolerated, rule 3)", lambda o: o["wire"][1]["bytes"].__setitem__(7, 0xFE) or o["wire"][1]["bytes"].__setitem__(8, 0x12), [])
case("a data byte differs", lambda o: o["wire"][0]["bytes"].__setitem__(2, 9), ["wire"])
case("a slot starts 1 us later", lambda o: o["wire"][0].__setitem__("t", 1001), ["slot-start"])
case("status bit 3 differs", lambda o: o["ticks"][0].__setitem__("status", 0), ["status"])
case("status bit 0 differs (outside the mask, tolerated)", lambda o: o["ticks"][1].__setitem__("status", 0x0001), [])
case("flag differs after the tick", lambda o: o["ticks"][1]["flags"].__setitem__("A", 0), ["tick"])
case("lite flag set before the tick (superset, tolerated)", lambda o: o["pre"][0]["flags"].__setitem__("A", 1), [])
hi = copy.deepcopy(base)
hi["pre"][0]["flags"]["A"] = 1
r = sorted(set(x for x, _ in diffcmp.compare(hi, base, cfg)))
ok.append(r == ["pre-flag"])
print("%-52s %s" % ("open flag set before the tick, lite not", "ok" if r == ["pre-flag"] else "WRONG %s" % r))
case("sleep 400 us later (within U, tolerated)", lambda o: o["sleep"][0].__setitem__("t", base["sleep"][0]["t"] + 250), [])
case("sleep 600 us later (outside U)", lambda o: o["sleep"][0].__setitem__("t", base["sleep"][0]["t"] + 600), ["sleep", "sleep-window"])
case("a node that never slept", lambda o: o["sleep"].clear(), ["sleep"])
case("sleep before n*U (a 4 s violation)", lambda o: o["sleep"][0].__setitem__("t", 9999 * 500 - 1), ["sleep-window"])
print("self-test: %d of %d cases right" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
