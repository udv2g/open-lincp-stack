# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Build helper for the LPC55 FLEXCOMM port's TARGET build (step 2 of docs/PORT-AND-TEST-LADDER.md): the open core, a generated configuration and the port compiled and linked with
arm-none-eabi-gcc for a Cortex-M33 (-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard), without LINP_TARGET_HOST, so the HAL's own register accesses and its inline assembly are
what is compiled. The fixtures of tests/ports/lpc55-flexcomm/target/ (a linker script for the LPC5536's memory, a reset handler, an empty board hook, the application's main) are test code, not part
of the port. The vector table is generated here from the interrupt numbers typed from the manual (RM table 13), not from the port's macros, so that a wrong number in the port is found.
Nothing here flashes anything or touches a board."""
import glob
import hashlib
import os
import shutil
import subprocess

if __name__ == "__main__":  # run as a script (--part-header): tests/ on the path, as make_target_record.py puts it
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
from support import STUBS, core_copy, generate_into, patch_macros, read, write
import bench_scenario

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = support.ROOT
PORT = os.path.join(ROOT, "ports", "lpc55-flexcomm")
SHARED = os.path.join(ROOT, "ports", "common", "engine")
TARGET = os.path.join(HERE, "target")
PREFIX = "arm-none-eabi-"
STANDIN = os.path.join(HERE, "standin")


SDK_STUB = os.path.join(HERE, "sdkstub")


def sdk_given():
    return bool([p for p in os.environ.get("LINTOOLS_LPC55_SDK_DEVICE", "").split(":") if p])


def sdk_device_dirs():
    """the include directories that give fsl_device_registers.h (the part-header rule, docs/PORT-CONTRACT.md PH1): LINTOOLS_LPC55_SDK_DEVICE, a colon-separated list of the SDK's device and CMSIS
    include directories, used where the SDK is installed, each followed by its periph1/ when it has one (from SDK 25 the device header includes one header per
    peripheral from there); else our stand-in (tests/ports/lpc55-flexcomm/standin/: the manual's values under the SDK's names)"""
    out = []
    for p in [p for p in os.environ.get("LINTOOLS_LPC55_SDK_DEVICE", "").split(":") if p]:
        out += [p] + ([os.path.join(p, "periph1")] if os.path.isdir(os.path.join(p, "periph1")) and os.path.join(p, "periph1") not in out else [])
    return out or [STANDIN]


def part_header_flags():
    """the include flags of the part header: the SDK's directories as system directories (their own warnings are not the port's; the port's text keeps
    -Werror), the stand-in as a plain one"""
    return ["-isystem" + p for p in sdk_device_dirs()] if sdk_given() else ["-I" + STANDIN]


def stub_dirs():
    """tests/stubs/ stands in for the SDK's fsl_common.h; with the SDK, sdkstub/ goes first: the same stub, with the SDK's IRQn_Type in place of the stub's"""
    return ([SDK_STUB] if sdk_given() else []) + [STUBS]


def sdk_defines():
    """the SDK's CPU macro that its fsl_device_registers.h selects the part by (LINTOOLS_LPC55_SDK_CPU, e.g. CPU_LPC55S36JBD100); none with the stand-in"""
    cpu = os.environ.get("LINTOOLS_LPC55_SDK_CPU", "")
    return ["-D" + cpu] if (cpu and os.environ.get("LINTOOLS_LPC55_SDK_DEVICE")) else []
CPU = ["-mcpu=cortex-m33", "-mthumb", "-mfpu=fpv5-sp-d16", "-mfloat-abi=hard"]
PORT_SOURCES = ["linp_engine_flexcomm.c", "linp_cpu_flexcomm.c", "linp_seam_flexcomm.c", "linp_hal_flexcomm.c", "linp_isr_flexcomm.c"]
OWN_SOURCES = ["linp_hal_flexcomm.c", "linp_isr_flexcomm.c"]       # held to C90 as well
STRICT = ["-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wdeclaration-after-statement", "-Wundef", "-Wcast-qual",
          "-Wpointer-arith", "-Wwrite-strings", "-Werror"]
DEFAULTS = ["LINP_SCI0_ENABLED=1", "LINP_SCI1_ENABLED=1", "LINP_SCI2_ENABLED=1", "LINP_SLOT0_FLEXCOMM=5", "LINP_SLOT1_FLEXCOMM=2", "LINP_SLOT2_FLEXCOMM=3", "LINP_NVIC_PRIO=2"]
# the interrupt numbers of the manual (RM table 13), typed here: Flexcomm n is 14 + n; CTIMER0 to CTIMER4
CT_IRQ = (10, 11, 36, 13, 37)
FLASH_BYTES = 246 * 1024
RAM_BYTES = 112 * 1024


def tool(name):
    return shutil.which(PREFIX + name)


def available():
    return tool("gcc") is not None and tool("size") is not None and tool("objdump") is not None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def merged(port_defines):
    names = {x.split("=")[0] for x in port_defines}
    return [d for d in DEFAULTS if d.split("=")[0] not in names] + list(port_defines)


def define_value(defs, name, default=None):
    for d in defs:
        if d.split("=")[0] == name:
            return d.split("=", 1)[1]
    return default


def vectors_c(defs):
    """vectors.c from the typed numbers: the initial stack pointer, the reset handler, the system handlers as the default one, and each enabled slot's routine at its Flexcomm's vector, the tick's at its
    CTIMER's. Returns (text, expected) with expected = {vector index: function name}."""
    expected = {}
    for slot in range(3):
        if define_value(defs, "LINP_SCI%d_ENABLED" % slot, "0") != "0":
            module = int(define_value(defs, "LINP_SLOT%d_FLEXCOMM" % slot))
            expected[16 + 14 + module] = "LINP_isr_fc%d" % slot
    expected[16 + CT_IRQ[int(define_value(defs, "LINP_TICK_CTIMER", "2"))]] = "LINP_isr_tick"
    names = sorted(set(expected.values()))
    lines = ["extern unsigned long _estack;", "void Reset_Handler(void);", "void Default_Handler(void);"]
    lines += ["void %s(void);" % n for n in names]
    lines.append("__attribute__((section(\".isr_vector\"), used)) const unsigned long vectors[16 + 64] = {")
    entries = ["(unsigned long)&_estack", "(unsigned long)Reset_Handler"] + ["(unsigned long)Default_Handler"] * 14
    for i in range(64):
        entries.append("(unsigned long)%s" % expected.get(16 + i, "Default_Handler"))
    lines.append("    " + ",\n    ".join(entries))
    lines.append("};")
    return "\n".join(lines) + "\n", expected


def app_main_c():
    return ('#include "lin_common_api.h"\n#include "lin_app_names.h"\n'
            "int main(void)\n{\n    (void)l_sys_init();\n    (void)l_ifc_init(LI0);\n    (void)l_ifc_init(LI1);\n"
            "    l_sch_set(LI0, LI0_Normal, 0U);\n    for (;;)\n    {\n        l_sch_tick(LI0);\n    }\n}\n")


class Result(object):
    pass


def run(cmd, log, cwd=None):
    """run a command, append it and its output to the log list, return the CompletedProcess"""
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    log.append("$ " + " ".join(cmd))
    if r.stdout:
        log.append(r.stdout.rstrip("\n"))
    if r.stderr:
        log.append(r.stderr.rstrip("\n"))
    log.append("[exit %d]" % r.returncode)
    return r


def build(out, port_defines=(), opt="-O2", gc=False, toml=None, ldf=None, c90_own=False, extra_cflags=(), port=None):
    """Compile and link the core, the generated configuration and the port into out/image.elf. Returns a Result with the paths, the log (list of lines), the objects and the expected vectors.
    Raises AssertionError with the log if a compile or the link fails."""
    port = port or PORT
    os.makedirs(out, exist_ok=True)
    res = Result()
    res.log = []
    res.out = out
    res.defs = merged(port_defines)
    res.opt = opt
    toml = toml or os.path.join(support.FIXTURES, "bench_pair.toml")
    ldf = ldf or support.BUS_LDF
    core = core_copy(os.path.join(out, "core"), patches=True)
    gen = os.path.join(out, "gen")
    generate_into(ldf, toml, gen)
    write(gen, "bench_expect.h", bench_scenario.bench_expect())
    text, res.expected = vectors_c(res.defs)
    write(out, "vectors.c", text)
    write(out, "app_main.c", app_main_c())
    own = ["-I" + p for p in [gen] + stub_dirs() + [os.path.join(port, "include"), os.path.join(SHARED, "include"), os.path.join(SHARED, "src")] + [os.path.join(core, s) for s in ("include", "coreapi", "transport")]]
    incs = own + part_header_flags()
    pdef = ["-D" + d for d in res.defs] + sdk_defines()
    # the port's own files as C90: on the stand-in only (the SDK's CMSIS headers are C99)
    incs90 = [i for i in own if i != "-I" + SDK_STUB] + ["-I" + STANDIN]
    pdef90 = ["-D" + d for d in res.defs]
    common = CPU + [opt, "-ffunction-sections", "-fdata-sections", "-fstack-usage", "-fcallgraph-info=su", "-ffile-prefix-map=%s=." % out, "-ffile-prefix-map=%s=." % ROOT] + list(extra_cflags)
    res.objs = {}
    fail = []

    def compile_one(src, name, flags, std):
        obj = os.path.join(out, name + ".o")
        r = run([PREFIX + "gcc"] + common + std + flags + pdef + incs + ["-c", src, "-o", obj], res.log)
        if r.returncode != 0 or r.stderr.strip():
            fail.append("%s: %s" % (src, r.stderr[:2000]))
        res.objs[name] = obj

    for src in core_sources(core) + [os.path.join(gen, "lin_cfg.c")]:
        compile_one(src, os.path.basename(src), ["-Wall", "-Wextra"] + patch_macros(), ["-std=c99"])
    for name in PORT_SOURCES:
        compile_one(os.path.join(port, "src", name), name, STRICT, ["-std=c99"])
        if c90_own and name in OWN_SOURCES:
            obj = os.path.join(out, name + ".c90.o")
            r = run([PREFIX + "gcc"] + common + ["-std=c90", "-pedantic"] + STRICT + pdef90 + incs90 + ["-c", os.path.join(port, "src", name), "-o", obj], res.log)
            if r.returncode != 0 or r.stderr.strip():
                fail.append("%s (C90): %s" % (name, r.stderr[:2000]))
    for src in (os.path.join(TARGET, "startup.c"), os.path.join(TARGET, "board_stub.c"), os.path.join(out, "vectors.c"), os.path.join(out, "app_main.c")):
        compile_one(src, os.path.basename(src), ["-Wall", "-Wextra"], ["-std=c99"])
    res.compile_failures = fail
    if fail:
        raise AssertionError("target compile:\n" + "\n".join(fail) + "\n" + "\n".join(res.log[-30:]))
    res.elf = os.path.join(out, "image.elf")
    res.map = os.path.join(out, "image.map")
    link = [PREFIX + "gcc"] + CPU + ["-nostartfiles", "--specs=nano.specs", "--specs=nosys.specs", "-T", os.path.join(TARGET, "link.ld"), "-Wl,-Map=" + res.map, "-Wl,--build-id=none",
                                     "-Wl,--no-warn-rwx-segments", "-Wl,--cref"] + (["-Wl,--gc-sections"] if gc else []) + list(res.objs.values()) + ["-o", res.elf]
    r = run(link, res.log)
    if r.returncode != 0 or "warning" in r.stderr.lower():
        raise AssertionError("target link:\n" + r.stderr[:3000])
    res.bin = os.path.join(out, "image.bin")
    run([PREFIX + "objcopy", "-O", "binary", res.elf, res.bin], res.log)
    return res


def core_sources(core):
    return (sorted(glob.glob(os.path.join(core, "coreapi", "*.c"))) + sorted(glob.glob(os.path.join(core, "transport", "*.c"))) +
            sorted(glob.glob(os.path.join(core, "diagnostic", "*.c"))) + [os.path.join(core, "lowlevel", "lin.c")])


# ---- what the tests read from the objects and the image ----
def nm(path, flags=("-g",)):
    r = subprocess.run([PREFIX + "nm"] + list(flags) + [path], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def undefined(path):
    return sorted(l.split()[-1] for l in nm(path).splitlines() if len(l.split()) >= 2 and l.split()[-2] == "U")


def defined(path):
    return sorted(l.split()[-1] for l in nm(path).splitlines() if len(l.split()) >= 3 and l.split()[-2] in "TtDdBbRrWw")


def symbols(elf):
    """name -> address of the image's symbols"""
    out = {}
    for line in nm(elf, ("-n",)).splitlines():
        p = line.split()
        if len(p) == 3:
            out[p[2]] = int(p[0], 16)
    return out


def disassemble(path):
    r = subprocess.run([PREFIX + "objdump", "-d", "--no-show-raw-insn", path], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def function_text(listing, name):
    """the lines of one function of an objdump listing"""
    lines = listing.splitlines()
    out = []
    inside = False
    for l in lines:
        if l.endswith("<%s>:" % name):
            inside = True
            continue
        if inside:
            if l.strip() == "" or (l.endswith(">:") and not l.startswith(" ")):
                break
            out.append(l)
    return out


def sizes(elf):
    """(text, data, bss) from `size` in Berkeley format"""
    r = subprocess.run([PREFIX + "size", elf], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    vals = r.stdout.splitlines()[1].split()
    return int(vals[0]), int(vals[1]), int(vals[2])


def object_sizes(res):
    """name -> (text, data, bss) per object"""
    out = {}
    for name, obj in sorted(res.objs.items()):
        r = subprocess.run([PREFIX + "size", obj], capture_output=True, text=True)
        vals = r.stdout.splitlines()[1].split()
        out[name] = (int(vals[0]), int(vals[1]), int(vals[2]))
    return out


def vector_words(res):
    with open(res.bin, "rb") as fh:
        raw = fh.read(4 * 80)
    return [int.from_bytes(raw[i:i + 4], "little") for i in range(0, 4 * 80, 4)]


def stack_usage(out):
    """(function, bytes, qualifier) from the .su files of the port's objects"""
    rows = []
    for path in sorted(glob.glob(os.path.join(out, "*.su"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) == 3:
                    rows.append((parts[0].split(":")[-1] if ":" in parts[0] else parts[0], int(parts[1]), parts[2], os.path.basename(path)))
    return rows


def callgraph(out):
    """(frames, edges, unresolved) from the .ci files (-fcallgraph-info=su): frames[name] = static frame bytes, edges[name] = set of callees, unresolved = set of functions that call through a pointer"""
    import re
    frames, edges, unresolved = {}, {}, set()
    for path in sorted(glob.glob(os.path.join(out, "*.ci"))):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for m in re.finditer(r'node: \{ title: "([^"]+)" label: "([^"]*)"', text):
            name, label = m.group(1), m.group(2)
            b = re.search(r"(\d+) bytes \(static\)", label)
            if b:
                frames[name] = max(frames.get(name, 0), int(b.group(1)))
        for m in re.finditer(r'edge: \{ sourcename: "([^"]+)" targetname: "([^"]+)"', text):
            edges.setdefault(m.group(1), set()).add(m.group(2))
            if m.group(2) == "__indirect_call":
                unresolved.add(m.group(1))
    return frames, edges, unresolved


def stack_chain(out, root):
    """the deepest static stack from `root` over the resolved calls: (bytes, path, functions on the path that call through a pointer)"""
    frames, edges, unresolved = callgraph(out)
    best = {}

    def depth(name, seen):
        if name in best:
            return best[name]
        if name in seen:
            return (0, [name])
        here = frames.get(name, 0)
        deepest = (0, [])
        for callee in sorted(edges.get(name, ())):
            if callee == "__indirect_call" or callee not in frames:
                continue
            d = depth(callee, seen | {name})
            if d[0] > deepest[0]:
                deepest = d
        best[name] = (here + deepest[0], [name] + deepest[1])
        return best[name]

    if root not in frames:                                     # a static function's title carries its file: path:name
        matches = sorted(n for n in frames if n.endswith(":" + root))
        assert matches, "no function %s in the call graph" % root
        root = matches[0]
    total, path = depth(root, frozenset())
    return total, path, sorted(set(path) & unresolved)


def part_header_text():
    """the part header as a build of the port sees it: fsl_device_registers.h through the target compiler's preprocessor with the build's own CPU flags (no
    -mcmse: a non-secure build), the SDK's CPU macro and the port's default definitions, the #if of the header resolved and its #defines kept (-E -dD -P), for
    tools/check_part_header.py --header -, so that the check reads the definitions a build gets and not the first of a header's alternatives"""
    r = subprocess.run([PREFIX + "gcc"] + CPU + ["-std=c99", "-E", "-dD", "-P", "-x", "c", "-"] + ["-D" + d for d in merged(())] + sdk_defines() + part_header_flags(),
                       input='#include "fsl_device_registers.h"\n', capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


if __name__ == "__main__":
    # python3 -I tests/ports/lpc55-flexcomm/target_build.py --part-header | python3 -I tools/check_part_header.py lpc55-flexcomm --header -
    import sys
    assert sys.argv[1:] == ["--part-header"], "usage: target_build.py --part-header"
    sys.stdout.write(part_header_text())
