<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# C1 report: semantic correctness of the generator (independent oracle, validator matrix, and code review of `model.py` and `ldf.py`)

Scope: the generator's semantics, reviewed with the harness in `tests/review/c1/` against an independent oracle (`tests/review/oracle.py`), plus a line-by-line review of `model.py`, `ldf.py`, `config.py`,
`generate.py` and `lexer.py`. Every headline number is from one frozen copy of the generator tree; line numbers refer to that tree.

## 1. Result in one paragraph

On the code as reviewed the generator is **correct on everything my independent oracle can express**. 5,100 seeded random valid cases (all frame ids, sizes 1..8, scalars 1..16 bits at
offsets that cross bytes, byte arrays, signals in several frames, one and two interfaces, every role pair, `inert`, one or two LDFs, `signal_flags`, section placement,
`const_tables`, idle timeouts, `timeout_unit_us` from 1 to 65535, declared time bases 0.001 .. 20 ms, actual time bases from 0.5x to 2x including 1.0833, jitter including values that
put `n * T_act` exactly on `jitter + T_Frame_Maximum`) agree with the oracle on every PID, id, length, handle, buffer offset, flag offset, initial byte, bit position, slot count,
go-to-sleep slot, `TIME_BASE_US`, idle count, handle numbering and V-13/V-17/V-18/V-19/V-22 outcome; 3,308 invalid variants are all refused; and 771 compiled C programs (about 60 random
writes each, plus reads, pokes and flag operations) never changed a bit outside the written signal. **I found no semantic defect in the tables or the accessors.**
The defects below are at the edges: tracebacks, silently accepted malformed LDF text, and line numbers. One is MAJOR (a duplicated `Master:` line silently replaces the first), the rest MINOR.

## 2. What I did, with numbers

| Part | Work | Numbers |
|---|---|---|
| 1 | `tests/review/c1/prop_generator.py` with `rmodel.py`, `oracle_gen.py`, `cacc.py`: own random model, LDF and TOML text rendered by the harness, oracle = `tests/review/oracle.py` (`pid`, `pack`, exact slot arithmetic) + `oracle_gen.py` | **headline run: seeds `101,102,103`, 1,700 cases each = 5,100 valid-case runs** (4,655 accepted by generator and oracle, 445 refused by both: V-15 idle ticks, go-to-sleep slot above 255, V-17/V-18, V-09), **3,308 derived invalid variants**, **771 C programs** (46,890 random writes through the generated macros; clang `-std=c99 -O1 -Wall -Wextra`, ASan+UBSan on one in four; 0 warnings from generated files), 153 s on 9 jobs. Earlier runs while building the harness: seeds 11,12,13 on an earlier tree (5,100 cases, 3,317 invalid, 610 C programs; 1,155 cases fell in the old/new time-base difference and the code followed the old rule: known state, now gone), seeds 1, 5, 7 (several thousand more cases while the harness was developed). Seeds are in `README.md`; case `S:N` is `rmodel.make_case("S", N)` |
| 1 | invalid variants | 28 kinds: one-nanosecond-off delay, equality at the strict boundary (a jitter is chosen so that `n * T_act == jitter + T_Frame_Maximum` exactly, N in 1/4/7), n = nmin - 1, n = 256, n = 0, overlap, id 60/61/64/100, duplicate id, size 0/9, scalar 17, init too big, unaligned array, signal outside the frame, duplicate names, unknown frame/node, role swap, same hardware, `time_base_ms` on a responder, idle outside 4000..10000. Each refused with a message of the expected class; for V-12b the "smallest valid slot" in the message is compared with the oracle. Valid cases include the slot one step inside the boundary (n = nmin) in 45 % of slots and n = 255 |
| 1 | `exhaustive_layouts.py`: every scalar layout through the generated macros | frame sizes 1..8 x widths 1..16 x every offset = **3,676 layouts** in 62 LDFs, five values each plus random received bytes, **29,408 write/poke steps** with the whole global buffer compared after each: 0 failures (the random run above does not need to be lucky about a corner) |
| 1 | kill rate of the harness (43 deliberate bugs in a scratch copy of `src/lingen`) | **42 of 43 mutants killed** (the 43rd, "V-18 gap `>` to `>=`", is equivalent: 1000/9 ms is not a terminating decimal, so no LDF can sit on the limit). Mutants: PID parity bits, T_Frame_Maximum factor, strict slot rule, floor-plus-one against ceiling, V-13 `>=`, idle floor against ceiling, buffer/flag offsets, tick range 254, 1/60 s as 16.667 ms, status gap 111 ms, wrap-around, go-to-sleep for 7 bytes, slot-count limit, hardware count, subscribed-only instances, scheduled frames, id and schedule order, `TIME_BASE_US` floor, commanders with different bases, V-14 without `const_tables`, id 60, size 9, one bit past the frame, unaligned array, overlap, idle limits, the id table without go-to-sleep, read shift, `l_bool` write, write-mask and read-helper C mistakes, JSON bit offset, initial buffer shift and array order, go-to-sleep response, V-19 once per build, publisher kept among frame subscribers. 4 were killed only by `validator_matrix.py` (status gap 111 ms, 255 slots, commanders with different bases, V-14 `const_tables`), the others by the property run. Mutants 1-6 were run with an earlier version of the harness; number 42 needed a harness extension (a signal that lists its own publisher as subscriber) and was re-run |
| 2 | `validator_matrix.py`: V-01 .. V-23 | 208 rows (firing case and nearest non-firing case), exact messages, `file:line` checked against a marker: `docs/reviews/parts/c1-validator-matrix.md` |
| 3 | `real_ldfs.py` and an LDF census over six real-world LDFs; line-by-line review of `model.py`, `ldf.py`, `config.py`, `generate.py`, `lexer.py` | 68 generator runs; census: "6 LDF files, protocol 2.1, 19.2 kbps, Diagnostic_frames/signals and Signal_encoding_types/representation in all six, no schedule command" |

Method notes. (1) Driving `python3 -I -m lingen ...` with `PYTHONPATH=src` cannot import the package, because `-I` ignores `PYTHONPATH`. `python3 -m lingen` with `PYTHONPATH=src`
(as `tests/test_cli.py` does) works, and the harness imports `lingen.generate.generate` in-process like `tests/support.py`. (2) `gcc` on the review machine is Apple clang; there was no real gcc and no
16-bit-`int` target, so the `-std=c90 -pedantic -Werror` and integer-width audit is not covered here. (3) The oracle has two modes: `spec` (revision 3: slot count from the *declared* base, wire time from the *actual* base)
and `legacy` (the rule the generator had before that rule changed). On the tree as reviewed `--strict-r35` reports 0 KNOWN_STATE: the 1,096 of 5,100 cases in which the two rules differ all follow the spec.

## 3. Part 1: what was compared

No mismatch on the tree as reviewed. Per case, against my own model and `oracle.py`:
`frames.json` (every field of every interface, frame, signal instance, schedule and slot: ids, PIDs, lengths, publishers, subscribers, handles, buffer and flag offsets, bit, byte, bit-in-byte, width, kind, `accessible`, ticks, wire delay, `time_base_us`, `frame_start`, `schedule_start`, inert fields);
`lin_cfg.h` (all counts and per-interface macros: `LIN_NUM_OF_IFCS` and friends with an inert interface, `HARDWARE_INSTANCE_COUNT`, `TIME_OUT_UNIT_US`, `LIN_LIx_TIME_BASE_US`);
`lin_cfg.c` (initial frame-data buffer byte for byte; the id lists `s_lin_ids_LIx`: the C tables hold ids and the core derives the PID, the PIDs appear only in row comments, which I compared as well; frame table rows; protocol rows: frame count, `frame_start`, idle ticks, schedule count and start, interface indices; schedule table; every schedule data row including the go-to-sleep data `00 FF*7`; `g_lin_virtual_ifc`; `g_lin_hardware_ifc`);
`lin_app_names.h` (handles with an inert interface, schedule ids 255 / 0 / handle, frame-flag macros use the right handle, inert macros constant);
the warnings as a set (V-13 interfaces, V-19 once, V-22 per signal, V-17/V-18 under `profile_checks = "warn"`).
Accessors: a write of any width at any offset changes only the signal's own bits (whole global buffer compared after every write; `g_lin_frame_updating_flag_tbl` back to 0), per-frame and plain names of multi-frame signals follow LP-5.4/5.5, arguments are evaluated once
(side-effecting argument, also on inert interfaces), inert reads return the LDF initial value, frame and signal flag macros hit the right handle and index, bytes poked into the buffer (a "received" frame) read back correctly through every accessor.
The flag layout beyond "contiguous, disjoint, per interface in order" is the generator's own convention; my oracle uses the same rule and the spec is silent.

Spec-silent choices the harness had to make (a spec change would change the harness, not the finding): schedules are ordered by code-point order of the name; idle ticks round up; a value wider than the signal written through `l_u8_wr` is truncated (the spec requires only that other bits are untouched);
the plain read of a published multi-frame signal is compared only while all instances agree.

## 4. Part 2: validator matrix

`docs/reviews/parts/c1-validator-matrix.md`. Headlines: all 23 validators fire with the right severity (E, W, or I with `--verbose`) and the line points at the construct, except RV-C1-06; every boundary vector gives the spec's answer
(0.125 ms with N = 4: 49 refused, 50 accepted; 1.0833 against 1 ms accepted with n = 10, one V-13 warning, `LIN_LI0_TIME_BASE_US 1083U`, go-to-sleep 9 ticks; n = 255 and 256; V-13 at 0.99 %, exactly 1 %, 1.01 % both ways; V-17 at 20, 50, 100 ms and the closest decimals to 1/60 s;
V-18 at 111.1, 111.11, 111.12, 111.2 ms; V-19 at 3999, 4000, 10000, 10001; V-15 at 254/255 slots, flags, tables and 65535/65536 idle ticks); the nine canonical `unsupported` strings are exact. Dead checks: V-15 "254 frame entries" and "65535 buffer bytes" (at most 122 entries and 960 bytes can exist), `model.py:155-156`;
spec rules not implemented: RV-C1-07, -08, -09; checks the spec does not state: listed in the matrix document.
Test gaps in the existing tests (`tests/test_config_and_slot_rules.py`, `tests/test_validators.py`): no test of the V-18 decimal edges (111.1 / 111.11 / 111.12 / 111.2 ms; only 130 ms), none of V-13 at 0.99 % / exactly 1 % / 1.01 %, none of the exact-equality slot built with a jitter, none of 254 slots / 254 flags as *accepted* cases or of 65535 idle ticks as accepted.
Those vectors are in `validator_matrix.py` and can be lifted into `tests/`.

## 5. Part 3: real LDFs and code review

**Real LDFs** (names only; the pairs `J3068-1/-1B`, `J3068-2-osb-LI0/-LI1`, `J3068_20kbpsVer11_3/-3B` are byte-identical within each pair; the "20kbps" files declare 19.2 kbps). 68 runs: commander on `EVSE_Master`, responders `VehicleAC_charger_slave` and `Cable_Slave`, two commanders on one LDF and on the two `osb` LDFs, two responders, commander + inert commander, mixed roles both ways,
with the declared 1 ms, with `time_base_ms` 1.0833 and 1.08, with and without `core.patches`: **0 refusals.** The only messages are the two warnings the spec designs, V-19 (once per build) and V-13 (1.0833 against 1 ms, once, naming both interfaces of a dual build). So the strict rules are not too strict for these files, and there is no refusal to justify against the standard.
The J3068 checks pass with room and agree with the LDF author's own comment: periods at 1 ms / at 1.0833 ms: `Ver` 44 / 47.67, `Init` 94 / 101.8, `Op` 52 / 56.33, `Op3` 72 / 78, `Op252` 212 / 229.7, `Op252Req` and `Op252Resp` 132 / 143.0 (the comment says "~143 ms"); none is a multiple of 20 ms or 50 ms; `SeStatus` and `EvStatus` recur within 56.33 ms in `Op`.
J3068 8.5.1.2 and 8.5.1.3 (edition 2024-09) are encoded faithfully by LP-3.5.
Too lax: nothing in these six files is accepted that should not be. Constructs present in the files that `ldf-subset.md` ignores: `Diagnostic_signals`, `Diagnostic_frames`, `Signal_encoding_types`, `Signal_representation`, and every Node_attributes entry except `response_error`.
One citation issue (NIT): the V-19 message and LP-8.4 attribute "a commander must not sleep on bus inactivity" to J3068 10.1.1.2; that clause says the SE goes to sleep after reading EvAwake = 0 and sending go-to-sleep commands (10.1.3 says the SE decides to wake); the inactivity rule is ISO 17987-2 5.4 for slaves (text not available to me). The conclusion is sound, the clause number is weak.

**Code review** (line numbers of the generator tree as reviewed; prime suspects first).
* Exact arithmetic: every decision is `Fraction`: `frame_max_time_ms` (40), `min_slots` (`need // time_base_ms` is a Fraction floor, `int()` of an exact value), the strict slot test (600), V-13 (548), V-17 (623), V-18 (640), `time_base_us` (half up, 380-384), idle ticks (506, integer ceiling). No `float` takes part in a decision; `float` appears only in messages (`_ms`, 650-654: `%g`, six digits: RV-C1-01), JSON and C comments.
  `int()` truncations are all on exact values (594, and 452 in `min_slots`). TOML floats were read through `Fraction(str(float))` until `_exact_float` replaced it (RV-C1-10, closed in the tree; the reproducer is kept as a regression test).
* Off-by-one: 59/60, 254/255, 255/256, 65535/65536 all behave as intended (matrix); `1 <= ticks <= 255` matches the core's 8-bit `delay_integer`, `len(sd.slots) > 254` matches `num_slots`.
* `ldf.py`: `parse_nodes` (263-288) never checks for a repeated `Master:` or `Slaves:` (RV-C1-08); `parse_node_attributes` (359-378) accepts any keyword (RV-C1-07); `parse` (188-255) does not enforce the section order and `build_bus` (151-154) does not require `LIN_language_version` (RV-C1-09); a frame *named* `DataDump`, `FreeFormat`, ... is taken for a schedule command (395; harmless, no reproducer).
* `lexer.py` 88, 101-103: `ch.isdigit()` is true for characters `[0-9]` does not match: AttributeError (RV-C1-04).
* `generate.py`: reading the configuration (65) and creating/writing the outputs (89-93) are outside the `GenError` handling (RV-C1-02, -03); `by_base.setdefault` keeps the first of two `--ldf` files with one base name (RV-C1-12).
* `config.py` `_scan_lines` (96-109): line mapping fails for dotted keys, inline tables, quoted keys (RV-C1-05).
* Stale comment: the `emit_names.py` module docstring says a frame flag wins over a signal flag of the same name "and a warning is issued"; the code, V-09 and GENERATOR.md raise an error (NIT).
* Dead code and unreachable limits: in the matrix document (`model.py` 155-156, the `< 0` half of 243, `_ms` OverflowError, V-15 frame/buffer limits). No other unhandled branch found.

## 6. Defects

| ID | Sev | Component | Title | Expected vs actual (location) | Reproducer |
|---|---|---|---|---|---|
| RV-C1-01 | MINOR | generator | V-12 messages print milliseconds with `%g` | a delay of 10.000001 ms is reported as "delay 10 ms ... is not a multiple of the 1 ms time base"; expected the value as written (`model.py:650-654`, used at 591-593, 604-608) | `tests/review/repro_RV-C1-01.py` |
| RV-C1-02 | MINOR | generator | missing or unreadable `--config` ends in a traceback | expected `file:1: cannot read ...`, exit 1 (`generate.py:65`) | `repro_RV-C1-02.py` |
| RV-C1-03 | MINOR | generator | an `--out` that cannot be created or written ends in a traceback after the validation | expected a message and exit 1 (`generate.py:89-93`) | `repro_RV-C1-03.py` |
| RV-C1-04 | MINOR | generator | a non-ASCII digit (U+00B2, U+0663, U+2467 ...) in an LDF crashes the tokenizer (AttributeError) | expected `file:line: unexpected character` (`lexer.py:88, 101-103`) | `repro_RV-C1-04.py` |
| RV-C1-05 | MINOR | generator | configuration errors say line 1 for valid TOML with dotted keys, inline tables or quoted keys | `config.md` "every error names the line of the key" (`config.py:96-109`) | `repro_RV-C1-05.py` |
| RV-C1-06 | MINOR | generator | V-15 aggregate errors (flags, schedule tables, frame entries, buffer) always at config line 1; the go-to-sleep-slot error blames the config's interface table when the time base is the LDF's `Master:` line | `model.md` section 7 "the file holding the text at fault" (`model.py:711-716, 733-741`) | `repro_RV-C1-06.py` |
| RV-C1-07 | MINOR | generator | unknown Node_attributes keywords are accepted (a typo of `response_error` is dropped silently) | `ldf-subset.md` 3.6 "any other keyword is a syntax error" (`ldf.py:359-378`) | `repro_RV-C1-07.py` |
| RV-C1-08 | **MAJOR** | generator | a second `Master:` (or `Slaves:`) line silently replaces the first: the tables use the second master's time base | one Master and one Slaves entry; expected a syntax error (`ldf.py:263-288`) | `repro_RV-C1-08.py` |
| RV-C1-09 | MINOR | generator | `LIN_language_version` may be missing; top-level sections may come in any order | `ldf-subset.md` 2 and 3.1 (`model.py:151-154`, `ldf.py:188-255`) | `repro_RV-C1-09.py` |
| RV-C1-10 | MINOR, **closed in the tree** | generator | `time_base_ms` was read through a binary float | `config.md` section 3 "read exactly as written": 0.12500000000000000001 was read as 0.125 and a valid slot refused (`config.py` line 238 before `_exact_float`, now 248); reproducer exits 0 now | `repro_RV-C1-10.py` |
| RV-C1-11 | MINOR | generator, spec | idle timeout rounded up to ticks without regard to the 4..10 s window | 10000 ms at `timeout_unit_us = 3000` gives 3334 ticks = 10.002 s, above LP-8.3's 10 s (`model.py:506`); spec silent on the rounding direction | `repro_RV-C1-11.py` |
| RV-C1-12 | MINOR | generator | two `--ldf` files with the same base name: the second is silently ignored; an `--ldf` no interface selects is not reported | `generate.py:36-37` (`setdefault`), 31-53 | `repro_RV-C1-12.py` |

Counts: 0 BLOCKER, 1 MAJOR, 11 MINOR (one closed in the tree), 0 NIT with a reproducer. NITs without a reproducer: `baud = 19200.0` is refused as not an integer (V-11 says "equals the LDF speed"); some messages lack the `V-nn:` tag; the stale `emit_names.py` docstring; the J3068 10.1.1.2 citation; a frame named like a schedule command; a UTF-8 BOM at the start of an LDF is refused with "unexpected character '﻿'" (spec silent on encoding; Windows editors write a BOM).
Run them all: `for f in tests/review/repro_RV-C1-*.py; do python3 -I $f >/dev/null; echo "$f $?"; done` (11 exit 1, RV-C1-10 exits 0, about 4 s in all).

## 7. What I could not do

* No real gcc, no 16-bit target, no `-std=c90 -pedantic -Werror` audit (not covered by this review). The C programs ran under Apple clang only.
* The harness cannot check what the spec leaves open (rounding, ordering, flag layout beyond contiguity); those choices are named in section 3.
* Re-run `prop_generator.py --strict-r35` and `validator_matrix.py` after any change to the generator (`tests/review/c1/README.md`). The headline run used one frozen copy of the generator tree.
* Equivalent mutants (no decimal input can tell them apart): "V-18 gap `>=`" (1000/9 ms is not a terminating decimal) and the go-to-sleep "floor+1 against ceiling" (only the V-12b message differs, which the harness checks).

## 8. Files

The harness is in `tests/review/c1/` (see its `README.md`); the reproducers are `tests/review/repro_RV-C1-01.py` .. `repro_RV-C1-12.py`.

## Addendum: checks against LIN 2.2A

* The NIT about the citation of J3068 10.1.1.2 for "a commander must not sleep on bus inactivity": the inactivity rule is **LIN 2.2A 2.6.3** (a slave enters bus sleep after 4 s to 10 s of bus inactivity; no rule for a master), so the conclusion is sound and the citation should be 2.6.3 (J3068 10.1.1.2 only says the SE sleeps after sending go-to-sleep commands).
* RV-C1-09 (sections may come in any order, `LIN_language_version` may be missing) is supported by the standard: LIN 2.2A 9.2 gives the overall syntax with a fixed order as normative; the language version is not optional.
* Byte arrays (LP-5.6): LIN 2.2A 9.2.3.1 gives the initial value of a byte array in big-endian order (most significant byte first) and 2.2.3 maps array bytes from the lowest numbered data byte; the text still allows both readings.
* C1's oracle and the generator both fill bits that no signal covers with 0; LIN 2.2A 2.3.3 requires 1 (defect RV-B-08): the harness agrees with the generator on this point because it used the same convention (`spec/model.md` section 5), so its 0 mismatches do not contradict the finding.
