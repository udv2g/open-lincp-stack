# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The interrupt-model check (docs/PORT-CONTRACT.md "The interrupt model"): for every build the portspec lists ([[interrupt_model]]: its defines and the model it declares),
the engine's unit of the vendored tree is preprocessed and LINP_IRQ_MODEL, as the engine has it after the hardware layer, must be that model (I1); the port's declared
model (the manifest's `interrupt_model`, schema 2, or the portspec's `interrupt_model_declared`) must be the model of its first build, the port as it is shipped, and a port that declares none fails (I2).
The engine itself refuses a declared model that does not match the build (an #error, engine_switches.py). Returns a list of problems."""
from portspec import resolve

VALUES = {"1": "ONE_LEVEL", "2": "RAISED_DOORBELL"}


def model_of(port, build):
    macros = port.macros(port.spec["engine_unit"], build.get("defines", []), build.get("undefines", []))
    if "LINP_IRQ_MODEL" not in macros:
        return None
    body = resolve(macros, "LINP_IRQ_MODEL").strip("() ")
    return VALUES.get(body.rstrip("uU"), body)


def check(port):
    problems = []
    builds = port.spec.get("interrupt_model", [])
    if not builds:
        return ["I1 %s: the portspec lists no [[interrupt_model]] build" % port.name]
    for b in builds:
        try:
            got = model_of(port, b)
        except RuntimeError as exc:
            problems.append("I1 %s, %s: the engine's unit does not preprocess: %s" % (port.name, b.get("build"), str(exc)[:300]))
            continue
        if got != b.get("model"):
            problems.append("I1 %s, %s: the portspec says %s, the build is %s" % (port.name, b.get("build"), b.get("model"), got))
    declared = port.manifest.get("interrupt_model") if (port.manifest and port.manifest.get("schema") == 2) else port.spec.get("interrupt_model_declared")
    if declared is None:
        problems.append("I2 %s: the port declares no interrupt model (schema 2: the manifest's interrupt_model; schema 1: the portspec's interrupt_model_declared)" % port.name)
    elif declared != builds[0].get("model"):
        problems.append("I2 %s: the port declares %s, its shipped build is %s" % (port.name, declared, builds[0].get("model")))
    return problems
