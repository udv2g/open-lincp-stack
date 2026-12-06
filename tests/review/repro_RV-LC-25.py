#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-25: a deviation of the bench's seam model from the seam (found in the lite core's review). Exits 1 while present (the check model_pulse_edge_is_activity of
# tests/review/lite/model_lc.inc fails), 0 once the model meets the seam.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.model_defect("model_pulse_edge_is_activity", "NIT bench (seam model): lite_uart.c gives an awake node no event for a dominant pulse (ext_on_pulse acts only in sleep); spec/lite-core.md section 5 requires ACTIVITY for any edge in every mode but sleep (LP-11.9), so no scenario can show the lite core restarting its idle count on a pulse (the built-in model of vbus.c has the same limit for the open core, documented in vbus.h)."))
