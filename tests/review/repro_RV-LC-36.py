#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-36: MINOR open core, found by the differential run of the lite core's review. Exits 1 while the open core's commander answers another node's
# id-60 header with a go-to-sleep command (data byte 0 = 0) that it never scheduled, and the cluster sleeps; 0 once it does not. The lite core does not answer.
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_diff  # noqa: E402

logs = repro_diff.run_both(["0 F 0", "0 I 0", "0 I 1", "20000 H 0 60"], 60000)
o = [f for f in logs["open8"]["wire"] if f["id"] == 60]
l = [f for f in logs["lite"]["wire"] if f["id"] == 60]
print("another node's header for id 60 (MasterReq) on a parked commander: open core response %s, sleeps %s; lite core response %s, sleeps %s"
      % (o[0]["bytes"] if o else None, sorted(set(s["ifc"] for s in logs["open8"]["sleep"])), l[0]["bytes"] if l else None, sorted(set(s["ifc"] for s in logs["lite"]["sleep"]))))
print("The open core's commander answers a header of a frame it publishes with the response buffer of its own last header of that frame (all zeros before its first "
      "go-to-sleep slot); for id 60 that is a go-to-sleep command, so every node on the bus sleeps although no application asked for it (LP-8.2: the command is sent in "
      "the go-to-sleep slot). Two masters on one bus are not LIN, but a tester's header is.")
bad = bool(o) and len(o[0]["bytes"]) == 9 and o[0]["bytes"][0] == 0 and logs["open8"]["sleep"]
print("DEFECT PRESENT" if bad else "fixed")
sys.exit(1 if bad else 0)
