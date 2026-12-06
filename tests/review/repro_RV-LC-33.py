#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-33: a defect of the bench's bus model found by the differential harness of the lite core's review. Exits 1 while present (the
# check model_dropped_byte_is_no_transition of tests/review/lite/model_lc.inc fails), 0 once fixed.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.model_defect("model_dropped_byte_is_no_transition", "NIT bench (bus model): tests/bench/vbus.c deliver_byte() advances the bus's last edge before it applies the faults, so a byte that a VB_FAULT_DROP removes for every node (for its sender 'the bus was not driven', vbus_ext.h) still counts in vb_last_transition_ns(), the origin of the idle window: an idle-window check measured from it is early by up to a byte. Seen in 5 of 2100 traces of this review's harness (the lite core slept 0.16 to 0.52 ms 'early'; without the drop faults the window holds) and in the constructed 'break with no sync' kind."))
