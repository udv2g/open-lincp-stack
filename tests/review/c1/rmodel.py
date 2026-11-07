# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""C1: random cluster model, written without the repository's parser or model.

Builds a random but valid LIN-CP cluster (own dataclasses), renders it as LDF text and TOML configuration text
itself, and keeps every number as an exact Fraction. Used by prop_generator.py. Standard library only.
"""
import random
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from typing import List, Optional


# ---------------------------------------------------------------------------------------------------------------
def D(text):
    """Exact value of a decimal text."""
    return Fraction(Decimal(text))


def dtext(fr):
    """Exact decimal text of a Fraction whose denominator has only factors 2 and 5."""
    d = Decimal(fr.numerator) / Decimal(fr.denominator)
    assert Fraction(d) == fr, fr
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


@dataclass
class Sig:
    name: str
    size: int
    arr: bool
    init: object              # int or list of ints
    pub: str
    subs: List[str]


@dataclass
class Frm:
    name: str
    fid: int
    pub: str
    size: int
    places: List[tuple]       # (signal name, bit offset)


@dataclass
class Sch:
    name: str
    slots: List[tuple]        # (frame name, delay Fraction in ms, delay text)


@dataclass
class Cluster:
    tag: str
    tdecl_s: str
    jitter_s: str
    master: str
    slaves: List[str]
    signals: dict = field(default_factory=dict)     # name -> Sig, in declaration order
    frames: List[Frm] = field(default_factory=list)
    scheds: List[Sch] = field(default_factory=list)
    resp_err: dict = field(default_factory=dict)    # slave -> signal name
    proto: str = "2.1"
    # rendering style
    crlf: bool = False
    hexnums: float = 0.0
    comments: bool = False
    diag_sections: bool = False
    encoding_sections: bool = False

    @property
    def tdecl(self):
        return D(self.tdecl_s)

    @property
    def jitter(self):
        return D(self.jitter_s)

    @property
    def nodes(self):
        return [self.master] + list(self.slaves)

    def frame(self, name):
        for f in self.frames:
            if f.name == name:
                return f
        return None


@dataclass
class Iface:
    name: str                  # LI0 / LI1
    node: str
    role: str
    cluster: int = 0
    inert: bool = False
    hardware: Optional[int] = 0
    tact_s: Optional[str] = None
    idle_ms: Optional[int] = None
    data_section: Optional[str] = None
    const_section: Optional[str] = None
    const_tables: Optional[bool] = None
    signal_flags: Optional[str] = None
    baud: Optional[int] = None
    with_ldf_key: bool = False

    @property
    def tact(self):
        return None if self.tact_s is None else D(self.tact_s)


@dataclass
class CoreCfg:
    unit_us: Optional[int] = None         # None: key omitted (500)
    section_style: Optional[str] = None
    state_in_cfg: Optional[bool] = None
    profile_checks: Optional[str] = None
    patches: Optional[list] = None
    kind: Optional[str] = None


@dataclass
class Case:
    seed: str
    clusters: List[Cluster]
    ifs: List[Iface]
    core: CoreCfg
    tags: set = field(default_factory=set)
    mutation: Optional[str] = None
    expect_reject: Optional[str] = None   # a mutation's own expected category (V-xx)
    ldf_names: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------------------------
# Frame time (LIN 2.x frame-length limit), exact, from first principles
def tfm_ms(n, baud=19200):
    return Fraction(7, 5) * (34 + 10 * (n + 1)) * Fraction(1000, baud)


def min_ticks(tact, jitter, n):
    """smallest integer m with m * tact > jitter + Tfm(n)  (strict)"""
    need = (jitter + tfm_ms(n)) / tact
    return int(need // 1) + 1


# ---------------------------------------------------------------------------------------------------------------
TDECL_CHOICES = [("1", 30), ("0.5", 8), ("2", 8), ("0.125", 8), ("0.25", 4), ("5", 3), ("0.1", 4), ("0.2", 3),
                 ("0.05", 3), ("10", 2), ("1.5", 2), ("3", 2), ("0.001", 1), ("0.002", 1), ("4", 1), ("20", 1),
                 ("0.0625", 1), ("1.0833", 2), ("0.9", 1), ("1.08", 1)]
JITTER_CHOICES = [("0", 40), ("0.1", 12), ("0.5", 6), ("0.25", 4), ("1", 6), ("0.01", 3), ("0.123", 2), ("2", 2),
                  ("0.0625", 2), ("0.3333", 1), ("0.001", 1)]
TACT_FACTORS = ["1", "1.0", "1.0833", "1.005", "0.995", "1.01", "0.99", "1.0101", "0.9899", "1.1", "0.5", "2", "1.02",
                "0.9", "1.0000001"]

WORDS = ["Ev", "Se", "Cmd", "Resp", "Info", "Stat", "Ctl", "Pwr", "Awake", "Ver", "Sel", "Pg", "Tmp", "Lim", "Req",
         "Ack", "Ctr", "Aux", "Hv", "Mode"]
SCHED_POOL = ["Normal", "Fast", "Slow", "Boot", "Diag", "A", "b", "Zz", "aa", "OP", "op", "Op252", "Idle", "Run",
              "Sched1", "Sched10", "Sched2", "Ab", "AB", "ab"]


def pick(rng, table):
    items = [t[0] for t in table]
    weights = [t[1] for t in table]
    return rng.choices(items, weights)[0]


def _rand_name(rng, used, underscore=False, prefix=""):
    for _ in range(100):
        base = prefix + rng.choice(WORDS) + rng.choice(WORDS) + str(rng.randrange(0, 100))
        if underscore and rng.random() < 0.7:
            cut = rng.randrange(2, len(base) - 1)
            base = base[:cut] + "_" + base[cut:]
        if base not in used and not base.startswith(("LI0_", "LI1_", "l_", "lin_", "LIN_")):
            used.add(base)
            return base
    raise RuntimeError("no free name")


# ---------------------------------------------------------------------------------------------------------------
def make_cluster(rng, tag, tdecl_s=None, jitter_s=None, big=False, name_pool=None):
    tdecl_s = tdecl_s or pick(rng, TDECL_CHOICES)
    nslaves = rng.randint(1, 3)
    cl = Cluster(tag, tdecl_s, jitter_s if jitter_s is not None else pick(rng, JITTER_CHOICES),
                 "Mst" + tag, ["Sl%s%d" % (tag, i) for i in range(nslaves)])
    cl.proto = rng.choice(["2.1", "2.2"])
    cl.crlf = rng.random() < 0.15
    cl.hexnums = rng.choice([0.0, 0.0, 0.3, 1.0])
    cl.comments = rng.random() < 0.35
    cl.diag_sections = rng.random() < 0.4
    cl.encoding_sections = rng.random() < 0.25
    used = set(cl.nodes)
    if big:
        nframes = rng.choice([30, 45, 60])
    else:
        nframes = rng.choices([1, 2, 3, 4, 5, 6, 8, 12, 20, 40, 60], [4, 7, 8, 8, 7, 5, 5, 3, 2, 1, 1])[0]
    ids = rng.sample(range(60), nframes)
    if rng.random() < 0.15 and 0 not in ids:
        ids[0] = 0
    if rng.random() < 0.15 and 59 not in ids:
        ids[-1] = 59
    ids = list(dict.fromkeys(ids))
    for fid in ids:
        pub = rng.choice(cl.nodes)
        size = rng.randint(1, 8)
        fname = _rand_name(rng, used, underscore=(rng.random() < 0.04), prefix="")
        fr = Frm(fname, fid, pub, size, [])
        occ = [False] * (8 * size)
        nsig = rng.choices([0, 1, 2, 3, 4, 5, 6, 8], [1, 5, 6, 6, 5, 4, 3, 1])[0]
        for _ in range(nsig):
            # reuse an existing signal of the same publisher (a signal packed into several frames)
            if rng.random() < 0.25:
                cands = [s for s in cl.signals.values() if s.pub == pub and s.name not in [p[0] for p in fr.places]]
                if cands:
                    s = rng.choice(cands)
                    offs = _free_offsets(occ, s.size, s.arr)
                    if offs:
                        off = rng.choice(offs)
                        _take(occ, off, s.size)
                        fr.places.append((s.name, off))
                        continue
            if rng.random() < 0.12 and size >= 1:
                nb = rng.randint(1, min(8, size))
                width, arr = 8 * nb, True
            else:
                width, arr = rng.choice([1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 8, 9, 10, 11, 12, 13, 14, 15, 16, 16]), False
            offs = _free_offsets(occ, width, arr)
            if not offs:
                continue
            # prefer offsets that cross byte boundaries when the width allows it
            cross = [o for o in offs if (o % 8) + width > 8 and not arr]
            off = rng.choice(cross) if (cross and rng.random() < 0.5) else rng.choice(offs)
            _take(occ, off, width)
            sname = _rand_name(rng, used, underscore=(rng.random() < 0.04))
            if arr:
                init = [rng.choice([0, 255, rng.randrange(256)]) for _ in range(width // 8)]
            else:
                init = rng.choice([0, (1 << width) - 1, rng.randrange(1 << width), rng.randrange(1 << width)])
            subs = [n for n in cl.nodes if n != pub and rng.random() < 0.5]
            if rng.random() < 0.05:
                subs.append(pub)            # a signal that lists its own publisher as a subscriber (spec silent, grammar allows it)
            cl.signals[sname] = Sig(sname, width, arr, init, pub, subs)
            fr.places.append((sname, off))
        rng.shuffle(fr.places)
        cl.frames.append(fr)
    # a few signals mapped to no frame (V-22 warning)
    if rng.random() < 0.06:
        for _ in range(rng.randint(1, 2)):
            sname = _rand_name(rng, used)
            w = rng.randint(1, 16)
            cl.signals[sname] = Sig(sname, w, False, rng.randrange(1 << w), rng.choice(cl.nodes), [])
    # shared names between a frame and a signal (flag-name overlap needs signal_flags): rare
    if rng.random() < 0.03 and cl.frames and cl.signals:
        f = rng.choice(cl.frames)
        s = rng.choice(list(cl.signals.values()))
        if f.name not in cl.signals and s.name not in [x.name for x in cl.frames] and "_" not in f.name:
            old = s.name
            del cl.signals[old]
            s.name = f.name
            cl.signals[f.name] = s
            for fr2 in cl.frames:
                fr2.places = [((f.name if n == old else n), o) for (n, o) in fr2.places]
    # response_error attributes
    for sl in cl.slaves:
        cands = [s for s in cl.signals.values() if s.pub == sl and s.size == 1 and not s.arr
                 and any(s.name == n for fr in cl.frames for (n, _o) in fr.places)]
        if cands and rng.random() < 0.6:
            cl.resp_err[sl] = rng.choice(cands).name
    return cl


def _free_offsets(occ, width, arr):
    total = len(occ)
    out = []
    step = 8 if arr else 1
    for off in range(0, total - width + 1, step):
        if not any(occ[off:off + width]):
            out.append(off)
    return out


def _take(occ, off, width):
    for i in range(off, off + width):
        occ[i] = True


# ---------------------------------------------------------------------------------------------------------------
def add_schedules(rng, cl, tact, boundary=False, gate=None):
    """Random schedules for cluster cl, valid for the actual time base tact (spec arithmetic: the slot count n is in
    declared time bases, the wire time is n * tact). gate: None, or a list of J3068 names to include."""
    cl.scheds = []
    if not cl.frames:
        return
    tdecl = cl.tdecl
    names = list(SCHED_POOL)
    rng.shuffle(names)
    nsched = rng.choices([0, 1, 2, 3, 4, 6], [3, 8, 6, 4, 2, 1])[0]
    chosen = names[:nsched]
    if gate:
        chosen = list(dict.fromkeys(list(gate) + chosen))
    for sname in chosen:
        slots = []
        nslots = rng.choices([1, 2, 3, 4, 6, 8, 12, 20], [5, 7, 7, 6, 5, 4, 2, 1])[0]
        pool = list(cl.frames)
        # J3068 names: favour SeStatus / EvStatus frames in Op
        for _ in range(nslots):
            fr = rng.choice(pool)
            nmin = min_ticks(tact, cl.jitter, fr.size)
            if nmin > 255:
                continue
            if rng.random() < 0.04:
                n = 255                     # the top of the 8-bit field
            elif boundary or rng.random() < 0.45:
                n = nmin
            elif rng.random() < 0.3:
                n = nmin + 1
            else:
                n = rng.randint(nmin, min(255, nmin + rng.choice([3, 10, 40, 255])))
            delay = n * tdecl
            slots.append((fr.name, delay, dtext(delay)))
        if slots and gate and sname in gate and rng.random() < 0.8:
            slots = _tune_period(rng, cl, tact, slots)
        if slots:
            cl.scheds.append(Sch(sname, slots))


def _tune_period(rng, cl, tact, slots):
    """Nudge the last slot so that the schedule period lands exactly on a multiple of 20 ms or of 50 ms (= 3/60 s), or just
    inside / outside the nine-per-second limit, whenever the arithmetic allows it: V-17 and V-18 boundary material."""
    tdecl = cl.tdecl
    sizes = [cl.frame(fn).size for (fn, _d, _t) in slots]
    ns = [int(d / tdecl) for (_f, d, _t) in slots]
    others = sum(ns[:-1])
    last_fr = cl.frame(slots[-1][0])
    nmin = min_ticks(tact, cl.jitter, last_fr.size)
    targets = [Fraction(20) * rng.randint(1, 12), Fraction(50) * rng.choice([1, 3, 5]), Fraction(50) * rng.choice([1, 3, 5]),
               Fraction(20) * rng.randint(1, 12) + rng.choice([0, 1]), Fraction(1000, 9)]
    tgt = rng.choice(targets)
    if tgt == Fraction(1000, 9):
        total = int(tgt / tact) + rng.choice([0, 1])
    else:
        t = tgt / tact
        if t.denominator != 1:
            return slots
        total = int(t)
    n = total - others
    if not nmin <= n <= 255:
        return slots
    newd = n * tdecl
    return slots[:-1] + [(slots[-1][0], newd, dtext(newd))]


def maybe_status_frames(rng, cl):
    """Rename two frames SeStatus / EvStatus so the V-18 check has something to look at."""
    if len(cl.frames) < 2:
        return
    used = {f.name for f in cl.frames} | set(cl.signals)
    if "SeStatus" in used or "EvStatus" in used:
        return
    a, b = rng.sample(cl.frames, 2)
    for fr, new in ((a, "SeStatus"), (b, "EvStatus")):
        old = fr.name
        fr.name = new
        for sc in cl.scheds:
            sc.slots = [((new if n == old else n), d, t) for (n, d, t) in sc.slots]


# ---------------------------------------------------------------------------------------------------------------
def boundary_jitter(rng, tdecl, tact):
    """A jitter making some frame's slot boundary exactly an integer number of actual time bases:
    jitter + Tfm(N) = m * tact for N in {1, 4, 7} (the sizes whose Tfm is a terminating decimal)."""
    n = rng.choice([1, 4, 7])
    base = tfm_ms(n)
    m = int(base // tact) + 1 + rng.choice([0, 0, 1, 2, 5])
    j = m * tact - base
    if j < 0 or j > 1000:
        return None
    try:
        return dtext(j)
    except AssertionError:
        return None


def make_case(master_seed, idx):
    seed = "%s:%d" % (master_seed, idx)
    rng = random.Random(seed)
    core = CoreCfg()
    if rng.random() < 0.3:
        core.unit_us = rng.choice([100, 125, 250, 500, 1000, 2000, 61, 62, 153, 3000, 1, 5000, 10000, 65535])
    core.section_style = rng.choice([None, None, "gnu", "pragma"])
    core.state_in_cfg = rng.choice([None, None, False, True])
    core.profile_checks = rng.choice([None, None, None, "error", "warn"])
    core.patches = rng.choice([None, None, None, [], ["commander-no-idle-sleep"]])
    # interface layout
    layout = rng.choices(["both", "li0", "li1"], [70, 15, 15])[0]
    roles = {"both": [rng.choice(["commander", "responder"]), rng.choice(["commander", "responder"])],
             "li0": [rng.choice(["commander", "responder"])], "li1": [rng.choice(["commander", "responder"])]}[layout]
    names = {"both": ["LI0", "LI1"], "li0": ["LI0"], "li1": ["LI1"]}[layout]
    same_ldf = rng.random() < 0.6 or len(names) == 1
    inert_idx = None
    if len(names) == 2 and rng.random() < 0.18:
        inert_idx = rng.randrange(2)
    # first cluster
    if len(names) == 1:
        inert_idx = None
    bnd = rng.random() < 0.15
    cl0 = make_cluster(rng, "A", big=(rng.random() < 0.03))
    clusters = [cl0]
    if not same_ldf:
        # the second LDF has the same declared base (two commanders must agree) unless one of them is not a commander
        t2 = cl0.tdecl_s if rng.random() < 0.7 else None
        clusters.append(make_cluster(rng, "B", tdecl_s=t2))
    ifs = []
    hw_pool = rng.sample(range(0, 6), 2) if rng.random() < 0.9 else rng.sample(range(0, 255), 2)
    if (core.section_style or "gnu") == "gnu":
        # Mach-O (the compile subset runs on macOS) needs "segment,section"; other hosts accept it too
        placement = (rng.choice([None, None, None, "__DATA,XGDATA", "__DATA,SEC.d"]),
                     rng.choice([None, None, None, "__DATA,XGCONST", "__DATA,SEC.c"]), rng.choice([None, True, False]))
    else:
        placement = (rng.choice([None, None, "XGATE_DATA", "SEC.d"]), rng.choice([None, None, "XGATE_CONST", "SEC.c"]),
                     rng.choice([None, True, False]))
    for k, (nm, role) in enumerate(zip(names, roles)):
        ci = 0 if same_ldf else k
        cl = clusters[ci]
        if role == "commander":
            node = cl.master
        else:
            node = rng.choice(cl.slaves)
        it = Iface(nm, node, role, cluster=ci, inert=(inert_idx == k), hardware=hw_pool[k])
        it.with_ldf_key = (not same_ldf) or rng.random() < 0.3
        if it.inert:
            it.hardware = None
        else:
            if rng.random() < 0.4:
                it.baud = 19200
            it.data_section, it.const_section, it.const_tables = placement
            if rng.random() < 0.25:
                it.signal_flags = rng.choice(["none", "subscribed", "all"])
            if role == "responder" and rng.random() < 0.5:
                it.idle_ms = rng.choice([4000, 5000, 7000, 10000, rng.randint(4000, 10000)])
            if role == "commander" and rng.random() < 0.2:
                it.idle_ms = 0
        ifs.append(it)
    # signal_flags must be equal... it is not required to be; keep per-interface
    # actual time base of the commanders (one value for both)
    cmdrs = [i for i in ifs if i.role == "commander" and not i.inert]
    tact_s = None
    mode = rng.choices(["omit", "same", "other"], [55, 10, 35])[0]
    if cmdrs and mode != "omit":
        cl = clusters[cmdrs[0].cluster]
        if mode == "same":
            tact_s = cl.tdecl_s if rng.random() < 0.5 else cl.tdecl_s + ("0" if "." in cl.tdecl_s else ".0")
        else:
            f = rng.choice(TACT_FACTORS)
            v = cl.tdecl * D(f)
            tact_s = dtext(v)
        for i in cmdrs:
            i.tact_s = tact_s
        # two commanders on different clusters with different declared bases: both need the explicit value
    if len(cmdrs) == 2 and not same_ldf and cmdrs[0].tact_s is None:
        # both commanders, different LDFs, the declared bases may differ: give both the same actual value
        v = clusters[0].tdecl_s
        for i in cmdrs:
            i.tact_s = v
    # effective tact for schedule generation: the real commanders of the cluster
    for cl_i, cl in enumerate(clusters):
        users = [i for i in cmdrs if i.cluster == cl_i]
        tact = users[0].tact if (users and users[0].tact_s is not None) else cl.tdecl
        if bnd:
            j = boundary_jitter(rng, cl.tdecl, tact)
            if j is not None:
                cl.jitter_s = j
        gate = None
        if rng.random() < 0.10:
            gate = rng.choice([["Op"], ["Ver", "Init", "Op"], ["Ver"], ["Init", "Op"]])
        add_schedules(rng, cl, tact, boundary=bnd, gate=gate)
        if gate and "Op" in gate and rng.random() < 0.7:
            maybe_status_frames(rng, cl)
    return Case(seed, clusters, ifs, core)


# ---------------------------------------------------------------------------------------------------------------
# rendering
def render_ldf(cl, rng):
    """LDF text of a cluster. rng only decides cosmetic things (comments, hex, whitespace)."""
    r = rng

    def num(v, force_dec=False):
        if cl.hexnums and not force_dec and r.random() < cl.hexnums:
            return "0x%X" % v
        return str(v)

    L = []

    def cm():
        if cl.comments and r.random() < 0.2:
            return r.choice(["  // note", "\t/* x */", " /* multi\n line */"])
        return ""

    L.append("LIN_description_file;")
    L.append('LIN_protocol_version = "%s";' % cl.proto)
    L.append('LIN_language_version = "%s";' % cl.proto)
    L.append("LIN_speed = 19.2 kbps;")
    L.append("Nodes {")
    L.append("  Master: %s, %s ms, %s ms;%s" % (cl.master, cl.tdecl_s, cl.jitter_s, cm()))
    L.append("  Slaves: %s;" % ", ".join(cl.slaves))
    L.append("}")
    L.append("Signals {")
    for s in cl.signals.values():
        if s.arr:
            init = "{" + ", ".join(num(b) for b in s.init) + "}"
        else:
            init = num(s.init)
        L.append("  %s: %d, %s, %s%s;%s" % (s.name, s.size, init, s.pub, "".join(", " + x for x in s.subs), cm()))
    L.append("}")
    if cl.diag_sections:
        L.append("Diagnostic_signals {\n  MasterReqB0: 8, 0;\n  SlaveRespB0: 8, 0;\n}")
    L.append("Frames {")
    for f in cl.frames:
        L.append("  %s: %s, %s, %d {%s" % (f.name, num(f.fid), f.pub, f.size, cm()))
        for (n, off) in f.places:
            L.append("    %s, %s;" % (n, num(off)))
        L.append("  }")
    L.append("}")
    if cl.diag_sections:
        L.append("Diagnostic_frames {\n  MasterReq: 0x3c {\n    MasterReqB0, 0;\n  }\n  SlaveResp: 0x3d {\n"
                 "    SlaveRespB0, 0;\n  }\n}")
    L.append("Node_attributes {")
    for sl in cl.slaves:
        L.append("  %s {" % sl)
        L.append('    LIN_protocol = "%s";' % cl.proto)
        L.append("    configured_NAD = 0x%02X;" % (1 + cl.slaves.index(sl)))
        if sl in cl.resp_err:
            L.append("    response_error = %s;" % cl.resp_err[sl])
        L.append("    P2_min = 50 ms;")
        L.append("    configurable_frames {")
        for f in cl.frames[:2]:
            L.append("      %s;" % f.name)
        L.append("    }")
        L.append("  }")
    L.append("}")
    L.append("Schedule_tables {")
    for sc in cl.scheds:
        L.append("  %s {" % sc.name)
        for (fn, d, dt) in sc.slots:
            txt = dt
            if r.random() < 0.15 and "." not in txt:
                txt += ".0"
            L.append("    %s delay %s ms;%s" % (fn, txt, cm()))
        L.append("  }")
    L.append("}")
    if cl.encoding_sections:
        L.append('Signal_encoding_types {\n  Enc1 {\n    logical_value, 0, "off";\n    physical_value, 1, 254, 1, 0, "x";\n  }\n}')
        L.append("Signal_representation {\n  Enc1: %s;\n}" % (next(iter(cl.signals)) if cl.signals else "X"))
    text = "\n".join(L) + "\n"
    if cl.crlf:
        text = text.replace("\n", "\r\n")
    return text


def render_toml(case, ldf_names, rng):
    L = []
    c = case.core
    core_lines = []
    if c.kind is not None:
        core_lines.append('kind = "%s"' % c.kind)
    if c.unit_us is not None:
        core_lines.append("timeout_unit_us = %d" % c.unit_us)
    if c.section_style is not None:
        core_lines.append('section_style = "%s"' % c.section_style)
    if c.state_in_cfg is not None:
        core_lines.append("state_in_cfg = %s" % ("true" if c.state_in_cfg else "false"))
    if c.profile_checks is not None:
        core_lines.append('profile_checks = "%s"' % c.profile_checks)
    if c.patches is not None:
        core_lines.append("patches = [%s]" % ", ".join('"%s"' % p for p in c.patches))
    if core_lines:
        L.append("[core]")
        L.extend(core_lines)
        L.append("")
    for it in case.ifs:
        L.append("[interface.%s]" % it.name)
        if it.with_ldf_key:
            L.append('ldf = "%s"' % ldf_names[it.cluster])
        L.append('node = "%s"' % it.node)
        L.append('role = "%s"' % it.role)
        if it.inert:
            L.append("inert = true")
        else:
            if it.hardware is not None:
                L.append("hardware = %d" % it.hardware)
            if it.baud is not None:
                L.append("baud = %d" % it.baud)
            if it.tact_s is not None:
                L.append("time_base_ms = %s" % (it.tact_s if ("." in it.tact_s or rng.random() < 0.5) else it.tact_s + ".0"))
            if it.idle_ms is not None:
                L.append("idle_timeout_ms = %d" % it.idle_ms)
            if it.data_section is not None:
                L.append('data_section = "%s"' % it.data_section)
            if it.const_section is not None:
                L.append('const_section = "%s"' % it.const_section)
            if it.const_tables is not None:
                L.append("const_tables = %s" % ("true" if it.const_tables else "false"))
            if it.signal_flags is not None:
                L.append('signal_flags = "%s"' % it.signal_flags)
        L.append("")
    return "\n".join(L)
