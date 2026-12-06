# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The seam-link check (docs/PORT-CONTRACT.md section 5, "The two engine forms and the seams"): the port's vendored tree (the manifest's [[files]], what an integrator compiles), built for the host
against its register model, linked with its core and each generated configuration of tests/test_port_contract.py (dual commander, dual responder, single with an
inert interface):
  S1  the port defines every symbol of its seam exactly once: the open core's 19 (docs/BENCH.md, the table tests/test_port_contract.py reads) or the lite core's 13
      (the 11 lite_port_* and lite_cs_enter, lite_cs_leave);
  S2  the port defines no other global name outside its namespace (linp_*, LINP_*) and the functions its seam header declares (lin_driver.h, lite_seam.h);
  S3  core, configuration, port and the register model's functions and the application's board hook (stand-ins for the names the portspec's `model_symbols` matches) link with no undefined and no
      duplicate symbol.
Returns a list of problems."""
import os
import re
import sys
import tempfile

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
from support import core_copy, generate_into, patch_macros, run, write

CONFIGS = (("dual-commander", "bench_dualcmd.toml"), ("dual-responder", "bench_dualresp.toml"), ("single-with-inert", "bench_inert.toml"))
LITE_SEAM = ["lite_port_%s" % s for s in ("init", "deinit", "header", "send", "receive", "ignore", "abort", "idle", "sleep", "wake_pulse", "rx_count")] + \
            ["lite_cs_enter", "lite_cs_leave"]
FLAGS = ["-std=c99", "-O1", "-w"]
MODEL = r"^(linp_host_|sim_|linp_board_)"          # the register model's functions, and the board hook (the application's)


def open_seam():
    import test_port_contract
    return list(test_port_contract.documented_symbols())


def nm(obj):
    r = run(["nm", "-g", obj])
    defined, undefined = [], []
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            kind, name = parts[-2], parts[-1]
            name = name[1:] if (name.startswith("_") and sys.platform == "darwin") else name
            (undefined if kind == "U" else defined).append(name)
    return defined, undefined


def compile_all(cc, srcs, flags, incs, d, tag):
    objs = []
    for i, s in enumerate(srcs):
        o = os.path.join(d, "%s%02d_%s.o" % (tag, i, os.path.basename(s)))
        r = run([cc] + FLAGS + flags + ["-I" + p for p in incs] + ["-c", s, "-o", o])
        if r.returncode != 0:
            raise RuntimeError("compile %s: %s" % (os.path.basename(s), r.stderr[:1500]))
        objs.append(o)
    return objs


def check(port, configs=CONFIGS):
    from portspec import cc
    import glob
    c = cc()
    problems = []
    lite = port.get("core", "open") == "lite"
    seam = LITE_SEAM if lite else open_seam()
    model = re.compile(port.spec.get("model_symbols", MODEL))
    header = os.path.join(support.ROOT, "lite", "include", "lite_seam.h") if lite else os.path.join(support.CORE, "include", "lin_driver.h")
    with open(header, encoding="utf-8") as fh:
        declared = set(re.findall(r"\b((?:LIN_|lite_)\w+)\s*\(", fh.read()))        # the seam header's own functions: a port may define them
    with tempfile.TemporaryDirectory() as d:
        if port.manifest is None and port.spec.get("sources"):
            psrcs = [port.path(s) for s in port.spec["sources"]]           # a test fixture without a manifest (use_manifest = false): its sources as listed
            pincs = [port.path(i) for i in port.spec.get("incs", [])]
        else:                                      # a port: its vendored tree, as an integrator gets it from the manifest (its portspec's sources are not used, RV-G96-01)
            tree = port.vendor(os.path.join(d, "tree"))
            top = "ports/%s/" % os.path.basename(port.top_dir)
            compiled = {g["from"] for g in port.manifest.get("files", []) if g["from"].startswith(top) and g["from"].endswith("/src")}
            compiled |= ({"ports/common/engine/src"} if port.spec.get("compiles_shared") else set())
            names = [n for g in port.manifest.get("files", []) if g["from"] in compiled for n in g["names"] if n.endswith(".c")]
            psrcs = [os.path.join(tree, "port", "src", n) for n in sorted(names)]
            pincs = [os.path.join(tree, "port", "include"), os.path.join(tree, "port", "src")]
        pincs = pincs + [port.path(port.spec["model"])]
        if lite:
            import lite_support
            core_srcs = lite_support.lite_sources()
            # the lite bench's compatibility headers, and its lin_driver.h, which the S12 SCI register model's host header (linp_host.h) includes
            core_incs = [os.path.join(support.HERE, "lite", "compat"), os.path.join(support.ROOT, "lite", "include"),
                         os.path.join(support.HERE, "ports", "common", "c", "lite")]
        else:
            core = core_copy(os.path.join(d, "core"), patches=True)
            core_srcs = (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) + sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
                         sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) + [os.path.join(core, "lowlevel", "lin.c")])
            core_incs = [os.path.join(core, s) for s in ("include", "coreapi", "transport")]
        for label, toml in configs:
            gd = os.path.join(d, label)
            os.makedirs(gd, exist_ok=True)
            gen = os.path.join(gd, "gen")
            if lite:
                import lite_support
                cfg = write(gd, "lite.toml", lite_support.lite_config(os.path.join(support.FIXTURES, toml)))
                generate_into(support.BUS_LDF, cfg, gen)
                cfg_c = os.path.join(gen, "lite_cfg.c")
            else:
                generate_into(support.BUS_LDF, os.path.join(support.FIXTURES, toml), gen)
                cfg_c = os.path.join(gen, "lin_cfg.c")
            incs = [gen, support.STUBS] + core_incs + pincs
            try:
                pobjs = compile_all(c, psrcs, port.defines(), incs, gd, "p")
                cobjs = compile_all(c, core_srcs + [cfg_c], ([] if lite else patch_macros()), [gen, support.STUBS] + core_incs, gd, "c")
            except RuntimeError as exc:
                problems.append("S3 %s, %s: %s" % (port.name, label, exc))
                continue
            pdef, pund = [], []
            for o in pobjs:
                a, b = nm(o)
                pdef += a
                pund += b
            for s in seam:
                if pdef.count(s) != 1:
                    problems.append("S1 %s, %s: the port defines %s %d times (once is the seam)" % (port.name, label, s, pdef.count(s)))
            for s in sorted(set(pdef) - set(seam) - declared):
                if not re.match(r"^(linp_|LINP_)", s):
                    problems.append("S2 %s, %s: the port defines %s, outside its namespace (linp_*, LINP_*)" % (port.name, label, s))
            alldef = set(pdef)
            for o in cobjs:
                alldef |= set(nm(o)[0])
            need = set(pund)
            for o in cobjs:
                need |= set(nm(o)[1])
            stand_in = sorted(n for n in need - alldef if model.match(n))
            stub = write(gd, "model_stub.c", "".join("void %s(void);\nvoid %s(void) {}\n" % (n, n) for n in stand_in) + "int main(void) { return 0; }\n")
            sobj = os.path.join(gd, "model_stub.o")
            r = run([c, "-c", "-w", stub, "-o", sobj])
            if r.returncode != 0:
                problems.append("S3 %s, %s: the model stand-ins do not compile: %s" % (port.name, label, r.stderr[:500]))
                continue
            r = run([c] + pobjs + cobjs + [sobj, "-o", os.path.join(gd, "link")])
            if r.returncode != 0:
                lines = [l for l in r.stderr.splitlines() if ("undefined" in l.lower() or "duplicate" in l.lower() or "multiple definition" in l.lower() or l.strip().startswith('"'))]
                problems.append("S3 %s, %s: the link fails: %s" % (port.name, label, " | ".join(lines[:12]) or r.stderr[:800]))
    return problems
