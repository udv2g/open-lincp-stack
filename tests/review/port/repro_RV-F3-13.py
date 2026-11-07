#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
# RV-F3-13: LOW test gap of the S12X port's host tests, found by mutating the port (docs/reviews/parts/f3-port-mutants.md).
# Exits 1 while mutant(s) C23 survive the repository's tests for the port, 0 once the repository's tests kill them, 2 if the harness cannot run
# (the UNMUTATED port does not build or fails its own tests: never a kill).
import os
import sys

sys.dont_write_bytecode = True      # a reproducer must not touch the repository (no __pycache__)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repro_lib  # noqa: E402

sys.exit(repro_lib.report_gap(['C23'], "LOW (candidate port defect, found as a survivor): LIN_DRV_GetTransmitStatus returns 0 remaining for an 8-byte response (the condition is `n < 8U`, which excludes n = 8) where the bench's driver model returns n + 1 - sent. The core never calls it. Mutant C23 (`n <= 8U`) survives because no test asks. transmit_status_counts_down_8_bytes (strict expected failure on the port today) passes on C23; the 2-byte twin passes on both.", 'transmit_status_counts_down_8_bytes (strict expected failure)'))
