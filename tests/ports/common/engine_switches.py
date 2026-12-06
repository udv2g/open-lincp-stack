# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Host tests of the shared engine's switches (ports/common/DESIGN.md sections 3 to 6; docs/PORT-CONTRACT.md): the engine in direct-call mode through the S12 SCI
port's hardware layer against a scripted register file (c/dc_engine.c), in every combination of the switches a port can set, and the combinations the engine
refuses, each of which must stop the build with its own message. The ports' own suites show that every switch at its default is today's engine."""
import atexit
import os
import shutil
import tempfile
import unittest

import _bootstrap  # noqa: F401  (tests/ on sys.path)
import support
from support import compilers, run

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = support.ROOT
P = lambda *a: os.path.join(ROOT, "ports", *a)  # noqa: E731
ENGINE_INC = P("common", "engine", "include")
ENGINE_SRC = P("common", "engine", "src")
COMMON_HAL = P("common", "hal")
S12SCI_INCS = [P("s12-sci", "include"), ENGINE_INC, COMMON_HAL, ENGINE_SRC, os.path.join(support.HERE, "ports", "s12-sci", "sim"),
               os.path.join(support.CORE, "include"), support.STUBS]
FLAGS = ["-std=c99", "-Wall", "-Wextra", "-Werror", "-Wconversion", "-Wshadow", "-Wundef", "-Wstrict-prototypes", "-Wmissing-prototypes", "-O1",
         "-DLINP_TARGET_HOST=1", "-DLINP_PART_XET256=1", "-DLINP_BUS_HZ=48000000UL", "-DLINP_SCI0_ENABLED=0", "-DLINP_SCI2_ENABLED=0", "-DLINP_TRACE_DEPTH=0U",
         "-DLINP_DIRECT_CALL=1"]
WINDOW = ["-DLINP_HAS_BREAK_WINDOW=1", "-DLINP_SCI_SEQ_BREAK_DETECT(p)=test_seq_break_detect()", "-DLINP_SCI_SEQ_FRAME_WINDOW(p)=test_seq_frame_window()"]

# the builds of c/dc_engine.c: name -> extra -D, and the block size each must have
BUILDS = {
    "responder": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER"], 26 + 46),
    "responder, common counters": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_COUNTERS=1"], 26 + 28),
    "both roles": ([], 38 + 46),
    "responder, no bit-error flag": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_HAS_BIT_ERROR=0"], 26 + 46),
    "responder, break window, relock, edges": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_CUT_FRAME=LINP_CUT_RELOCK", "-DLINP_EDGE_ACTIVITY=1"] + WINDOW, 26 + 46),
    "responder, break window, FE00": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_CUT_FRAME=LINP_CUT_FE00"] + WINDOW, 26 + 46),
    "the S08PA set: one instance, no counters": (["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_ONE_INSTANCE=1", "-DLINP_COUNTERS=0", "-DLINP_HAS_BIT_ERROR=0",
                                                  "-DLINP_CUT_FRAME=LINP_CUT_RELOCK", "-DLINP_EDGE_ACTIVITY=1"] + WINDOW, 22),
}

# each refused combination: (what, unit, include path, -D, the text of the #error)
XG_INCS = [P("s12x-xgate", "include"), ENGINE_INC, COMMON_HAL, os.path.join(support.HERE, "ports", "s12x-xgate", "sim"), os.path.join(support.CORE, "include"), support.STUBS,
           os.path.join(support.HERE, "ports", "s12x-xgate", "standin")]          # the target branch's derivative.h on the host: our stand-in (docs/PORT-CONTRACT.md PH1)
SCI_WRAP = P("s12-sci", "src", "linp_engine_s12sci.c")
SCI_CPU = P("s12-sci", "src", "linp_cpu_s12sci.c")
XG_ENGINE = os.path.join(ENGINE_SRC, "linp_engine.c")
SCI_BASE = ["-DLINP_TARGET_HOST=1", "-DLINP_PART_XET256=1", "-DLINP_BUS_HZ=48000000UL", "-DLINP_SCI0_ENABLED=0", "-DLINP_SCI2_ENABLED=0"]
RAISED = ["-DLINP_SCI_IRQ_LEVEL=2", "-DLINP_TICK_IRQ_LEVEL=2"]
REFUSED = [
    ("direct-call on the XGATE", XG_ENGINE, XG_INCS, ["-DLINP_TARGET_S12X=1", "-DLINP_DIRECT_CALL=1"], "LINP_DIRECT_CALL needs the engine on the CPU"),
    ("direct-call in a raised build", SCI_WRAP, S12SCI_INCS, SCI_BASE + RAISED + ["-DLINP_DIRECT_CALL=1"], "LINP_DIRECT_CALL needs LINP_IRQ_MODEL one level"),
    ("direct-call with the open-core adapter", SCI_CPU, S12SCI_INCS, SCI_BASE + ["-DLINP_DIRECT_CALL=1"], "needs the ring build"),
    ("one instance without direct-call", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_ONE_INSTANCE=1"], "LINP_ONE_INSTANCE needs LINP_DIRECT_CALL 1"),
    ("one instance with two SCIs", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_SCI0_ENABLED=1", "-DLINP_DIRECT_CALL=1", "-DLINP_ONE_INSTANCE=1"],
     "LINP_ONE_INSTANCE needs exactly one LINP_SCIn_ENABLED"),
    ("a cut-frame policy without a break window", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_DIRECT_CALL=1", "-DLINP_CUT_FRAME=LINP_CUT_RELOCK"],
     "needs LINP_HAS_BREAK_WINDOW 1"),
    ("a small counter set in a ring build", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_COUNTERS=1"], "LINP_COUNTERS below 2 needs LINP_DIRECT_CALL 1"),
    ("one level declared on the XGATE", XG_ENGINE, XG_INCS, ["-DLINP_TARGET_S12X=1", "-DLINP_IRQ_MODEL=LINP_IRQ_ONE_LEVEL"], "LINP_IRQ_MODEL is one level, but"),
    ("raised declared in a one-level build", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_IRQ_MODEL=LINP_IRQ_RAISED_DOORBELL"], "but this build has no doorbell"),
    ("one level declared in a raised build", SCI_WRAP, S12SCI_INCS, SCI_BASE + RAISED + ["-DLINP_IRQ_MODEL=LINP_IRQ_ONE_LEVEL"], "LINP_IRQ_MODEL is one level, but"),
    ("an unknown role set", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_ROLE_SET=2"], "LINP_ROLE_SET is LINP_ROLES_BOTH or LINP_ROLES_RESPONDER"),
]
# and the same units with the combination made right: they compile (so each refusal above is the one named, not some other error)
ACCEPTED = [
    ("the XGATE port as it is", XG_ENGINE, XG_INCS, ["-DLINP_TARGET_S12X=1"]),
    ("the XGATE port declaring its model", XG_ENGINE, XG_INCS, ["-DLINP_TARGET_S12X=1", "-DLINP_IRQ_MODEL=LINP_IRQ_RAISED_DOORBELL"]),
    ("direct-call on one level", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_DIRECT_CALL=1"]),
    ("a raised build declaring its model", SCI_WRAP, S12SCI_INCS, SCI_BASE + RAISED + ["-DLINP_IRQ_MODEL=LINP_IRQ_RAISED_DOORBELL"]),
    ("a cut-frame policy with a break window", SCI_WRAP, S12SCI_INCS, SCI_BASE + ["-DLINP_DIRECT_CALL=1", "-DLINP_CUT_FRAME=LINP_CUT_RELOCK", "-DLINP_HAS_BREAK_WINDOW=1",
                                                                                  "-DLINP_SCI_SEQ_BREAK_DETECT(p)=((void)0)", "-DLINP_SCI_SEQ_FRAME_WINDOW(p)=((void)0)"]),
    ("the open-core adapter in a ring build", SCI_CPU, S12SCI_INCS, SCI_BASE),
]


def cc():
    ccs = compilers()
    return ccs[0] if ccs else None


def build_dc(d, extra):
    exe = os.path.join(d, "dc_engine")
    r = run([cc()] + FLAGS + list(extra) + ["-I" + p for p in S12SCI_INCS] + [os.path.join(HERE, "c", "dc_engine.c"), "-o", exe])
    if r.returncode != 0:
        raise AssertionError("dc_engine.c %s:\n%s" % (" ".join(extra), r.stderr[:4000]))
    return exe


_GEN = []


def generated():
    """a generated configuration of the bench pair (the open-core adapter includes the core's lin.h, which includes it)"""
    if not _GEN:
        d = tempfile.mkdtemp(prefix="pci-gen-")
        atexit.register(shutil.rmtree, d, True)
        support.generate_into(support.BUS_LDF, os.path.join(support.FIXTURES, "bench_pair.toml"), d)
        _GEN.append(d)
    return _GEN[0]


def syntax(unit, incs, defines):
    extra = ["-I" + generated(), "-I" + os.path.join(support.CORE, "coreapi"), "-I" + os.path.join(support.CORE, "transport")] + support.patch_macros()
    return run([cc(), "-fsyntax-only", "-std=c99", "-Wall", "-Wextra", "-Wno-unknown-pragmas"] + defines + ["-I" + p for p in incs] + extra + [unit])


@unittest.skipUnless(compilers(), "no C compiler found")
class EngineDirectCall(unittest.TestCase):
    """the engine in direct-call mode, every build of BUILDS, every scenario of c/dc_engine.c: the latch never holds more than two events and is empty when the interrupt
    returns, no operation in any mode delivers an event (lite/include/lite_seam.h rule 2), the safety net ignores a frame the core did not decide, a decision is taken once and only inside
    the event, a command from inside the event stands, the errors carry the ids the lite core needs, and the hardware layer's version 2 hooks act as the contract says"""

    def test_every_build_and_scenario(self):
        with tempfile.TemporaryDirectory() as d:
            for name, (extra, size) in BUILDS.items():
                bd = tempfile.mkdtemp(dir=d)
                exe = build_dc(bd, extra)
                scens = run([exe, "list"]).stdout.split()
                self.assertIn("ops_post_nothing", scens)
                for s in scens:
                    with self.subTest(build=name, scenario=s):
                        r = run([exe, s])
                        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                        if s == "block_size":
                            self.assertIn("block %d bytes" % size, r.stdout)

    def test_the_s08pa_block_is_22_bytes(self):
        """DESIGN.md 4.5: direct-call, responder only, one instance, counters off: the frame state (8), the latch (5), one buffer (9)"""
        self.assertEqual(BUILDS["the S08PA set: one instance, no counters"][1], 22)


@unittest.skipUnless(compilers(), "no C compiler found")
class EngineRefusedCombinations(unittest.TestCase):
    """docs/PORT-CONTRACT.md section 3, "The switches": every combination the engine refuses stops the build with its own message, and the same unit with the combination made right compiles"""

    def test_each_refused_combination_stops_the_build(self):
        for what, unit, incs, defines, message in REFUSED:
            with self.subTest(what):
                r = syntax(unit, incs, defines)
                self.assertNotEqual(r.returncode, 0, what + " compiled")
                self.assertIn(message, r.stderr)

    def test_the_accepted_combinations_compile(self):
        for what, unit, incs, defines in ACCEPTED:
            with self.subTest(what):
                r = syntax(unit, incs, defines)
                self.assertEqual(r.returncode, 0, r.stderr[:3000])


if __name__ == "__main__":
    unittest.main()
