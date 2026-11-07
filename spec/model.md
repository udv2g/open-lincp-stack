<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Semantic model, derived values and validators

**Status:** revision 15, 2026-11-03. Sources: LIN 2.2A §2.2, §2.3, §2.4, §9.2; SAE J3068 8.5.1; `lincp-profile.md`. The numbers
in the tables were computed from the formulas below (exact rational arithmetic) on 2026-10-16 and are test vectors.

## 1. Entities

| Entity | Content |
|---|---|
| **Cluster** (one per LDF) | speed 19.2 kbit/s; master node with `time_base` and `jitter`; slave nodes |
| **Signal** | name; kind scalar (1..16 bits) or byte array (8..64 bits); initial value; one publisher node; subscriber nodes |
| **Frame** | name; id 0..59; publisher; size N = 1..8 bytes; signal placements (signal, LSB offset in bits) |
| **Schedule** | name; ordered slots (frame, delay in ms) |
| **Interface** (from the configuration) | `LI0`/`LI1`; node; role; hardware instance; actual time base; idle timeout; placement; `inert` flag |
| **Instance** of a signal | one (signal, frame) pair; a signal in k frames has k instances (`lincp-profile.md` LP-5.4) |

An interface sees only the frames its node publishes or subscribes to, plus, for a commander, every frame its schedules use.

## 2. Exact time arithmetic

`T_Bit = 1/19200 s`. `T_Header_Nominal = 34·T_Bit`; `T_Response_Nominal(N) = 10·(N+1)·T_Bit`; `T_Frame_Maximum(N) = 1.4·(34 + 10·(N+1))·T_Bit` (LIN 2.3.2).
All comparisons use rationals or integer nanoseconds scaled to avoid rounding (1.4 = 7/5, `T_Bit` = 1/19200 s): never binary floating point.

| N (data bytes) | nominal bits | `T_Frame_Maximum` | smallest valid slot at `T_act` = `T_decl` = 1 ms, jitter 0 |
|---|---|---|---|
| 1 | 54 | 3937.50 µs | 4 ms |
| 2 | 64 | 4666.67 µs | 5 ms |
| 3 | 74 | 5395.83 µs | 6 ms |
| 4 | 84 | 6125.00 µs | 7 ms |
| 5 | 94 | 6854.17 µs | 7 ms |
| 6 | 104 | 7583.33 µs | 8 ms |
| 7 | 114 | 8312.50 µs | 9 ms |
| 8 | 124 | 9041.67 µs | 10 ms |

**Two time bases (LP-3.1, corrected 2026-10-17).** `T_decl` is the LDF's declared time base, `T_act` the actual period of the `l_sch_tick` call (`time_base_ms`, default `T_decl`). The slot count of
a schedule entry is `n = delay / T_decl`, an exact integer 1..255 in the track A core (an 8-bit field) (V-12a); it lasts `n·T_act` on the wire.
**Slot rule (LP-3.2).** A slot is valid iff `n·T_act > jitter + T_Frame_Maximum(N)` (strict) (V-12b). Boundary vector: `T_decl = T_act` = 0.125 ms, jitter 0, N = 4:
`T_Frame_Maximum` = 6.125 ms = 49 bases exactly, so **n = 49 is invalid and n = 50 is valid** (a rule written with ≥ or ceil accepts 49).
Legacy-timing vector: `T_decl` = 1 ms, `T_act` = 1.0833 ms (read exactly as written): a `delay 10 ms` slot is n = 10 and lasts 10.833 ms; it is valid for N = 8 (9.0417 ms < 10.833 ms); the schedule `Op`
of the J3068/2 LDF (52 declared ms) lasts 56.33 ms and passes V-17 and V-18.
**LDF-level slot checks:** the same two statements with `T_decl` in place of `T_act` (V-12a: `n` an exact integer; V-12c: `n·T_decl > jitter + T_Frame_Maximum(N)`) are properties of the LDF and are checked for every interface whatever its role (LIN 9.2.5).
**Go-to-sleep slot (LP-8.2):** the smallest n with `n·T_act > jitter + T_Frame_Maximum(8)` (10 ms at `T_act` 1 ms, jitter 0; 9 ticks = 9.75 ms at 1.0833 ms).
A schedule's **period** is the sum of `n·T_act` over its slots (V-17, V-18). `LIN_LIx_TIME_BASE_US` is `T_act` rounded to the nearest microsecond; validators use the exact value.

## 3. Protected identifier and checksum (LP-2.3, LP-2.4)

`P0 = ID0 ^ ID1 ^ ID2 ^ ID4`, `P1 = ~(ID1 ^ ID3 ^ ID4 ^ ID5)`, `PID = ID | P0<<6 | P1<<7`.
Vectors (computed from the formula): id → PID: `0x00→0x80`, `0x01→0xC1`, `0x02→0x42`, `0x03→0x03`, `0x0F→0xCF`, `0x10→0x50`, `0x3B→0xFB`, `0x3C→0x3C`,
`0x3D→0x7D`, `0x3E→0xFE`, `0x3F→0xBF`.
Checksum = bitwise inverse of the sum of the bytes with end-around carry; enhanced adds the PID first. Vectors: data `4A 55 93 E5`: classic `E6`;
enhanced with PID `0x3C`: `AA`; enhanced with PID `0xCF` (id 0x0F): `17`. The go-to-sleep frame (id 60, data `00 FF FF FF FF FF FF FF`, classic) has checksum `00`.

## 4. Signal packing (LP-5.1)

Bit *b* of the frame (b = 8·byte + bit-in-byte, bit 0 = LSB of byte 0) is transmitted in increasing b. A scalar signal of `size` bits at `offset` occupies
frame bits `offset .. offset+size−1`, its LSB at `offset`. The signal value is `Σ bit(offset+i)·2^i`. A byte array of `size/8` bytes at `offset` (a multiple of 8)
occupies data bytes `offset/8 ..`, element *i* at byte `offset/8 + i` (LP-5.6). Reference implementation for tests: a bit-level reader/writer written
independently of the emitted C. A write MUST change only the signal's own bits.

## 5. Handles and layout (track A emission; a core of another design defines its own)

Deterministic, so identical inputs give identical bytes: frames of an interface ordered by id, then the go-to-sleep entry last; signals ordered by name;
schedule slots in LDF order; schedules ordered by name after the two built-in ones (`LIN_NULL_SCHEDULE`, `GOTO_SLEEP_SCHEDULE`). Frame handles, schedule handles,
buffer offsets and flag offsets are global over interfaces; each interface owns a contiguous, disjoint range (`lincp-profile.md` LP-9.1). **The initial buffer of every frame is all ones, over which the initial value of each signal instance is packed** (LP-5.7: LIN 2.3.3 and J3068 Appendix D make every bit no signal covers recessive).
A write changes only the signal's own bits (§4), so those bits stay 1 on the wire. Example: a 2-byte frame with one 4-bit signal of initial value 5 at offset 0 starts as `F5 FF`.

## 6. Generated names (carried-over interface)

`LIx_<schedule>`, `LIx_<frame>` as needed; accessors `l_<type>_<rd|wr>_LIx_<S>`; per-frame accessors for multi-frame signals `…_LIx_<S>_<F>`; frame flags
`l_flg_<tst|clr>_LIx_<F>_flag`. Names are the single list in `interface-names.md`; the model rejects any collision (V-09), including `S_F` equal to another
signal's name, a frame and a signal with the same name when both produce flags/accessors, and any name starting with a reserved prefix (`LI0_`, `LI1_`, `l_`, `lin_`, `LIN_`)
that the LDF author did not get from the generator.

## 7. Validators

Severity **E** stops generation (nothing written), **W** prints a warning, **I** is an informational line printed only with `--verbose`; exit status unchanged for W and I. Every message starts `file:line:`; the file is the one holding the text at fault.

| ID | Rule | Sev | Spec |
|---|---|---|---|
| V-01 | Names unique within nodes, signals, frames, schedules (nodes also across Master and Slaves) | E | LIN 9.2 |
| V-02 | Scalar size 1..16; byte-array size 8..64 in whole bytes | E | LIN 9.2.3.1 |
| V-03 | Initial value fits; array initial list length = size/8, each 0..255 | E | LIN 9.2.3.1 |
| V-04 | Publisher and subscribers exist in the node set; exactly one publisher | E | LIN 2.2.1 |
| V-05 | Frame id 0..59 and unique; size 1..8; names `MasterReq`/`SlaveResp` not used for frames | E | LIN 9.2.4.1 |
| V-06 | Frame signals exist, are published by the frame's publisher, lie inside the frame, do not overlap, appear at most once; byte arrays byte-aligned | E | LIN 9.2.4.1, 2.2.3 |
| V-07 | Schedule slots name declared unconditional frames; `LIN_NULL_SCHEDULE`/`GOTO_SLEEP_SCHEDULE` not declared by the LDF | E | LIN 9.2.5 |
| V-08 | `response_error` names a one-bit scalar signal published by that slave | E | LIN 9.2.2.2 |
| V-09 | Generated names do not collide (§6) | E | this spec |
| V-10 | Interface node exists; a commander's node is the Master, a responder's a Slave | E | LP-1.2 |
| V-11 | Interface `baud` (if given) equals the LDF speed, which is 19.2 kbit/s | E | LP-2.1 |
| V-12 | (a) every delay is a whole multiple `n` of the LDF's declared time base `T_decl`, 1 ≤ n ≤ 255; (c) `n·T_decl > jitter + T_Frame_Maximum(N)`: (a) and (c) are checked for the LDF of **every** interface whatever its role; (b) `n·T_act > jitter + T_Frame_Maximum(N)` with the actual period `T_act`, commanders only | E | LP-3.1, LP-3.2 |
| V-13 | All commanders share one actual `T_act` (E); a responder has none, so `time_base_ms` on a responder is an error (E); `T_act` differing from `T_decl` by more than 1 % (W, never an error; **one line per distinct (`T_act`, `T_decl`) pair, naming every interface that uses it**) | E, W | LP-3.1, LP-4.3, LP-9.4 |
| V-14 | Placement keys (section, const policy) equal on LI0 and LI1 (track A shares arrays) **For `core.kind = "lite"`: lifted: the lite core's state is per interface, so the placement keys may differ per interface (`lite-core.md` section 6)** | E | LP-13 G-2 |
| V-15 | Capacity limits of the chosen core that a profile design can reach (track A: 254 schedule tables **counting the two built-in ones**, 254 slots per schedule, 254 signal flags if enabled, 65535 idle ticks). The core's frame-entry and buffer-byte limits cannot be reached (at most 122 entries and 960 bytes on two interfaces) and are not validators **For `core.kind = "lite"`: the lite core's own limits: frames per interface 254, schedules 254 counting the built-in ones, slots per schedule 254, `k_idle` 65535** | E | LP-12 |
| V-16 | A responder whose node has `response_error`: track A does not wire it (accepted deviation) **For `core.kind = "lite"`: not emitted: the lite core wires `response_error`** | I | LP-7.2, G-1 |
| V-17 | J3068 schedule period is an integer multiple of 20 ms or of 1/60 s, formal check on the exact sum (J3068 LDFs only: a schedule named `Ver`, `Init` or `Op` exists); **in addition a period within one `T_act` of such a multiple is a warning** | E (`profile_checks="warn"`: W); near miss: W always | LP-3.5a |
| V-18 | Schedule `Op`: `SeStatus` or `EvStatus` gap longer than 1000/9 ms = 111.11… ms, compared exactly (wrap-around included), when those frames exist | E (`warn`: W) | LP-3.5b |
| V-19 | Idle timeout: responder 4..10 s configured (checked first) **and a realised interval (n·U, (n+1)·U], n = ⌈T_cfg/U⌉, with `n·U ≥ 4 s` (closed) and `(n+1)·U < 10 s` (open)** (for every kind of last event, which needs a core whose idle count runs through a header or a response cut off and is not restarted by a timeout: the lite core, and the open core with patch 0008, G-20): the standard's conformance test is strict at both ends, 4 s < t < 10 s, and a late event report only adds to the upper end, so no port can sit on it (a window closed at the upper end would accept a realised 10.000 s exactly); the message names the interval and the end that failed. **Warning** (never an error) when an accepted configuration has **less than 1 ms** to either end, `n·U − 4 s < 1 ms` or `10 s − (n+1)·U < 1 ms`, exact arithmetic, the message naming both margins. Commander: disabled (`0`); on the stock track A core a commander gets the maximum counter and **one** warning per build naming the commander interfaces, not one per interface. **For `core.kind = "lite"`: the commander row has nothing to emit; the responder rule is as written with the counter `k_idle = n + 1` (`lite-core.md` section 5)** | E / W | LP-8.3, LP-8.4 (LIN 2.6.3), G-9 |
| V-20 | `LI0` and `LI1` use different hardware instances (unless the second is `inert`) | E | LP-9.1 |
| V-21 | An `inert` interface has no role-specific options (`config.md` §4) | E | LP-9.6 |
| V-22 | A signal mapped to no frame | W | ldf-subset §3.4 |
| V-23 | A responder node has no `response_error` attribute (LIN 9.2.2.2 makes it mandatory for a LIN 2.x slave, but track A cannot wire it anyway, G-1: accepted deviation, so **informational**; a core that wires it natively, track B, raises this to a warning) **For `core.kind = "lite"`: a warning, as the row says for a core that wires `response_error`** | I | LP-7.2, LIN 9.2.2.2 |

## 8. `frames.json` (test oracle; content, not byte layout)

Per interface: node, role, hardware instance, actual time base, frame range. Per frame: name, id, **PID**, length, publisher, subscribers, handle, buffer offset, flag
offset. Per signal instance: signal, frame, bit offset, byte, bit-in-byte, width, kind, publisher, subscribers, buffer offset. Per schedule: handle and slots
(frame id, delay in time bases). It is generated, never hand-written, and the tests compare it with hand-checked tables and with J3068 Appendix D (the frame-id
table is the independent oracle that would have caught the swapped EvID/SeID: `EvID` = 15, `SeID` = 16).

## 9. Output obligations

Every generated file carries `Generated by lin-tools <version> from sha256:<digest>`, the SPDX line and the copyright line; no timestamps, paths or host names; the digest
covers the LDF bytes (per interface, in order) and the configuration bytes. C90-safe constructs only. Same inputs, same bytes, on any host (T:deterministic_output).

**The application-names header declares the API.** `lin_app_names.h` brings the prototypes of the functions of `interface-names.md` section 1 that the build's roles provide into scope (`l_sys_init`, `l_ifc_init`, `l_ifc_wake_up`, `l_ifc_read_status` always; `l_sch_set`, `l_sch_tick` when an interface is a commander) by including the core's API header
after the generated configuration header, and says so in its own comment. A translation unit that includes only that header and calls those functions must compile with implicit function declarations treated as errors (`-Werror=implicit-function-declaration`; C1801 on CodeWarrior) for a commander, a responder and a two-commander build. A header that
claims to be sufficient and is not is a defect of the generator, whatever the host benches include by themselves (`T:app_names_declares_the_api`). In a build with no commander interface `l_sch_set` and `l_sch_tick` are not declared and a call is a compile error (`T:responder_only_has_no_schedule_api`).
