# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Checks of the LPC55 FLEXCOMM port's target build on an MCUXpresso SDK (tests/ports/lpc55-flexcomm/target_build.py with LINTOOLS_LPC55_SDK_DEVICE set),
without the SDK. A fake device header is written from the port's stand-in (tests/ports/lpc55-flexcomm/standin/fsl_device_registers.h, the
manual's values) in the SDK's form: each module base defined twice under the secure-build condition, the secure alias (0x5xxx_xxxx) first, and the interrupt
numbers as an `IRQn_Type` enumeration. The compiles use the host's clang for a Cortex-M33 (syntax only).

    python3 -I -m unittest discover -s tests/review/lpc55-sdk -p test_sdk_build.py -v      (LPR_ROOT=<checkout> to check another tree)

  1. the part-header check on the header TEXT takes the first of a module's two definitions, the secure alias, and fails (why the build preprocesses it);
  2. target_build.part_header_text() resolves the header's conditions: a non-secure build compares the non-secure bases and passes; a secure build (-mcmse)
     fails; a wrong non-secure base, or a wrong interrupt number, fails and is named;
  3. the port's own text keeps its warnings with the SDK's directories as system ones (-isystem): a narrowing in the HAL fails under -Werror;
  4. the SDK stub (sdkstub/fsl_common.h) gives no interrupt number: a wrong one in the SDK header still stops the HAL's compile-time agreement check;
  5. the record's path, target_build.py --part-header run as a script under -I from outside the tree into check_part_header.py --header -, with an
     arm-none-eabi-gcc that is the host's clang: it runs and the check agrees; the CPU macro reaches the preprocessor (a fake selector stops without it,
     and the check then fails on the empty output); a wrong base fails on this path too."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("LPR_ROOT") or os.path.join(HERE, "..", "..", ".."))
LPC = os.path.join(ROOT, "tests", "ports", "lpc55-flexcomm")
for _p in (LPC, os.path.join(ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
WORK = os.path.join(ROOT, "build", "review-lpc55-sdk")
CROSS = ["--target=thumbv8m.main-none-eabihf", "-mcpu=cortex-m33", "-mfloat-abi=hard", "-mfpu=fpv5-sp-d16"]
CLANG = shutil.which("clang") or shutil.which("cc")
BASE_LINE = re.compile(r"^#define (\w+_BASE) \((0x4[0-9A-Fa-f]{7})u\)(.*)$")


def has_step():
    """the tree has the SDK build step (target_build.part_header_text and sdkstub/)"""
    if not os.path.isdir(os.path.join(LPC, "sdkstub")):
        return False
    with open(os.path.join(LPC, "target_build.py")) as fh:
        return "def part_header_text(" in fh.read()


def has_cross():
    if not CLANG or not has_step():
        return False
    r = subprocess.run([CLANG] + CROSS + ["-ffreestanding", "-fsyntax-only", "-x", "c", "-"], input="int x;\n", capture_output=True, text=True)
    return r.returncode == 0


def our_facts():
    """[(kind, header name, our value)] of the port's facts (tools/part_header/lpc55-flexcomm.toml), our values from the check against an empty header"""
    import json
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        empty, js = os.path.join(d, "empty.h"), os.path.join(d, "out.json")
        open(empty, "w").close()
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "check_part_header.py"), "lpc55-flexcomm", "--header", empty, "--json", js],
                       capture_output=True, text=True, cwd=ROOT)
        with open(js) as fh:
            return [(r["kind"], r["header"], r["our_value"]) for r in json.load(fh)["rows"]]


def fake_sdk(d, base=None, irq=None):
    """the fake device folder in d: fsl_device_registers.h; base = (NAME, value) changes a non-secure base, irq = (NAME, value) an interrupt number"""
    with open(os.path.join(LPC, "standin", "fsl_device_registers.h")) as fh:
        text = fh.read()
    out = []
    for line in text.splitlines():
        m = BASE_LINE.match(line)
        if m:
            name, value = m.group(1), m.group(2)
            if base and base[0] == name:
                value = base[1]
            secure = "0x5" + m.group(2)[3:]
            out += ["#if (defined(__ARM_FEATURE_CMSE) && (__ARM_FEATURE_CMSE & 0x2))", "#define %s (%su)" % (name, secure), "#else",
                    "#define %s (%su)" % (name, value), "#endif"]
            continue
        if irq and re.match(r"^\s*%s = \d+,?$" % irq[0], line):
            line = "    %s = %d%s" % (irq[0], irq[1], "," if line.rstrip().endswith(",") else "")
        if line.strip() == "typedef enum":
            line = "typedef enum IRQn"
        out.append(line.replace("} linp_standin_irqn_t;", "} IRQn_Type;"))
    have = set(re.findall(r"\b(\w+)\b", "\n".join(out)))
    extra = ["#define %s 0x%XU" % (n, v) for k, n, v in our_facts() if n not in have and k in ("mask", "define")]     # our own values, the facts the stand-in lacks
    i = max(k for k, l in enumerate(out) if l.startswith("#endif"))
    out[i:i] = extra
    dev = os.path.join(d, "device")
    os.makedirs(dev, exist_ok=True)
    with open(os.path.join(dev, "fsl_device_registers.h"), "w") as fh:
        fh.write("/* a fake device header of the review: the port's stand-in values in the SDK's form */\n" + "\n".join(out) + "\n")
    return dev


def check_header(text):
    """(exit, output, the header names of the facts that do not agree)"""
    import json
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        js = os.path.join(d, "out.json")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "check_part_header.py"), "lpc55-flexcomm", "--header", "-", "--json", js],
                           input=text, capture_output=True, text=True, cwd=ROOT)
        bad = set()
        if os.path.isfile(js):
            with open(js) as fh:
                bad = {x["header"] for x in json.load(fh)["rows"] if x["result"] != "agree"}
        return r.returncode, r.stdout + r.stderr, bad


class Env(object):
    def __init__(self, dev, cmse=False):
        self.dev, self.cmse = dev, cmse

    def __enter__(self):
        import target_build as tb
        self.tb = tb
        self.saved = (tb.PREFIX, tb.CPU, os.environ.get("LINTOOLS_LPC55_SDK_DEVICE"), os.environ.get("LINTOOLS_LPC55_SDK_CPU"))
        tb.PREFIX, tb.CPU = "", CROSS + (["-mcmse"] if self.cmse else [])     # "gcc" is the host's clang here
        os.environ["LINTOOLS_LPC55_SDK_DEVICE"] = self.dev
        os.environ.pop("LINTOOLS_LPC55_SDK_CPU", None)
        return tb

    def __exit__(self, *a):
        self.tb.PREFIX, self.tb.CPU = self.saved[0], self.saved[1]
        for k, v in (("LINTOOLS_LPC55_SDK_DEVICE", self.saved[2]), ("LINTOOLS_LPC55_SDK_CPU", self.saved[3])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def tmp():
    os.makedirs(WORK, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=WORK)


@unittest.skipUnless(has_cross() and shutil.which("gcc"), "no host clang for a Cortex-M33, or no SDK build step in this tree")
class PartHeaderThroughThePreprocessor(unittest.TestCase):
    def test_1_the_header_text_alone_takes_the_secure_alias(self):
        with tmp() as d:
            with open(os.path.join(fake_sdk(d), "fsl_device_registers.h")) as fh:
                code, out, bad = check_header(fh.read())
            self.assertEqual(code, 1, "the text check should read the first definition, the secure alias: " + out[-600:])
            self.assertTrue(bad and all(n.endswith("_BASE") for n in bad), bad)

    def test_2_a_non_secure_build_compares_the_non_secure_bases(self):
        with tmp() as d:
            with Env(fake_sdk(d)) as tb:
                text = tb.part_header_text()
            self.assertIn("(0x40086000u)", text)
            self.assertNotIn("(0x50086000u)", text)
            code, out, bad = check_header(text)
            self.assertEqual((code, bad), (0, set()), out[-1200:])

    def test_2_a_secure_build_compares_the_secure_aliases_and_fails(self):
        with tmp() as d:
            with Env(fake_sdk(d), cmse=True) as tb:
                text = tb.part_header_text()
            self.assertIn("(0x50086000u)", text)
            code, out, bad = check_header(text)
            self.assertEqual(code, 1)
            self.assertTrue(bad and all(n.endswith("_BASE") for n in bad), bad)

    def test_2_a_wrong_non_secure_base_fails(self):
        with tmp() as d:
            with Env(fake_sdk(d, base=("FLEXCOMM5_BASE", "0x40097000"))) as tb:
                code, out, bad = check_header(tb.part_header_text())
            self.assertEqual((code, bad), (1, {"FLEXCOMM5_BASE"}), out[-800:])

    def test_2_a_wrong_interrupt_number_fails(self):
        with tmp() as d:
            with Env(fake_sdk(d, irq=("FLEXCOMM5_IRQn", 29))) as tb:
                code, out, bad = check_header(tb.part_header_text())
            self.assertEqual((code, bad), (1, {"FLEXCOMM5_IRQn"}), out[-800:])


@unittest.skipUnless(has_cross(), "no host clang for a Cortex-M33, or no SDK build step in this tree")
class HalCompile(unittest.TestCase):
    """the HAL's target branch, compiled as target_build.py compiles a port file on the SDK: sdkstub/ first, the port's and the engine's include directories
    as plain ones, the SDK's as system ones, the port flags with -Werror (syntax only)"""

    def compile(self, dev, extra_src=""):
        import target_build as tb
        with tmp() as d:
            src = os.path.join(d, "unit.c")
            with open(src, "w") as fh:
                fh.write('#include "fsl_common.h"\n#include "linp_hal_flexcomm.c"\n' + extra_src)
            own = [os.path.join(LPC, "sdkstub"), os.path.join(ROOT, "tests", "stubs"), os.path.join(ROOT, "ports", "lpc55-flexcomm", "include"),
                   os.path.join(ROOT, "ports", "lpc55-flexcomm", "src"), os.path.join(ROOT, "ports", "common", "engine", "include"),
                   os.path.join(ROOT, "ports", "common", "engine", "src")]
            strict = [f for f in tb.STRICT if f not in ("-Wdeclaration-after-statement",)]
            cmd = ([CLANG] + CROSS + ["-ffreestanding", "-fsyntax-only", "-std=c99"] + strict + ["-D" + x for x in tb.merged(())] +
                   ["-I" + p for p in own] + ["-isystem" + dev, src])
            r = subprocess.run(cmd, capture_output=True, text=True)
            return r.returncode, r.stderr

    def test_control_the_hal_compiles_on_the_fake_sdk(self):
        with tmp() as d:
            code, err = self.compile(fake_sdk(d))
            self.assertEqual(code, 0, err[-1500:])

    def test_3_a_narrowing_in_the_ports_own_text_still_fails(self):
        with tmp() as d:
            code, err = self.compile(fake_sdk(d), "unsigned char linp_rv_narrow(unsigned long v);\nunsigned char linp_rv_narrow(unsigned long v) { return v; }\n")
            self.assertNotEqual(code, 0)
            self.assertRegex(err, r"unit\.c:\d+:\d+: error: implicit conversion", err[-800:])

    def test_4_the_stub_keeps_the_sdks_interrupt_numbers(self):
        with open(os.path.join(LPC, "sdkstub", "fsl_common.h")) as fh:
            stub = fh.read()
        with open(os.path.join(ROOT, "tests", "stubs", "fsl_common.h")) as fh:
            stub += fh.read()
        self.assertEqual(re.findall(r"\b\w+_IRQn\b", stub), [], "a stub that names an interrupt number could stand in for the SDK's")
        with tmp() as d:
            code, err = self.compile(fake_sdk(d), "typedef char linp_rv_sdk_enum[(sizeof(IRQn_Type) == sizeof(enum IRQn)) ? 1 : -1];\n")
            self.assertEqual(code, 0, "after the stub, IRQn_Type is the SDK's: " + err[-800:])

    def test_4_a_wrong_interrupt_number_stops_the_compile(self):
        with tmp() as d:
            code, err = self.compile(fake_sdk(d, irq=("FLEXCOMM5_IRQn", 29)))
            self.assertNotEqual(code, 0, "a wrong FLEXCOMM5_IRQn passes the HAL's agreement check")
            self.assertIn("linp_chk_fc5", err)


CPU_MACRO = "CPU_LPC55S36JBD100"


def fake_sdk_by_cpu(d, **kw):
    """the fake device folder with the part selected by the CPU macro, as an SDK's fsl_device_registers.h selects it: the fake part header becomes
    fake_part.h, and fsl_device_registers.h includes it only under CPU_MACRO and stops the compile without it"""
    dev = fake_sdk(d, **kw)
    os.rename(os.path.join(dev, "fsl_device_registers.h"), os.path.join(dev, "fake_part.h"))
    with open(os.path.join(dev, "fsl_device_registers.h"), "w") as fh:
        fh.write("/* fake selector of the review */\n#if defined(%s)\n#include \"fake_part.h\"\n#else\n#error \"fake selector: no part macro\"\n#endif\n" % CPU_MACRO)
    return dev


def fake_prefix(d):
    """a folder with arm-none-eabi-gcc: a shell line that runs the host's clang for the Cortex-M33 (target_build.py runs PREFIX + "gcc" from the path)"""
    b = os.path.join(d, "bin")
    os.makedirs(b, exist_ok=True)
    p = os.path.join(b, "arm-none-eabi-gcc")
    with open(p, "w") as fh:
        fh.write('#!/bin/sh\nexec "%s" --target=thumbv8m.main-none-eabihf "$@"\n' % CLANG)
    os.chmod(p, 0o755)
    return b


def script_pipeline(d, dev, cpu):
    """the record's two commands, run from a folder outside the tree under -I: target_build.py --part-header, its output to check_part_header.py --header -.
    (exit of the first, its stderr, exit of the check, the header names that do not agree)"""
    env = dict(os.environ)
    env["PATH"] = fake_prefix(d) + os.pathsep + env.get("PATH", "")
    env["LINTOOLS_LPC55_SDK_DEVICE"] = dev
    env.pop("LINTOOLS_LPC55_SDK_CPU", None)
    if cpu:
        env["LINTOOLS_LPC55_SDK_CPU"] = cpu
    r = subprocess.run([sys.executable, "-I", os.path.join(LPC, "target_build.py"), "--part-header"], capture_output=True, text=True, cwd=d, env=env)
    code, out, bad = check_header(r.stdout)
    return r.returncode, r.stderr, code, bad


@unittest.skipUnless(has_cross(), "no host clang for a Cortex-M33, or no SDK build step in this tree")
class PartHeaderScript(unittest.TestCase):
    """5. the record's path: target_build.py run as a script under -I from outside the tree (it must put tests/ on the path itself), with the SDK's CPU
    macro, feeding the check through a pipe"""

    def test_5_the_script_runs_from_outside_the_tree_and_the_check_agrees(self):
        with tmp() as d:
            pre, err, code, bad = script_pipeline(d, fake_sdk_by_cpu(d), CPU_MACRO)
            self.assertEqual(pre, 0, err[-800:])
            self.assertEqual((code, bad), (0, set()))

    def test_5_the_cpu_macro_reaches_the_preprocessor(self):
        with tmp() as d:
            pre, err, code, bad = script_pipeline(d, fake_sdk_by_cpu(d), None)
            self.assertNotEqual(pre, 0, "without LINTOOLS_LPC55_SDK_CPU the selector's #error should stop the preprocessing")
            self.assertIn("fake selector: no part macro", err)
            self.assertEqual(code, 1, "the check passed on the empty output of a failed preprocessing")

    def test_5_a_wrong_base_fails_on_the_script_path(self):
        with tmp() as d:
            pre, err, code, bad = script_pipeline(d, fake_sdk_by_cpu(d, base=("FLEXCOMM5_BASE", "0x40097000")), CPU_MACRO)
            self.assertEqual((pre, code, bad), (0, 1, {"FLEXCOMM5_BASE"}), err[-800:])


if __name__ == "__main__":
    unittest.main()
