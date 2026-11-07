#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-D1-05 (MINOR, core): l_ifc_wake_up does not restart the responder's idle count; it relies on the driver raising an event for the node's own wake-up pulse

Claim: the idle counter is reloaded only inside the driver callback (lowlevel/lin.c:609); lin_lld_tx_wake_up (:233-252) and l_ifc_wake_up
(coreapi/lin_common_api.c:465-470) do not touch it. A responder that the application put to sleep 4.9 s into its count and then wakes itself falls asleep
again 0.1 s later in the bench model (whose own wake-up pulse raises no event on the sender); the profile gives a woken node its full 5 s (LP-8.3). Port
contract: the node's own wake-up must raise an event, or the core should reload.
Reference: spec/lincp-profile.md LP-8.3, LP-11.6; lowlevel/lin.c; tests/bench/vbus.c LIN_DRV_SendWakeupSignal
Run from the repository root: python3 -I tests/review/repro_RV-D1-05.py   (exit 1 while the defect is present, 0 when fixed, 2 if the
harness could not run; about 5 s; builds in a scratch directory and removes it; LINTOOLS_PAIR_SNAPSHOT=DIR builds against a checked-out copy
of the repository instead of the working tree)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "d1"))
import d1lib  # noqa: E402


def main():
    return d1lib.repro(__doc__.splitlines()[2],
                       [dict(cfile="d1_pair.c", scenario="wake_up_restarts_idle_count")])


if __name__ == "__main__":
    sys.exit(main())
