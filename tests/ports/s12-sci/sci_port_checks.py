# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Static checks of the CPU-engine S12 port (ports/s12-sci/): the layering lint, the single-writer rule and the XGATE subset on the shared sources it reuses, the configuration
errors (a part, a clock, a level the build must refuse), the register code against the manual's numbers. Run: python3 -I -m unittest discover -s tests/ports/s12-sci -p 'sci_port_checks.py'"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_layering as cl  # noqa: E402
import support  # noqa: E402
from support import compilers, run  # noqa: E402

ROOT = support.ROOT
PORT = os.path.join(ROOT, "ports", "s12-sci")
SHARED = os.path.join(ROOT, "ports", "common", "engine")


class Layering(unittest.TestCase):
    def test_the_sources_keep_their_layers(self):
        self.assertEqual(cl.check_all(), [])

    def test_a_part_name_or_an_address_in_the_engine_is_found(self):
        eng = cl.read(os.path.join(SHARED, "src", "linp_engine.c"))
        self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic void x(void){ (void)LINP_PART_G96; }\n"))
        self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic unsigned char y(void){ return *(volatile unsigned char *)0x00C8U; }\n"))
        self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\nstatic void z(void){ asm sei; }\n"))
        self.assertTrue(cl.shared_problems("linp_engine.c", eng + "\n#define SCI0 0x00C8U\n"))
        self.assertEqual(cl.shared_problems("linp_engine.c", eng), [])

    def test_an_interrupt_routine_that_touches_a_field_is_found(self):
        isr = cl.read(os.path.join(PORT, "src", "linp_isr_s12sci.c"))
        self.assertEqual(cl.isr_problems("x", isr), [])
        self.assertTrue(cl.isr_problems("x", isr + "\nvoid f(void){ linp_sci0.mode = 0U; linp_glob.tick = 0U; }\n"))
        self.assertTrue(cl.isr_problems("x", isr.replace("linp_engine_tick(", "linp_not_the_tick(")))

    def test_a_flag_written_with_a_bit_operation_is_found(self):
        hal = cl.read(os.path.join(PORT, "src", "linp_hal_s12sci.c"))
        self.assertEqual(cl.hal_problems("x", hal), [])
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid f(void){ LINP_BSET8(LINP_TIM_TFLG1, LINP_TICK_MASK); }\n"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid g(void){ LINP_BCLR8(LINP_PITTF, 1U); }\n"))
        self.assertTrue(cl.hal_problems("x", hal + "\nvoid h(void){ *(volatile linp_u8 *)0x4EU = 1U; }\n"))


class SciRegisterModel(unittest.TestCase):
    def constants(self, path):
        import re
        names = r"LINP_(?:SCI_(?:BDH|BDL|CR1|ASR1|ACR1|ACR2|CR2|SR1|SR2|DRH|DRL)|CR2_\w+|SR1_\w+|SR2_\w+|ASR1_\w+|ACR1_\w+|ACR2_\w+)"
        out = {}
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"#define\s+(%s)\s+(0x[0-9A-Fa-f]+U)\b" % names, line)
                if m:
                    out[m.group(1)] = m.group(2).upper()
        return out

    def test_the_xgate_port_and_this_one_define_the_same_sci_v5_numbers(self):
        """the S12SCIV5 offsets and bits are defined in each port's HAL (the XGATE port's linp_hal.h keeps its own text, which a mutation harness patches): one table of numbers, two copies, and
        this test is what keeps them one"""
        a = self.constants(os.path.join(ROOT, "ports", "s12x-xgate", "include", "linp_hal.h"))
        b = self.constants(os.path.join(PORT, "include", "linp_hal_s12sciv5.h"))
        self.assertGreater(len(a), 30)
        self.assertEqual(a, b)


class Lints(unittest.TestCase):
    def tool(self, *args):
        return run([sys.executable, "-I"] + list(args))

    def test_the_single_writer_rule_holds_for_the_shared_sources(self):
        """every shared field has one writer; the CPU-engine port runs the same CPU side and engine, and its command producer's critical section now holds the engine's command entry:
        the ordering the rule checks (entry complete, then the index moves, then the engine is asked) is unchanged, so the lint is run as it is (DESIGN.md section 4)"""
        r = self.tool(os.path.join(support.HERE, "ports", "s12x-xgate", "check_single_writer.py"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_engine_is_still_in_the_xgate_subset(self):
        """the engine is shared with the XGATE port: a change made for the CPU build must not leave the subset"""
        r = self.tool(os.path.join(support.HERE, "ports", "s12x-xgate", "check_xgate_subset.py"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@unittest.skipUnless(compilers(), "no C compiler found")
class ConfigurationErrors(unittest.TestCase):
    """what the build must refuse, from the HAL header and the part tables (tests the #error lines)"""

    def compile(self, defines, expect_error=None):
        cc = compilers()[0]
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "t.c")
            with open(src, "w") as fh:
                fh.write('#include "linp_s12sci_config.h"\n#include "linp_config.h"\n#include "linp_hal.h"\nint main(void){return 0;}\n')
            cmd = [cc, "-fsyntax-only", "-std=c99", "-Wall", "-Wextra", "-I" + os.path.join(PORT, "include"), "-I" + os.path.join(SHARED, "include"), "-I" + os.path.join(ROOT, "ports", "common", "hal")] + ["-D" + x for x in defines] + [src]
            r = run(cmd)
        if expect_error is None:
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0, "this configuration must not compile: %s" % defines)
            self.assertIn(expect_error, r.stderr)

    def test_the_two_parts_compile(self):
        self.compile(["LINP_PART_XET256=1", "LINP_BUS_HZ=48000000UL"])
        self.compile(["LINP_PART_G96=1", "LINP_BUS_HZ=24000000UL"])
        self.compile(["LINP_PART_XET256=1", "LINP_BUS_HZ=48000000UL", "LINP_SCI_IRQ_LEVEL=4", "LINP_TICK_IRQ_LEVEL=4"])

    def test_no_part_or_two_parts_do_not(self):
        self.compile([], "define LINP_PART_XET256 or LINP_PART_G96")
        self.compile(["LINP_PART_XET256=1", "LINP_PART_G96=1"], "exactly one part per build")

    def test_a_g96_build_names_its_bus_clock(self):
        """docs/PORT-CONTRACT.md K4: a G96 build gives no default bus clock, the build stops with a message that names it; an XET256 build keeps the engine's 48 MHz"""
        self.compile(["LINP_PART_G96=1"], "LINP_BUS_HZ: name the G96's bus clock")
        self.compile(["LINP_PART_XET256=1"])

    def test_a_bus_clock_above_the_parts_limit_does_not(self):
        self.compile(["LINP_PART_G96=1", "LINP_BUS_HZ=48000000UL"], "above the part's bus clock limit")     # a G96 at the XET256's 48 MHz
        self.compile(["LINP_PART_XET256=1", "LINP_BUS_HZ=64000000UL"], "above the part's bus clock limit")

    def test_the_g96_cannot_be_raised(self):
        """S12SINTV1 has no priority levels (RM 6.1): the build refuses a level above the RTI's rather than pretend"""
        self.compile(["LINP_PART_G96=1", "LINP_BUS_HZ=24000000UL", "LINP_SCI_IRQ_LEVEL=4"], "no interrupt priority levels")
        self.compile(["LINP_PART_G96=1", "LINP_BUS_HZ=24000000UL", "LINP_TICK_IRQ_LEVEL=2"], "no interrupt priority levels")

    def test_a_level_outside_1_to_7_or_below_the_rtis_does_not(self):
        self.compile(["LINP_PART_XET256=1", "LINP_BUS_HZ=48000000UL", "LINP_SCI_IRQ_LEVEL=8"], "interrupt levels are 1 to 7")
        self.compile(["LINP_PART_XET256=1", "LINP_BUS_HZ=48000000UL", "LINP_SCI_IRQ_LEVEL=1", "LINP_RTI_IRQ_LEVEL=2"], "below the RTI's level")

    def test_an_unknown_sci_version_does_not(self):
        """the HAL is chosen by the SCI block version (DESIGN.md 1.4): a version without a HAL file is refused"""
        self.compile(["LINP_PART_XET256=1", "LINP_SCI_VERSION=6"], "no HAL for this SCI block version")


if __name__ == "__main__":
    unittest.main()
