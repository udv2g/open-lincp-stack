# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The RAM-budget settings check (docs/PORT-CONTRACT.md "The switches", "Settings every new port decides", version 1):

  T1  a port whose cpu is an 8-bit one ships with the engine's trace off: LINP_TRACE_DEPTH 0 in force in its engine unit when the portspec's defines do not set
      it (the trace ring is 8 + 6 x LINP_TRACE_DEPTH bytes of linp_glob, 104 at the default 16). Other ports may keep it; the check says what they ship.
Returns a list of problems."""
import os

from portspec import resolve

EIGHT_BIT = {"hcs08", "s08", "hc08", "avr", "8051", "stm8"}


def trace_depth(port):
    macros = port.macros(port.spec["engine_unit"], undef=["LINP_TRACE_DEPTH", "LINP_XG_TRACE"])
    return int(resolve(macros, "LINP_TRACE_DEPTH").strip("()").rstrip("uUlL") or "0", 0), resolve(macros, "LINP_XG_TRACE")


def check(port):
    if str(port.get("cpu", "")).lower() not in EIGHT_BIT:
        return []
    depth, _ = trace_depth(port)
    if depth != 0:
        return ["T1 %s: an 8-bit port ships with LINP_TRACE_DEPTH %d (%d bytes of RAM for the trace ring): set it to 0 in the port's configuration"
                % (port.name, depth, 8 + 6 * depth)]
    return []
