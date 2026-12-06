#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-24: a deviation of the bench's seam model from the seam (found in the lite core's review). Exits 1 while present (the check model_header_refused_during_own_pulse of
# tests/review/lite/model_lc.inc fails), 0 once the model meets the seam.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.model_defect("model_header_refused_during_own_pulse", "NIT bench (seam model): lite_uart.c lite_port_header() accepts a header while the node's own wake-up pulse is on the bus; spec/lite-core.md section 5 says header() is non-zero while a wake-up pulse is in progress (the model refuses only for a busy bus, and its own pulse does not mark the bus busy)."))
