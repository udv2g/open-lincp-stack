# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Seeded random bus traces for the differential harness. A trace is a list of stimuli in virtual time; the same trace is replayed on
the open core (patches 0001 to 0007) and on the lite core by an executor on each side (the open side over tests/bench/vbus.c, the lite side over the lite seam model), and the two
logs go to diffcmp.compare. The generator knows nothing of either core. Stimulus kinds (args in the dict):

    sch_set (ifc, sched, entry)   app_write (ifc, signal, value)   flag_clear (ifc, frame)   flag_take (ifc, frame)   goto_sleep (ifc)   wake_up (ifc)   init (ifc)
    fault (bus, nth_frame, byte, op: flip|clear|drop, mask)   foreign_header (bus, id)   foreign_frame (bus, id, data)   pulse (bus, us)   hold_dominant (bus, us)   silence (us)
    mute (bus, on)   first_header (lost|processed)

    python3 -I tests/review/lite/trace_gen.py SEED [N]        prints N traces (default 1) as JSON lines
"""
import json
import random
import sys

sys.dont_write_bytecode = True
FAULT_OPS = ("flip", "clear", "drop")
SCHEDULES = ("Ver", "Init", "Op", "Op252", "Op3", "NULL")


def trace(seed, ifcs=2, length_ms=3000):
    rnd = random.Random(seed)
    t = 0
    out = [{"t": 0, "k": "first_header", "v": rnd.choice(("lost", "processed"))}]
    for ifc in range(ifcs):
        out.append({"t": 0, "k": "init", "ifc": ifc})
        out.append({"t": 0, "k": "sch_set", "ifc": ifc, "sched": rnd.choice(SCHEDULES[:3]), "entry": 0})
    while t < length_ms * 1000:
        t += rnd.choice((300, 1000, 1083, 4000, 13000, 52000, 250000))
        r = rnd.random()
        ifc = rnd.randrange(ifcs)
        if r < 0.25:
            out.append({"t": t, "k": "sch_set", "ifc": ifc, "sched": rnd.choice(SCHEDULES), "entry": rnd.choice((0, 1, 2))})
        elif r < 0.45:
            out.append({"t": t, "k": "app_write", "ifc": ifc, "signal": "s%d" % rnd.randrange(8), "value": rnd.randrange(65536)})
        elif r < 0.55:
            out.append({"t": t, "k": rnd.choice(("flag_clear", "flag_take")), "ifc": ifc, "frame": rnd.randrange(22)})
        elif r < 0.75:
            out.append({"t": t, "k": "fault", "bus": ifc, "nth_frame": rnd.randrange(1, 6), "byte": rnd.randrange(12), "op": rnd.choice(FAULT_OPS), "mask": 1 << rnd.randrange(8)})
        elif r < 0.82:
            out.append({"t": t, "k": "foreign_header", "bus": ifc, "id": rnd.randrange(64)})
        elif r < 0.88:
            out.append({"t": t, "k": "foreign_frame", "bus": ifc, "id": rnd.randrange(60), "data": [rnd.randrange(256) for _ in range(rnd.randrange(1, 9))]})
        elif r < 0.93:
            out.append({"t": t, "k": "pulse", "bus": ifc, "us": rnd.choice((100, 149, 151, 250, 400, 5000, 6000))})
        elif r < 0.96:
            out.append({"t": t, "k": "goto_sleep", "ifc": ifc})
        elif r < 0.98:
            out.append({"t": t, "k": "wake_up", "ifc": ifc})
        else:
            out.append({"t": t, "k": "silence", "us": rnd.choice((4100000, 4900000, 5100000, 9900000))})
            t += out[-1]["us"]
    return {"seed": seed, "stimuli": out}


if __name__ == "__main__":
    seed = int(sys.argv[1])
    for i in range(int(sys.argv[2]) if len(sys.argv) > 2 else 1):
        print(json.dumps(trace(seed + i), sort_keys=True))
