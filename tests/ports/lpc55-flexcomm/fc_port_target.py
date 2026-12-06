# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""The LPC55 FLEXCOMM port built for the target (step 2 of docs/PORT-AND-TEST-LADDER.md, the label "builds"): the open core, a generated configuration and the port, compiled and linked with
arm-none-eabi-gcc for a Cortex-M33 (-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard), without LINP_TARGET_HOST. Skipped where the Arm toolchain is not installed.
What only the target tool chain shows: no message from a port file or a generated file at five optimisation levels and in eleven configurations; the vector table the image carries (read from the
image, against the interrupt numbers typed from the manual); the instructions the HAL's inline assembly became; what the port asks of a C library; whether anything in it uses the FPU; the sizes
and the stack against the memory of the part; a structure layout equal to the one the host tests ran; a build that repeats to the byte. Nothing here flashes anything or touches a board."""
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import support  # noqa: E402
import target_build as tb  # noqa: E402
from support import TempDir, compilers, run  # noqa: E402

# the build matrix: name, port definitions, optimisation, whether the port's own files are also compiled as C90
CONFIGS = (
    ("default, three slots on modules 5, 2 and 3", (), "-O2", True),
    ("default at -Os", (), "-Os", True),
    ("default at -O1", (), "-O1", False),
    ("default at -O3", (), "-O3", False),
    ("default at -O0", (), "-O0", False),
    ("slot 0 not enabled", ("LINP_SCI0_ENABLED=0",), "-O2", False),
    ("software-timed break, break character discarded", ("LINP_FC_BREAK_MODE=1", "LINP_FC_BREAK_CHAR=1"), "-Os", True),
    ("48 MHz function clock, 96 MHz timer, divider 1, CTIMER4, transceiver hook",
     ("LINP_FC_CLKSEL=3", "LINP_FC_HZ=48000000UL", "LINP_FC_CLKDIV=1", "LINP_CTIMER_HZ=96000000UL", "LINP_TICK_CTIMER=4", "LINP_BOARD_HAS_PHY_HOOK=1"), "-O2", True),
    ("modules 7 and 0, tick on CTIMER0, priority 7", ("LINP_SLOT2_FLEXCOMM=7", "LINP_SLOT1_FLEXCOMM=0", "LINP_TICK_CTIMER=0", "LINP_NVIC_PRIO=7"), "-O2", False),
    ("small rings and no trace (the smallest build)", ("LINP_CMD_DEPTH=2U", "LINP_EVT_DEPTH=4U", "LINP_XG_TRACE=0", "LINP_TRACE_DEPTH=0U"), "-Os", False),
    ("trace depth 128, as in the host tests", ("LINP_TRACE_DEPTH=128U",), "-O2", False),
)
ALLOWED_NEEDS = re.compile(r"^(linp_|LINP_|lin_|l_|LIN_|g_lin_)")
CPU_STATE = re.compile(r"\b(cpsid|cpsie|msr|mrs|wfi|wfe|svc|bkpt|dsb|isb|dmb)\b")
FPU = re.compile(r":\s+v[a-z0-9]+(\.[a-z0-9]+)?\s")
PORT_AND_SHARED = tb.PORT_SOURCES


def needs_toolchain(cls):
    return unittest.skipUnless(tb.available(), "no arm-none-eabi-gcc")(cls)


# ---- the checks, as functions that return the problems they find, so that the mutations below can show that each of them can fail ----
def problems_needs(res):
    out = []
    for name in PORT_AND_SHARED:
        strangers = [n for n in tb.undefined(res.objs[name]) if not ALLOWED_NEEDS.match(n)]
        if name == "linp_cpu_flexcomm.c":
            strangers = [n for n in strangers if n != "memset"]        # the shared CPU side's compiler-generated clearing
        out += ["%s needs %s" % (name, n) for n in strangers]
    out += ["the HAL needs %s" % n for n in tb.undefined(res.objs["linp_hal_flexcomm.c"]) if not n.startswith("linp_board_")]
    return out


def problems_cpu_state(res):
    out = []
    hal = tb.disassemble(res.objs["linp_hal_flexcomm.c"])
    save = "\n".join(tb.function_text(hal, "linp_hal_irq_save"))
    restore = "\n".join(tb.function_text(hal, "linp_hal_irq_restore"))
    if not (re.search(r"mrs\s+r\d+, PRIMASK", save) and re.search(r"cpsid\s+i", save) and not re.search(r"cpsie", save)):
        out.append("linp_hal_irq_save is not mrs PRIMASK, cpsid i")
    if not (re.search(r"cpsie\s+i", restore) and not re.search(r"cpsid|mrs|msr", restore)):
        out.append("linp_hal_irq_restore is not cpsie i")
    for name, obj in res.objs.items():
        lines = [l.strip() for l in tb.disassemble(obj).splitlines() if CPU_STATE.search(l)]
        if name == "linp_hal_flexcomm.c":
            if len(lines) != 3:
                out.append("%s has %d CPU-state instructions, not the critical section's 3" % (name, len(lines)))
        elif lines:
            out.append("%s has CPU-state instructions: %s" % (name, lines))
    return out


def problems_fpu(res):
    out = []
    for name in PORT_AND_SHARED:
        lines = [l.strip() for l in tb.disassemble(res.objs[name]).splitlines() if FPU.search(l)]
        if lines:
            out.append("%s uses the FPU: %s" % (name, lines[:2]))
    return out


STACK_BOUND = 600


def problems_stack(res):
    out = []
    rows = tb.stack_usage(res.out)
    out += ["dynamic frame: %s" % (r,) for r in rows if r[2] != "static"]
    tick = tb.stack_chain(res.out, "LINP_isr_tick")[0]
    fc = tb.stack_chain(res.out, "LINP_isr_fc0")[0]
    callback = tb.stack_chain(res.out, "CallbackHandler")[0]
    if tick >= STACK_BOUND:
        out.append("the tick interrupt's chain is %d bytes" % tick)
    if fc + callback >= STACK_BOUND:
        out.append("the Flexcomm interrupt's chain is %d + %d bytes" % (fc, callback))
    return out


def problems_size(res):
    text, data, bss = tb.sizes(res.elf)
    out = []
    if text + data >= tb.FLASH_BYTES // 10:
        out.append("code and constants %d bytes" % (text + data))
    if data + bss >= tb.RAM_BYTES // 10:
        out.append("RAM %d bytes" % (data + bss))
    return out


def problems_vectors(res):
    out = []
    sym = tb.symbols(res.elf)
    words = tb.vector_words(res)
    if words[0] != 0x2001C000 or words[1] != (sym["Reset_Handler"] | 1):
        out.append("stack pointer or reset vector")
    for idx, fn in res.expected.items():
        if words[idx] != (sym[fn] | 1):
            out.append("vector %d is not %s" % (idx, fn))
    for idx in range(2, 80):
        if idx not in res.expected and words[idx] != (sym["Default_Handler"] | 1):
            out.append("vector %d is not the default handler" % idx)
    return out


@needs_toolchain
class FcTargetBuild(unittest.TestCase):
    """built once per configuration, shared by the tests (a build is about 2 s)"""
    results = {}
    tmp = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="lingen-fc-target-")

    @classmethod
    def tearDownClass(cls):
        cls.results = {}
        cls.tmp.cleanup()

    @classmethod
    def built(cls, index):
        if index not in cls.results:
            name, defs, opt, c90 = CONFIGS[index]
            cls.results[index] = tb.build(os.path.join(cls.tmp.name, "c%d" % index), port_defines=defs, opt=opt, c90_own=c90)
        return cls.results[index]

    def test_every_source_builds_and_links_with_no_message_in_every_configuration(self):
        """no message from a port file (-Werror under the strictest flags the repository uses), none from the core, none from a generated file, none from the linker; the port's own files also as strict C90"""
        for i, (name, defs, opt, c90) in enumerate(CONFIGS):
            with self.subTest(config=name):
                res = self.built(i)
                self.assertEqual(res.compile_failures, [])
                self.assertTrue(os.path.isfile(res.elf))
                text, data, bss = tb.sizes(res.elf)
                self.assertLess(text + data, tb.FLASH_BYTES)
                self.assertLess(data + bss, tb.RAM_BYTES)

    def test_the_vector_table_names_each_routine_at_the_manuals_vector(self):
        """read from the image: word 0 is the initial stack pointer, word 1 the reset handler, each slot's routine is at its Flexcomm's vector (16 + 14 + module) and the tick's at its CTIMER's
        (16 + 10, 11, 36, 13 or 37), with the Thumb bit set; every other vector is the default handler. The table is the fixture's, written from the manual's numbers: what this shows is that every routine
        INTEGRATION.md tells the application to place exists, links and can be placed there"""
        for i, (name, defs, opt, c90) in enumerate(CONFIGS):
            with self.subTest(config=name):
                res = self.built(i)
                self.assertEqual(len(res.expected), len(set(res.expected)))
                self.assertEqual(problems_vectors(res), [])

    def test_the_port_asks_of_the_rest_of_the_program_only_the_core_the_board_hook_and_its_own_routines(self):
        """the undefined symbols of each port object: the engine and the CPU side of the shared sources, the core's and the generated names, the board hook; no library routine except what the shared CPU
        side's compiler-generated clearing needs (memset); the HAL needs nothing but the board hook"""
        self.assertEqual(problems_needs(self.built(0)), [])
        self.assertIn("memset", tb.undefined(self.built(0).objs["linp_cpu_flexcomm.c"]))

    def test_what_the_image_takes_from_the_c_library_is_what_the_shared_cpu_side_and_the_fixture_ask(self):
        res = self.built(0)
        with open(res.map, encoding="utf-8") as fh:
            m = re.search(r"Archive member included.*?\n\n(.*?)\n\n", fh.read(), re.S)
        self.assertIsNotNone(m)
        members = sorted(set(x for x in re.findall(r"\(([\w.\-]+)\)", m.group(1)) if x.endswith(".o")))
        self.assertEqual(members, ["libc_a-memcpy.o", "libc_a-memset.o"])

    def test_the_critical_section_is_two_instructions_and_nothing_else_touches_the_cpu_state(self):
        """the HAL's inline assembly became `mrs rN, PRIMASK; cpsid i` and `cpsie i` (if the interrupts were enabled), as written: in `linp_hal_irq_save` and `linp_hal_irq_restore` and nowhere else; no
        object of the port, the shared sources, the core or the generated configuration has a CPU-state or barrier instruction"""
        for i in range(5):
            with self.subTest(config=CONFIGS[i][0]):
                self.assertEqual(problems_cpu_state(self.built(i)), [])

    def test_nothing_in_the_port_or_the_shared_sources_uses_the_fpu(self):
        """the engine and the HAL are integer code: no floating-point instruction in an interrupt context (a hard-float build with the FPU on would otherwise save and restore its registers at the interrupt)"""
        for i in (0, 1, 3):
            with self.subTest(config=CONFIGS[i][0]):
                self.assertEqual(problems_fpu(self.built(i)), [])

    def test_the_stack_of_the_interrupt_contexts_is_small_and_static(self):
        """-fstack-usage and -fcallgraph-info: every frame is static (no alloca, no variable-length array); the deepest chain from each interrupt routine over the resolved calls, plus the core's callback chain
        (the pointer call of the CPU side's hand-off; the two chains of the Flexcomm interrupt are added, which is more than it can need), is below 600 bytes, and the hardware's exception frame is 32 bytes (104 with the
        FPU's lazy stacking) on top; the application's own callbacks are on top of that and are the application's"""
        res = self.built(0)
        self.assertGreater(len(tb.stack_usage(res.out)), 100)
        print("  stack: tick %d, Flexcomm %d, the core's callback chain %d bytes" % (tb.stack_chain(res.out, "LINP_isr_tick")[0], tb.stack_chain(res.out, "LINP_isr_fc0")[0], tb.stack_chain(res.out, "CallbackHandler")[0]))
        self.assertEqual(problems_stack(res), [])

    def test_the_images_fit_with_room_and_the_port_owns_little_ram(self):
        """flash 246 KB and SRAM 112 KB of an LPC5536; the full link (nothing garbage-collected, every function of the core and the port) is under a tenth of each"""
        res = self.built(0)
        self.assertEqual(problems_size(res), [])
        sym = tb.symbols(res.elf)
        for name in ("linp_sci0", "linp_sci1", "linp_sci2", "linp_glob"):
            self.assertTrue(0x20000000 <= sym[name] < 0x2001C000, name)

    def test_a_structure_the_engine_and_the_cpu_side_share_has_on_the_target_the_size_it_had_in_the_host_tests(self):
        """the host proof ran with this layout or it did not prove the target's: sizeof of the shared block (300 bytes a slot), the shared globals (104) and the port's own diagnostics (12), compiled for the Arm and
        for the host; the engine's read-out `linp_diag_t` is the one structure that differs, by the width of `unsigned long`, and is not shared between two compilers"""
        src = ('#include "linp_flexcomm_config.h"\n#include "linp_config.h"\n#include "linp_shared.h"\n#include "linp_diag.h"\n#include "linp_hal.h"\n'
               "const char sz_inst[sizeof(linp_inst_t)] = {0};\nconst char sz_glob[sizeof(linp_glob_t)] = {0};\nconst char sz_diag[sizeof(linp_diag_t)] = {0};\nconst char sz_fcd[sizeof(linp_fc_diag_t)] = {0};\n")
        names = ("sz_inst", "sz_glob", "sz_diag", "sz_fcd")
        incl = ["-I" + os.path.join(tb.PORT, "include"), "-I" + os.path.join(tb.SHARED, "include"), "-I" + os.path.join(tb.SHARED, "src"), "-I" + os.path.join(HERE, "sim")]
        defs = ["-D" + d for d in tb.merged(())]
        with TempDir() as d:
            core = support.core_copy(os.path.join(d, "core"), patches=True)
            incl += ["-I" + support.STUBS] + ["-I" + os.path.join(core, sub) for sub in ("include", "coreapi", "transport")]
            path = os.path.join(d, "sz.c")
            with open(path, "w") as fh:
                fh.write(src)
            tgt = os.path.join(d, "sz_arm.o")
            # the Arm compile reads the part header as the target build does: the SDK's device folders or the stand-in, the SDK's CPU macro, and with the SDK its stub first
            sdk_stub = ["-I" + tb.SDK_STUB] if tb.sdk_given() else []
            r = run([tb.PREFIX + "gcc"] + tb.CPU + ["-std=c99", "-c", path, "-o", tgt] + sdk_stub + incl + tb.part_header_flags() + defs + tb.sdk_defines())
            self.assertEqual(r.returncode, 0, r.stderr)
            out = run([tb.PREFIX + "nm", "-S", tgt]).stdout
            arm = {}
            for line in out.splitlines():
                p = line.split()
                if len(p) == 4 and p[3] in names:
                    arm[p[3]] = int(p[1], 16)
            cc = compilers()[0]
            prog = os.path.join(d, "szp.c")
            with open(prog, "w") as fh:
                fh.write("\n".join(l for l in src.splitlines() if not l.startswith("const char")) +
                         '\n#include <stdio.h>\nint main(void){ printf("%lu %lu %lu %lu\\n", (unsigned long)sizeof(linp_inst_t), (unsigned long)sizeof(linp_glob_t), (unsigned long)sizeof(linp_diag_t), (unsigned long)sizeof(linp_fc_diag_t)); return 0; }\n')
            exe = os.path.join(d, "szp")
            r = run([cc, "-std=c99", "-DLINP_TARGET_HOST=1", prog, "-o", exe] + incl + defs)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = dict(zip(names, [int(x) for x in run([exe]).stdout.split()]))
        for n in ("sz_inst", "sz_glob", "sz_fcd"):
            self.assertEqual(arm[n], got[n], n)
        # linp_diag_t is the application's read-out and is made of `unsigned long` counters: 4 bytes each on the Arm and 8 on a 64-bit host (76 and 104). Nothing shares it between two compilers.
        self.assertEqual(arm["sz_diag"], 76)
        self.assertIn(got["sz_diag"], (76, 104))

    def test_the_build_repeats_to_the_byte(self):
        """two builds in two directories give the same image: nothing of the build's place, date or time is in it (build id off, paths mapped)"""
        a = self.built(0)
        with TempDir() as d:
            b = tb.build(os.path.join(d, "again"), port_defines=CONFIGS[0][1], opt=CONFIGS[0][2], c90_own=CONFIGS[0][3])
            self.assertEqual(tb.sha256(a.elf), tb.sha256(b.elf))
            self.assertEqual(tb.sha256(a.bin), tb.sha256(b.bin))

    def test_a_garbage_collected_link_keeps_the_routines_the_vector_table_names(self):
        """--gc-sections drops what nothing refers to, and the port's routines are referred to by the vector table only: they stay"""
        with TempDir() as d:
            res = tb.build(os.path.join(d, "gc"), opt="-Os", gc=True)
            sym = tb.symbols(res.elf)
            for fn in res.expected.values():
                self.assertIn(fn, sym)
            self.assertLessEqual(sum(tb.sizes(res.elf)[:2]), sum(tb.sizes(self.built(1).elf)[:2]))


# ---- the checks can fail: a change to a copy of the port that the target build must refuse or one of the checks above must find ----
HAL = "src/linp_hal_flexcomm.c"
ISR = "src/linp_isr_flexcomm.c"
MUTATIONS = (
    ("a warning in a port file (an unused variable)", HAL, "#define LINP_NSLOTS 3U\n", "#define LINP_NSLOTS 3U\nstatic int fc_unused;\n", "build"),
    ("a C99 line comment in a port file (the port's own files are strict C90)", HAL, "#define LINP_NSLOTS 3U\n", "#define LINP_NSLOTS 3U\n// a C99 comment\n", "build"),
    ("a second wait-for-interrupt instruction in the HAL", HAL, "    st->echo_wait = (linp_u8)(st->echo_wait - 1U);\n", "    st->echo_wait = (linp_u8)(st->echo_wait - 1U);\n    __asm__ volatile(\"wfi\");\n", "cpu_state"),
    ("the critical section restores with cpsid", HAL, '__asm__ volatile("cpsie i" : : : "memory");', '__asm__ volatile("cpsid i" : : : "memory");', "cpu_state"),
    ("a floating-point operation in the tick", HAL, "    mr = FCR(LINP_CT_BASE, LINP_CT_MR0) + TPT;\n", "    mr = (uint32_t)((float)FCR(LINP_CT_BASE, LINP_CT_MR0) * 1.0f) + TPT;\n", "fpu"),
    ("a 64-bit division (a library helper) in the HAL", HAL, "    mr = FCR(LINP_CT_BASE, LINP_CT_MR0) + TPT;\n", "    mr = FCR(LINP_CT_BASE, LINP_CT_MR0) + (uint32_t)((((uint64_t)FCR(LINP_CT_BASE, LINP_CT_TC)) << 20) / (uint64_t)(fcs[0].echo_wait + 1U));\n", "needs"),
    ("a large local array in the interrupt routine", ISR, "static void serve(linp_inst_t *p, linp_u8 slot)\n{\n    linp_u8 n;\n", "static void serve(linp_inst_t *p, linp_u8 slot)\n{\n    volatile linp_u8 pad[700];\n    linp_u8 n;\n\n    pad[0] = slot;\n    slot = pad[0];\n", "stack"),
    ("a routine the vector table names is missing", ISR, "void LINP_isr_tick(void)\n{", "static void LINP_isr_tick_unused(void)\n{", "build"),
)


@needs_toolchain
class FcTargetMutations(unittest.TestCase):
    """each change is made to a copy of the port and built with the same flags; the build must refuse it, or the check named must find it (a control builds the copy unchanged and every check passes)"""
    CHECKS = {"needs": problems_needs, "cpu_state": problems_cpu_state, "fpu": problems_fpu, "stack": problems_stack, "size": problems_size, "vectors": problems_vectors}

    def copy(self, d, mutation):
        port = os.path.join(d, "port")
        shutil.copytree(tb.PORT, port, ignore=shutil.ignore_patterns("__pycache__"))
        if mutation is not None:
            name, rel, old, new, expect = mutation
            path = os.path.join(port, rel)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertEqual(text.count(old), 1, "the text of the mutation is not in %s (the sources changed): %s" % (rel, name))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new))
        return port

    def test_the_control_passes_every_check(self):
        with TempDir() as d:
            port = self.copy(d, None)
            res = tb.build(os.path.join(d, "b"), port=port, opt="-O2", c90_own=True)
            for name, check in self.CHECKS.items():
                self.assertEqual(check(res), [], name)

    def test_each_change_is_refused_or_found(self):
        for mutation in MUTATIONS:
            name, rel, old, new, expect = mutation
            if expect is None:
                continue
            with self.subTest(change=name), TempDir() as d:
                port = self.copy(d, mutation)
                try:
                    res = tb.build(os.path.join(d, "b"), port=port, opt="-O2", c90_own=True)
                except AssertionError:
                    self.assertEqual(expect, "build", "the build refused a change that a check should have found: %s" % name)
                    continue
                self.assertNotEqual(expect, "build", "the build accepted: %s" % name)
                self.assertNotEqual(self.CHECKS[expect](res), [], "check %s did not find: %s" % (expect, name))


if __name__ == "__main__":
    unittest.main()
