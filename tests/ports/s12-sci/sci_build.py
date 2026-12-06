# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helper for the CPU-engine S12 port's host tests (ports/s12-sci/): the unmodified bench programs of tests/bench/ linked with the byte engine and CPU side of
ports/common/engine/ (the shared sources, through the wrappers of ports/s12-sci/src), the port's own HAL functions and interrupt routines, over the register-level models of
tests/ports/s12-sci/sim/ (the S12SCIV5, the interrupt module, the PIT or TIM of the PART being built), instead of the bench's own driver model (-DVB_EXTERNAL_DRIVER).
PART is XET256 or G96: one HAL, one part table each; the models differ where the parts do."""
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
PORT = os.path.join(ROOT, "ports", "s12-sci")
SHARED = os.path.join(ROOT, "ports", "common", "engine")                    # the byte engine, the CPU side and the seam, shared and not copied
COMMON_HAL = os.path.join(ROOT, "ports", "common", "hal")             # linp_sci_v5.h, the S12SCIV5 register sequences
SIM = os.path.join(HERE, "sim")
FIXTURES = support.FIXTURES

PORT_SOURCES = ["linp_engine_s12sci.c", "linp_cpu_s12sci.c", "linp_seam_s12sci.c", "linp_hal_s12sci.c", "linp_isr_s12sci.c"]    # wrappers of the shared sources, and the port's own
PARTS = {"XET256": ["LINP_PART_XET256=1", "LINP_BUS_HZ=48000000UL"], "G96": ["LINP_PART_G96=1", "LINP_BUS_HZ=24000000UL"]}   # the usual bus clock of each part
# the flags our own files are held to: the strictest the repository uses (-std=c99 -Wall -Wextra) plus the ones that find the C a 16-bit compiler would reject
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


def build(cc, d, config_toml, bench_c, extra=(), patches=True, ldf=None, defines=(), port_defines=(), extra_sources=(), strict=True, part="XET256"):
    """Build bench program `bench_c` (tests/bench/) or another C program (an absolute path) against the port. Returns the executable's path."""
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
    part_defs = [d for d in PARTS[part] if d.split("=")[0] not in [x.split("=")[0] for x in port_defines]]      # a port define (a different bus clock) replaces the part's default
    base_flags = ["-std=c99", "-Wall", "-Wextra", "-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + (patch_macros() if patches else []) + list(extra) + ["-D%s" % x for x in defines] + \
        ["-D%s" % x for x in part_defs] + ["-D%s" % x for x in port_defines]      # the bench programs include the port's HAL header too (the scenarios of c/port_bench_sci.c read its part table)
    # ports/s12-sci/include, then the shared engine and ports/common/hal (the S12SCIV5 sequences): the shared sources must get this port's linp_hal.h
    incs = ["-I" + p for p in [gen, STUBS, BENCH, os.path.join(PORT, "include"), os.path.join(SHARED, "include"), COMMON_HAL, os.path.join(SHARED, "src"), SIM] + includes]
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
    pdef_all = part_defs + list(port_defines)
    pflags = (STRICT if strict else ["-std=c99", "-Wall", "-Wextra"]) + ["-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + list(extra) + ["-D%s" % x for x in pdef_all]
    for name in PORT_SOURCES:
        src = os.path.join(PORT, "src", name)
        obj = os.path.join(d, "o_" + name + ".o")
        compile_one(cc, src, obj, pflags + ["-D%s" % x for x in defines], incs, [PORT, SHARED])
        objs.append(obj)
    for src in [os.path.join(SIM, "sim.c")] + list(extra_sources):
        obj = os.path.join(d, "o_" + os.path.basename(src) + ".o")
        compile_one(cc, src, obj, base_flags + ["-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + ["-D%s" % x for x in pdef_all], incs, [HERE])
        objs.append(obj)
    r = run([cc] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:4000])
    return exe


def cc_or_skip():
    ccs = compilers()
    return ccs[0] if ccs else None
