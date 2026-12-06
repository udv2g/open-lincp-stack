# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Reproducers of the review of ports/common and docs/PORT-CONTRACT.md at version 0 (defects RV-PC-01 to RV-PC-12; the contract's changes since
are in its section 15, "Changes from version 0"). Each test states what the contract or the design says and fails while the defect is present.

    python3 -I -m unittest discover -s tests/review/ports-common -p test_findings.py -v      (one: ... -k RV_PC_04)

Scratch copies and builds go under build/review-pc-*/ of this checkout; the real tree is never edited."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
COMMON = os.path.join(ROOT, "tests", "ports", "common")
for _p in (HERE, COMMON, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import engine_switches as es  # noqa: E402
import check_port_sweep as sweep  # noqa: E402



def base_rev():
    """the commit before the shared tree existed: REVIEW_BASE, else the parent of the first commit that added ports/common/engine"""
    if os.environ.get("REVIEW_BASE"):
        return os.environ["REVIEW_BASE"]
    first = subprocess.run(["git", "-C", ROOT, "rev-list", "--reverse", "HEAD", "--", "ports/common/engine"], capture_output=True, text=True).stdout.split()
    return (first[0] + "^") if first else "HEAD"
WORK = os.path.join(ROOT, "build", "review-pc-findings")


def dc_repro(build_flags, scenario):
    """tests/review/ports-common/c/dc_repro.c on the dc_engine.c harness, built as engine_switches.py builds it (without -Werror: the harness's helpers
    that a scenario does not use are unused here)"""
    os.makedirs(WORK, exist_ok=True)
    d = tempfile.mkdtemp(dir=WORK)
    try:
        exe = os.path.join(d, "dc_repro")
        flags = [f for f in es.FLAGS if f not in ("-Werror", "-Wmissing-prototypes")] + ["-Wno-unused-function"]
        r = subprocess.run([es.cc()] + flags + list(build_flags) + ["-I" + os.path.join(COMMON, "c")] + ["-I" + p for p in es.S12SCI_INCS] +
                           [os.path.join(HERE, "c", "dc_repro.c"), "-o", exe], capture_output=True, text=True)
        if r.returncode != 0:
            raise AssertionError("dc_repro.c does not build: " + r.stderr[:2000])
        r = subprocess.run([exe, scenario], capture_output=True, text=True)
        return r.returncode, r.stdout
    finally:
        shutil.rmtree(d, True)


FE00 = ["-DLINP_ROLE_SET=LINP_ROLES_RESPONDER", "-DLINP_CUT_FRAME=LINP_CUT_FE00"] + es.WINDOW
S08PA_SET = es.BUILDS["the S08PA set: one instance, no counters"][0]


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_01(unittest.TestCase):
    """FE00: a break that cuts a received response while an overrun is pending yields three events in one handler; the latch drops BREAK_OK (contract S4, H10)"""

    def test_break_ok_is_delivered(self):
        code, out = dc_repro(FE00, "fe00_overrun_cut")
        self.assertEqual(code, 0, out)


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_02(unittest.TestCase):
    """FE00: a break that cuts the node's own response is a read-back error and idle, not the break (contract H10 "inside the frame window"; S08PA design 3.3)"""

    def test_cut_while_sending_is_the_break(self):
        code, out = dc_repro(FE00, "fe00_cut_while_sending")
        self.assertEqual(code, 0, out)


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_03(unittest.TestCase):
    """an overrun in the header phase carries the previous frame's id, not LITE_ID_NONE (contract S6)"""

    def test_header_phase_overrun_names_no_frame(self):
        code, out = dc_repro(S08PA_SET, "overrun_id_in_header")
        self.assertEqual(code, 0, out)


def probe(cfg_drop=(), extra=()):
    """the S08PA-shaped probe (tests/review/ports-common/s08shape/) compiled and linked with the host compiler under the repository's warning set"""
    os.makedirs(WORK, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        inc = os.path.join(d, "include")
        shutil.copytree(os.path.join(HERE, "s08shape", "include"), inc)
        path = os.path.join(inc, "linp_s08x_config.h")
        with open(path) as fh:
            lines = fh.read().splitlines(True)
        with open(path, "w") as fh:
            fh.write("".join(l for l in lines if not any(re.match(r"#define %s\b" % n, l) for n in cfg_drop)))
        srcs = [os.path.join(HERE, "s08shape", "src", n) for n in sorted(os.listdir(os.path.join(HERE, "s08shape", "src")))] + [os.path.join(HERE, "s08shape", "probe_main.c")]
        return subprocess.run([es.cc(), "-std=c99", "-Wall", "-Wextra", "-Werror"] + list(extra) + ["-I" + inc, "-I" + os.path.join(ROOT, "ports", "common", "engine", "include"),
                              "-I" + os.path.join(ROOT, "ports", "common", "engine", "src"), "-I" + os.path.join(ROOT, "lite", "include")] + srcs + ["-o", os.path.join(d, "probe")],
                              capture_output=True, text=True)


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_04(unittest.TestCase):
    """LINP_ONE_INSTANCE 1 with the engine trace at its default (on): trace() no longer uses its block pointer, and the repository's -Wall -Wextra -Werror build stops"""

    def test_control_trace_off_compiles(self):
        r = probe()
        self.assertEqual(r.returncode, 0, r.stderr[:1500])

    def test_one_instance_with_the_trace_on_compiles(self):
        r = probe(cfg_drop=("LINP_TRACE_DEPTH", "LINP_XG_TRACE"))
        self.assertEqual(r.returncode, 0, r.stderr[:1500])


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_05(unittest.TestCase):
    """contract R7: a value outside a switch's list stops the build; LINP_ONE_INSTANCE, LINP_HAS_BREAK_WINDOW and LINP_EDGE_ACTIVITY take any value"""

    def test_each_out_of_list_value_is_refused(self):
        for rule, what, kw in sweep.BUILD_MUTANTS:
            if what in ("LINP_ONE_INSTANCE 2", "LINP_HAS_BREAK_WINDOW 2", "LINP_EDGE_ACTIVITY 2"):
                with self.subTest(what):
                    caught, first = sweep.probe_compile(**kw)
                    self.assertTrue(caught, "%s compiles" % what)


def missed(rule_what):
    for rule, what, check, port, edits, code in sweep.FILE_MUTANTS:
        if what == rule_what:
            return sweep.file_mutant(rule, what, check, port, edits, code)
    raise KeyError(rule_what)


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_06(unittest.TestCase):
    """check_port `layering` (contract L1 to L4, P3) passes broken copies it is named as catching"""

    def test_each_mutant_is_caught(self):
        for what in ("an include by path with angle brackets", "__asm in the shared engine", "__asm in a port file outside asm_in",
                     "an interrupt routine writes the block's mode by name (dot access)", "an interrupt routine writes a register through a hardware-layer hook"):
            with self.subTest(what):
                caught, first = missed(what)
                self.assertTrue(caught, what)


class RV_PC_07(unittest.TestCase):
    """check_port `board-hook` B2 ("the header declares nothing else: board facts are the application's") passes a board fact as a variable or a macro"""

    def test_each_mutant_is_caught(self):
        for what in ("a board fact as a variable in linp_board.h", "a board fact as a macro in linp_board.h"):
            with self.subTest(what):
                caught, first = missed(what)
                self.assertTrue(caught, what)


@unittest.skip("replaced by Check_RV_PC_08 in tests/review/ports-common-2/test_findings.py: the LPC55 manifest is schema 2, so this mutant no longer makes an undeclared port")
class RV_PC_08(unittest.TestCase):
    """check_port `irq-model` I2 ("the port declares its model ... else in its portspec") passes a schema-1 port that declares none: the check takes the build's.
    Replaced by Check_RV_PC_08 (tests/review/ports-common-2/test_findings.py), which builds a schema-1 copy with no declaration; kept, skipped, for its row"""

    def test_undeclared_model_is_caught(self):
        caught, first = missed("the schema-1 port's declaration removed from its portspec")
        self.assertTrue(caught)


@unittest.skipUnless(es.cc(), "no C compiler")
class RV_PC_09(unittest.TestCase):
    """check_port `counters` (contract C2, section 8: absent is said by the mask, never reported as present or zero) gives a lite port built with LINP_COUNTERS 0,
    the S08PA field build, the mask of LINP_COUNTERS 1"""

    def test_mask_follows_the_counter_set(self):
        caught, first = sweep.counters_mutant()
        self.assertTrue(caught, first)


class RV_PC_10(unittest.TestCase):
    """contract P1 and P4 name check_port as their check; no check reads the port's README, DESIGN and INTEGRATION files or any include path"""

    def test_each_mutant_is_caught(self):
        for what in ("the port's DESIGN.md removed", "the port's INTEGRATION.md removed", "the integration guide's include path names another port's directory"):
            with self.subTest(what):
                caught, first = missed(what)
                self.assertTrue(caught, what)


@unittest.skipUnless(es.cc() and shutil.which("git"), "no C compiler or git")
class RV_PC_11(unittest.TestCase):
    """contract E1's check, identity.py with an --allow-level2 allowance naming seven shared files: a change OUTSIDE every switch block of
    linp_engine.c, in the branch that LINP_FIRST_HEADER_LOST 1 (a documented integrator option, ports/s12x-xgate/INTEGRATION.md) compiles, passes levels 1 and 2.
    tests/review/ports-common/defaults_resolve.py, which resolves only the new switches, sees it."""

    ALLOW = "--allow-level2=linp_config.h,linp_engine.h,linp_shared.h,linp_cpu.c,linp_data.c,linp_engine.c,linp_inst_dc.h"

    def test_identity_fails_a_change_outside_the_switch_blocks(self):
        os.makedirs(WORK, exist_ok=True)
        d = tempfile.mkdtemp(dir=WORK)
        try:
            clone = os.path.join(d, "clone")
            subprocess.run(["git", "clone", "-q", ROOT, clone], check=True)
            subprocess.run(["git", "-C", clone, "checkout", "-q", "--detach", subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                                                                                                    text=True).stdout.strip()], check=True)
            eng = os.path.join(clone, "ports", "common", "engine", "src", "linp_engine.c")
            with open(eng) as fh:
                text = fh.read()
            old = "#elif LINP_FIRST_HEADER_LOST\n        return;"
            self.assertIn(old, text)
            with open(eng, "w") as fh:
                fh.write(text.replace(old, "#elif LINP_FIRST_HEADER_LOST\n        p->ign = 1U;", 1))
            subprocess.run(["git", "-C", clone, "-c", "user.name=review", "-c", "user.email=review@invalid", "commit", "-q", "-am", "mutant"], check=True)
            r = subprocess.run([sys.executable, "-I", os.path.join(clone, "tests", "ports", "common", "identity.py"), "--base", base_rev(), "--tip", "HEAD",
                                "--work", os.path.join(d, "id"), self.ALLOW], capture_output=True, text=True, cwd=clone)
            r2 = subprocess.run([sys.executable, "-I", os.path.join(HERE, "defaults_resolve.py"), base_rev(), "HEAD", "--repo", clone], capture_output=True, text=True)
            self.assertIn("p -> ign = 1U", r2.stdout, "the review's own check must see the mutant: " + r2.stdout[-1500:])
            self.assertNotEqual(r.returncode, 0, "identity.py passes the mutant:\n" + (r.stdout + r.stderr)[-1500:])
        finally:
            shutil.rmtree(d, True)


class RV_PC_12(unittest.TestCase):
    """a new CPU-engine port written from the contract alone: the contract never names LINP_ENGINE_ON_XGATE (default 1, the XGATE port's) nor the engine trace
    (LINP_TRACE_DEPTH, LINP_XG_TRACE: on by default, 6 bytes an entry and linp_glob even in direct-call mode). A direct-call port that leaves the first alone is stopped
    by R1 with a message about the XGATE; a ring-build port is not stopped at all and is taken as raised with a doorbell (I1)"""

    def test_the_contract_names_them(self):
        with open(os.path.join(ROOT, "docs", "PORT-CONTRACT.md"), encoding="utf-8") as fh:
            text = fh.read()
        for name in ("LINP_ENGINE_ON_XGATE", "LINP_TRACE_DEPTH"):
            with self.subTest(name):
                self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
