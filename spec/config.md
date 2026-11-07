<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Generator configuration file

**Status:** revision 15, 2026-11-03. This file is the schema of the generator's configuration (`docs/GENERATOR.md` describes its use); where the two disagree this file wins and the generator is re-checked against it.

TOML, UTF-8. Every error names the file and the line of the key. A key that is not listed here is an error (typos are caught). The LDF is the source of truth for
the cluster; this file says what one MCU does with it.

## 1. Shape

```toml
[core]                                # optional
kind            = "open"              # which core the output is for: "open" = the BSD core (track A), "lite" = lin-cp-lite (track B, lite-core.md)
timeout_unit_us = 500                 # period of the driver's timeout tick (all interfaces); macro TIME_OUT_UNIT_US
section_style   = "gnu"               # "gnu": __attribute__((section("NAME"))); "pragma": #pragma DATA_SEG / CONST_SEG NAME
state_in_cfg    = false               # define the per-interface state arrays here. Only with a core whose lowlevel/lin.c does not define them
profile_checks  = "error"             # "error" (default) or "warn" for the J3068 schedule checks V-17, V-18
patches         = []                  # patches/ entries the core carries, e.g. ["commander-no-idle-sleep"]

[interface.LI0]                       # required unless LI1 alone is a real interface (§4); [interface.LI1] optional
ldf             = "bus.ldf"           # optional when exactly one --ldf is given
node            = "EVSE_Master"       # a node of the LDF
role            = "commander"         # or "responder"
hardware        = 0                   # hardware instance index the port binds to; LI0 and LI1 differ (V-20)
baud            = 19200               # optional; the profile's only value
time_base_ms    = 1                   # commander only (§3)
idle_timeout_ms = 5000                # §5; the default depends on the role
data_section    = "XGATE_DATA"        # optional placement of mutable objects
const_section   = "XGATE_CONST"       # optional placement of const objects
const_tables    = true                # false: frame table, schedule tables, schedule data, identifier lists and driver configurations are emitted mutable (data section); true: all of them const (flash, LP-11.12)
signal_flags    = "none"              # "none" | "subscribed" | "all" — extension, not part of the profile (LP-6.3)
inert           = false               # §4
```

## 2. Keys

| Key | Type, default | Rule | Why |
|---|---|---|---|
| `core.kind` | string, `"open"` | `"open"` (the BSD core, track A) or `"lite"` (`lin-cp-lite`, track B, specified in `lite-core.md`). Lite is for the G96 with two commanders and for the S08PA, open for the rest (`lite-core.md` section 1). With `"lite"`: `core.patches` must be empty, `core.state_in_cfg` is an error | `lite-core.md` section 6 |
| `core.timeout_unit_us` | integer µs, 500 | > 0; `idle_timeout_ms` converted with it (rounded **up** to whole ticks), must fit 65535 ticks (V-15) and must realise a time inside 4..10 s, the upper end open (§5, V-19) | the driver's tick; one value for the node |
| `core.section_style` | `"gnu"` or `"pragma"`, `"gnu"` | `"pragma"` emits `#pragma DATA_SEG` / `CONST_SEG` for CodeWarrior | XGATE-visible placement (LP-10.5) |
| `core.state_in_cfg` | bool, **false** | the open core's `lowlevel/lin.c` defines `g_lin_tl_descriptor_array`, `g_lin_protocol_state_array`, `g_lin_master_data_array`; defining them here as well is a link error. `true` only with a patched `lin.c`, which is the way to put the state in XGATE RAM on track A | checked in the open core's `lowlevel/lin.c` |
| `core.profile_checks` | `"error"` or `"warn"`, `"error"` | applies to V-17 and V-18 only | LP-3.5 |
| `core.patches` | list of names, `[]` | names of `patches/` entries the build applies to the vendored core; unknown or repeated name is an error. Known names: `commander-no-idle-sleep` (0001: idle supervision only for slaves; with it V-19 and gap G-9 are not reported), `commander-flag-after-data` (0002, gap G-10), `s12-build-adaptations` (0003, gap G-7 item 3), `driver-event-guards` (0004, gap G-12), `sleep-and-idle` (0005, gaps G-11, G-13, G-14), `commander-bus-activity` (0006, gap G-15: a commander's status-word bit 4 only on activity, LP-7.4; no generator warning depends on it), `no-tl-descriptor` (0007, gap G-5 RAM note: the transport-layer descriptor array and its two `l_sch_tick` sites compiled out with `SUPPORT_TRANSPORT_LAYER 0`), `idle-through-timeouts` (0008, gap G-20, RV-B-14: a responder's idle count runs in every awake node state and a timeout the core raises itself does not restart it, LP-8.3, so the realised window holds for a header or a frame cut off; no generator rule or warning depends on it). **Exactly the names of the patches that exist are known** (eight), in the order of their patch numbers, and the unknown-name error lists them all. **A claimed patch is verified at build time**: the generated `lin_cfg.h` defines a marker macro for every claimed patch and the patched core refuses to compile when it is missing (RV-D1-09), so a configuration that names a patch the core lacks fails to build, and a configuration of **any role** (a responder-only one too) must claim every patch the core it is built against carries | `patches/README.md`; gaps G-7, G-9..G-15 |
| `interface.<I>.ldf` | path | relative to this file; optional with exactly one `--ldf` | |
| `.node`, `.role` | string | V-10 | LP-1.2 |
| `.hardware` | integer ≥ 0 | distinct per interface unless one is `inert` (V-20) | |
| `.baud` | 19200 | equals the LDF speed (V-11) | LP-2.1 |
| `.time_base_ms` | real > 0 | commander only; error on a responder (V-13). §3 | LP-3.1 |
| `.idle_timeout_ms` | integer ms | responder: 4000..10000, default **5000**, **and the realised interval must satisfy `n·U ≥ 4 s` and `(n+1)·U < 10 s`** (§5; 10000 is therefore never accepted, and a margin below 1 ms to either end is a warning); commander: `0` (= disabled), the default. Any other commander value is an error (V-19) | LP-8.3, LP-8.4 |
| `.data_section`, `.const_section`, `.const_tables` | as shown. A section name is one or more of `A-Z a-z 0-9 _ . , $ -` and nothing else: no space, no control character, **not even a trailing newline** (RV-C2-05) | equal on LI0 and LI1 on the open core (V-14) | LP-13 G-2 |
| `.signal_flags` | `"none"`, default | `"none"` still emits a one-byte flag table (a zero-length array is not C) | LP-6.3; saves 176 B on the dual-commander J3068/2 build |
| `.inert` | bool, false | §4 | LP-9.6 |

## 3. The time base

`time_base_ms` is `T_act`, the **actual period at which the application calls `l_sch_tick(LIx)`** (LIN 7.2.4.1 makes that period the time base). Default: the LDF's declared `Master:` time base `T_decl`.
Responders carry none: the standard gives them no time base (LP-4.3). Both commanders of a dual build are ticked by one timer and MUST agree (V-13).
The schedule's slot counts are computed from the *declared* base (`n = delay / T_decl`, V-12a); `T_act` decides how long they last on the wire, so the slot fit (V-12b), the
go-to-sleep slot, V-17 and V-18 use `T_act`. `time_base_ms` is any positive real number given as a decimal (read exactly, e.g. `1.0833`; it need not be a whole number of microseconds); the generated
`LIN_LIx_TIME_BASE_US` is `T_act` rounded to the nearest microsecond. A configuration can therefore describe an application whose tick differs from the declared base (a ~1.0833 ms tick against a declared 1 ms).

*Conformance note:* an application that runs `l_sch_tick` from a periodic interrupt of about 1.08 ms while the LDF declares 1 ms
makes a `delay 10 ms` slot last about 10.8 ms on the wire. The generator warns (V-13, more than 1 % apart) but accepts it. The fix is a separate 1 ms timer for the LIN tick.

## 4. Single-channel products: `inert`

A product with one working interface keeps the other interface's *names* so that application code referencing both compiles unchanged
(an application's wrapper macros may choose the interface at run time):

```toml
[interface.LI0]  ldf="bus.ldf"  node="EVSE_Master" role="commander" hardware=0 time_base_ms=1
[interface.LI1]  ldf="bus.ldf"  node="EVSE_Master" role="commander" inert=true
```

An inert interface needs `ldf`, `node` and `role` (they decide which names exist and whether they are read- or write-side) and **nothing else**: `hardware`, `baud`,
`time_base_ms`, `idle_timeout_ms`, placement keys and `signal_flags` are errors on it (V-21). The generator then, for that interface only:

1. defines every accessor, flag macro and schedule id of the interface, so the application compiles;
2. makes reads return the signal's LDF initial value as a constant, writes evaluate their argument once and store nothing, `l_flg_tst_…` return false and `l_flg_clr_…` do nothing;
3. allocates no frame buffer, flags, state, schedule data or hardware binding, and does not count it in `LIN_NUM_OF_IFCS`, `LIN_NUM_OF_MASTER_IFCS`, `LIN_NUM_OF_SLAVE_IFCS` or `HARDWARE_INSTANCE_COUNT`;
4. defines the handle `LIx` as 255 (invalid), the schedule ids of the interface as 255 as well, and a macro `LIN_LIx_IS_INERT 1` (`LIN_LIx_IS_COMMANDER` is defined too: the role decides which names are read-side or write-side); passing it to a core function (`l_ifc_init`, `l_sch_tick`, `l_sch_set`, `l_ifc_wake_up`) is a programming error
   (the application guards those calls).

At most one interface is inert. Handle values of real interfaces are their order among the real ones, so `[interface.LI1]` alone (LI0 omitted, or inert with handle 255) is valid and `LI1` then has handle 0. Omitting `[interface.LI1]` altogether (not inert) defines **no** `LI1_*` names:
an application that still references them fails to compile, which is the right outcome for a product that never should.

## 5. Idle timeout

Responder: automatic bus sleep after 4..10 s of inactivity (I2 5.4), default 5 s. **Rounding and window (RV-B-09):** with the driver tick `U` (`core.timeout_unit_us`)
the configured time T_cfg becomes n = ⌈T_cfg / U⌉ ticks; the core sleeps the node between n·U (exclusive) and (n+1)·U (inclusive) after the event that restarted the count. The generator checks, in this order, the configured range 4000..10000 ms, n ≤ 65535 (V-15), and then **`n·U ≥ 4 s` and `(n+1)·U < 10 s`**:
the lower end closed, the upper end **open**, in exact arithmetic. For an ideal port the node then sleeps strictly between 4 s and 10 s, which is what the standard's conformance test asks (ISO 17987-6: 4 s < t_SLEEP < 10 s; the words of LIN 2.6.3 are "earliest 4 s and latest 10 s"). A window closed at both ends would accept a realised 10.000 s exactly, which no port can meet,
because the port's event report always comes after the bus transition the standard measures from (LP-8.3). After the round-up n·U ≥ T_cfg ≥ 4 s, so only the upper end can fail; 10000 ms is therefore never accepted. A refusal is an error naming the interval and the end that failed.
**Margin warning:** an accepted configuration with **less than 1 ms** to either end (`n·U − 4 s < 1 ms` or `10 s − (n+1)·U < 1 ms`) draws one warning per interface naming both margins (V-19; the wording is free, tests match `V-19` and the word `margin`); it never changes the exit status. The port's own latency and the tick's accuracy are the port's to state and show (LP-8.3, LP-11.9).

**The idle count and a header or a response cut off (RV-B-14).** The rule above counts from the event that restarted the count and holds for every kind of last event only if the core's count runs through a header or a response that is cut off and a timeout does not restart it: the lite core, and the open core **with patch 0008** (`lincp-profile.md` LP-8.3 and gap G-20). The generator has no extra term for it. An open core without patch 0008 sleeps later than (n+1)·U after a cut header or frame by up to X = (H + R8 + 1)·U, with H = ⌊T_Header_Maximum / U⌋ + 1 and R8 = ⌊T_Response_Maximum(8) / U⌋ + 1 (10 ms at U = 500 µs, 11 ms at 1000, 14 ms at 2000, 15 ms at 3000), so a value within X of 10 s breaches ISO 17987-6 PT-CT 64.4 to 64.7 there; the generator does not model that, and the margin warning (1 ms) does not see it.

Examples (T_cfg ms, U µs → n, interval in ms; the result is the generator's, exact):

| T_cfg | U | n | interval (ms) | result |
|---|---|---|---|---|
| 5000 | 500 | 10000 | (5000, 5000.5] | accepted, nothing |
| 4000 | 500 | 8000 | (4000, 4000.5] | accepted, **warning** (0 ms to 4 s) |
| 4000 | 1000 | 4000 | (4000, 4001] | accepted, **warning** |
| 4000 | 2000 | 2000 | (4000, 4002] | accepted, **warning** |
| 4000 | 3000 | 1334 | (4002, 4005] | accepted, nothing (2 ms to 4 s) |
| 4001 | 500 | 8002 | (4001, 4001.5] | accepted, nothing (exactly 1 ms to 4 s) |
| 9998 | 500 | 19996 | (9998, 9998.5] | accepted, nothing (1.5 ms to 10 s) |
| 9999 | 500 | 19998 | (9999, 9999.5] | accepted, **warning** (0.5 ms to 10 s) |
| 10000 | 500 | 20000 | (10000, 10000.5] | **refused** |
| 9998 | 1000 | 9998 | (9998, 9999] | accepted, nothing (exactly 1 ms to 10 s) |
| 9999 | 1000 | 9999 | (9999, 10000] | **refused**: the upper end is exactly 10 s |
| 10000 | 1000 | 10000 | (10000, 10001] | **refused** |
| 9996 | 2000 | 4998 | (9996, 9998] | accepted, nothing (2 ms to 10 s) |
| 9997 | 2000 | 4999 | (9998, 10000] | **refused**: exactly 10 s |
| 9998 | 2000 | 4999 | (9998, 10000] | **refused**: exactly 10 s |
| 9999 | 2000 | 5000 | (10000, 10002] | **refused** |
| 9990 | 3000 | 3330 | (9990, 9993] | accepted, nothing |
| 9996 | 3000 | 3332 | (9996, 9999] | accepted, nothing (exactly 1 ms to 10 s) |
| 9997 | 3000 | 3333 | (9999, 10002] | **refused** |
| 10000 | 3000 | 3334 | (10002, 10005] | **refused**: wholly above 10 s |

3999 and 10001 ms are refused by the range check at every U; at U = 1 µs 4000 and 10000 ms are refused by V-15 (n above 65535). At 500 µs no whole-millisecond value ends at exactly 10 s, and at 3000 µs none does either; that is why the boundary examples use 1000 and 2000 µs.
Commander: none (LP-8.4):
`0` disables; on the stock open core the generator emits the largest counter (65535 ticks, 32.8 s at 500 µs) and prints one warning per build (V-19, gap G-9). With `patches/0001-commander-no-idle-sleep.patch` applied and
`core.patches = ["commander-no-idle-sleep"]` a commander is never supervised and nothing is reported; track B replaces the whole question.

## 6. Command line

`python3 -m lingen --ldf FILE [--ldf FILE ...] --config FILE --out DIR`; several `--ldf` select by file name through each interface's `ldf` key.

* **Exit status:** `0` generated; `1` an error in the input or an I/O problem, always reported as `file:line: message` (an unreadable or missing configuration or LDF, an output directory that cannot be created or written, a configuration or LDF that the parser cannot digest: **never a traceback**);
  `2` command-line usage; **`70` internal error** (a bug in the generator: one line `internal error: <exception type>: <message>` on standard error, and no output left behind). `T:exit_status_internal_error` forces one with a deliberately failing hook.
* **Two `--ldf` files with the same base name** are an error (the base name is the selector); an `--ldf` that no interface selects is a **warning** naming it (RV-C1-12).
* **Staged output:** the generator writes every file under a temporary name in the output directory and renames them only when all are complete; on any failure no file of this run remains and the files of an earlier run are untouched. A reader never sees an empty or
  truncated file (RV-C2-02; `T:output_staged_no_partial`).
* **Configuration line numbers** count LF and CRLF line ends only; U+2028, U+2029 and U+0085 are not line ends in TOML (RV-C2-08), and every error names the line of the key whether it is written plainly, dotted, quoted or inside an inline table (RV-C1-05).
