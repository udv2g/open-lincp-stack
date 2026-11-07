#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""RV-F-A6 (MINOR, port tests and docs): the host models are documented as having an XGATE semaphore register and the interrupt controller's priority rule; the code has neither

Claim: tests/ports/s12x-xgate/README.md says the models implement "the XGATE (software trigger, channel flags, priorities, run-to-completion threads, the SIF leg to the CPU at INT_XGPRIO, XGSEM)
and the interrupt controller's priority rules (a request must be greater than the running level)"; DESIGN.md 3.4 says "the host models implement the register interface they would need" for the
semaphores; include/linp_config.h defines LINP_XGSEM ("the XGATE hardware semaphore the CPU takes while it re-initialises an SCI") although DESIGN.md says no semaphore is used. In
tests/ports/s12x-xgate/sim/sim.c there is no XGSEM register and no semaphore state, `INT_XGPRIO` is a constant 1 returned to the port, the CPU leg (cpu_dispatch) runs the hand-off and tick
routines one after the other with no running-level comparison and no nesting, and LINP_XGSEM is used nowhere. Consequence: the single-context assumption of DESIGN.md 3.1 (the RTI, the hand-offs
and the tick are at one CPU level and never preempt each other, RM 6.4.2, p. 272) is asserted, not tested: nothing in the host suite could fail if INT_XGPRIO were different from the RTI's
level, if a level-4 interrupt (console, tunnel) preempted a hand-off, or if the main loop were interrupted inside the port's CPU code (the testpoints only interleave the XGATE with the CPU producer).
Run from the repository root: python3 -I tests/review/port/f2/repro_RV-F-A6.py   (exit 1 while the documents claim what the models do not have, 0 when they agree; instant)
"""
import os
import re
import sys

sys.dont_write_bytecode = True       # do not leave bytecode of portlib or of the modules of tests/ behind
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import portlib  # noqa: E402


def main():
    readme = portlib.read(os.path.join(portlib.PORT_TESTS, "README.md"))
    sim = portlib.read(os.path.join(portlib.PORT_TESTS, "sim", "sim.c"))
    simh = portlib.read(os.path.join(portlib.PORT_TESTS, "sim", "sim.h"))
    cfg = portlib.read(portlib.port_file("include", "linp_config.h"))
    claims = []
    if re.search(r"XGSEM", readme):
        claims.append("tests/ports/s12x-xgate/README.md names XGSEM among what the models implement")
    if re.search(r"priority rules.*greater than the running level|greater\*? than the running level", readme, flags=re.S):
        claims.append("README.md says the models implement the interrupt controller's rule 'a request must be greater than the running level'")
    has_sem = re.search(r"xgsem|semaphore", sim + simh, flags=re.I) is not None
    has_level = re.search(r"\bipl\b|running level|cur_level|cpu_level|PRIOLVL", sim, flags=re.I) is not None
    xgprio_const = re.search(r"sim\.xgprio\s*=\s*1U", sim) is not None and not re.search(r"xgprio\s*=\s*[^1U;\s]", sim)
    xgsem_used = len(re.findall(r"LINP_XGSEM", portlib.read(portlib.port_file("src", "linp_cpu.c")) + portlib.read(portlib.port_file("src", "linp_engine.c")) +
                                portlib.read(portlib.port_file("include", "linp_hal.h")))) > 0
    print("claims:" + "".join("\n  - " + c for c in claims) if claims else "claims: none found in the README (it has been corrected)")
    print("sim.c has a semaphore register or state: %s" % has_sem)
    print("sim.c compares a request's level with a running CPU level: %s (INT_XGPRIO is a constant 1: %s)" % (has_level, xgprio_const))
    print("LINP_XGSEM (defined in linp_config.h: %s) is used by the port: %s" % ("yes" if "LINP_XGSEM" in cfg else "no", xgsem_used))
    if (claims and (not has_sem or not has_level)) or ("LINP_XGSEM" in cfg and not xgsem_used):
        return portlib.PRESENT
    return portlib.FIXED


if __name__ == "__main__":
    sys.exit(main())
