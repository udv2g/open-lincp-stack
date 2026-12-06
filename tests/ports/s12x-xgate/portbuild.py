# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helper for the S12X port's host tests (ports/s12x-xgate/): the unmodified bench programs of tests/bench/ linked with the port's real engine,
CPU side and seam over the register-level models of tests/ports/s12x-xgate/sim/, instead of the bench's own driver model (-DVB_EXTERNAL_DRIVER)."""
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
PORT = os.path.join(ROOT, "ports", "s12x-xgate")


def common_dirs(port):
    """the shared engine beside the port directory (ports/common): (engine/include, ports/common/hal, engine/src), in the order of the include path"""
    common = os.path.join(os.path.dirname(port), "common")
    return [os.path.join(common, "engine", "include"), os.path.join(common, "hal"), os.path.join(common, "engine", "src")]
SIM = os.path.join(HERE, "sim")
FIXTURES = support.FIXTURES

PORT_SOURCES = ["linp_engine.c", "linp_cpu.c", "linp_seam.c", "linp_data.c", "linp_xgate_threads.c", "linp_isr_s12x.c"]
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


def build(cc, d, config_toml, bench_c, extra=(), patches=True, ldf=None, defines=(), port_defines=(), extra_sources=(), strict=True):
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
    base_flags = ["-std=c99", "-Wall", "-Wextra", "-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + (patch_macros() if patches else []) + list(extra) + ["-D%s" % x for x in defines]
    shared = common_dirs(PORT)
    incs = ["-I" + p for p in [gen, STUBS, BENCH, os.path.join(PORT, "include")] + shared + [SIM] + includes]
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
    pflags = (STRICT if strict else ["-std=c99", "-Wall", "-Wextra"]) + ["-O1", "-g", "-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + list(extra) + ["-D%s" % x for x in port_defines]
    for name in PORT_SOURCES:
        src = os.path.join(PORT, "src", name)
        if not os.path.exists(src):
            src = os.path.join(shared[2], name)                                   # a shared source of ports/common/engine/src
        obj = os.path.join(d, "o_" + name + ".o")
        compile_one(cc, src, obj, pflags + ["-D%s" % x for x in defines], incs, [PORT, os.path.dirname(shared[1])])
        objs.append(obj)
    for src in [os.path.join(SIM, "sim.c")] + list(extra_sources):
        obj = os.path.join(d, "o_" + os.path.basename(src) + ".o")
        compile_one(cc, src, obj, base_flags + ["-DLINP_TARGET_HOST=1", "-DLINP_TRACE_DEPTH=128U"] + ["-D%s" % x for x in port_defines], incs, [HERE])
        objs.append(obj)
    r = run([cc] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:4000])
    return exe


def cc_or_skip():
    ccs = compilers()
    return ccs[0] if ccs else None
