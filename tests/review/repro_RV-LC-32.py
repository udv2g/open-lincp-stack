#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-LC-32: MINOR test gap (lite bench), found by mutating the lite core in the lite core's review: mutant LD13.
# Exits 1 while LD13 survives the repository's lite bench, 0 once something kills it, 3 if the kill scenario kill_every_carrier_carries_it of tests/review/lite/carriers_lc.inc (built on fixtures/bus2carriers.ldf)
# does not pass on the core and fail on the mutant.
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lite"))
import repro_lc  # noqa: E402

sys.exit(repro_lc.gap('LD13', 'kill_every_carrier_carries_it', 'MINOR test gap (lite bench, fixtures): LP-7.2: response_error has the same value in every carrier frame and any successful carrier clears it. Every fixture in the tree gives the responder one carrier (J3068/2 has two), so a core that writes only the first carrier survives; tests/review/lite/fixtures/bus2carriers.ldf packs RespError into RespB too.', two_carriers=True))
