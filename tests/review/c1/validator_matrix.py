# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1, part 2: validator matrix V-01 .. V-23 of spec/model.md section 7.

Every row is a minimal LDF + configuration that must fire the validator, with the line the message must point at
(found by searching the text for a marker string chosen by the harness, never by asking the generator), and the nearest case that must
NOT fire it. Run:

    python3 -I tests/review/c1/validator_matrix.py [--md FILE] [--json FILE]

Exit status is 0 when every row behaves as the *spec* says; rows where the generator deviates from the spec are printed as
DEVIATION (they are the defects / known state listed in the report). The table is printed as Markdown.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("C1_LINGEN_SRC") or os.path.join(ROOT, "src")
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(HERE, ".."))

from lingen.diag import GenError  # noqa: E402
from lingen.generate import generate  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------
class Ldf:
    """Raw-line LDF builder: every construct is one line, so a marker string finds its line."""

    def __init__(self):
        self.proto = '"2.1"'
        self.speed = "19.2 kbps"
        self.master = "M, 1 ms, 0 ms"
        self.slaves = "S1, S2"
        self.signals = ["  SigA: 8, 0, M, S1;", "  SigB: 8, 0, S1, M;"]
        self.frames = [("  FrameA: 1, M, 8 {", ["    SigA, 0;"]), ("  FrameB: 2, S1, 8 {", ["    SigB, 0;"])]
        self.attrs = []                       # raw lines inside Node_attributes
        self.scheds = [("  Norm {", ["    FrameA delay 10 ms;", "    FrameB delay 10 ms;"])]
        self.extra_top = []                   # raw text blocks inserted before Nodes
        self.diag = []

    def text(self):
        L = ["LIN_description_file;", "LIN_protocol_version = %s;" % self.proto, 'LIN_language_version = "2.1";',
             "LIN_speed = %s;" % self.speed]
        L += self.extra_top
        L += ["Nodes {", "  Master: %s;" % self.master, "  Slaves: %s;" % self.slaves, "}", "Signals {"] + self.signals + ["}"]
        L += ["Frames {"]
        for h, body in self.frames:
            L += [h] + body + ["  }"]
        L += ["}"]
        L += ["Node_attributes {"] + self.attrs + ["}"]          # mandatory (LIN 2.2A 9.2); an empty section is valid syntax
        L += ["Schedule_tables {"]
        for h, body in self.scheds:
            L += [h] + body + ["  }"]
        L += ["}"]
        return "\n".join(L) + "\n"


BASE_TOML = """[interface.LI0]
node = "M"
role = "commander"
hardware = 0
[interface.LI1]
node = "S1"
role = "responder"
hardware = 1
"""

CMD_ONLY_TOML = """[interface.LI0]
node = "M"
role = "commander"
hardware = 0
"""


def line_of(text, needle, nth=1):
    k = 0
    for i, ln in enumerate(text.split("\n"), 1):
        if needle in ln:
            k += 1
            if k == nth:
                return i
    raise AssertionError("marker %r not found in:\n%s" % (needle, text))


class Row:
    """expect: "E" (refused, message matches rx, at where), "OK" (accepted, no warning matching rx when rx given),
    "W" (accepted, exactly count warnings matching rx), "I" (accepted, an info line matching rx).
    known: a tag when the *spec* is right and the generator is known not to follow it yet."""

    def __init__(self, vid, title, ldf=None, toml=BASE_TOML, expect="E", rx="", where=None, inside=None, note="",
                 count=1, alt_where=None, known=None, post=None):
        self.vid, self.title, self.ldf, self.toml = vid, title, ldf, toml
        self.expect, self.rx, self.where, self.inside, self.note = expect, rx, where, inside, note
        self.count = count
        self.alt_where = alt_where
        self.known = known
        self.post = post                    # callable(out_dir) -> (ok, text), run on the generated files of an accepted case


def run_text(ldf_text, toml_text, post=None):
    """-> ("E", message, GenError) | ("OK", result)   (files in a temp dir, relative names bus.ldf / gen.toml)"""
    with tempfile.TemporaryDirectory(prefix="c1vm-") as d:
        cwd = os.getcwd()
        os.chdir(d)
        try:
            with open("bus.ldf", "w", newline="") as fh:
                fh.write(ldf_text)
            with open("gen.toml", "w", newline="") as fh:
                fh.write(toml_text)
            try:
                res = generate(["bus.ldf"], "gen.toml", "out")
                res.post = post("out") if post else None
                return ("OK", res, None)
            except GenError as exc:
                if os.path.exists("out/lin_cfg.c"):
                    return ("E", "WROTE FILES DESPITE ERROR: " + str(exc), exc)
                return ("E", str(exc), exc)
            except Exception as exc:                       # a traceback is a defect
                import traceback
                return ("CRASH", traceback.format_exc()[-400:], exc)
        finally:
            os.chdir(cwd)


def toml_with(base, **kw):
    return base


# ---------------------------------------------------------------------------------------------------------------
def build_rows():
    R = []

    def ldf(f=None):
        b = Ldf()
        if f:
            f(b)
        return b

    # ---- V-01 --------------------------------------------------------------------------------------------
    def dup_node(b):
        b.slaves = "S1, M"
    R.append(Row("V-01", "node name used by Master and a slave", ldf(dup_node), rx=r"node 'M' is declared more than once",
                 where=("ldf", "Slaves:"), inside=ldf()))

    def dup_sig(b):
        b.signals.append("  SigA: 4, 0, M, S1;")
    R.append(Row("V-01", "signal declared twice", ldf(dup_sig), rx=r"signal 'SigA' is declared more than once",
                 where=("ldf", "SigA: 4", ), inside=ldf()))

    def dup_frame(b):
        b.frames.append(("  FrameA: 3, M, 8 {", []))
    R.append(Row("V-01", "frame declared twice", ldf(dup_frame), rx=r"frame 'FrameA' is declared more than once",
                 where=("ldf", "FrameA: 3"), inside=ldf()))

    def dup_sched(b):
        b.scheds.append(("  Norm {", ["    FrameA delay 10 ms;"]))
    R.append(Row("V-01", "schedule declared twice", ldf(dup_sched), rx=r"schedule table 'Norm' is declared more than once",
                 where=("ldf", "Norm {", 2), inside=ldf()))

    def same_name_other_kind(b):
        b.frames[0] = ("  SigA: 1, M, 8 {", b.frames[0][1])     # a frame named like a signal: other namespace
        b.scheds[0] = ("  Norm {", ["    SigA delay 10 ms;", "    FrameB delay 10 ms;"])
    R.append(Row("V-01", "(non-firing) a frame with a signal's name (separate name spaces)", ldf(same_name_other_kind),
                 expect="OK", where=None))

    # ---- V-02 --------------------------------------------------------------------------------------------
    for size, label in ((0, "size 0"), (17, "size 17")):
        def sc(b, size=size):
            b.signals[0] = "  SigA: %d, 0, M, S1;" % size
            if size == 0:
                b.frames[0] = (b.frames[0][0], ["    SigA, 0;"])
        R.append(Row("V-02", "scalar signal %s" % label, ldf(sc), rx=r"scalar signal 'SigA' has size %d" % size,
                     where=("ldf", "SigA: %d" % size), inside=ldf()))

    def s16(b):
        b.signals[0] = "  SigA: 16, 0xFFFF, M, S1;"
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;"])
    R.append(Row("V-02", "(non-firing) scalar size 16", ldf(s16), expect="OK"))

    def s1(b):
        b.signals[0] = "  SigA: 1, 1, M, S1;"
    R.append(Row("V-02", "(non-firing) scalar size 1", ldf(s1), expect="OK"))
    for size, init, label in ((7, "{0}", "7 bits"), (72, "{0,0,0,0,0,0,0,0,0}", "72 bits"), (0, "{0}", "0 bits")):
        def arr(b, size=size, init=init):
            b.signals[0] = "  SigA: %d, %s, M, S1;" % (size, init)
        R.append(Row("V-02", "byte array of %s" % label, ldf(arr), rx=r"byte array 'SigA' has size %d" % size,
                     where=("ldf", "SigA: %d" % size), inside=ldf()))

    def a64(b):
        b.signals[0] = "  SigA: 64, {1,2,3,4,5,6,7,8}, M, S1;"
    R.append(Row("V-02", "(non-firing) byte array of 64 bits", ldf(a64), expect="OK"))

    def a8(b):
        b.signals[0] = "  SigA: 8, {200}, M, S1;"
    R.append(Row("V-02", "(non-firing) byte array of 8 bits (braces, not a scalar)", ldf(a8), expect="OK"))

    # ---- V-03 --------------------------------------------------------------------------------------------
    def init256(b):
        b.signals[0] = "  SigA: 8, 256, M, S1;"
    R.append(Row("V-03", "initial value 256 in 8 bits", ldf(init256), rx=r"initial value 256 of signal 'SigA' does not fit in 8 bits",
                 where=("ldf", "SigA: 8, 256"), inside=ldf()))

    def init255(b):
        b.signals[0] = "  SigA: 8, 255, M, S1;"
    R.append(Row("V-03", "(non-firing) initial value 255 in 8 bits", ldf(init255), expect="OK"))

    def init_2pow16(b):
        b.signals[0] = "  SigA: 16, 65536, M, S1;"
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;"])
    R.append(Row("V-03", "initial value 65536 in 16 bits", ldf(init_2pow16), rx=r"does not fit in 16 bits",
                 where=("ldf", "SigA: 16, 65536")))

    def arr_len(b):
        b.signals[0] = "  SigA: 16, {1}, M, S1;"
    R.append(Row("V-03", "byte array of 16 bits with one initial byte", ldf(arr_len), rx=r"needs 2 initial bytes, found 1",
                 where=("ldf", "SigA: 16, {1}")))

    def arr_big(b):
        b.signals[0] = "  SigA: 16, {1, 256}, M, S1;"
    R.append(Row("V-03", "byte array element 256", ldf(arr_big), rx=r"initial byte outside 0\.\.255", where=("ldf", "SigA: 16, {1, 256}")))

    def arr_ok(b):
        b.signals[0] = "  SigA: 16, {1, 255}, M, S1;"
    R.append(Row("V-03", "(non-firing) byte array elements 1 and 255", ldf(arr_ok), expect="OK"))

    # ---- V-04 --------------------------------------------------------------------------------------------
    def unk_pub(b):
        b.signals[0] = "  SigA: 8, 0, Ghost, S1;"
    R.append(Row("V-04", "signal publisher not a node", ldf(unk_pub), rx=r"unknown publisher node 'Ghost'",
                 where=("ldf", "SigA: 8, 0, Ghost")))

    def unk_sub(b):
        b.signals[0] = "  SigA: 8, 0, M, S1, Ghost;"
    R.append(Row("V-04", "signal subscriber not a node", ldf(unk_sub), rx=r"unknown subscriber node 'Ghost'",
                 where=("ldf", "SigA: 8, 0, M, S1, Ghost")))

    def unk_fpub(b):
        b.frames[0] = ("  FrameA: 1, Ghost, 8 {", ["    SigA, 0;"])
    R.append(Row("V-04", "frame publisher not a node", ldf(unk_fpub), rx=r"frame 'FrameA': unknown publisher node 'Ghost'",
                 where=("ldf", "FrameA: 1, Ghost")))

    def no_pub(b):
        b.signals[0] = "  SigA: 8, 0;"
    R.append(Row("V-04", "signal without a publisher (grammar: exactly one publisher is syntax, not a validator)", ldf(no_pub),
                 rx=r"expected ',' but found ';'", where=("ldf", "SigA: 8, 0;")))

    def sub_is_pub(b):
        b.signals[0] = "  SigA: 8, 0, M, M, S1;"
    R.append(Row("V-04", "(non-firing) publisher also listed as subscriber (spec silent)", ldf(sub_is_pub), expect="OK"))

    # ---- V-05 --------------------------------------------------------------------------------------------
    for fid, label in ((60, "60"), (61, "61"), (64, "64"), (255, "255")):
        def idx(b, fid=fid):
            b.frames[0] = ("  FrameA: %d, M, 8 {" % fid, ["    SigA, 0;"])
        R.append(Row("V-05", "frame id %s" % label, ldf(idx), rx=r"id %d is outside 0\.\.59" % fid, where=("ldf", "FrameA: %d" % fid),
                     inside=None))

    def id59(b):
        b.frames[0] = ("  FrameA: 59, M, 8 {", ["    SigA, 0;"])
    R.append(Row("V-05", "(non-firing) frame id 59", ldf(id59), expect="OK"))

    def id0(b):
        b.frames[0] = ("  FrameA: 0, M, 8 {", ["    SigA, 0;"])
    R.append(Row("V-05", "(non-firing) frame id 0", ldf(id0), expect="OK"))

    def idhex(b):
        b.frames[0] = ("  FrameA: 0x3B, M, 8 {", ["    SigA, 0;"])
    R.append(Row("V-05", "(non-firing) frame id 0x3B written in hex", ldf(idhex), expect="OK"))

    def iddup(b):
        b.frames[1] = ("  FrameB: 1, S1, 8 {", ["    SigB, 0;"])
    R.append(Row("V-05", "duplicate frame id", ldf(iddup), rx=r"id 1 is already used by frame 'FrameA'", where=("ldf", "FrameB: 1")))

    for sz in (0, 9):
        def fsz(b, sz=sz):
            b.frames[0] = ("  FrameA: 1, M, %d {" % sz, [])
        R.append(Row("V-05", "frame size %d" % sz, ldf(fsz), rx=r"has size %d" % sz, where=("ldf", "FrameA: 1")))
    for sz in (1, 8):
        def fszok(b, sz=sz):
            b.frames[0] = ("  FrameA: 1, M, %d {" % sz, [])
        R.append(Row("V-05", "(non-firing) frame size %d" % sz, ldf(fszok), expect="OK"))

    for nm in ("MasterReq", "SlaveResp"):
        def rsv(b, nm=nm):
            b.frames[0] = ("  %s: 1, M, 8 {" % nm, ["    SigA, 0;"])
            b.scheds[0] = ("  Norm {", ["    FrameB delay 10 ms;"])
        R.append(Row("V-05", "frame named %s" % nm, ldf(rsv), rx=r"frame name '%s' is reserved" % nm, where=("ldf", "%s: 1" % nm)))

    # ---- V-06 --------------------------------------------------------------------------------------------
    def unk_sig(b):
        b.frames[0] = (b.frames[0][0], ["    Nope, 0;"])
    R.append(Row("V-06", "frame lists an unknown signal", ldf(unk_sig), rx=r"unknown signal 'Nope'", where=("ldf", "Nope, 0")))

    def other_pub(b):
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;", "    SigB, 8;"])
    R.append(Row("V-06", "signal published by another node than the frame's", ldf(other_pub),
                 rx=r"frame 'FrameA' is published by 'M' but signal 'SigB' is published by 'S1'", where=("ldf", "SigB, 8")))

    def outside(b):
        b.signals[0] = "  SigA: 8, 0, M, S1;"
        b.frames[0] = ("  FrameA: 1, M, 2 {", ["    SigA, 9;"])
    R.append(Row("V-06", "signal one bit past the end of a 2-byte frame", ldf(outside), rx=r"does not fit in the 2-byte frame",
                 where=("ldf", "SigA, 9")))

    def exact_fit(b):
        b.signals[0] = "  SigA: 8, 0, M, S1;"
        b.frames[0] = ("  FrameA: 1, M, 2 {", ["    SigA, 8;"])
    R.append(Row("V-06", "(non-firing) signal ends on the last bit of the frame", ldf(exact_fit), expect="OK"))

    def overlap(b):
        b.signals.insert(1, "  SigC: 4, 0, M, S1;")
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;", "    SigC, 7;"])
    R.append(Row("V-06", "two signals share bit 7", ldf(overlap), rx=r"signal 'SigC' overlaps signal 'SigA'", where=("ldf", "SigC, 7")))

    def adjacent(b):
        b.signals.insert(1, "  SigC: 4, 0, M, S1;")
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;", "    SigC, 8;"])
    R.append(Row("V-06", "(non-firing) adjacent signals, no shared bit", ldf(adjacent), expect="OK"))

    def twice(b):
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;", "    SigA, 8;"])
    R.append(Row("V-06", "same signal twice in one frame", ldf(twice), rx=r"lists signal 'SigA' twice", where=("ldf", "SigA, 8")))

    def arr_unal(b):
        b.signals[0] = "  SigA: 8, {0}, M, S1;"
        b.frames[0] = (b.frames[0][0], ["    SigA, 4;"])
    R.append(Row("V-06", "byte array not on a byte boundary", ldf(arr_unal), rx=r"must start on a byte boundary", where=("ldf", "SigA, 4")))

    def arr_al(b):
        b.signals[0] = "  SigA: 8, {0}, M, S1;"
        b.frames[0] = (b.frames[0][0], ["    SigA, 8;"])
    R.append(Row("V-06", "(non-firing) byte array on byte 1", ldf(arr_al), expect="OK"))

    def neg_off(b):
        b.frames[0] = (b.frames[0][0], ["    SigA, -1;"])
    R.append(Row("V-06", "negative offset (syntax: the lexer has no negative integer)", ldf(neg_off), rx=r"expected integer", where=("ldf", "SigA, -1")))

    def multi(b):
        b.frames[1] = ("  FrameB: 2, M, 8 {", ["    SigA, 0;"])
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;"])
    R.append(Row("V-06", "(non-firing) the same signal in two frames of the same publisher (LP-5.4)", ldf(multi), expect="OK"))

    # ---- V-07 --------------------------------------------------------------------------------------------
    def sch_unk(b):
        b.scheds[0] = (b.scheds[0][0], ["    Ghost delay 10 ms;"])
    R.append(Row("V-07", "schedule slot names an undeclared frame", ldf(sch_unk), rx=r"unknown frame 'Ghost'", where=("ldf", "Ghost delay")))
    for cmd in ("MasterReq", "SlaveResp", "AssignNAD"):
        def sch_cmd(b, cmd=cmd):
            b.scheds[0] = (b.scheds[0][0], ["    %s delay 10 ms;" % cmd])
        R.append(Row("V-07", "schedule command %s (unsupported construct, section 5 of ldf-subset)" % cmd, ldf(sch_cmd),
                     rx=r"unsupported \(outside the LIN-CP profile\): schedule command %s$" % cmd, where=("ldf", "%s delay" % cmd)))
    for nm in ("LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE"):
        def sch_res(b, nm=nm):
            b.scheds.append(("  %s {" % nm, ["    FrameA delay 10 ms;"]))
        R.append(Row("V-07", "LDF declares %s" % nm, ldf(sch_res), rx=r"schedule table name '%s' is supplied by the stack" % nm,
                     where=("ldf", "%s {" % nm)))

    def empty_sched(b):
        b.scheds.append(("  Empty {", []))
    R.append(Row("V-07", "schedule with no slots (spec silent)", ldf(empty_sched), rx=r"has no slots", where=("ldf", "Empty {"),
                 note="spec silent: the grammar allows it; the generator refuses"))

    # ---- V-08 --------------------------------------------------------------------------------------------
    def ra(attr_lines, sigs=None):
        def f(b):
            if sigs:
                b.signals += sigs
                b.frames[1] = (b.frames[1][0], b.frames[1][1] + ["    %s, 8;" % s.split(":")[0].strip() for s in sigs])
            b.attrs = ["  S1 {"] + attr_lines + ["  }"]
        return f
    R.append(Row("V-08", "response_error names an undeclared signal", ldf(ra(["    response_error = Nope;"])),
                 rx=r"response_error signal 'Nope' is not declared", where=("ldf", "response_error = Nope")))
    R.append(Row("V-08", "response_error signal of 2 bits", ldf(ra(["    response_error = E2;"], ["  E2: 2, 0, S1, M;"])),
                 rx=r"must be a 1-bit scalar", where=("ldf", "response_error = E2")))
    def ra_other(b):
        b.signals.append("  E1: 1, 0, M, S1;")
        b.frames[0] = (b.frames[0][0], b.frames[0][1] + ["    E1, 8;"])
        b.attrs = ["  S1 {", "    response_error = E1;", "  }"]
    R.append(Row("V-08", "response_error signal published by another node", ldf(ra_other),
                 rx=r"is published by 'M'", where=("ldf", "response_error = E1")))
    R.append(Row("V-08", "(non-firing) response_error: 1-bit scalar published by that slave",
                 ldf(ra(["    response_error = E1;"], ["  E1: 1, 0, S1, M;"])), expect="OK"))

    def ra_master(b):
        b.attrs = ["  M {", "    configured_NAD = 1;", "  }"]
    R.append(Row("V-08", "Node_attributes for the master", ldf(ra_master), rx=r"is the master, attributes apply to slave nodes",
                 where=("ldf", "  M {")))

    def ra_arr(b):
        b.signals.append("  E8: 8, {0}, S1, M;")
        b.frames[1] = (b.frames[1][0], b.frames[1][1] + ["    E8, 8;"])
        b.attrs = ["  S1 {", "    response_error = E8;", "  }"]
    R.append(Row("V-08", "response_error is a byte array", ldf(ra_arr), rx=r"must be a 1-bit scalar", where=("ldf", "response_error = E8")))

    # ---- V-09 --------------------------------------------------------------------------------------------
    for pre in ("LI0_", "LI1_", "l_", "lin_", "LIN_"):
        def pre_sig(b, pre=pre):
            b.signals[0] = "  %sSigA: 8, 0, M, S1;" % pre
            b.frames[0] = (b.frames[0][0], ["    %sSigA, 0;" % pre])
        R.append(Row("V-09", "signal name starts with %s" % pre, ldf(pre_sig), rx=r"V-09: signal '%sSigA' starts with a prefix" % pre,
                     where=("ldf", "%sSigA: 8" % pre)))
    for pre, what in (("LI0_", "frame"), ("lin_", "frame"), ("LIN_", "schedule"), ("l_", "schedule")):
        def pre_other(b, pre=pre, what=what):
            if what == "frame":
                b.frames[0] = ("  %sFrameA: 1, M, 8 {" % pre, ["    SigA, 0;"])
                b.scheds[0] = (b.scheds[0][0], ["    %sFrameA delay 10 ms;" % pre, "    FrameB delay 10 ms;"])
            else:
                b.scheds[0] = ("  %sNorm {" % pre, b.scheds[0][1])
        R.append(Row("V-09", "%s name starts with %s" % (what, pre), ldf(pre_other), rx=r"V-09: %s '%s" % (what if what == "frame" else "schedule table", pre),
                     where=("ldf", "%s%s" % (pre, "FrameA: 1" if what == "frame" else "Norm {"))))
    for okname in ("LI2_x", "Li0_x", "LINx", "lin1", "lx", "LI0", "L_x", "li0_x"):
        def okn(b, okname=okname):
            b.signals[0] = "  %s: 8, 0, M, S1;" % okname
            b.frames[0] = (b.frames[0][0], ["    %s, 0;" % okname])
        R.append(Row("V-09", "(non-firing) signal name %s (near a reserved prefix)" % okname, ldf(okn), expect="OK"))

    def sf_collide(b):
        b.signals += ["  SigA_FrameB: 8, 0, M, S1;"]
        b.signals.append("  SigB2: 1, 0, S1, M;")
        b.frames[0] = (b.frames[0][0], ["    SigA, 0;", "    SigA_FrameB, 8;"])
        b.frames[1] = (b.frames[1][0], ["    SigB, 0;", "    SigA, 8;"])
        b.frames[1] = ("  FrameB: 2, M, 8 {", ["    SigA, 8;"])
    R.append(Row("V-09", "signal A in frames FrameA and FrameB (names A_FrameA, A_FrameB) and another signal named SigA_FrameB", ldf(sf_collide),
                 rx=r"generated name '.*SigA_FrameB.*' collides", where=("ldf", "SigA, 8"), alt_where=("ldf", "SigA_FrameB, 8"),
                 note="two culprit lines; the message names the second and cites the first"))

    # ---- V-12 --------------------------------------------------------------------------------------------
    def slot(delay, master="M, 1 ms, 0 ms", frame="FrameA"):
        def f(b):
            b.master = master
            b.scheds[0] = (b.scheds[0][0], ["    %s delay %s ms;" % (frame, delay)])
        return f
    R.append(Row("V-12", "delay 10.5 ms with a 1 ms time base (not a multiple)", ldf(slot("10.5")),
                 rx=r"not a multiple of the 1 ms time base", where=("ldf", "delay 10.5"), inside=ldf(slot("10"))))
    R.append(Row("V-12", "delay one nanosecond off a multiple (10.000001 ms)", ldf(slot("10.000001")),
                 rx=r"not a multiple", where=("ldf", "delay 10.000001")))
    R.append(Row("V-12", "delay 0 ms", ldf(slot("0")), rx=r"must be positive|1\.\.255|time bases", where=("ldf", "delay 0 ms")))
    R.append(Row("V-12", "delay 255 ms, 1 ms base (n = 255)", ldf(slot("255")), expect="OK"))
    R.append(Row("V-12", "delay 256 ms, 1 ms base (n = 256)", ldf(slot("256")), rx=r"256 time bases \(1\.\.255\)", where=("ldf", "delay 256")))
    R.append(Row("V-12", "N=8 frame, delay 9 ms (9 ms < 9.0417 ms)", ldf(slot("9")), rx=r"V-12: .*not longer than", where=("ldf", "delay 9 ms")))
    R.append(Row("V-12", "N=8 frame, delay 10 ms (valid, smallest)", ldf(slot("10")), expect="OK"))

    def n4(delay, master):
        def f(b):
            b.master = master
            b.frames[0] = ("  FrameA: 1, M, 4 {", ["    SigA, 0;"])
            b.scheds[0] = (b.scheds[0][0], ["    FrameA delay %s ms;" % delay])
        return f
    R.append(Row("V-12", "0.125 ms base, N=4: n = 49 (49 x 0.125 = 6.125 ms = T_Frame_Maximum exactly)", ldf(n4("6.125", "M, 0.125 ms, 0 ms")),
                 rx=r"V-12: .*not longer than", where=("ldf", "delay 6.125"), inside=ldf(n4("6.25", "M, 0.125 ms, 0 ms"))))
    R.append(Row("V-12", "0.125 ms base, N=4: n = 50 (6.25 ms)", ldf(n4("6.25", "M, 0.125 ms, 0 ms")), expect="OK"))
    R.append(Row("V-12", "0.125 ms base, N=4: n = 48 (6.0 ms)", ldf(n4("6", "M, 0.125 ms, 0 ms")), rx=r"V-12: .*not longer than",
                 where=("ldf", "delay 6 ms")))

    def jit(delay, jitter):
        def f(b):
            b.master = "M, 1 ms, %s ms" % jitter
            b.frames[0] = ("  FrameA: 1, M, 4 {", ["    SigA, 0;"])
            b.scheds[0] = (b.scheds[0][0], ["    FrameA delay %s ms;" % delay])
        return f
    R.append(Row("V-12", "jitter 0.875 ms + 6.125 ms = 7 ms: n = 7 (equality) invalid", ldf(jit("7", "0.875")),
                 rx=r"V-12: .*not longer than", where=("ldf", "delay 7 ms"), inside=ldf(jit("8", "0.875"))))
    R.append(Row("V-12", "jitter 0.875 ms: n = 8 valid", ldf(jit("8", "0.875")), expect="OK"))
    return R


def build_config_rows():
    R = []

    def tml(extra_core="", li0="", li1=None, li0_role="commander", li0_node="M", li1_role="responder", li1_node="S1"):
        t = ""
        if extra_core:
            t += "[core]\n" + extra_core + "\n"
        t += '[interface.LI0]\nnode = "%s"\nrole = "%s"\nhardware = 0\n%s' % (li0_node, li0_role, li0)
        if li1 is not False:
            t += '[interface.LI1]\nnode = "%s"\nrole = "%s"\nhardware = 1\n%s' % (li1_node, li1_role, li1 or "")
        return t

    # ---- V-10 --------------------------------------------------------------------------------------------
    R.append(Row("V-10", "interface node not in the LDF", None, toml=tml(li1_node="Ghost"), rx=r"node 'Ghost' is not declared", where=("toml", 'node = "Ghost"'),
                 inside=None))
    R.append(Row("V-10", "commander on a slave node", None, toml=tml(li0_node="S1"), rx=r"it cannot be a commander", where=("toml", 'role = "commander"')))
    R.append(Row("V-10", "responder on the master node", None, toml=tml(li1_node="M"), rx=r"it cannot be a responder", where=("toml", 'role = "responder"')))
    R.append(Row("V-10", "(non-firing) commander on the master, responder on a slave", None, toml=tml(), expect="OK"))
    # ---- V-11 --------------------------------------------------------------------------------------------
    R.append(Row("V-11", "baud 9600", None, toml=tml(li0="baud = 9600\n"), rx=r"baud 9600 does not match", where=("toml", "baud = 9600")))
    R.append(Row("V-11", "baud 19201", None, toml=tml(li0="baud = 19201\n"), rx=r"baud 19201 does not match", where=("toml", "baud = 19201")))
    R.append(Row("V-11", "(non-firing) baud 19200", None, toml=tml(li0="baud = 19200\n"), expect="OK"))
    R.append(Row("V-11", "baud written as the float 19200.0 (spec: equals 19200)", None, toml=tml(li0="baud = 19200.0\n"), expect="OK",
                 note="the generator refuses a TOML float: 'baud must be an integer'; spec V-11 says only 'equals the LDF speed'"))
    # ---- V-13 --------------------------------------------------------------------------------------------
    R.append(Row("V-13", "time_base_ms on a responder", None, toml=tml(li1="time_base_ms = 1\n"), rx=r"time_base_ms only applies to a commander", where=("toml", "time_base_ms")))
    dual_cmd = '[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\ntime_base_ms = %s\n[interface.LI1]\nnode = "M"\nrole = "commander"\nhardware = 1\ntime_base_ms = %s\n'
    R.append(Row("V-13", "two commanders with different actual time bases", None, toml=dual_cmd % ("1", "2"),
                 rx=r"both commanders with different time bases", where=("toml", "time_base_ms = 2"), inside=None))
    R.append(Row("V-13", "(non-firing) two commanders, equal time_base_ms written 1 and 1.0", None, toml=dual_cmd % ("1", "1.0"), expect="OK"))
    # ---- V-14 --------------------------------------------------------------------------------------------
    R.append(Row("V-14", "data_section differs between LI0 and LI1", None, toml=tml(li0='data_section = "A"\n', li1='data_section = "B"\n'),
                 rx=r"V-14: data_section differs", where=("toml", 'data_section = "B"')))
    R.append(Row("V-14", "const_section only on LI0", None, toml=tml(li0='const_section = "A"\n'), rx=r"V-14: const_section differs", where=("toml", "[interface.LI1]")))
    R.append(Row("V-14", "const_tables differs", None, toml=tml(li0="const_tables = false\n"), rx=r"V-14: const_tables differs", where=("toml", "[interface.LI1]")))
    R.append(Row("V-14", "(non-firing) both interfaces use the same placement", None,
                 toml=tml(li0='data_section = "A"\nconst_tables = false\n', li1='data_section = "A"\nconst_tables = false\n'), expect="OK"))
    R.append(Row("V-14", "(non-firing) placement on LI0 and LI1 inert", None,
                 toml=tml(li0='data_section = "A"\n', li1=False) + '[interface.LI1]\nnode = "S1"\nrole = "responder"\ninert = true\n', expect="OK"))
    # ---- V-19 --------------------------------------------------------------------------------------------
    for v, ok in ((3999, False), (4000, True), (10000, True), (10001, False)):
        R.append(Row("V-19", "responder idle_timeout_ms = %d" % v, None, toml=tml(li1="idle_timeout_ms = %d\n" % v),
                     expect="OK" if ok else "E", rx=r"V-19: a responder goes to sleep after 4000\.\.10000 ms", where=("toml", "idle_timeout_ms = %d" % v)))
    R.append(Row("V-19", "commander idle_timeout_ms = 1", None, toml=tml(li0="idle_timeout_ms = 1\n"), rx=r"V-19: a commander does not sleep", where=("toml", "idle_timeout_ms = 1")))
    R.append(Row("V-19", "(non-firing) commander idle_timeout_ms = 0", None, toml=tml(li0="idle_timeout_ms = 0\n"), expect="OK"))
    # ---- V-20 --------------------------------------------------------------------------------------------
    R.append(Row("V-20", "LI0 and LI1 on hardware instance 0", None,
                 toml='[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n[interface.LI1]\nnode = "S1"\nrole = "responder"\nhardware = 0\n',
                 rx=r"V-20: LI0 and LI1 use the same hardware instance 0", where=("toml", "hardware = 0", 2)))
    # ---- V-21 --------------------------------------------------------------------------------------------
    for key, val in (("hardware", "1"), ("baud", "19200"), ("time_base_ms", "1"), ("idle_timeout_ms", "5000"), ("data_section", '"A"'),
                     ("const_section", '"A"'), ("const_tables", "false"), ("signal_flags", '"all"')):
        R.append(Row("V-21", "inert interface with %s" % key, None,
                     toml=tml(li1=False) + '[interface.LI1]\nnode = "S1"\nrole = "responder"\ninert = true\n%s = %s\n' % (key, val),
                     rx=r"V-21: an inert interface takes no '%s'" % key, where=("toml", "%s = %s" % (key, val), 1)))
    R.append(Row("V-21", "(non-firing) inert interface with node, role and ldf only", None,
                 toml=tml(li1=False) + '[interface.LI1]\nldf = "bus.ldf"\nnode = "S1"\nrole = "responder"\ninert = true\n', expect="OK"))
    R.append(Row("V-21", "two inert interfaces", None,
                 toml='[interface.LI0]\nnode = "M"\nrole = "commander"\ninert = true\n[interface.LI1]\nnode = "S1"\nrole = "responder"\ninert = true\n',
                 rx=r"no real interface", where=("toml", "[interface.LI0]")))
    return R


def build_canonical_rows():
    """The nine canonical 'unsupported' strings of spec/ldf-subset.md section 5, compared character for character."""
    R = []

    def sec(name):
        def f(b):
            b.extra_top = []
        return f
    base = Ldf().text()

    def mk(text):
        class T(Ldf):
            def text(self_inner):
                return text
        return T()
    def ins_after_signals(block):
        return base.replace("Frames {", block + "\nFrames {", 1)

    cases = [
        ("sporadic frames (Sporadic_frames)", ins_after_signals("Sporadic_frames {\n}\n"), "Sporadic_frames {"),
        ("event-triggered frames (Event_triggered_frames)", ins_after_signals("Event_triggered_frames {\n}\n"), "Event_triggered_frames {"),
        ("node composition (Node_composition)", base.replace("Signals {", "Node_composition {\n}\nSignals {", 1), "Node_composition {"),
        ("signal groups (Signal_groups)", base + "Signal_groups {\n}\n", "Signal_groups {"),
        ("Channel_name postfix (Channel_name)", base.replace("Nodes {", 'Channel_name = "x";\nNodes {', 1), "Channel_name"),
        ("schedule command MasterReq", base.replace("    FrameA delay 10 ms;", "    MasterReq delay 10 ms;"), "MasterReq delay"),
        ('LIN_protocol_version "2.0" (accepted: "2.1", "2.2")', base.replace('LIN_protocol_version = "2.1"', 'LIN_protocol_version = "2.0"'), "LIN_protocol_version"),
        ('LIN_language_version "2.0" (accepted: "2.1", "2.2")', base.replace('LIN_language_version = "2.1"', 'LIN_language_version = "2.0"'), "LIN_language_version"),
        ("LIN_speed 10 kbps (accepted: 19.2 kbps)", base.replace("LIN_speed = 19.2 kbps", "LIN_speed = 10 kbps"), "LIN_speed"),
        ("LIN_speed 19.2 kbps (accepted: 19.2 kbps)", base.replace("LIN_speed = 19.2 kbps", "LIN_speed = 19.20 kbps"), None),
    ]
    for construct, text, needle in cases:
        want = "unsupported (outside the LIN-CP profile): " + construct
        if needle is None:
            R.append(Row("§5", "(non-firing) LIN_speed written 19.20 kbps", mk(text), expect="OK"))
            continue
        R.append(Row("§5", "canonical text: " + construct, mk(text), rx="^unsupported_exact$", where=("ldf", needle)))
        R[-1].canonical = want
    return R


def split_ticks(total, lo, hi, k):
    """k slot lengths (in ticks) between lo and hi that sum to total."""
    assert lo * k <= total <= hi * k, (total, lo, hi, k)
    out = [lo] * k
    left = total - lo * k
    i = 0
    while left:
        add = min(hi - out[i], left)
        out[i] += add
        left -= add
        i += 1
    return out


def j_ldf(master="M, 1 ms, 0 ms", scheds=(), n=8, extra_frames=None):
    """J3068-shaped cluster: frames SeStatus (id 1, master), EvStatus (id 2, S1), Fill (id 3, master)."""
    b = Ldf()
    b.master = master
    b.signals = ["  SeS: 8, 0, M, S1;", "  EvS: 8, 0, S1, M;", "  Fl: 8, 0, M, S1;"]
    b.frames = [("  SeStatus: 1, M, %d {" % n, ["    SeS, 0;"]), ("  EvStatus: 2, S1, %d {" % n, ["    EvS, 0;"]),
                ("  Fill: 3, M, %d {" % n, ["    Fl, 0;"])]
    b.scheds = [("  %s {" % name, ["    %s delay %s ms;" % (f, d) for (f, d) in slots]) for (name, slots) in scheds]
    return b


def tfmt(x):
    from decimal import Decimal
    t = format(Decimal(x), "f")
    return t.rstrip("0").rstrip(".") if "." in t else t


def gap_slots(tick_ms, total_ticks, lo, hi, order):
    """Slots of an Op schedule: list of (frame, delay text). order: frame names in the order the slots start (the first
    len(order) slots use them, the rest are 'Fill'). Slot lengths are split so the whole period is total_ticks ticks."""
    k = len(order)
    while lo * k > total_ticks:
        raise AssertionError("too many slots")
    kk = max(k, -(-total_ticks // hi))
    lens = split_ticks(total_ticks, lo, hi, kk)
    names = list(order) + ["Fill"] * (kk - k)
    from decimal import Decimal
    return [(nm, tfmt(Decimal(tick_ms) * ln)) for nm, ln in zip(names, lens)]


def build_extra_rows():
    R = []

    def tml(core="", li0="", li1=None, both_cmd=False):
        t = ""
        if core:
            t += "[core]\n" + core + "\n"
        t += '[interface.LI0]\nnode = "M"\nrole = "commander"\nhardware = 0\n%s' % li0
        if both_cmd:
            t += '[interface.LI1]\nnode = "M"\nrole = "commander"\nhardware = 1\n%s' % (li1 or "")
        elif li1 is not False:
            t += '[interface.LI1]\nnode = "S1"\nrole = "responder"\nhardware = 1\n%s' % (li1 or "")
        return t

    # ---- V-12 / V-13 time-base vectors (two time bases) ---------------------------------------------------
    def tb1(delay, tact=None, decl="1"):
        b = Ldf()
        b.master = "M, %s ms, 0 ms" % decl
        b.scheds = [("  Norm {", ["    FrameA delay %s ms;" % delay, "    FrameB delay %s ms;" % delay])]
        return b, (tml(li0=("time_base_ms = %s\n" % tact) if tact else ""))
    b, t = tb1("10", "1.0833")
    R.append(Row("V-12/V-13", "time_base_ms = 1.0833 against a declared 1 ms, delay 10 ms (spec: accepted, n = 10, one V-13 warning)", b, toml=t,
                 expect="W", rx=r"V-13", count=1, where=("toml", "time_base_ms")))
    b, t = tb1("10", "1.08")
    R.append(Row("V-12/V-13", "time_base_ms = 1.08 (whole microseconds), delay 10 ms (spec: n = 10, lasts 10.8 ms; old rule: 10/1.08 not an integer)", b,
                 toml=t, expect="W", rx=r"V-13", count=1))
    for tact, pct, warn in (("10", "0", False), ("10.099", "0.99 % above", False), ("10.1", "exactly 1 % above", False),
                            ("10.101", "1.01 % above", True), ("9.901", "0.99 % below", False), ("9.9", "exactly 1 % below", False),
                            ("9.899", "1.01 % below", True)):
        b, t = tb1("10", tact, decl="10")
        R.append(Row("V-13", "T_decl 10 ms, time_base_ms %s (%s), delay 10 ms" % (tact, pct), b, toml=t,
                     expect="W" if warn else "OK", rx=r"V-13", count=1, where=("toml", "time_base_ms") if warn else None))
        # a delay equal to T_act is not a whole number of declared bases (the pre-round-4 rule accepted it)
        if tact != "10":
            b, t = tb1(tact, tact, decl="10")
            R.append(Row("V-12", "T_decl 10 ms, time_base_ms %s, delay = T_act (not a multiple of T_decl: refused by the spec)" % tact, b, toml=t,
                         expect="E", rx=r"V-12: schedule 'Norm': delay %s ms of frame 'FrameA' is not a multiple of the 10 ms time base declared" % re.escape(tact),
                         where=("ldf", "FrameA delay %s" % tact)))
    # dual commander: warning per interface
    b, _t = tb1("10", None)
    R.append(Row("V-13", "both interfaces commanders, time_base_ms 1.02 on both (> 1 %): one warning naming both interfaces",
                 tb1("102", None, decl="1")[0], toml=tml(li0="time_base_ms = 1.02\n", li1="time_base_ms = 1.02\n", both_cmd=True),
                 expect="W", rx=r"V-13: LI0, LI1:", count=1, where=("toml", "time_base_ms"), note="spec V-13 says nothing about once-per-build (V-19 does); round-4 code merges, the earlier code printed one per interface"))

    # ---- V-15 --------------------------------------------------------------------------------------------
    def flags_ldf(nsig):
        b = Ldf()
        sigs = []
        frames = []
        per = [64, 64, 64, 64]
        k = 0
        for fi in range(4):
            body = []
            for j in range(per[fi]):
                if k >= nsig:
                    break
                sigs.append("  B%d: 1, 0, M, S1;" % k)
                body.append("    B%d, %d;" % (k, j))
                k += 1
            frames.append(("  Fr%d: %d, M, 8 {" % (fi, fi + 1), body))
        b.signals, b.frames = sigs, frames
        b.scheds = [("  Norm {", ["    Fr0 delay 10 ms;"])]
        return b
    cfg_flags = tml(li0='signal_flags = "all"\n', li1=False)
    R.append(Row("V-15", "254 signal flags (signal_flags = all)", flags_ldf(254), toml=cfg_flags, expect="OK"))
    R.append(Row("V-15", "255 signal flags", flags_ldf(255), toml=cfg_flags, rx=r"V-15: 255 signal flags exceed", where=("toml", "[interface.LI0]")))

    def many_sched(n):
        b = Ldf()
        b.scheds = [("  S%03d {" % i, ["    FrameA delay 10 ms;"]) for i in range(n)]
        return b
    R.append(Row("V-15", "252 LDF schedules + 2 built-in = 254 tables (one commander)", many_sched(252), toml=CMD_ONLY_TOML, expect="OK"))
    R.append(Row("V-15", "253 LDF schedules + 2 built-in = 255 tables", many_sched(253), toml=CMD_ONLY_TOML, rx=r"V-15: 255 schedule tables",
                 where=("toml", "[interface.LI0]"), note="spec says '254 schedule tables' without saying whether the 2 built-in ones count"))

    def many_slots(n):
        b = Ldf()
        b.scheds = [("  Big {", ["    FrameA delay 10 ms;"] * n)]
        return b
    R.append(Row("V-15", "254 slots in one schedule", many_slots(254), toml=CMD_ONLY_TOML, expect="OK"))
    R.append(Row("V-15", "255 slots in one schedule", many_slots(255), toml=CMD_ONLY_TOML, rx=r"has 255 slots \(at most 254\)", where=("ldf", "Big {")))
    R.append(Row("V-15", "idle ticks 65535 (responder 4784 ms, timeout_unit_us 73)", None, toml=tml(core="timeout_unit_us = 73", li1="idle_timeout_ms = 4784\n"),
                 expect="OK"))
    R.append(Row("V-15", "idle ticks 65536 (responder 4653 ms, timeout_unit_us 71)", None, toml=tml(core="timeout_unit_us = 71", li1="idle_timeout_ms = 4653\n"),
                 rx=r"V-15: idle_timeout_ms 4653 needs 65536 ticks", where=("toml", "idle_timeout_ms = 4653")))

    def sixty(prefix):
        b = Ldf()
        sigs, frames = [], []
        for fid in range(60):
            sigs.append("  Sg%d: 8, 0, M, S1;" % fid)
            frames.append(("  Fr%d: %d, M, 8 {" % (fid, fid), ["    Sg%d, 0;" % fid]))
        b.signals, b.frames = sigs, frames
        b.scheds = [("  Norm {", ["    Fr%d delay 10 ms;" % i for i in range(60)])]
        return b
    R.append(Row("V-15", "all 60 ids on both interfaces (122 frame entries: the 254 limit is unreachable; 480 buffer bytes: 65535 unreachable)", sixty(""),
                 toml=tml(li0="", li1=False) + '[interface.LI1]\nnode = "S1"\nrole = "responder"\nhardware = 1\n', expect="OK"))

    # ---- V-16 / V-23 (informational, --verbose) -----------------------------------------------------------
    R.append(Row("V-23", "responder node without response_error", None, expect="I", rx=r"V-23: LI1: responder node S1 has no response_error", where=("ldf", "Slaves:")))

    def with_re(b):
        b.signals.append("  E1: 1, 0, S1, M;")
        b.frames[1] = (b.frames[1][0], b.frames[1][1] + ["    E1, 8;"])
        b.attrs = ["  S1 {", "    response_error = E1;", "  }"]
    bb = Ldf()
    with_re(bb)
    R.append(Row("V-16", "responder node with response_error", bb, expect="I", rx=r"V-16: LI1: response_error signal 'E1'", where=("ldf", "response_error = E1")))

    # ---- V-22 ---------------------------------------------------------------------------------------------
    bb = Ldf()
    bb.signals.append("  SigC: 4, 0, M, S1;")
    R.append(Row("V-22", "signal mapped to no frame", bb, expect="W", rx=r"signal 'SigC' is not mapped to any frame", where=("ldf", "SigC: 4")))
    R.append(Row("V-22", "(non-firing) all signals mapped", Ldf(), expect="OK", rx=r"not mapped"))

    # ---- V-19 warnings -------------------------------------------------------------------------------------
    R.append(Row("V-19", "single commander on a stock core: one warning", None, toml=CMD_ONLY_TOML, expect="W", rx=r"V-19:", count=1, where=("toml", "[interface.LI0]")))
    R.append(Row("V-19", "two commander interfaces: still one warning, naming both", None, toml=tml(both_cmd=True), expect="W", rx=r"V-19: LI0, LI1:", count=1))
    R.append(Row("V-19", "core.patches = [commander-no-idle-sleep]: no warning", None, toml=tml(core='patches = ["commander-no-idle-sleep"]'), expect="OK", rx=r"V-19"))
    R.append(Row("V-19", "responder only: no warning", None, toml='[interface.LI0]\nnode = "S1"\nrole = "responder"\nhardware = 0\n', expect="OK", rx=r"V-19"))
    R.append(Row("V-19", "unknown patch name", None, toml=tml(core='patches = ["nope"]'), rx=r"unknown core patch 'nope'", where=("toml", "patches")))

    # ---- V-17 ----------------------------------------------------------------------------------------------
    def op(master, slots, name="Op", n=8):
        return j_ldf(master=master, scheds=[(name, slots)], n=n)
    ok_toml = CMD_ONLY_TOML
    cases = [("20", [("SeStatus", "10"), ("EvStatus", "10")], True), ("21", [("SeStatus", "10"), ("EvStatus", "11")], False),
             ("30", [("SeStatus", "10"), ("EvStatus", "20")], False), ("40", [("SeStatus", "20"), ("EvStatus", "20")], True),
             ("50 (= 3/60 s)", [("SeStatus", "25"), ("EvStatus", "25")], True), ("60", [("SeStatus", "30"), ("EvStatus", "30")], True),
             ("100", [("SeStatus", "50"), ("EvStatus", "50")], True), ("110", [("SeStatus", "50"), ("EvStatus", "60")], False)]
    for label, slots, fires in cases:
        R.append(Row("V-17", "schedule Op, period %s ms" % label, op("M, 1 ms, 0 ms", slots), toml=ok_toml, expect="E" if fires else "OK",
                     rx=r"V-17: schedule 'Op' repeats every", where=("ldf", "  Op {")))
    R.append(Row("V-17", "schedule Op, period 20 ms, profile_checks = warn", op("M, 1 ms, 0 ms", cases[0][1]), toml="[core]\nprofile_checks = \"warn\"\n" + ok_toml,
                 expect="W", rx=r"V-17:", count=1, where=("ldf", "  Op {")))
    R.append(Row("V-17", "period 20 ms in a schedule named Norm only (no Ver/Init/Op: V-17 not applied)", j_ldf(scheds=[("Norm", cases[0][1])]), toml=ok_toml,
                 expect="OK", rx=r"V-17"))
    R.append(Row("V-17", "schedule named Ver (gate) with period 20 ms", op("M, 1 ms, 0 ms", cases[0][1], name="Ver"), toml=ok_toml, expect="E",
                 rx=r"V-17: schedule 'Ver'", where=("ldf", "  Ver {")))
    R.append(Row("V-17", "schedule named OP (not the gate): period 20 ms is not checked", op("M, 1 ms, 0 ms", cases[0][1], name="OP"), toml=ok_toml, expect="OK",
                 rx=r"V-17"))
    R.append(Row("V-17", "one slot of 16.667 ms (T_decl 16.667 ms, whole microseconds): not a multiple of 1/60 s", op("M, 16.667 ms, 0 ms", [("SeStatus", "16.667")]),
                 toml=ok_toml, expect="OK", rx=r"V-17"))
    R.append(Row("V-17", "one slot of 16.6667 ms (T_decl 16.6667 ms: closest decimal to 1/60 s; not a whole number of microseconds)",
                 op("M, 16.6667 ms, 0 ms", [("SeStatus", "16.6667")]), toml=ok_toml, expect="OK", rx=r"V-17"))

    # ---- V-18 ----------------------------------------------------------------------------------------------
    def opg(tick, total_ticks, lo, hi, order, master=None, n=8, extra=None):
        slots = gap_slots(tick, total_ticks, lo, hi, order)
        return op(master or "M, %s ms, 0 ms" % tick, slots, n=n)
    R.append(Row("V-18", "Op: SeStatus and EvStatus gap 110 ms (T 1 ms)", opg("1", 110, 10, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="OK", rx=r"V-18"))
    R.append(Row("V-18", "Op: gap 111 ms", opg("1", 111, 10, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="OK", rx=r"V-18"))
    R.append(Row("V-18", "Op: gap 112 ms", opg("1", 112, 10, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="E", rx=r"V-18: in schedule 'Op' frame 'SeStatus' has a gap of 112 ms",
                 where=("ldf", "  Op {")))
    R.append(Row("V-18", "Op: gap 111.1 ms (T 0.1 ms)", opg("0.1", 1111, 91, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="OK", rx=r"V-18"))
    R.append(Row("V-18", "Op: gap 111.11 ms (T 0.041 ms, 2710 ticks)", opg("0.041", 2710, 221, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="OK", rx=r"V-18"))
    R.append(Row("V-18", "Op: gap 111.12 ms (T 0.02 ms, N = 1)", opg("0.02", 5556, 198, 255, ["SeStatus", "EvStatus"], n=1), toml=ok_toml, expect="E", rx=r"V-18: .*111\.12 ms",
                 where=("ldf", "  Op {")))
    R.append(Row("V-18", "Op: gap 111.2 ms (T 0.1 ms)", opg("0.1", 1112, 91, 255, ["SeStatus", "EvStatus"]), toml=ok_toml, expect="E", rx=r"V-18: .*111\.2 ms",
                 where=("ldf", "  Op {")))
    # frames twice (periods 161, 131, 141, 151 ms: none is a multiple of 20 ms or 50 ms, so V-17 stays quiet)
    two = [("SeStatus", "10"), ("EvStatus", "10"), ("Fill", "60"), ("SeStatus", "10"), ("EvStatus", "10"), ("Fill", "61")]
    R.append(Row("V-18", "Op: both status frames twice, period 161 ms, gaps 80/81 ms", op("M, 1 ms, 0 ms", two), toml=ok_toml, expect="OK", rx=r"V-1[78]"))
    wrap_ok = [("SeStatus", "10"), ("EvStatus", "10"), ("SeStatus", "10"), ("EvStatus", "10"), ("Fill", "91")]
    R.append(Row("V-18", "Op: starts at 0, 20 ms, period 131 ms: wrap-around gap 111 ms (both frames)", op("M, 1 ms, 0 ms", wrap_ok), toml=ok_toml, expect="OK", rx=r"V-1[78]"))
    wrap_bad = [("SeStatus", "10"), ("EvStatus", "10"), ("SeStatus", "10"), ("EvStatus", "10"), ("Fill", "101")]
    R.append(Row("V-18", "Op: starts at 0, 20 ms, period 141 ms: wrap-around gap 121 ms", op("M, 1 ms, 0 ms", wrap_bad), toml=ok_toml, expect="E",
                 rx=r"V-18: in schedule 'Op' frame 'SeStatus' has a gap of 121 ms", where=("ldf", "  Op {")))
    R.append(Row("V-18", "Op without EvStatus; SeStatus gap 151 ms", op("M, 1 ms, 0 ms", [("SeStatus", "50"), ("Fill", "101")]), toml=ok_toml, expect="E",
                 rx=r"V-18: .*'SeStatus'", where=("ldf", "  Op {")))
    R.append(Row("V-18", "Op without SeStatus; EvStatus gap 151 ms", op("M, 1 ms, 0 ms", [("EvStatus", "50"), ("Fill", "101")]), toml=ok_toml, expect="E",
                 rx=r"V-18: .*'EvStatus'", where=("ldf", "  Op {")))
    R.append(Row("V-18", "Op with neither status frame, period 151 ms (frames exist but are not scheduled in Op)", op("M, 1 ms, 0 ms", [("Fill", "50"), ("Fill", "101")]), toml=ok_toml,
                 expect="OK", rx=r"V-18"))
    two_sch = j_ldf(scheds=[("Ver", [("SeStatus", "11"), ("EvStatus", "11")]), ("OP", [("SeStatus", "50"), ("Fill", "101")]), ("op", [("SeStatus", "50"), ("Fill", "101")])])
    R.append(Row("V-18", "schedules named OP and op (not Op): gap 151 ms is not checked", two_sch, toml=ok_toml, expect="OK", rx=r"V-18"))
    R.append(Row("V-18", "Op, both frames once, gap 151 ms, profile_checks = warn: two warnings", op("M, 1 ms, 0 ms", [("SeStatus", "10"), ("EvStatus", "10"), ("Fill", "131")]),
                 toml="[core]\nprofile_checks = \"warn\"\n" + ok_toml, expect="W", rx=r"V-18:", count=2, where=("ldf", "  Op {")))
    # two time bases: the period and the gaps use the actual time base (spec LP-3.5 uses T_act)
    R.append(Row("V-17", "T_decl 1 ms, T_act 1.0833 ms, Op of 52 declared ms: lasts 56.33 ms, passes V-17 (spec vector of model.md section 2)",
                 op("M, 1 ms, 0 ms", [("SeStatus", "10"), ("EvStatus", "42")]), toml="[interface.LI0]\nnode = \"M\"\nrole = \"commander\"\nhardware = 0\ntime_base_ms = 1.0833\n",
                 expect="OK", rx=r"V-1[78]"))
    R.append(Row("V-17", "T_decl 1 ms, T_act 1.0833 ms: declared period 20 ms is 21.666 ms on the wire: the check uses the wire time (no V-17)",
                 op("M, 1 ms, 0 ms", [("SeStatus", "10"), ("EvStatus", "10")]), toml="[interface.LI0]\nnode = \"M\"\nrole = \"commander\"\nhardware = 0\ntime_base_ms = 1.0833\n",
                 expect="OK", rx=r"V-1[78]"))
    R.append(Row("V-17", "T_decl 1 ms, T_act 1.0526315789 ms ... as decimal 1.05: declared 20 ms lasts 21 ms (no V-17); declared 19 ms lasts 19.95 ms",
                 op("M, 1 ms, 0 ms", [("SeStatus", "10"), ("EvStatus", "10")]), toml="[interface.LI0]\nnode = \"M\"\nrole = \"commander\"\nhardware = 0\ntime_base_ms = 1.05\n",
                 expect="OK", rx=r"V-1[78]"))
    R.append(Row("V-17", "T_decl 1 ms, T_act 2 ms: declared 10+10 ms lasts 40 ms: V-17 fires on the wire time (period 40 = 2 x 20)",
                 op("M, 1 ms, 0 ms", [("SeStatus", "10"), ("EvStatus", "10")]), toml="[interface.LI0]\nnode = \"M\"\nrole = \"commander\"\nhardware = 0\ntime_base_ms = 2\n",
                 expect="E", rx=r"V-17: schedule 'Op' repeats every 40 ms", where=("ldf", "  Op {")))

    def post_tb(exp_ticks, exp_us, exp_delay, gts_ticks):
        def f(out):
            import json as _j
            doc = _j.load(open(os.path.join(out, "frames.json")))
            it = doc["interfaces"][0]
            sc = {x["name"]: x for x in it["schedules"]}
            norm = sc["Norm"]["slots"][0]
            g = sc["GOTO_SLEEP_SCHEDULE"]["slots"][0]
            hdr = open(os.path.join(out, "lin_cfg.h")).read()
            m = re.search(r"LIN_LI0_TIME_BASE_US (\d+)U", hdr)
            got = (norm["ticks"], it["time_base_us"], round(norm["delay_ms"], 4), g["ticks"], int(m.group(1)) if m else None)
            want = (exp_ticks, exp_us, exp_delay, gts_ticks, exp_us)
            return got == want, "ticks/us/wire ms/gts ticks/macro = %r (expected %r)" % (got, want)
        return f
    for tact, us, wire, gts, dly, n in (("1.0833", 1083, 10.833, 9, "10", 10), ("1.0835", 1084, 10.835, 9, "10", 10), ("1.0834", 1083, 10.834, 9, "10", 10),
                                        ("1.0005", 1001, 10.005, 10, "10", 10), ("0.9", 900, 9.9, 11, "11", 11)):
        b, t = tb1(dly, tact)
        R.append(Row("V-12", "T_decl 1 ms, time_base_ms %s, delay %s ms: n = %d, TIME_BASE_US = %d, go-to-sleep slot %d ticks" % (tact, dly, n, us, gts), b, toml=t,
                     expect="OK", rx=r"V-12", post=post_tb(n, us, wire, gts)))
    return R


def _line_ok(exc, where, alt, ldf_text, toml_text):
    cands = [where] + ([alt] if alt else [])
    msgs = []
    for w in cands:
        which, needle = w[0], w[1]
        nth = w[2] if len(w) > 2 else 1
        text = ldf_text if which == "ldf" else toml_text
        want = line_of(text, needle, nth)
        fname = "bus.ldf" if which == "ldf" else "gen.toml"
        if os.path.basename(exc.file) == fname and exc.line == want:
            return True, ""
        msgs.append("%s:%d" % (fname, want))
    return False, " (expected %s)" % " or ".join(msgs)


def evaluate(rows):
    """Run every row; returns list of dicts."""
    out = []
    for r in rows:
        ldf_text = r.ldf.text() if r.ldf is not None else Ldf().text()
        kind, a, exc = run_text(ldf_text, r.toml, r.post)
        rec = {"vid": r.vid, "title": r.title, "expect": r.expect, "kind": kind, "note": r.note, "known": r.known}
        if kind == "CRASH":
            rec.update(result="CRASH", message=a, ok=False)
            out.append(rec)
            continue
        if r.expect == "E":
            if kind != "E":
                rec.update(result="NOT REFUSED", message="(accepted)", ok=False)
            else:
                rec["message"] = a
                if getattr(r, "canonical", None):
                    good_rx = (a.split(": ", 1)[1] == r.canonical)
                    rec["canonical"] = r.canonical
                else:
                    good_rx = re.search(r.rx, a) is not None
                line_ok = None
                if r.where:
                    line_ok, why = _line_ok(exc, r.where, r.alt_where, ldf_text, r.toml)
                    rec["line"] = "%s:%d%s" % (os.path.basename(exc.file), exc.line, why)
                rec["ok"] = good_rx and (line_ok is not False)
                rec["result"] = "refused" if rec["ok"] else ("MESSAGE?" if not good_rx else "WRONG LINE")
        elif r.expect == "OK":
            if kind == "E":
                rec.update(result="REFUSED", message=a, ok=False)
            else:
                bad = [w for w in a.warnings if r.rx and re.search(r.rx, w)]
                rec.update(result="accepted" if not bad else "WARNED", message="; ".join(bad), ok=not bad,
                           warnings=a.warnings, infos=a.infos)
        elif r.expect in ("W", "I"):
            if kind == "E":
                rec.update(result="REFUSED", message=a, ok=False)
            else:
                pool = a.warnings if r.expect == "W" else a.infos
                hit = [w for w in pool if re.search(r.rx, w)]
                rec.update(message=" || ".join(hit)[:400], warnings=a.warnings, infos=a.infos)
                rec["ok"] = (len(hit) == r.count)
                rec["result"] = ("warned x%d" % len(hit)) if r.expect == "W" else ("info x%d" % len(hit))
                if r.where and hit:
                    m = re.match(r"(.*?):(\d+): ", hit[0])
                    which, needle = r.where[0], r.where[1]
                    text = ldf_text if which == "ldf" else r.toml
                    want = line_of(text, needle, r.where[2] if len(r.where) > 2 else 1)
                    fname = "bus.ldf" if which == "ldf" else "gen.toml"
                    okl = m and os.path.basename(m.group(1)) == fname and int(m.group(2)) == want
                    rec["line"] = "%s:%s%s" % (os.path.basename(m.group(1)), m.group(2), "" if okl else " (expected %s:%d)" % (fname, want))
                    rec["ok"] = rec["ok"] and bool(okl)
        if kind == "OK" and r.post is not None and getattr(a, "post", None) is not None:
            pok, ptxt = a.post
            rec["post"] = ptxt
            if not pok:
                rec["ok"] = False
                rec["result"] = "OUTPUT WRONG"
        if not rec.get("ok") and r.known:
            rec["result"] = "KNOWN STATE (%s): %s" % (r.known, rec.get("result"))
            rec["known_ok"] = True
        out.append(rec)
    return out


def md_tables(res):
    """Markdown for the report: per validator a table of firing cases and one of the nearest cases that must not fire."""
    def esc(t):
        return t.replace("|", "\\|").replace("\n", " ")
    order = []
    for r in res:
        if r["vid"] not in order:
            order.append(r["vid"])
    out = []
    for vid in sorted(order, key=lambda v: (v[:2] != "V-", v)):
        rows = [r for r in res if r["vid"] == vid]
        fire = [r for r in rows if r["expect"] in ("E", "W", "I")]
        quiet = [r for r in rows if r["expect"] == "OK"]
        out.append("#### %s\n" % vid)
        if fire:
            out.append("| firing case | sev | message printed (exact) | line | result |\n|---|---|---|---|---|")
            for r in fire:
                sev = r["expect"]
                msg = r.get("message", "")
                out.append("| %s | %s | `%s` | %s | %s |" % (esc(r["title"]), sev, esc(msg[:330]) if msg else "-", esc(r.get("line", "-")), esc(r["result"])))
            out.append("")
        if quiet:
            out.append("| nearest case that must not fire | result |\n|---|---|")
            for r in quiet:
                extra = (" " + r["post"]) if r.get("post") else ""
                out.append("| %s | %s%s |" % (esc(r["title"]), esc(r["result"]), esc(extra)))
            out.append("")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--md", default="", help="write the Markdown tables of the report to this file")
    args = ap.parse_args(argv)
    rows = build_rows() + build_config_rows() + build_extra_rows() + build_canonical_rows()
    res = evaluate(rows)
    bad = 0
    for r in res:
        flag = "ok " if r["ok"] else ("KNOWN" if r.get("known_ok") else "DEVIATION")
        if not r["ok"] and not r.get("known_ok"):
            bad += 1
        print("%-5s %-9s %-10s %s | %s %s" % (r["vid"], flag, r["result"], r["title"], r.get("message", "")[:160], r.get("line", "")))
    print("%d rows, %d deviating from the spec text (see report)" % (len(res), bad))
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(res, fh, indent=1)
    if args.md:
        with open(args.md, "w") as fh:
            fh.write(md_tables(res))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
