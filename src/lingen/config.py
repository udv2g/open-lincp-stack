# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
"""Our own small TOML configuration, replacing the NXP node-private file. Schema: spec/config.md (revision 1).

    [core]                      # optional
    kind            = "open"    # the open BSD core (track A) or "lite" (lin-cp-lite, track B: spec/lite-core.md)
    timeout_unit_us = 500       # period of lin_lld_timeout_service ticks (macro TIME_OUT_UNIT_US)
    section_style   = "gnu"     # how a named section is emitted: "gnu" (attribute) or "pragma" (#pragma DATA_SEG ...)
    state_in_cfg    = false     # define the per-interface state arrays here (only with a core whose lowlevel/lin.c does not)
    profile_checks  = "error"   # the J3068 schedule checks V-17, V-18: "error" or "warn"
    patches         = []        # patches/ entries the core carries, e.g. ["commander-no-idle-sleep"] (closes gap G-9, no V-19 warning)

    [interface.LI0]             # at least one real interface; LI1 optional
    ldf             = "bus.ldf" # optional when exactly one --ldf is given
    node            = "EVSE_Master"
    role            = "commander"           # or "responder": a property of the interface, may differ per interface
    hardware        = 0                     # hardware instance index (the UART/SCI the port binds to)
    baud            = 19200                 # optional; must equal the LDF's LIN_speed
    time_base_ms    = 1                     # commander only: the actual period of the application's l_sch_tick call
    idle_timeout_ms = 5000                  # responder 4000..10000 (default 5000); commander 0 = disabled (the default)
    data_section    = "XGATE_DATA"          # optional: section for mutable objects
    const_section   = "XGATE_CONST"         # optional: section for const objects
    const_tables    = true                  # false: frame/schedule tables are emitted mutable (data section)
    signal_flags    = "none"                # extension, not part of the profile: "subscribed" or "all" adds per-signal flags
    inert           = false                 # true: the interface keeps its names but has no hardware, buffers or state

tomllib gives no positions, so a tiny line scanner maps (table, key) to the line of its assignment; every
configuration error names file and line.
"""
import math
import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from .diag import GenError

ROLES = ("commander", "responder")
FLAG_MODES = ("none", "subscribed", "all")
PROFILE_CHECKS = ("error", "warn")
KINDS = ("open", "lite")
SECTION_STYLES = ("gnu", "pragma")
IFACE_NAMES = ("LI0", "LI1")
# keys that make no sense on an inert interface (model.md V-21)
_INERT_FORBIDDEN = ("hardware", "baud", "time_base_ms", "idle_timeout_ms", "data_section", "const_section",
                    "const_tables", "signal_flags")
RESPONDER_IDLE_MS = (4000, 10000)
RESPONDER_IDLE_DEFAULT_MS = 5000

_CORE_KEYS = ("kind", "timeout_unit_us", "section_style", "state_in_cfg", "profile_checks", "patches")
# patches/ entries of the vendored core that the build applies (spec/config.md section 2); they change which gaps the generator reports
KNOWN_PATCHES = ("commander-no-idle-sleep", "commander-flag-after-data", "s12-build-adaptations", "driver-event-guards", "sleep-and-idle",
                 "commander-bus-activity", "no-tl-descriptor", "idle-through-timeouts")
PATCH_FILES = {"commander-no-idle-sleep": "0001", "commander-flag-after-data": "0002", "s12-build-adaptations": "0003",
               "driver-event-guards": "0004", "sleep-and-idle": "0005", "commander-bus-activity": "0006",
               "no-tl-descriptor": "0007", "idle-through-timeouts": "0008"}


def patch_macro(name):
    """The suffix of the marker macros of a claimed patch: LIN_CFG_CLAIMS_<X> (lin_cfg.h) and LIN_CORE_CARRIES_<X> (the patched lin.h)."""
    return name.upper().replace("-", "_")


_IFACE_KEYS = ("ldf", "node", "role", "hardware", "baud", "time_base_ms", "idle_timeout_ms", "data_section",
               "const_section", "const_tables", "signal_flags", "inert")

# A section name: letters, digits and _ . , $ - only. fullmatch, not match with $: "$" also matches before a final newline (RV-C2-05).
_RE_SECTION_NAME = re.compile(r"[A-Za-z0-9_.,$\-]+")


@dataclass
class InterfaceConfig:
    name: str                       # "LI0" or "LI1": the table name, which prefixes every generated name
    table_index: int                # 0 or 1
    node: str
    role: str
    inert: bool = False
    hardware: Optional[int] = None  # None on an inert interface
    ldf: Optional[str] = None
    baud: Optional[int] = None
    time_base_ms: Optional[Fraction] = None
    idle_timeout_ms: int = 0        # resolved: responder 4000..10000 (default 5000), commander 0 (disabled)
    data_section: Optional[str] = None
    const_section: Optional[str] = None
    const_tables: bool = True
    signal_flags: str = "none"
    lines: Dict[str, int] = field(default_factory=dict)   # key -> line; "" is the table header


@dataclass
class Config:
    path: str
    raw: bytes
    kind: str = "open"
    timeout_unit_us: int = 500
    section_style: str = "gnu"
    state_in_cfg: bool = False
    profile_checks: str = "error"
    patches: tuple = ()
    interfaces: List[InterfaceConfig] = field(default_factory=list)
    core_lines: Dict[str, int] = field(default_factory=dict)


class _Scan(Exception):
    pass


def _toml_positions(text):
    """Map the path of every table and key of a (valid) TOML text to the line where it is first written: dotted keys, quoted keys, inline
    tables and headers with spaces or quotes included. Only LF ends a line (CRLF counts once; U+2028, U+2029, U+0085 and a lone CR are not
    line ends in TOML, RV-C2-08). tomllib has already accepted the text; on anything unexpected the map is simply what was found so far."""
    pos = {}
    n = len(text)
    st = {"i": 0, "line": 1}

    def peek(k=0):
        j = st["i"] + k
        return text[j] if j < n else ""

    def adv(k=1):
        for _ in range(k):
            if st["i"] < n and text[st["i"]] == "\n":
                st["line"] += 1
            st["i"] += 1

    def skip_blank(newlines):
        while st["i"] < n:
            c = text[st["i"]]
            if c in " \t\r" or (newlines and c == "\n"):
                adv()
            elif c == "#":
                while st["i"] < n and text[st["i"]] != "\n":
                    adv()
            else:
                break

    def quoted():
        q = peek()
        if text.startswith(q * 3, st["i"]):
            adv(3)
            out = []
            while st["i"] < n and not text.startswith(q * 3, st["i"]):
                if q == '"' and peek() == "\\":
                    out.append(peek(1))
                    adv(2)
                else:
                    out.append(peek())
                    adv()
            adv(3)
            return "".join(out)
        adv()
        out = []
        while st["i"] < n and peek() != q and peek() != "\n":
            if q == '"' and peek() == "\\":
                out.append(peek(1))
                adv(2)
            else:
                out.append(peek())
                adv()
        adv()
        return "".join(out)

    def key_path():
        parts = []
        while True:
            skip_blank(False)
            c = peek()
            if c in ('"', "'"):
                parts.append(quoted())
            else:
                j = st["i"]
                while st["i"] < n and (text[st["i"]].isalnum() and text[st["i"]].isascii() or text[st["i"]] in "_-"):
                    adv()
                if st["i"] == j:
                    raise _Scan()
                parts.append(text[j:st["i"]])
            skip_blank(False)
            if peek() == ".":
                adv()
                continue
            return tuple(parts)

    def mark(base, path, line):
        for k in range(1, len(path) + 1):
            pos.setdefault(base + path[:k], line)

    def value(base):
        skip_blank(False)
        c = peek()
        if c in ('"', "'"):
            quoted()
        elif c == "[":
            adv()
            while True:
                skip_blank(True)
                if peek() == "]":
                    adv()
                    return
                if peek() == ",":
                    adv()
                    continue
                if st["i"] >= n:
                    raise _Scan()
                value(base)
        elif c == "{":
            adv()
            while True:
                skip_blank(True)
                if peek() == "}":
                    adv()
                    return
                if peek() == ",":
                    adv()
                    continue
                if st["i"] >= n:
                    raise _Scan()
                line = st["line"]
                path = key_path()
                mark(base, path, line)
                skip_blank(False)
                if peek() != "=":
                    raise _Scan()
                adv()
                value(base + path)
        else:
            while st["i"] < n and peek() not in ",]}\n#":
                adv()

    table = ()
    try:
        while True:
            skip_blank(True)
            if st["i"] >= n:
                break
            line = st["line"]
            if peek() == "[":
                double = peek(1) == "["
                adv(2 if double else 1)
                table = key_path()
                skip_blank(False)
                adv(2 if double else 1)
                mark((), table, line)
            else:
                path = key_path()
                mark(table, path, line)
                skip_blank(False)
                if peek() != "=":
                    raise _Scan()
                adv()
                value(table + path)
    except (_Scan, RecursionError):
        pass
    return pos


def _exact_float(text):
    """A TOML float literal read as written (1.0833 is 10833/10000, not the nearest binary double). Literals with an absurd
    exponent or inf/nan stay binary floats, so that the range checks reject them without building a gigantic integer."""
    d = Decimal(text)
    if d.is_finite() and -30 < d.adjusted() < 30 and len(d.as_tuple().digits) <= 60:
        return Fraction(d)
    return float(text)


def parse_config_text(raw, filename):
    text = raw.decode("utf-8", errors="replace")
    try:
        data = tomllib.loads(text, parse_float=_exact_float)
    except tomllib.TOMLDecodeError as exc:
        m = re.search(r"line (\d+)", str(exc))
        raise GenError(filename, int(m.group(1)) if m else 1, "invalid TOML: %s" % exc)
    except RecursionError:
        raise GenError(filename, 1, "invalid TOML: nested too deeply")
    except ValueError as exc:                      # e.g. an integer of more than 4300 digits
        raise GenError(filename, 1, "invalid TOML: %s" % exc)
    where = _toml_positions(text)

    def line_of(table, key=""):
        """line of a key, or of its table header when the key is absent; table is 'core' or 'interface.LI0' ('' for the top level)"""
        path = tuple(p for p in table.split(".") if p) + ((key,) if key else ())
        return where.get(path) or where.get(path[:-1]) or where.get(path[:1]) or 1

    def line_of_name(name):
        return where.get((name,)) or 1

    cfg = Config(path=filename, raw=raw)
    for key in data:
        if key not in ("core", "interface"):
            raise GenError(filename, line_of_name(key), "unknown table or key '%s' (expected [core] and [interface.LI0])" % key)

    core = data.get("core", {})
    if not isinstance(core, dict):
        raise GenError(filename, line_of("core"), "'core' must be a table")
    for key, val in core.items():
        ln = line_of("core", key)
        if key not in _CORE_KEYS:
            raise GenError(filename, ln, "unknown key '%s' in [core]" % key)
        cfg.core_lines[key] = ln
        if key == "kind":
            if val not in KINDS:
                raise GenError(filename, ln, "core.kind must be \"open\" (the BSD core, track A) or \"lite\" (lin-cp-lite, track B)")
            cfg.kind = val
        elif key == "timeout_unit_us":
            if not isinstance(val, int) or isinstance(val, bool) or not 1 <= val <= 65535:
                raise GenError(filename, ln, "timeout_unit_us must be an integer in 1..65535")
            cfg.timeout_unit_us = val
        elif key == "section_style":
            if val not in SECTION_STYLES:
                raise GenError(filename, ln, "section_style must be one of %s" % ", ".join(SECTION_STYLES))
            cfg.section_style = val
        elif key == "state_in_cfg":
            if not isinstance(val, bool):
                raise GenError(filename, ln, "state_in_cfg must be true or false")
            cfg.state_in_cfg = val
        elif key == "profile_checks":
            if val not in PROFILE_CHECKS:
                raise GenError(filename, ln, "profile_checks must be \"error\" or \"warn\"")
            cfg.profile_checks = val
        elif key == "patches":
            if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
                raise GenError(filename, ln, "core.patches must be a list of patch names, e.g. [\"commander-no-idle-sleep\"]")
            for x in val:
                if x not in KNOWN_PATCHES:
                    raise GenError(filename, ln, "unknown core patch '%s' (known: %s)" % (x, ", ".join(KNOWN_PATCHES)))
            if len(set(val)) != len(val):
                raise GenError(filename, ln, "core.patches lists a patch twice")
            cfg.patches = tuple(val)

    if cfg.kind == "lite":
        # spec/config.md section 2: patches belong to the open core, and the open core's lowlevel/lin.c is the reason for state_in_cfg
        if cfg.patches:
            raise GenError(filename, cfg.core_lines["patches"], "core.patches must be empty with core.kind = \"lite\" (patches belong to the open core)")
        if "state_in_cfg" in cfg.core_lines:
            raise GenError(filename, cfg.core_lines["state_in_cfg"], "core.state_in_cfg is open-core only: the lite core keeps its state in objects "
                           "of its own, remove the key with core.kind = \"lite\"")

    ifaces = data.get("interface")
    if ifaces is None:
        raise GenError(filename, 1, "no [interface.LI0] or [interface.LI1] table")
    if not isinstance(ifaces, dict):
        raise GenError(filename, line_of("interface"), "'interface' must contain tables named LI0 and LI1")
    for name in ifaces:
        if name not in IFACE_NAMES:
            raise GenError(filename, where.get(("interface", name)) or line_of("interface"), "unknown interface '%s' (only LI0 and LI1)" % name)
    if not ifaces:
        raise GenError(filename, line_of("interface"), "no [interface.LI0] or [interface.LI1] table")
    for idx, name in enumerate(IFACE_NAMES):
        if name in ifaces:
            cfg.interfaces.append(_parse_interface(ifaces[name], name, idx, cfg, filename, line_of))
    _check_cross(cfg, filename)
    return cfg


def _parse_interface(tbl, name, idx, cfg, filename, line_of):
    table = "interface." + name
    if not isinstance(tbl, dict):
        raise GenError(filename, line_of(table), "'%s' must be a table" % table)
    lines = {"": line_of(table)}
    for key in tbl:
        if key not in _IFACE_KEYS:
            raise GenError(filename, line_of(table, key), "unknown key '%s' in [%s]" % (key, table))
        lines[key] = line_of(table, key)

    def need(key):
        if key not in tbl:
            raise GenError(filename, lines[""], "[%s] is missing required key '%s'" % (table, key))
        return tbl[key]

    def string(key, val):
        if not isinstance(val, str) or not val:
            raise GenError(filename, lines[key], "%s must be a non-empty string" % key)
        return val

    def integer(key, val, lo, hi):
        if not isinstance(val, int) or isinstance(val, bool) or not lo <= val <= hi:
            raise GenError(filename, lines[key], "%s must be an integer in %d..%d" % (key, lo, hi))
        return val

    def section(key, val):
        val = string(key, val)
        if not _RE_SECTION_NAME.fullmatch(val):
            raise GenError(filename, lines[key], "%s '%s' has characters not allowed in a section name" % (key, val))
        return val

    ic = InterfaceConfig(name=name, table_index=idx, node="", role="", lines=lines)
    if "inert" in tbl:
        if not isinstance(tbl["inert"], bool):
            raise GenError(filename, lines["inert"], "inert must be true or false")
        ic.inert = tbl["inert"]
    ic.node = string("node", need("node"))
    ic.role = need("role")
    if ic.role not in ROLES:
        raise GenError(filename, lines["role"], "role must be 'commander' or 'responder'")
    if "ldf" in tbl:
        ic.ldf = string("ldf", tbl["ldf"])
    if ic.inert:
        for key in _INERT_FORBIDDEN:
            if key in tbl:
                raise GenError(filename, lines[key], "V-21: an inert interface takes no '%s' (spec/config.md section 4); "
                               "it needs only ldf, node and role" % key)
        return ic
    ic.hardware = integer("hardware", need("hardware"), 0, 254)
    if "baud" in tbl:
        ic.baud = integer("baud", tbl["baud"], 1, 1000000)
    if "time_base_ms" in tbl:
        v = tbl["time_base_ms"]
        if isinstance(v, bool) or not isinstance(v, (int, float, Fraction)) or not math.isfinite(v) or not 0 < v <= 1000000:
            raise GenError(filename, lines["time_base_ms"], "time_base_ms must be a number in (0, 1000000]")
        ic.time_base_ms = Fraction(v) if isinstance(v, (int, Fraction)) else Fraction(str(v))     # exact: LP-3.1, config.md section 3
        if ic.role != "commander":
            raise GenError(filename, lines["time_base_ms"], "V-13: time_base_ms only applies to a commander interface "
                           "(a responder has no time base)")
    # idle supervision (V-19): responder 4000..10000 ms (default 5000); commander 0 = disabled (the default)
    if ic.role == "responder":
        ic.idle_timeout_ms = RESPONDER_IDLE_DEFAULT_MS
        if "idle_timeout_ms" in tbl:
            v = integer("idle_timeout_ms", tbl["idle_timeout_ms"], 0, 3600000)
            if not RESPONDER_IDLE_MS[0] <= v <= RESPONDER_IDLE_MS[1]:
                raise GenError(filename, lines["idle_timeout_ms"], "V-19: a responder goes to sleep after %d..%d ms of "
                               "bus inactivity (ISO 17987-2 5.4); %d ms is outside that range"
                               % (RESPONDER_IDLE_MS[0], RESPONDER_IDLE_MS[1], v))
            ic.idle_timeout_ms = v
    else:
        ic.idle_timeout_ms = 0
        if "idle_timeout_ms" in tbl:
            v = integer("idle_timeout_ms", tbl["idle_timeout_ms"], 0, 3600000)
            if v != 0:
                raise GenError(filename, lines["idle_timeout_ms"], "V-19: a commander does not sleep on bus inactivity "
                               "(J3068 10.1.1.2); idle_timeout_ms must be 0 (disabled), not %d" % v)
    if "data_section" in tbl:
        ic.data_section = section("data_section", tbl["data_section"])
    if "const_section" in tbl:
        ic.const_section = section("const_section", tbl["const_section"])
    if "const_tables" in tbl:
        if not isinstance(tbl["const_tables"], bool):
            raise GenError(filename, lines["const_tables"], "const_tables must be true or false")
        ic.const_tables = tbl["const_tables"]
    if "signal_flags" in tbl:
        if tbl["signal_flags"] not in FLAG_MODES:
            raise GenError(filename, lines["signal_flags"], "signal_flags must be 'none', 'subscribed' or 'all'")
        ic.signal_flags = tbl["signal_flags"]
    return ic


def _check_cross(cfg, filename):
    real = [i for i in cfg.interfaces if not i.inert]
    inert = [i for i in cfg.interfaces if i.inert]
    if not real:
        raise GenError(filename, cfg.interfaces[0].lines[""], "no real interface: at least one interface must not be inert")
    if len(inert) > 1:
        raise GenError(filename, inert[1].lines["inert"], "at most one interface may be inert (line %d is the other)"
                       % inert[0].lines["inert"])
    if len(real) == 2 and real[0].hardware == real[1].hardware:
        raise GenError(filename, real[1].lines["hardware"],
                       "V-20: LI0 and LI1 use the same hardware instance %d (line %d)"
                       % (real[1].hardware, real[0].lines["hardware"]))
