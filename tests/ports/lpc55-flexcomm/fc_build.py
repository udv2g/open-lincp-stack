# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helper for the FLEXCOMM port's host tests (ports/lpc55-flexcomm/): the unmodified bench programs of tests/bench/ linked with the byte engine and CPU side of
ports/common/engine/ (the shared sources, through the wrappers of ports/lpc55-flexcomm/src), the port's own HAL and interrupt routines, over the register-level models of
tests/ports/lpc55-flexcomm/sim/ (the Flexcomm USART with its FIFOs, the CTIMER, the NVIC, SYSCON, IOCON), instead of the bench's own driver model (-DVB_EXTERNAL_DRIVER).
All three LIN slots are enabled and mapped to Flexcomm modules 5, 2 and 3 (the bench's hardware instances 0, 1 and 2), so that the slot-to-module mapping is never the identity."""
import glob
import os
import re

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
from support import STUBS, compilers, core_copy, generate_into, patch_macros, read, run, sanitizer_flags, write
import bench_scenario

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = support.ROOT
BENCH = os.path.join(support.HERE, "bench")
PORT = os.path.join(ROOT, "ports", "lpc55-flexcomm")
SHARED = os.path.join(ROOT, "ports", "common", "engine")                    # the byte engine, the CPU side and the seam, shared and not copied
SIM = os.path.join(HERE, "sim")
FIXTURES = support.FIXTURES

PORT_SOURCES = ["linp_engine_flexcomm.c", "linp_cpu_flexcomm.c", "linp_seam_flexcomm.c", "linp_hal_flexcomm.c", "linp_isr_flexcomm.c"]    # wrappers of the shared sources, and the port's own
# the build the tests use unless a test says otherwise: three slots on modules 5, 2 and 3, the core's NVIC priority 2, the 12 MHz function clock and a 12 MHz tick timer (the reset state)
DEFAULTS = ["LINP_SCI0_ENABLED=1", "LINP_SCI1_ENABLED=1", "LINP_SCI2_ENABLED=1", "LINP_SLOT0_FLEXCOMM=5", "LINP_SLOT1_FLEXCOMM=2", "LINP_SLOT2_FLEXCOMM=3", "LINP_NVIC_PRIO=2"]
# the flags the port's files are held to: the strictest the repository uses (-std=c99 -Wall -Wextra) plus the ones that find the C a 16-bit compiler would reject
STRICT = ["-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement",
          "-Wundef", "-Wcast-qual", "-Wpointer-arith", "-Wwrite-strings"]


def core_sources(core):
    return (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) + sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
            sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) + [os.path.join(core, "lowlevel", "lin.c")])


def compile_one(cc, src, obj, flags, incs, ours_dirs):
    r = run([cc] + flags + incs + ["-c", src, "-o", obj])
    if r.returncode != 0:
        raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:4000]))
    ours = [l for l in r.stderr.splitlines() if ("warning" in l) and any(d in l for d in ours_dirs)]
    if ours:
        raise AssertionError("warnings in our files:\n" + "\n".join(ours))


def merged_defines(port_defines):
    """the default build's definitions, with those of `port_defines` replacing the ones of the same name"""
    names = {x.split("=")[0] for x in port_defines}
    return [d for d in DEFAULTS if d.split("=")[0] not in names] + list(port_defines)


def build(cc, d, config_toml, bench_c, extra=(), patches=True, ldf=None, defines=(), port_defines=(), extra_sources=(), strict=True, port=None, sim=None):
    """Build bench program `bench_c` (tests/bench/) or another C program (an absolute path) against the port. Returns the executable's path. `port` and `sim` name another copy of
    ports/lpc55-flexcomm/ and of the models (the mutation tests build a changed copy: fc_port_mutations.py)."""
    port = port or PORT
    sim = sim or SIM
    core = core_copy(os.path.join(d, "core"), patches=patches)
    includes = [os.path.join(core, sub) for sub in ("include", "coreapi", "transport")]
    gen = os.path.join(d, "gen")
    if not patches:
        text = re.sub(r"(?m)^patches\s*=.*\n", "", read(config_toml))
        config_toml = write(d, "stock.toml", text)
    generate_into(ldf or support.BUS_LDF, config_toml, gen)
    write(gen, "bench_expect.h", bench_scenario.bench_expect())
    with open(os.path.join(gen, "frames.json"), encoding="utf-8") as fh:
        write(gen, "bench_layout.h", bench_scenario.bench_layout(fh.read()))
    exe = os.path.join(d, "portbench")
    pdef = merged_defines(port_defines)
    base_flags = ["-std=c99", "-Wall", "-Wextra", "-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + (patch_macros() if patches else []) + list(extra) + \
        ["-D%s" % x for x in defines] + ["-D%s" % x for x in pdef]         # the bench programs include the port's HAL header too (the scenarios read its constants)
    # ports/lpc55-flexcomm/include, then the shared engine (ports/common/engine): the shared sources must get this port's linp_hal.h
    incs = ["-I" + p for p in [gen, STUBS, BENCH, os.path.join(port, "include"), os.path.join(SHARED, "include"), os.path.join(SHARED, "src"), sim] + includes]
    objs = []
    bench_src = bench_c if os.path.isabs(bench_c) else os.path.join(BENCH, bench_c)
    plain = core_sources(core) + [os.path.join(gen, "lin_cfg.c"), bench_src]
    for src in plain:
        obj = os.path.join(d, "o_" + os.path.basename(src) + ".o")
        compile_one(cc, src, obj, base_flags, incs, [BENCH, gen, HERE])
        objs.append(obj)
    # the bus model without its own driver, plus the external-node hook
    obj = os.path.join(d, "o_vbus.o")
    compile_one(cc, os.path.join(BENCH, "vbus.c"), obj, base_flags + ["-DVB_EXTERNAL_DRIVER"], incs, [BENCH, gen])
    objs.append(obj)
    # the port: held to the strict flags; the models are test code
    pflags = (STRICT if strict else ["-std=c99", "-Wall", "-Wextra"]) + ["-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + list(extra) + ["-D%s" % x for x in pdef] + ["-D%s" % x for x in defines]
    for name in PORT_SOURCES:
        src = os.path.join(port, "src", name)
        obj = os.path.join(d, "o_" + name + ".o")
        compile_one(cc, src, obj, pflags, incs, [port, SHARED])
        objs.append(obj)
    for src in [os.path.join(sim, "sim.c")] + list(extra_sources):
        obj = os.path.join(d, "o_" + os.path.basename(src) + ".o")
        compile_one(cc, src, obj, base_flags, incs, [HERE])
        objs.append(obj)
    r = run([cc] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:4000])
    return exe


def cc_or_skip():
    ccs = compilers()
    return ccs[0] if ccs else None
