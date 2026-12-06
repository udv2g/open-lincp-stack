# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helpers for the lin-cp-lite tests: a configuration for core.kind = "lite" from the open core's bench fixtures, the generated tables, and the host bench
(tests/bench/vbus.c as the bus, tests/lite/lite_uart.c as the seam driver model, the lite core) with strict warnings on our files."""
import os
import re

import support
from support import STUBS, TempDir, generate_into, read, run, write
import bench_scenario

ROOT = support.ROOT
HERE = support.HERE
LITE = os.path.join(ROOT, "lite")
LITE_TESTS = os.path.join(HERE, "lite")
BENCH = os.path.join(HERE, "bench")
sys_path_done = False

# every behaviour the open core's patches add is a requirement of the lite core: the bench's patch switches are all on
PATCH_MACROS = ["-DLIN_CORE_PATCH_%s=1" % n for n in ("COMMANDER_NO_IDLE_SLEEP", "COMMANDER_FLAG_AFTER_DATA", "S12_BUILD_ADAPTATIONS", "DRIVER_EVENT_GUARDS",
                                                       "SLEEP_AND_IDLE", "COMMANDER_BUS_ACTIVITY", "IDLE_THROUGH_TIMEOUTS")]


def lite_config(open_toml_path):
    """The same configuration for the lite core: kind = "lite", no patches, no state_in_cfg."""
    text = read(open_toml_path)
    text = re.sub(r"(?m)^(patches|state_in_cfg)\s*=.*\n", "", text)
    text = text.replace("[core]\n", '[core]\nkind = "lite"\n', 1) if "[core]" in text else '[core]\nkind = "lite"\n' + text
    return text


def lite_expect():
    """bench_expect with the pair's RespA as the lite core sends it: response_error is the core's (LP-7.2), so the application's initial write of 1 is not on the wire"""
    orig = bench_scenario.pair_values

    def pair_values():
        f = orig()
        f["RESPA"] = bench_scenario.wire(16, bench_scenario.pack(8, [(0, 1, 0), (1, 1, 0), (6, 12, 0x123), (24, 16, 0x7E1F), (40, 8, 0x77)]))
        return f

    bench_scenario.pair_values = pair_values
    try:
        text = bench_scenario.bench_expect()
    finally:
        bench_scenario.pair_values = orig
    err = bench_scenario.wire(16, bench_scenario.pack(8, [(0, 1, 0), (1, 1, 1), (6, 12, 0x123), (24, 16, 0x7E1F), (40, 8, 0x77)]))
    return text + bench_scenario.arr("W_RESPA_ERR", err) + "\n"        # RespA with response_error set: the frame after an error in a response


def lite_sources():
    return [os.path.join(LITE, "src", "lite_core.c")]


def build_bench(cc, d, config_toml, bench_c, extra=(), ldf=None, adapt=None, driver=None):
    """Build one lite bench program in directory d; returns the executable. bench_c is a file of tests/bench; adapt: a function (bench_dir) -> source text.
    driver: None for the bench's seam driver model (tests/lite/lite_uart.c), or {"sources": [(path, flags), ...], "incs": [dir, ...]} that replaces it: a port's
    engine, adapter, hardware layer and register model driving the same virtual bus through the external-node hook (tests/bench/vbus_ext.h). Each source is
    compiled with its own flags (and `extra`); a warning in any of them fails the build."""
    gen = os.path.join(d, "gen")
    cfg = write(d, "lite.toml", lite_config(config_toml))
    generate_into(ldf or support.BUS_LDF, cfg, gen)
    write(gen, "bench_expect.h", lite_expect())
    with open(os.path.join(gen, "frames.json"), encoding="utf-8") as fh:
        write(gen, "bench_layout.h", bench_scenario.bench_layout(fh.read()))
    if adapt is not None:
        src_c = write(d, "bench_prog.c", adapt(BENCH))
    else:
        src_c = os.path.join(BENCH, bench_c)
    incs = ["-I" + p for p in [os.path.join(LITE_TESTS, "compat"), os.path.join(LITE, "include"), gen, BENCH, LITE_TESTS] + list((driver or {}).get("incs", ()))]
    flags = ["-std=c99", "-Wall", "-Wextra", "-O1", "-DVB_EXTERNAL_DRIVER"] + PATCH_MACROS + list(extra)
    strict = ["-std=c90", "-pedantic", "-Wall", "-Wextra", "-Wconversion", "-Werror", "-O1"] + list(extra)
    objs = []
    model = [(os.path.join(LITE_TESTS, "lite_uart.c"), flags, True)] if driver is None else [(s, list(fl) + list(extra), True) for s, fl in driver["sources"]]
    jobs = [(s, strict, False) for s in lite_sources()] + [(os.path.join(gen, "lite_cfg.c"), strict, False)] + [
        (os.path.join(BENCH, "vbus.c"), flags, True)] + model + [(src_c, flags, True)]
    for src, fl, ours_only_warn in jobs:
        obj = os.path.join(d, "%02d_%s.o" % (len(objs), os.path.basename(src)))
        r = run([cc] + fl + incs + ["-c", src, "-o", obj])
        if r.returncode != 0:
            raise AssertionError("compile %s failed:\n%s" % (src, r.stderr[:4000]))
        ours = [l for l in r.stderr.splitlines() if "warning" in l]
        if ours:
            raise AssertionError("warnings in our files (%s):\n%s" % (src, "\n".join(ours)))
        objs.append(obj)
    exe = os.path.join(d, "bench")
    r = run([cc] + list(extra) + objs + ["-o", exe])
    if r.returncode != 0:
        raise AssertionError("link failed:\n" + r.stderr[:4000])
    return exe
