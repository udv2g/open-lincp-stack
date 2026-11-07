# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""LDF-subset parser (hand-written recursive descent over lexer tokens).

Accepts the LIN-CP profile: LIN 2.1 / 2.2 files at 19.2 kbps with Nodes, Node_attributes, Signals (scalar and
byte array), unconditional Frames and Schedule_tables made of frame slots with delays. Diagnostic_signals,
Diagnostic_frames, Signal_encoding_types and Signal_representation are skipped (documentation only). Anything else
raises UnsupportedError carrying the line of the offending construct.
"""
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Union

from .diag import GenError, UnsupportedError
from .lexer import tokenize, IDENT, INT, REAL, STRING, PUNCT, EOF

SUPPORTED_PROTOCOLS = ("2.1", "2.2")
SUPPORTED_SPEED_KBPS = Fraction(192, 10)

_SCHEDULE_COMMANDS = ("MasterReq", "SlaveResp", "AssignNAD", "ConditionalChangeNAD", "DataDump",
                      "SaveConfiguration", "AssignFrameIdRange", "FreeFormat", "AssignFrameId")

# LIN 9.2 fixes the order of the top-level sections ("shall"); spec/ldf-subset.md sections 2 and 7. The unsupported ones keep their place so that
# the order is judged on the whole file; they are reported as unsupported before anything else.
_ORDER = ("LIN_protocol_version", "LIN_language_version", "LIN_speed", "Channel_name", "Nodes", "Node_composition", "Signals",
          "Diagnostic_signals", "Frames", "Sporadic_frames", "Event_triggered_frames", "Diagnostic_frames", "Node_attributes",
          "Schedule_tables", "Signal_groups", "Signal_encoding_types", "Signal_representation")
_ORDER_INDEX = {w: i for i, w in enumerate(_ORDER)}
_MANDATORY = ("LIN_protocol_version", "LIN_language_version", "LIN_speed", "Nodes", "Signals", "Frames", "Node_attributes", "Schedule_tables")
# The attributes of a slave that spec/ldf-subset.md section 3.6 parses (and ignores except response_error), LIN 9.2.2.2.
_NODE_ATTRIBUTES = ("LIN_protocol", "configured_NAD", "initial_NAD", "product_id", "response_error", "fault_state_signals", "P2_min", "ST_min",
                    "N_As_timeout", "N_Cr_timeout", "configurable_frames")

# Sections that are skipped when present (documentation or unscheduled diagnostic boilerplate).
_SKIPPED_SECTIONS = ("Diagnostic_signals", "Diagnostic_frames", "Signal_encoding_types", "Signal_representation")
_REJECTED_SECTIONS = {
    "Sporadic_frames": "sporadic frames (Sporadic_frames)",
    "Event_triggered_frames": "event-triggered frames (Event_triggered_frames)",
    "Node_composition": "node composition (Node_composition)",
    "Signal_groups": "signal groups (Signal_groups)",
}


@dataclass
class NodeDef:
    master: str
    time_base_ms: Fraction
    jitter_ms: Fraction
    slaves: List[str]
    line: int
    master_line: int = 0
    slaves_line: int = 0


@dataclass
class SignalDef:
    name: str
    size: int
    init: Union[int, List[int]]
    is_array: bool
    publisher: str
    subscribers: List[str]
    line: int


@dataclass
class FrameSignalDef:
    name: str
    offset: int
    line: int


@dataclass
class FrameDef:
    name: str
    frame_id: int
    publisher: str
    size: int
    signals: List[FrameSignalDef]
    line: int


@dataclass
class SlotDef:
    frame: str
    delay_ms: Fraction
    line: int


@dataclass
class ScheduleDef:
    name: str
    slots: List[SlotDef]
    line: int


@dataclass
class NodeAttrDef:
    node: str
    response_error: Optional[str]
    response_error_line: int
    line: int


@dataclass
class Ldf:
    path: str
    raw: bytes
    protocol_version: str = ""
    language_version: str = ""
    speed_kbps: Optional[Fraction] = None
    header_line: int = 1
    speed_line: int = 1
    nodes: Optional[NodeDef] = None
    signals: List[SignalDef] = field(default_factory=list)
    frames: List[FrameDef] = field(default_factory=list)
    schedules: List[ScheduleDef] = field(default_factory=list)
    node_attrs: List[NodeAttrDef] = field(default_factory=list)
    skipped_sections: List[str] = field(default_factory=list)
    section_lines: Dict[str, int] = field(default_factory=dict)      # top-level section keyword -> line


class _Parser:
    def __init__(self, tokens, filename):
        self.t = tokens
        self.i = 0
        self.f = filename

    # -- token helpers --------------------------------------------------------------------------------------
    @property
    def cur(self):
        return self.t[self.i]

    def err(self, msg, tok=None):
        return GenError(self.f, (tok or self.cur).line, msg)

    def syntax(self, msg, tok=None):
        """A rule of spec/ldf-subset.md section 7: reported as 'syntax error: ...' at the offending line."""
        return GenError(self.f, (tok or self.cur).line, "syntax error: " + msg)

    def advance(self):
        tok = self.t[self.i]
        if tok.kind != EOF:
            self.i += 1
        return tok

    def at_punct(self, ch):
        return self.cur.kind == PUNCT and self.cur.text == ch

    def at_word(self, word):
        return self.cur.kind == IDENT and self.cur.text == word

    def expect_punct(self, ch):
        if not self.at_punct(ch):
            raise self.err("expected '%s' but found %s" % (ch, self.describe()))
        return self.advance()

    def expect_word(self, word):
        if not self.at_word(word):
            raise self.err("expected '%s' but found %s" % (word, self.describe()))
        return self.advance()

    def ident(self, what):
        if self.cur.kind != IDENT:
            raise self.err("expected %s but found %s" % (what, self.describe()))
        return self.advance().text

    def integer(self, what):
        if self.cur.kind != INT:
            raise self.err("expected integer %s but found %s" % (what, self.describe()))
        return self.advance().value

    def number(self, what):
        if self.cur.kind not in (INT, REAL):
            raise self.err("expected number %s but found %s" % (what, self.describe()))
        tok = self.advance()
        return Fraction(tok.value)

    def string(self, what):
        if self.cur.kind != STRING:
            raise self.err("expected string %s but found %s" % (what, self.describe()))
        return self.advance().value

    def describe(self):
        tok = self.cur
        if tok.kind == EOF:
            return "end of file"
        return repr(tok.text)

    def skip_block(self):
        """Skip a '{ ... }' block, balanced."""
        start = self.expect_punct("{")
        depth = 1
        while depth:
            if self.cur.kind == EOF:
                raise GenError(self.f, start.line, "unterminated '{'")
            if self.at_punct("{"):
                depth += 1
            elif self.at_punct("}"):
                depth -= 1
            self.advance()

    # -- grammar --------------------------------------------------------------------------------------------
    def parse(self, ldf):
        first = self.cur
        self.expect_word("LIN_description_file")
        self.expect_punct(";")
        ldf.header_line = first.line
        seen = {}
        while self.cur.kind != EOF:
            tok = self.cur
            if tok.kind != IDENT:
                raise self.err("expected a section keyword but found %s" % self.describe())
            word = tok.text
            if word in _REJECTED_SECTIONS:
                raise UnsupportedError(self.f, tok.line, _REJECTED_SECTIONS[word])
            if word == "Channel_name":
                raise UnsupportedError(self.f, tok.line, "Channel_name postfix (Channel_name)")
            if word in seen:
                raise self.syntax("section '%s' is repeated (first at line %d)" % (word, seen[word]), tok)
            if word in _ORDER_INDEX:
                for earlier, line_no in seen.items():
                    if _ORDER_INDEX[earlier] > _ORDER_INDEX[word]:
                        raise self.syntax("section '%s' is out of order: LIN 9.2 puts it before '%s' (line %d)" % (word, earlier, line_no), tok)
            seen.setdefault(word, tok.line)
            ldf.section_lines[word] = tok.line
            if word == "LIN_protocol_version":
                self.advance()
                self.expect_punct("=")
                ldf.protocol_version = self.string("(protocol version)")
                self.expect_punct(";")
                if ldf.protocol_version not in SUPPORTED_PROTOCOLS:
                    raise UnsupportedError(self.f, tok.line,
                                           'LIN_protocol_version "%s" (accepted: "2.1", "2.2")' % ldf.protocol_version)
            elif word == "LIN_language_version":
                self.advance()
                self.expect_punct("=")
                ldf.language_version = self.string("(language version)")
                self.expect_punct(";")
                if ldf.language_version not in SUPPORTED_PROTOCOLS:
                    raise UnsupportedError(self.f, tok.line,
                                           'LIN_language_version "%s" (accepted: "2.1", "2.2")' % ldf.language_version)
            elif word == "LIN_speed":
                self.advance()
                self.expect_punct("=")
                speed = self.number("(speed)")
                unit = self.ident("'kbps'")
                self.expect_punct(";")
                if unit != "kbps":
                    raise GenError(self.f, tok.line, "LIN_speed unit must be 'kbps', found '%s'" % unit)
                ldf.speed_kbps = speed
                ldf.speed_line = tok.line
                if speed != SUPPORTED_SPEED_KBPS:
                    raise UnsupportedError(self.f, tok.line, "LIN_speed %s kbps (accepted: 19.2 kbps)" % _fmt(speed))
            elif word == "Nodes":
                self.advance()
                ldf.nodes = self.parse_nodes(tok.line)
            elif word == "Signals":
                self.advance()
                ldf.signals = self.parse_signals()
            elif word == "Frames":
                self.advance()
                ldf.frames = self.parse_frames()
            elif word == "Node_attributes":
                self.advance()
                ldf.node_attrs = self.parse_node_attributes()
            elif word == "Schedule_tables":
                self.advance()
                ldf.schedules = self.parse_schedules()
            elif word in _SKIPPED_SECTIONS:
                self.advance()
                self.parse_ignored(word)
                ldf.skipped_sections.append(word)
            else:
                raise self.err("unexpected '%s' at top level" % word)
        for word in _MANDATORY:
            if word not in seen:
                raise self.syntax("the mandatory section '%s' is missing (LIN 9.2)" % word)
        return ldf

    def parse_nodes(self, line):
        self.expect_punct("{")
        master = None
        slaves = None
        tb = jit = None
        master_line = slaves_line = line
        while not self.at_punct("}"):
            tok = self.cur
            if self.at_word("Master"):
                if master is not None:
                    raise self.syntax("a second 'Master:' line in Nodes (the first is at line %d)" % master_line, tok)
                master_line = tok.line
                self.advance()
                self.expect_punct(":")
                master = self.ident("(master node name)")
                self.expect_punct(",")
                tb = self.number("(time base)")
                self.expect_word("ms")
                self.expect_punct(",")
                jit = self.number("(jitter)")
                self.expect_word("ms")
                self.expect_punct(";")
            elif self.at_word("Slaves"):
                if slaves is not None:
                    raise self.syntax("a second 'Slaves:' line in Nodes (the first is at line %d)" % slaves_line, tok)
                slaves_line = tok.line
                self.advance()
                self.expect_punct(":")
                slaves = [self.ident("(slave node name)")]
                while self.at_punct(","):
                    self.advance()
                    slaves.append(self.ident("(slave node name)"))
                self.expect_punct(";")
            else:
                raise self.err("expected 'Master' or 'Slaves' in Nodes but found %s" % self.describe(), tok)
        self.expect_punct("}")
        if master is None:
            raise GenError(self.f, line, "Nodes has no Master")
        return NodeDef(master, tb, jit, slaves or [], line, master_line, slaves_line)

    # -- sections that are accepted and ignored, each checked against its LIN 9.2 production (spec/ldf-subset.md section 4) -----------------------
    def signed_number(self, what):
        sign = 1
        if self.at_punct("-") or self.at_punct("+"):
            sign = -1 if self.advance().text == "-" else 1
        return sign * self.number(what)

    def parse_ignored(self, word):
        self.expect_punct("{")
        if word == "Diagnostic_signals":                    # 9.2.3.2: name: size, init ;
            while not self.at_punct("}"):
                self.ident("(diagnostic signal name)")
                self.expect_punct(":")
                self.integer("(signal size)")
                self.expect_punct(",")
                self.integer("(initial value)")
                self.expect_punct(";")
        elif word == "Diagnostic_frames":                   # 9.2.4.4: name: id { signal, offset ; ... }
            while not self.at_punct("}"):
                self.ident("(diagnostic frame name)")
                self.expect_punct(":")
                self.integer("(frame id)")
                self.expect_punct("{")
                while not self.at_punct("}"):
                    self.ident("(signal name)")
                    self.expect_punct(",")
                    self.integer("(signal offset)")
                    self.expect_punct(";")
                self.expect_punct("}")
        elif word == "Signal_encoding_types":               # 9.2.6.1
            while not self.at_punct("}"):
                self.ident("(encoding type name)")
                self.expect_punct("{")
                while not self.at_punct("}"):
                    kind = self.cur
                    if self.at_word("logical_value"):
                        self.advance()
                        self.expect_punct(",")
                        self.integer("(signal value)")
                    elif self.at_word("physical_value"):
                        self.advance()
                        for _ in range(4):
                            self.expect_punct(",")
                            self.signed_number("(physical value parameter)")
                    elif self.at_word("bcd_value") or self.at_word("ascii_value"):
                        self.advance()
                    else:
                        raise self.syntax("expected logical_value, physical_value, bcd_value or ascii_value in a signal encoding type but found %s"
                                          % self.describe(), kind)
                    if self.at_punct(","):
                        self.advance()
                        self.string("(text info)")
                    self.expect_punct(";")
                self.expect_punct("}")
        else:                                               # Signal_representation, 9.2.6.2: encoding: signal {, signal} ;
            while not self.at_punct("}"):
                self.ident("(encoding type name)")
                self.expect_punct(":")
                self.ident("(signal name)")
                while self.at_punct(","):
                    self.advance()
                    self.ident("(signal name)")
                self.expect_punct(";")
        self.expect_punct("}")

    def parse_signals(self):
        self.expect_punct("{")
        out = []
        while not self.at_punct("}"):
            line = self.cur.line
            name = self.ident("(signal name)")
            self.expect_punct(":")
            size = self.integer("(signal size)")
            self.expect_punct(",")
            if self.at_punct("{"):
                self.advance()
                init = [self.integer("(array init byte)")]
                while self.at_punct(","):
                    self.advance()
                    init.append(self.integer("(array init byte)"))
                self.expect_punct("}")
                is_array = True
            else:
                init = self.integer("(initial value)")
                is_array = False
            self.expect_punct(",")
            pub = self.ident("(publisher)")
            subs = []
            while self.at_punct(","):
                self.advance()
                subs.append(self.ident("(subscriber)"))
            self.expect_punct(";")
            out.append(SignalDef(name, size, init, is_array, pub, subs, line))
        self.expect_punct("}")
        return out

    def parse_frames(self):
        self.expect_punct("{")
        out = []
        while not self.at_punct("}"):
            line = self.cur.line
            name = self.ident("(frame name)")
            self.expect_punct(":")
            fid = self.integer("(frame id)")
            self.expect_punct(",")
            pub = self.ident("(publisher)")
            self.expect_punct(",")
            size = self.integer("(frame size)")
            self.expect_punct("{")
            sigs = []
            while not self.at_punct("}"):
                sline = self.cur.line
                sname = self.ident("(signal name)")
                self.expect_punct(",")
                off = self.integer("(signal offset)")
                self.expect_punct(";")
                sigs.append(FrameSignalDef(sname, off, sline))
            self.expect_punct("}")
            out.append(FrameDef(name, fid, pub, size, sigs, line))
        self.expect_punct("}")
        return out

    def parse_node_attributes(self):
        self.expect_punct("{")
        out = []
        seen_nodes = {}
        while not self.at_punct("}"):
            line = self.cur.line
            node = self.ident("(node name)")
            if node in seen_nodes:
                raise self.syntax("a second Node_attributes entry for node '%s' (the first is at line %d)" % (node, seen_nodes[node]),
                                  self.t[self.i - 1])
            seen_nodes[node] = line
            self.expect_punct("{")
            resp_err = None
            resp_line = line
            seen_attrs = {}
            while not self.at_punct("}"):
                key_tok = self.cur
                key = self.ident("(node attribute)")
                if key not in _NODE_ATTRIBUTES:
                    raise self.syntax("unknown node attribute '%s' (accepted: %s)" % (key, ", ".join(_NODE_ATTRIBUTES)), key_tok)
                if key in seen_attrs:
                    raise self.syntax("node attribute '%s' is repeated for node '%s' (first at line %d)" % (key, node, seen_attrs[key]), key_tok)
                seen_attrs[key] = key_tok.line
                if self.at_punct("{"):
                    if key != "configurable_frames":
                        raise self.err("unexpected block '%s' in node attributes" % key, key_tok)
                    self.skip_block()
                    continue
                self.expect_punct("=")
                values = []
                while not self.at_punct(";"):
                    if self.cur.kind == EOF:
                        raise self.err("unterminated attribute '%s'" % key, key_tok)
                    values.append(self.advance())
                self.expect_punct(";")
                if key == "response_error":
                    if len(values) != 1 or values[0].kind != IDENT:
                        raise GenError(self.f, key_tok.line, "response_error needs one signal name")
                    resp_err = values[0].text
                    resp_line = key_tok.line
            self.expect_punct("}")
            out.append(NodeAttrDef(node, resp_err, resp_line, line))
        self.expect_punct("}")
        return out

    def parse_schedules(self):
        self.expect_punct("{")
        out = []
        while not self.at_punct("}"):
            line = self.cur.line
            name = self.ident("(schedule table name)")
            self.expect_punct("{")
            slots = []
            while not self.at_punct("}"):
                tok = self.cur
                cmd = self.ident("(frame name)")
                if cmd in _SCHEDULE_COMMANDS:
                    raise UnsupportedError(self.f, tok.line, "schedule command %s" % cmd)
                self.expect_word("delay")
                delay = self.number("(slot delay)")
                self.expect_word("ms")
                self.expect_punct(";")
                slots.append(SlotDef(cmd, delay, tok.line))
            self.expect_punct("}")
            out.append(ScheduleDef(name, slots, line))
        self.expect_punct("}")
        return out


def _fmt(x):
    return str(float(x)) if x.denominator != 1 else str(int(x))


def parse_ldf_text(raw, filename):
    """Parse LDF bytes; 'filename' is only used in messages."""
    text = raw.decode("utf-8", errors="replace")
    tokens = tokenize(text, filename)
    ldf = Ldf(path=filename, raw=raw)
    _Parser(tokens, filename).parse(ldf)
    return ldf


def parse_ldf(path, display=None):
    with open(path, "rb") as fh:
        raw = fh.read()
    return parse_ldf_text(raw, display or path)
