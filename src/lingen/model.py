# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Semantic model and validators.

build_bus() turns one parsed LDF into a validated cluster (signals, frames with bit positions, schedules).
build_design() binds the cluster(s) to the configured interfaces, applies the node's role, and lays out the
tables the open core expects: global frame handles, frame-data-buffer offsets, flag offsets, schedule handles.

Every error names a file and a line (LDF errors the LDF, configuration errors the configuration file).
"""
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional

from .diag import GenError, UnsupportedError
from .ldf import SUPPORTED_SPEED_KBPS

RESERVED_FRAME_NAMES = ("MasterReq", "SlaveResp")
RESERVED_SCHEDULE_NAMES = ("LIN_NULL_SCHEDULE", "GOTO_SLEEP_SCHEDULE")
# object names the generator itself produces from (model.md section 6, V-09)
RESERVED_PREFIXES = ("LI0_", "LI1_", "l_", "lin_", "LIN_")
GOTO_SLEEP_ID = 0x3C
MAX_MS = 1000000           # no time base, jitter or slot delay in a LIN cluster comes near a thousand seconds
BAUD = 19200
MAX_FLAGS = 254            # flag offsets are 8 bits and 0xFF means "none" in the core
MAX_FRAMES = 254           # frame handles are 8 bits and 0xFF means "not found" in the core
MAX_SCHEDULES = 254


def compute_pid(frame_id):
    """Protected identifier of a 6-bit frame identifier (LIN 2.2A, 2.3.1.3, equations 1 and 2)."""
    bit = [(frame_id >> i) & 1 for i in range(6)]
    p0 = bit[0] ^ bit[1] ^ bit[2] ^ bit[4]
    p1 = 1 ^ (bit[1] ^ bit[3] ^ bit[4] ^ bit[5])
    return frame_id | (p0 << 6) | (p1 << 7)


def frame_max_time_ms(length, baud=BAUD):
    """T_Frame_Maximum = 1.4 * (34 + 10 * (N + 1)) bit times (LIN 2.2A, 2.4.2)."""
    return Fraction(14, 10) * (34 + 10 * (length + 1)) * Fraction(1000, baud)


# -- cluster ------------------------------------------------------------------------------------------------
@dataclass
class Signal:
    name: str
    width: int
    is_array: bool
    init: object                 # int (scalar) or list of byte values (array, element 0 = frame byte 0)
    publisher: str
    subscribers: List[str]
    line: int


@dataclass
class Placement:
    """One signal in one frame."""
    signal: Signal
    frame: "Frame" = None
    bit_offset: int = 0
    line: int = 0

    @property
    def byte(self):
        return self.bit_offset // 8

    @property
    def shift(self):
        return self.bit_offset % 8

    @property
    def nbytes(self):
        return (self.shift + self.signal.width + 7) // 8


@dataclass
class Frame:
    name: str
    frame_id: int
    pid: int
    length: int
    publisher: str
    placements: List[Placement]
    line: int

    @property
    def subscribers(self):
        subs = set()
        for p in self.placements:
            subs.update(p.signal.subscribers)
        subs.discard(self.publisher)
        return sorted(subs)

    def initial_bytes(self):
        """The initial frame data: all ones (LIN 2.2A 2.3.3: every bit no signal covers is recessive, LP-5.7), with the initial value of each signal
        instance packed over it."""
        data = [0xFF] * self.length
        for p in self.placements:
            sig = p.signal
            if sig.is_array:
                for i, b in enumerate(sig.init):
                    data[p.byte + i] = b
            else:
                v = sig.init << p.shift
                covered = ((1 << sig.width) - 1) << p.shift
                for k in range(p.nbytes):
                    mask = (covered >> (8 * k)) & 0xFF
                    data[p.byte + k] = (data[p.byte + k] & ~mask & 0xFF) | ((v >> (8 * k)) & mask)
        return data


@dataclass
class Slot:
    frame: Frame
    delay_ms: Fraction
    line: int


@dataclass
class Schedule:
    name: str
    slots: List[Slot]
    line: int


@dataclass
class Bus:
    ldf: object
    master: str
    slaves: List[str]
    time_base_ms: Fraction
    jitter_ms: Fraction
    signals: Dict[str, Signal]
    frames: List[Frame]          # sorted by frame id
    schedules: List[Schedule]    # sorted by name
    response_error: Dict[str, str]   # node -> signal name
    response_error_line: Dict[str, int] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    @property
    def path(self):
        return self.ldf.path

    def frame_by_name(self, name):
        for f in self.frames:
            if f.name == name:
                return f
        return None


def build_bus(ldf):
    f = ldf.path
    nd = ldf.nodes                    # the parser guarantees the mandatory sections (spec/ldf-subset.md section 7)
    node_names = [nd.master] + list(nd.slaves)
    seen = set()
    for n in node_names:
        if n in seen:
            raise GenError(f, nd.slaves_line, "node '%s' is declared more than once" % n)
        seen.add(n)
    if not 0 < nd.time_base_ms <= MAX_MS:
        raise GenError(f, nd.master_line, "master time base must be positive and at most %d ms" % MAX_MS)
    if not 0 <= nd.jitter_ms <= MAX_MS:
        raise GenError(f, nd.master_line, "master jitter must be between 0 and %d ms" % MAX_MS)
    nodes = set(node_names)

    # signals
    signals = {}
    for sd in ldf.signals:
        if sd.name.startswith(RESERVED_PREFIXES):
            raise GenError(f, sd.line, "V-09: signal '%s' starts with a prefix reserved for generated names (%s)"
                           % (sd.name, ", ".join(RESERVED_PREFIXES)))
        if sd.name in signals:
            raise GenError(f, sd.line, "signal '%s' is declared more than once (first at line %d)"
                           % (sd.name, signals[sd.name].line))
        if sd.is_array:
            if sd.size not in (8, 16, 24, 32, 40, 48, 56, 64):
                raise GenError(f, sd.line, "byte array '%s' has size %d (8, 16, ... 64 bits)" % (sd.name, sd.size))
            if len(sd.init) != sd.size // 8:
                raise GenError(f, sd.line, "byte array '%s' of %d bits needs %d initial bytes, found %d"
                               % (sd.name, sd.size, sd.size // 8, len(sd.init)))
            if any(not 0 <= b <= 255 for b in sd.init):
                raise GenError(f, sd.line, "byte array '%s' has an initial byte outside 0..255" % sd.name)
            init = list(sd.init)
        else:
            if not 1 <= sd.size <= 16:
                raise GenError(f, sd.line, "scalar signal '%s' has size %d (1..16 bits; byte arrays use { })"
                               % (sd.name, sd.size))
            if not 0 <= sd.init < (1 << sd.size):
                raise GenError(f, sd.line, "initial value %d of signal '%s' does not fit in %d bits"
                               % (sd.init, sd.name, sd.size))
            init = sd.init
        if sd.publisher not in nodes:
            raise GenError(f, sd.line, "signal '%s': unknown publisher node '%s'" % (sd.name, sd.publisher))
        for s in sd.subscribers:
            if s not in nodes:
                raise GenError(f, sd.line, "signal '%s': unknown subscriber node '%s'" % (sd.name, s))
        signals[sd.name] = Signal(sd.name, sd.size, sd.is_array, init, sd.publisher,
                                  sorted(set(sd.subscribers)), sd.line)

    # frames
    frames = []
    names = {}
    ids = {}
    placed_signals = set()
    for fd in ldf.frames:
        if fd.name.startswith(RESERVED_PREFIXES):
            raise GenError(f, fd.line, "V-09: frame '%s' starts with a prefix reserved for generated names (%s)"
                           % (fd.name, ", ".join(RESERVED_PREFIXES)))
        if fd.name in RESERVED_FRAME_NAMES:
            raise GenError(f, fd.line, "frame name '%s' is reserved for the diagnostic frames" % fd.name)
        if fd.name in names:
            raise GenError(f, fd.line, "frame '%s' is declared more than once (first at line %d)"
                           % (fd.name, names[fd.name]))
        if not 0 <= fd.frame_id <= 59:
            raise GenError(f, fd.line, "frame '%s': id %d is outside 0..59 (60 is the go-to-sleep command)"
                           % (fd.name, fd.frame_id))
        if fd.frame_id in ids:
            raise GenError(f, fd.line, "frame '%s': id %d is already used by frame '%s' (line %d)"
                           % (fd.name, fd.frame_id, ids[fd.frame_id][0], ids[fd.frame_id][1]))
        if not 1 <= fd.size <= 8:
            raise GenError(f, fd.line, "frame '%s' has size %d (1..8 bytes)" % (fd.name, fd.size))
        if fd.publisher not in nodes:
            raise GenError(f, fd.line, "frame '%s': unknown publisher node '%s'" % (fd.name, fd.publisher))
        names[fd.name] = fd.line
        ids[fd.frame_id] = (fd.name, fd.line)
        used = 0
        in_frame = set()
        fr = Frame(fd.name, fd.frame_id, compute_pid(fd.frame_id), fd.size, fd.publisher, [], fd.line)
        for fs in fd.signals:
            sig = signals.get(fs.name)
            if sig is None:
                raise GenError(f, fs.line, "frame '%s': unknown signal '%s'" % (fd.name, fs.name))
            if fs.name in in_frame:
                raise GenError(f, fs.line, "frame '%s' lists signal '%s' twice" % (fd.name, fs.name))
            in_frame.add(fs.name)
            if sig.publisher != fd.publisher:
                raise GenError(f, fs.line, "frame '%s' is published by '%s' but signal '%s' is published by '%s'"
                               % (fd.name, fd.publisher, fs.name, sig.publisher))
            if fs.offset < 0 or fs.offset + sig.width > 8 * fd.size:
                raise GenError(f, fs.line, "signal '%s' (%d bits at bit %d) does not fit in the %d-byte frame '%s'"
                               % (fs.name, sig.width, fs.offset, fd.size, fd.name))
            if sig.is_array and fs.offset % 8:
                raise GenError(f, fs.line, "byte array '%s' must start on a byte boundary (bit %d)"
                               % (fs.name, fs.offset))
            mask = ((1 << sig.width) - 1) << fs.offset
            if used & mask:
                other = [p for p in fr.placements if ((1 << p.signal.width) - 1) << p.bit_offset & mask][0]
                raise GenError(f, fs.line, "signal '%s' overlaps signal '%s' in frame '%s'"
                               % (fs.name, other.signal.name, fd.name))
            used |= mask
            fr.placements.append(Placement(sig, fr, fs.offset, fs.line))
            placed_signals.add(fs.name)
        fr.placements.sort(key=lambda p: p.bit_offset)
        frames.append(fr)
    frames.sort(key=lambda fr: fr.frame_id)

    # node attributes
    resp_err = {}
    resp_line = {}
    for na in ldf.node_attrs:
        if na.node not in nodes:
            raise GenError(f, na.line, "Node_attributes: unknown node '%s'" % na.node)
        if na.node == nd.master:
            raise GenError(f, na.line, "Node_attributes: '%s' is the master, attributes apply to slave nodes" % na.node)
        if na.response_error is not None:
            sig = signals.get(na.response_error)
            if sig is None:
                raise GenError(f, na.response_error_line, "node '%s': response_error signal '%s' is not declared"
                               % (na.node, na.response_error))
            if sig.width != 1 or sig.is_array:
                raise GenError(f, na.response_error_line, "node '%s': response_error signal '%s' must be a 1-bit scalar"
                               % (na.node, sig.name))
            if sig.publisher != na.node:
                raise GenError(f, na.response_error_line, "node '%s': response_error signal '%s' is published by '%s'"
                               % (na.node, sig.name, sig.publisher))
            resp_err[na.node] = sig.name
            resp_line[na.node] = na.response_error_line

    # schedules
    bus = Bus(ldf, nd.master, list(nd.slaves), nd.time_base_ms, nd.jitter_ms, signals, frames, [], resp_err,
              resp_line)
    sch_names = {}
    for sd in ldf.schedules:
        if sd.name in RESERVED_SCHEDULE_NAMES:
            raise GenError(f, sd.line, "schedule table name '%s' is supplied by the stack" % sd.name)
        if sd.name.startswith(RESERVED_PREFIXES):
            raise GenError(f, sd.line, "V-09: schedule table '%s' starts with a prefix reserved for generated names (%s)"
                           % (sd.name, ", ".join(RESERVED_PREFIXES)))
        if sd.name in sch_names:
            raise GenError(f, sd.line, "schedule table '%s' is declared more than once (first at line %d)"
                           % (sd.name, sch_names[sd.name]))
        sch_names[sd.name] = sd.line
        if not sd.slots:
            raise GenError(f, sd.line, "schedule table '%s' has no slots" % sd.name)
        if len(sd.slots) > 254:
            raise GenError(f, sd.line, "schedule table '%s' has %d slots (at most 254)" % (sd.name, len(sd.slots)))
        slots = []
        for sl in sd.slots:
            fr = bus.frame_by_name(sl.frame)
            if fr is None:
                raise GenError(f, sl.line, "schedule table '%s': unknown frame '%s'" % (sd.name, sl.frame))
            if not 0 < sl.delay_ms <= MAX_MS:
                raise GenError(f, sl.line, "schedule table '%s': slot delay of '%s' must be positive and at most %d ms"
                               % (sd.name, sl.frame, MAX_MS))
            slots.append(Slot(fr, sl.delay_ms, sl.line))
        bus.schedules.append(Schedule(sd.name, slots, sd.line))
    bus.schedules.sort(key=lambda s: s.name)
    _check_ldf_slots(bus)

    for name in sorted(set(signals) - placed_signals):
        bus.warnings.append("%s:%d: signal '%s' is not mapped to any frame; no accessors are generated"
                            % (f, signals[name].line, name))
    return bus


# -- interfaces ---------------------------------------------------------------------------------------------
NOT_A_HANDLE = 255                            # handle of an inert interface (config.md section 4)
IDLE_MAX_TICKS = 65535
IDLE_LOW_US = 4000000                         # V-19: the realised idle window (n*U, (n+1)*U] must have n*U >= 4 s (closed) ...
IDLE_HIGH_US = 10000000                       # ... and (n+1)*U < 10 s (open): LP-8.3, config.md section 5
IDLE_MARGIN_US = 1000                         # V-19 warning: less than 1 ms to either end (LP-8.3, revision 7)
J3068_GATE_SCHEDULES = ("Ver", "Init", "Op")
MAINS_PERIODS_MS = (Fraction(20), Fraction(50, 3))          # 20 ms and 1/60 s (J3068 8.5.1.2)
STATUS_MIN_RATE_GAP_MS = Fraction(1000, 9)                  # nine times per second (J3068 8.5.1.3)


@dataclass
class Instance:
    """A signal as seen by one interface: one placement in a frame of that interface's table."""
    placement: Placement
    flag_index: Optional[int] = None          # absolute index into the flag table, if it has a flag


@dataclass
class TableFrame:
    """One entry of an interface's frame table."""
    frame: Optional[Frame]                    # None: the go-to-sleep (MasterReq, id 60) entry
    frame_id: int
    pid: int
    response: str                             # "PUB" or "SUB"
    kind: str                                 # "UNCD" or "DIAG"
    length: int
    handle: int = 0                           # global frame handle
    buf_offset: int = 0
    flag_offset: int = 0
    flag_count: int = 0
    instances: List[Instance] = field(default_factory=list)   # accessible signals of this frame
    scheduled: bool = False


@dataclass
class TableSchedule:
    name: str                                 # LDF name, or LIN_NULL_SCHEDULE / GOTO_SLEEP_SCHEDULE
    kind: str                                 # NULL, GOTO_SLEEP, NORM
    slots: List[tuple]                        # (TableFrame, ticks, delay_ms, line)
    handle: int = 0


@dataclass
class Interface:
    cfg: object
    bus: Bus
    index: int                                # handle among the real interfaces; NOT_A_HANDLE if inert
    name: str
    role: str
    node: str
    inert: bool
    baud: Optional[int]
    time_base_ms: Optional[Fraction]
    idle_ticks: int
    frames: List[TableFrame] = field(default_factory=list)
    schedules: List[TableSchedule] = field(default_factory=list)
    frame_start: int = 0
    schedule_start: int = 0
    master_index: int = 0                     # index among commander interfaces
    slave_index: int = 0                      # index among responder interfaces
    response_error: Optional[str] = None

    @property
    def time_base_us(self):
        """LIN_LIx_TIME_BASE_US: the actual period T_act rounded to the nearest microsecond (halves up); validators use T_act itself."""
        if self.time_base_ms is None:
            return None
        return int((self.time_base_ms * 1000 + Fraction(1, 2)) // 1)

    @property
    def commander(self):
        return self.role == "commander"

    @property
    def n_user_frames(self):
        return len(self.frames) - 1           # the last entry is the go-to-sleep frame

    @property
    def hardware(self):
        return self.cfg.hardware

    def table_frame(self, frame_name):
        for tf in self.frames:
            if tf.frame is not None and tf.frame.name == frame_name:
                return tf
        return None


@dataclass
class Design:
    config: object
    interfaces: List[Interface]
    frame_buf_size: int = 0
    flag_buf_size: int = 0
    n_frames: int = 0
    n_schedules: int = 0
    hardware_count: int = 0
    n_masters: int = 0
    n_slaves: int = 0
    warnings: List[str] = field(default_factory=list)
    infos: List[str] = field(default_factory=list)
    v19_reported: bool = False
    v13_reported: set = field(default_factory=set)
    _seen: set = field(default_factory=set)

    @property
    def real(self):
        return [i for i in self.interfaces if not i.inert]

    def warn(self, text):
        if text not in self._seen:                    # a set beside the list: 100,000 warnings must not cost 100,000 list scans (RV-C2-04)
            self._seen.add(text)
            self.warnings.append(text)

    def info(self, text):
        if ("I", text) not in self._seen:
            self._seen.add(("I", text))
            self.infos.append(text)


def multi_frame_groups(itf):
    """[(signal name, [(TableFrame, Instance), ...])] for every signal the LDF packs into several frames and that this
    interface can reach, instances in frame-id order, signals by name (LP-5.4, LP-5.5)."""
    count = {}
    for fr in itf.bus.frames:
        for p in fr.placements:
            count[p.signal.name] = count.get(p.signal.name, 0) + 1
    groups = {}
    for tf in itf.frames:
        for inst in tf.instances:
            if count[inst.placement.signal.name] > 1:
                groups.setdefault(inst.placement.signal.name, []).append((tf, inst))
    return [(name, sorted(groups[name], key=lambda t: t[0].frame_id)) for name in sorted(groups)]


def min_slots(length, time_base_ms, jitter_ms):
    """Smallest number of time bases n with n * T_base strictly greater than jitter + T_Frame_Maximum(length) (LP-3.2)."""
    need = jitter_ms + frame_max_time_ms(length)
    return int(need // time_base_ms) + 1


def build_design(config, buses):
    """buses: list parallel to config.interfaces (the same Bus object may appear twice)."""
    interfaces = []
    for ic, bus in zip(config.interfaces, buses):
        interfaces.append(_build_interface(config, ic, bus))
    design = Design(config, interfaces)
    n = 0
    for itf in interfaces:
        if itf.inert:
            itf.index = NOT_A_HANDLE
        else:
            itf.index = n
            n += 1
    for itf in interfaces:
        _interface_notes(design, itf)
    _check_shared(design)
    for itf in design.real:
        if itf.commander:
            _check_schedules(design, itf)
    _layout(design)
    for bus in {id(b): b for b in buses}.values():
        for w in bus.warnings:
            design.warn(w)
    return design


def _build_interface(config, ic, bus):
    cf = config.path
    ln = ic.lines
    nd_line = bus.ldf.nodes.line
    if ic.node != bus.master and ic.node not in bus.slaves:
        raise GenError(cf, ln["node"], "node '%s' is not declared in %s (Nodes at line %d)"
                       % (ic.node, bus.path, nd_line))
    if ic.role == "commander" and ic.node != bus.master:
        raise GenError(cf, ln["role"], "node '%s' is a slave in %s (line %d); it cannot be a commander; the master is '%s'"
                       % (ic.node, bus.path, nd_line, bus.master))
    if ic.role == "responder" and ic.node == bus.master:
        raise GenError(cf, ln["role"], "node '%s' is the master in %s (line %d); it cannot be a responder"
                       % (ic.node, bus.path, nd_line))
    baud = None
    tb = None
    idle_ticks = 0
    if not ic.inert:
        baud = BAUD
        if ic.baud is not None and ic.baud != baud:
            raise GenError(cf, ln["baud"], "baud %d does not match the LDF's LIN_speed (%d, %s line %d); the profile is 19200"
                           % (ic.baud, baud, bus.path, bus.ldf.speed_line))
        if ic.role == "commander":
            tb = ic.time_base_ms if ic.time_base_ms is not None else bus.time_base_ms      # T_act, read exactly (LP-3.1)
            idle_ticks = IDLE_MAX_TICKS                  # unused once the commander-no-idle-sleep patch is applied (G-9)
        else:
            idle_ticks = -(-(ic.idle_timeout_ms * 1000) // config.timeout_unit_us)
            if idle_ticks > IDLE_MAX_TICKS:
                raise GenError(cf, ln.get("idle_timeout_ms", ln[""]),
                               "V-15: idle_timeout_ms %d needs %d ticks of %d us (at most %d)"
                               % (ic.idle_timeout_ms, idle_ticks, config.timeout_unit_us, IDLE_MAX_TICKS))
            # V-19, the realised window (R4-3a, revision 7 RV-B-09): n = ceil(T_cfg / U) ticks; the core sleeps the node after more than n*U and by
            # (n+1)*U of inactivity, which is 4 s < t < 10 s for an ideal port when n*U >= 4 s (closed: t > n*U still holds) and (n+1)*U < 10 s (OPEN:
            # a late event report only adds to the upper end). Exact integer microseconds.
            low_us, high_us = idle_ticks * config.timeout_unit_us, (idle_ticks + 1) * config.timeout_unit_us
            failed = []
            if low_us < IDLE_LOW_US:
                failed.append("its lower end %s ms is below %s ms" % (_ms(Fraction(low_us, 1000)), _ms(Fraction(IDLE_LOW_US, 1000))))
            if high_us >= IDLE_HIGH_US:
                failed.append("its upper end %s ms is not below %s ms (the upper end is open: a late event report only adds to it)"
                              % (_ms(Fraction(high_us, 1000)), _ms(Fraction(IDLE_HIGH_US, 1000))))
            if failed:
                raise GenError(cf, ln.get("idle_timeout_ms", ln[""]),
                               "V-19: idle_timeout_ms %d at timeout_unit_us %d is %d ticks and realises the interval (%s ms, %s ms] of bus "
                               "inactivity, which is not inside the window of LP-8.3 (n*U >= %s ms and (n+1)*U < %s ms): %s; choose a value or a tick "
                               "that keeps the interval inside it (the configured time rounds up to whole ticks)"
                               % (ic.idle_timeout_ms, config.timeout_unit_us, idle_ticks, _ms(Fraction(low_us, 1000)), _ms(Fraction(high_us, 1000)),
                                  _ms(Fraction(IDLE_LOW_US, 1000)), _ms(Fraction(IDLE_HIGH_US, 1000)), " and ".join(failed)))
    itf = Interface(ic, bus, 0, ic.name, ic.role, ic.node, ic.inert, baud, tb, idle_ticks)
    node = ic.node

    # which frames are in this interface's table
    scheduled = set()
    if itf.commander:
        for sch in bus.schedules:
            for sl in sch.slots:
                scheduled.add(sl.frame.name)
    for fr in bus.frames:
        pub = fr.publisher == node
        sub = node in fr.subscribers
        sched = fr.name in scheduled
        if not (pub or sub or sched):
            continue
        tf = TableFrame(fr, fr.frame_id, fr.pid, "PUB" if pub else "SUB", "UNCD", fr.length)
        tf.scheduled = sched
        for p in fr.placements:
            if pub or node in p.signal.subscribers:
                tf.instances.append(Instance(p))
        itf.frames.append(tf)
    itf.frames.append(TableFrame(None, GOTO_SLEEP_ID, compute_pid(GOTO_SLEEP_ID),
                                 "PUB" if itf.commander else "SUB", "DIAG", 8))
    return itf


def _interface_notes(design, itf):
    """Warnings and informational lines that need only the interface (V-13, V-16, V-19, V-23)."""
    if itf.inert:
        return
    cfg = design.config
    ic = itf.cfg
    ln = ic.lines
    bus = itf.bus
    if itf.commander:
        declared = bus.time_base_ms
        key = (ic.time_base_ms, declared)
        if (ic.time_base_ms is not None and declared > 0 and abs(ic.time_base_ms - declared) * 100 > declared
                and key not in design.v13_reported):
            design.v13_reported.add(key)                  # one line per build and pair of bases (two commanders share one timer)
            names = ", ".join(i.name for i in design.real if i.commander and (i.cfg.time_base_ms, i.bus.time_base_ms) == key)
            design.warn("%s:%d: V-13: %s: the actual time base %s ms differs from the %s ms the LDF declares (%s line %d) by "
                        "more than 1 %%; slots will last %s times as long as the LDF says"
                        % (cfg.path, ln["time_base_ms"], names, _ms(ic.time_base_ms), _ms(declared), bus.path,
                           bus.ldf.nodes.master_line, _ms(ic.time_base_ms / declared)))
        if cfg.kind != "lite" and "commander-no-idle-sleep" not in cfg.patches and not design.v19_reported:
            design.v19_reported = True                    # one line per build, naming every commander interface
            names = ", ".join(i.name for i in design.interfaces if i.commander and not i.inert)
            design.warn("%s:%d: V-19: %s: a commander must not sleep on bus inactivity (J3068 10.1.1.2) but the stock open "
                        "core's idle supervision cannot be switched off (gap G-9); the counter is set to its maximum, %d ticks "
                        "= %s s. Apply patches/0001-commander-no-idle-sleep.patch and list it in core.patches to close the gap"
                        % (cfg.path, ln.get("idle_timeout_ms", ln[""]), names, IDLE_MAX_TICKS,
                           _ms(Fraction(IDLE_MAX_TICKS * cfg.timeout_unit_us, 1000000))))
    else:
        low_us = itf.idle_ticks * cfg.timeout_unit_us                           # V-19 margin warning (revision 7): the window was checked in
        high_us = (itf.idle_ticks + 1) * cfg.timeout_unit_us                     # _build_interface, here only the distance to its two ends
        if low_us - IDLE_LOW_US < IDLE_MARGIN_US or IDLE_HIGH_US - high_us < IDLE_MARGIN_US:
            design.warn("%s:%d: V-19: %s: idle_timeout_ms %d at timeout_unit_us %d realises the interval (%s ms, %s ms] of bus inactivity "
                        "and leaves a margin of %s ms to the 4000 ms end and a margin of %s ms to the 10000 ms end; less than %s ms to an end "
                        "leaves no room for the port's event latency (LP-8.3, LP-11.9); the configuration is accepted"
                        % (cfg.path, ln.get("idle_timeout_ms", ln[""]), itf.name, ic.idle_timeout_ms, cfg.timeout_unit_us,
                           _ms(Fraction(low_us, 1000)), _ms(Fraction(high_us, 1000)), _ms(Fraction(low_us - IDLE_LOW_US, 1000)),
                           _ms(Fraction(IDLE_HIGH_US - high_us, 1000)), _ms(Fraction(IDLE_MARGIN_US, 1000))))
        if itf.node in bus.response_error:
            itf.response_error = bus.response_error[itf.node]
            if cfg.kind != "lite":
                design.info("%s:%d: V-16: %s: response_error signal '%s' of node %s is not wired to the core on track A "
                            "(accepted deviation G-1)"
                            % (bus.path, bus.response_error_line[itf.node], itf.name, itf.response_error, itf.node))
        elif cfg.kind == "lite":
            # the lite core wires response_error natively (LP-7.2): a responder node without the attribute is a warning (spec/model.md V-23)
            design.warn("%s:%d: V-23: %s: responder node %s has no response_error attribute (LIN 9.2.2.2 makes it mandatory for a LIN 2.x slave) "
                        "and cannot meet LP-7.2" % (bus.path, bus.ldf.nodes.slaves_line, itf.name, itf.node))
        else:
            design.info("%s:%d: V-23: %s: responder node %s has no response_error attribute and cannot meet LP-7.2 "
                        "(accepted deviation)" % (bus.path, bus.ldf.nodes.slaves_line, itf.name, itf.node))


def _check_schedules(design, itf):
    """Commander only: V-12b, the slot length on the wire against the frame time (V-12a and V-12c are LDF properties, checked for every interface
    in build_bus), the J3068 schedule checks (V-17, V-18); builds the schedule slots. A slot is (frame, n, n * T_act in ms, LDF line)."""
    bus = itf.bus
    t_decl = bus.time_base_ms                       # the LDF's declared base: only the slot count n comes from it
    t_act = itf.time_base_ms                        # the period of l_sch_tick: how long a slot lasts on the wire
    j3068 = any(s.name in J3068_GATE_SCHEDULES for s in bus.schedules)
    for sch in bus.schedules:
        slots = []
        for sl in sch.slots:
            ticks = int(sl.delay_ms / t_decl)       # an exact integer 1..255: build_bus checked it
            need = bus.jitter_ms + frame_max_time_ms(sl.frame.length)
            duration = ticks * t_act
            if duration <= need:                          # LP-3.2: strictly longer, exact arithmetic
                lasts = ""
                if t_act != t_decl:
                    lasts = " (%d time bases of %s ms: %s ms on the wire)" % (ticks, _ms(t_act), _ms(duration))
                raise GenError(bus.path, sl.line,
                               "V-12: schedule '%s': delay %s ms of frame '%s'%s is not longer than its maximum frame time "
                               "plus jitter (%s ms at %d bit/s); the smallest valid slot at %s ms is %d time bases"
                               % (sch.name, _ms(sl.delay_ms), sl.frame.name, lasts, _ms(need), BAUD, _ms(t_act),
                                  min_slots(sl.frame.length, t_act, bus.jitter_ms)))
            slots.append((itf.table_frame(sl.frame.name), ticks, duration, sl.line))
        itf.schedules.append(TableSchedule(sch.name, "NORM", slots))
        if j3068:
            _j3068_checks(design, itf, sch, slots)


def _j3068_checks(design, itf, sch, slots):
    """V-17 (schedule period) and V-18 (status frame rate in Op); LP-3.5."""
    bus = itf.bus
    cfg = design.config
    tb = itf.time_base_ms
    problems = []
    period = sum((ticks for (_tf, ticks, _d, _l) in slots), 0) * tb
    for mains in MAINS_PERIODS_MS:
        if (period / mains).denominator == 1:
            problems.append("V-17: schedule '%s' repeats every %s ms, an integer multiple of %s ms (J3068 8.5.1.2: the period must "
                            "not be a multiple of 20 ms or of 1/60 s)" % (sch.name, _ms(period), _ms(mains)))
            break
    else:
        # the check above is formal (exact sum, exact T_act); a period within one T_act of such a multiple is a warning that profile_checks does
        # not touch: a tick of jitter would make it one
        for mains in MAINS_PERIODS_MS:
            k = round(period / mains)
            if k >= 1 and abs(period - k * mains) <= tb:
                design.warn("%s:%d: V-17: schedule '%s' repeats every %s ms, within one time base (%s ms) of %d x %s ms (J3068 8.5.1.2: the "
                            "period must not be a multiple of 20 ms or of 1/60 s)" % (bus.path, sch.line, sch.name, _ms(period), _ms(tb), k, _ms(mains)))
                break
    if sch.name == "Op":
        for fname in ("SeStatus", "EvStatus"):
            starts = []
            at = Fraction(0)
            for (tf, ticks, _d, _l) in slots:
                if tf.frame is not None and tf.frame.name == fname:
                    starts.append(at)
                at += ticks * tb
            if not starts:
                continue
            gaps = [starts[(k + 1) % len(starts)] - starts[k] + (period if k + 1 == len(starts) else 0)
                    for k in range(len(starts))]
            worst = max(gaps)
            if worst > STATUS_MIN_RATE_GAP_MS:
                problems.append("V-18: in schedule 'Op' frame '%s' has a gap of %s ms between starts, more than %s ms "
                                "(J3068 8.5.1.3: at least nine times per second)" % (fname, _ms(worst), _ms(STATUS_MIN_RATE_GAP_MS)))
    for text in problems:
        if cfg.profile_checks == "warn":
            design.warn("%s:%d: %s" % (bus.path, sch.line, text))
        else:
            raise GenError(bus.path, sch.line, text)


def _check_ldf_slots(bus):
    """V-12a and V-12c: properties of the LDF, checked for every interface whatever its role (spec/model.md section 2). The slot count n is the
    delay in declared time bases, an exact integer 1..255; and n * T_decl is strictly longer than jitter + T_Frame_Maximum(N) (LIN 9.2.5)."""
    t_decl = bus.time_base_ms
    for sch in bus.schedules:
        for sl in sch.slots:
            ratio = sl.delay_ms / t_decl
            if ratio.denominator != 1:
                raise GenError(bus.path, sl.line,
                               "V-12: schedule '%s': delay %s ms of frame '%s' is not a multiple of the %s ms time base "
                               "declared in the LDF (%s line %d)" % (sch.name, _ms(sl.delay_ms), sl.frame.name, _ms(t_decl),
                                                                     bus.path, bus.ldf.nodes.master_line))
            ticks = int(ratio)
            if not 1 <= ticks <= 255:
                raise GenError(bus.path, sl.line, "schedule '%s': delay of '%s' is %d time bases (1..255)"
                               % (sch.name, sl.frame.name, ticks))
            need = bus.jitter_ms + frame_max_time_ms(sl.frame.length)
            if sl.delay_ms <= need:                       # LP-3.2: strictly longer, exact arithmetic
                raise GenError(bus.path, sl.line,
                               "V-12: schedule '%s': delay %s ms of frame '%s' is not longer than its maximum frame time "
                               "plus jitter (%s ms at %d bit/s); the smallest valid slot at %s ms is %d time bases"
                               % (sch.name, _ms(sl.delay_ms), sl.frame.name, _ms(need), BAUD, _ms(t_decl),
                                  min_slots(sl.frame.length, t_decl, bus.jitter_ms)))


def _ms(x):
    """Milliseconds as written: an exact decimal when the value has a finite one (a delay of 10.000001 ms prints as that), else six digits."""
    x = Fraction(x)
    dd = x.denominator
    twos = fives = 0
    while dd % 2 == 0:
        dd //= 2
        twos += 1
    while dd % 5 == 0:
        dd //= 5
        fives += 1
    if dd == 1 and abs(x.numerator) < 10 ** 60:
        k = max(twos, fives)
        scaled = x.numerator * 10 ** k // x.denominator
        digits = str(abs(scaled)).rjust(k + 1, "0")
        text = (digits[:-k] + "." + digits[-k:]) if k else digits
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return ("-" if x < 0 else "") + text
    try:
        return "%g" % float(x)
    except OverflowError:
        return "out of range"


def _check_shared(design):
    """Arrays the core defines once for all interfaces cannot be placed differently per interface (V-14)."""
    cfg = design.config
    real = design.real
    if cfg.kind == "lite":
        for itf in real:
            if itf.cfg.signal_flags != "none":
                raise GenError(cfg.path, itf.cfg.lines.get("signal_flags", itf.cfg.lines[""]),
                               "core.kind = \"lite\" has no per-signal flags (spec/lite-core.md section 6): signal_flags = \"%s\" has no meaning for it; remove the key or use \"none\""
                               % itf.cfg.signal_flags)
    if len(real) == 2:
        a, b = real[0].cfg, real[1].cfg
        for key in (() if cfg.kind == "lite" else ("data_section", "const_section", "const_tables")):     # V-14 is lifted for lite: its state is per interface
            if getattr(a, key) != getattr(b, key):
                raise GenError(cfg.path, b.lines.get(key, b.lines[""]),
                               "V-14: %s differs between %s (line %d) and %s: the core defines the frame table, buffers "
                               "and state as one array over all interfaces, so they cannot be split between sections"
                               % (key, a.name, a.lines.get(key, a.lines[""]), b.name))
        if real[0].commander and real[1].commander and real[0].time_base_ms != real[1].time_base_ms:
            raise GenError(cfg.path, b.lines.get("time_base_ms", b.lines[""]),
                           "V-13: %s and %s are both commanders with different time bases (%s ms, %s ms); one timer ticks both"
                           % (real[0].name, real[1].name, _ms(real[0].time_base_ms), _ms(real[1].time_base_ms)))


def _check_lite_limits(design):
    """V-15 for lite (spec/lite-core.md section 6): the lite core's own limits, per interface: frame table entries (the go-to-sleep entry included) and schedules (the two
    built-in ones included) at most 254, slots per schedule at most 254, the idle window's count k = n + 1 at most 65535, a data buffer offset in 16 bits, the flag byte
    index in 8 bits."""
    cfg = design.config
    for itf in design.real:
        frames = [tf for tf in itf.frames if tf.kind == "UNCD"]
        if len(frames) + 1 > 254:
            raise GenError(itf.bus.path, itf.bus.ldf.section_lines.get("Frames", 1),
                           "V-15: %s has %d frames and the go-to-sleep entry; the lite core's frame index is 8 bits (at most 254 entries)" % (itf.name, len(frames)))
        if sum(tf.length for tf in frames) > 65535:
            raise GenError(cfg.path, itf.cfg.lines[""], "V-15: the data buffer of %s exceeds 65535 bytes" % itf.name)
        if itf.commander:
            if len(itf.schedules) > 254:
                raise GenError(itf.bus.path, itf.bus.ldf.section_lines.get("Schedule_tables", 1),
                               "V-15: %d schedule tables on %s (at most 254; the two built-in ones count)" % (len(itf.schedules), itf.name))
            for ts in itf.schedules:
                if len(ts.slots) > 254:
                    raise GenError(itf.bus.path, itf.bus.ldf.section_lines.get("Schedule_tables", 1),
                                   "V-15: schedule '%s' has %d slots (at most 254)" % (ts.name, len(ts.slots)))
        elif itf.idle_ticks + 1 > IDLE_MAX_TICKS:
            raise GenError(cfg.path, itf.cfg.lines.get("idle_timeout_ms", itf.cfg.lines[""]),
                           "V-15: the idle window of %s needs a count of %d (k = n + 1; at most %d)" % (itf.name, itf.idle_ticks + 1, IDLE_MAX_TICKS))


def _layout(design):
    cfg = design.config
    handle = 0
    buf = 0
    flags = 0
    sched = 0
    masters = slaves = 0
    for itf in design.real:
        itf.frame_start = handle
        if itf.commander:
            itf.master_index = masters
            masters += 1
        else:
            itf.slave_index = slaves
            slaves += 1
        for tf in itf.frames:
            tf.handle = handle
            handle += 1
            if tf.kind == "UNCD":
                tf.buf_offset = buf
                buf += tf.length
                involved = tf.response == "PUB" or any(
                    itf.node in i.placement.signal.subscribers for i in tf.instances)
                if involved:
                    tf.flag_offset = flags
                    for inst in tf.instances:
                        sub = itf.node in inst.placement.signal.subscribers
                        if itf.cfg.signal_flags == "all" or (itf.cfg.signal_flags == "subscribed" and sub):
                            inst.flag_index = flags
                            flags += 1
                    tf.flag_count = flags - tf.flag_offset
                    if tf.flag_count == 0:
                        tf.flag_offset = 0
        if flags > MAX_FLAGS and cfg.kind != "lite":   # V-15, at the key that asked for the flags (the open core's design-wide flag offsets)
            raise GenError(cfg.path, itf.cfg.lines.get("signal_flags", itf.cfg.lines[""]),
                           "V-15: %d signal flags exceed the core's 8-bit flag offsets (at most %d); "
                           "set signal_flags = \"none\" or \"subscribed\", or use fewer signals" % (flags, MAX_FLAGS))
        if itf.commander:
            null = TableSchedule("LIN_NULL_SCHEDULE", "NULL", [])
            gts_frame = itf.frames[-1]
            ticks = min_slots(8, itf.time_base_ms, itf.bus.jitter_ms)       # LP-8.2: the smallest valid slot
            if ticks > 255:                         # blame the text that holds the time base: the configuration key, else the LDF's Master line
                if itf.cfg.time_base_ms is not None:
                    where_file, where_line = cfg.path, itf.cfg.lines["time_base_ms"]
                else:
                    where_file, where_line = itf.bus.path, itf.bus.ldf.nodes.master_line
                raise GenError(where_file, where_line,
                               "time base %s ms needs %d time bases for the go-to-sleep slot (at most 255)"
                               % (_ms(itf.time_base_ms), ticks))
            gts = TableSchedule("GOTO_SLEEP_SCHEDULE", "GOTO_SLEEP",
                                [(gts_frame, ticks, ticks * itf.time_base_ms, 0)])
            itf.schedules = [null, gts] + itf.schedules
            itf.schedule_start = sched
            for ts in itf.schedules:
                ts.handle = sched
                sched += 1
            if sched > MAX_SCHEDULES and cfg.kind != "lite":   # V-15: the two built-in schedules count
                raise GenError(itf.bus.path, itf.bus.ldf.section_lines.get("Schedule_tables", 1),
                               "V-15: %d schedule tables (at most %d; the two built-in ones, LIN_NULL_SCHEDULE and GOTO_SLEEP_SCHEDULE, count "
                               "for every commander interface)" % (sched, MAX_SCHEDULES))
        else:
            itf.schedule_start = 0
    design.frame_buf_size = buf
    design.flag_buf_size = flags
    design.n_frames = handle
    design.n_schedules = sched
    design.n_masters = masters
    design.n_slaves = slaves
    design.hardware_count = max(i.cfg.hardware for i in design.real) + 1
    # Not validators (spec/model.md V-15, revision 4): at most 122 frame table entries and 960 buffer bytes can exist on two interfaces, far below
    # the core's 8-bit handles and 16-bit offsets; these stay as assertions of the generator itself.
    if cfg.kind == "lite":
        _check_lite_limits(design)
    else:
        assert design.n_frames <= MAX_FRAMES and buf <= 65535, "frame table or buffer beyond the core's limits"
