<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# C1: validator matrix V-01 .. V-23

> **Status.** Review report from October 2026, written against the repository as it stood then. Every defect in it is tracked in [`../DEFECTS.md`](../DEFECTS.md), where its status is measured by running its reproducer; all rows from this report are FIXED there. Line numbers, counts and 'present' or 'exits 1' statements below describe the reviewed tree, not today's sources. The tables of section 2 were regenerated from the harness on the current tree (see "Regenerated").

Scope: the validators V-01 .. V-23 of the generator, each with a firing case and the nearest non-firing case. Every row is run by `tests/review/c1/validator_matrix.py` (208 rows, re-runnable in seconds); the tables below are its output
(`--md`), messages are copied character for character, with the file names `bus.ldf` and `gen.toml` the harness uses. "line" is the `file:line` the message
carries and whether it equals the line of a marker string the harness puts in the text (the line of the construct at fault), not a line the generator reported.
Result **refused / accepted / warned xN / info xN** means the generator behaved as the spec says for that row; a row that does not is listed at the start of section 2.

**Regenerated.** The tables of section 2 are the output of `python3 -I tests/review/c1/validator_matrix.py --md FILE` on the current tree (208 rows, under a second), so their messages and line numbers are current. The harness still carries the expectations of the first review, so it flags 9 rows as differing from them; they are listed at the start of section 2 and are the places where the generator changed after that review: the `baud = 19200.0` NIT of section 1, the V-15 aggregate errors (placed at the text at fault since RV-C1-06 was fixed), the V-19 upper end (open since RV-B-09 was fixed) and the V-17 and V-18 warnings for a period within one time base of a multiple of 20 ms. Section 1 below is the first review's summary and is kept as a record; rerun the harness before quoting a message.

## 1. Summary

* 208 rows, **207 behave as the spec text says**. The one deviation is a NIT (`baud = 19200.0` is refused as "not an integer"; V-11 only says "equals the LDF speed").
* Every one of V-01 .. V-23 fires on a minimal input, with the right severity, and the line points at the text at fault, **with two exceptions that are defects**:
  the aggregate V-15 limits (signal flags, schedule tables) and the go-to-sleep slot error are not placed at the text at fault (RV-C1-06, since fixed).
* The nine canonical `unsupported` strings of `spec/ldf-subset.md` section 5 are produced character for character (rows "canonical text").
* Boundary vectors, all as the spec says: 0.125 ms base with N = 4 (n = 49 refused with the message naming 50 as the smallest valid slot, n = 50 accepted, n = 48 refused);
  jitter 0.875 ms with N = 4 (n = 7 is equality, refused; n = 8 accepted); `time_base_ms = 1.0833` against a declared 1 ms (accepted, n = 10, V-13 warning exactly once, wire time 10.833 ms,
  `LIN_LI0_TIME_BASE_US 1083U`, go-to-sleep slot 9 ticks = 9.75 ms); 1.0835 gives 1084 (half up), 1.0834 gives 1083; a delay one nanosecond off a multiple (refused, but the message prints `10 ms`: RV-C1-01);
  n = 255 accepted and n = 256 refused; V-13 threshold: 0.99 % and exactly 1 % (above and below) no warning, 1.01 % warns (both directions); V-19 3999 and 10001 refused, 4000 and 10000 accepted;
  V-15 idle ticks 65535 accepted and 65536 refused; V-15 254 slots / 254 signal flags / 254 tables accepted, 255 refused.
* **Dead (cannot be triggered by any input)**: the V-15 limits "254 frame entries" and "65535 buffer bytes": LDF ids are 0..59, so an interface has at most 61 table entries (60 frames and the go-to-sleep entry),
  two interfaces at most 122 entries and 2 x 60 x 8 = 960 buffer bytes (row "all 60 ids on both interfaces" is accepted); the corresponding branches of `model.py` can never run.
  Also unreachable: the `LIN_speed` branch of `model.py` (the parser has already refused `LIN_speed`, and the text it would print is not the canonical one), the `fs.offset < 0` half of one condition (the lexer has no sign),
  the `OverflowError` branch of `_ms` (values are capped at 10^6 ms), and the "exactly one publisher" half of V-04 (the grammar makes it a syntax error, row "signal without a publisher").
* **Messages that deviate from the canonical strings**: none. **Messages without the V-id**: V-01..V-08, V-10, V-11, V-22, the "1..255 time bases" and "delay must be positive" forms of V-12 and the go-to-sleep error do not
  start with their `V-nn:` tag while V-09, V-12 (b and "not a multiple"), V-13..V-15, V-17..V-21 do. The spec does not require the tag; a uniform tag would make the table below greppable (NIT).
* **Rules in `spec/` that are not implemented**: the keyword list of Node_attributes (`ldf-subset.md` 3.6, "any other keyword is a syntax error": RV-C1-07, since fixed), the mandatory `LIN_language_version` and the fixed order of the
  top-level sections (`ldf-subset.md` 2 and 3.1: RV-C1-09), one `Master:` and one `Slaves:` entry (RV-C1-08). V-12 (a) and (b) are applied only to real commander interfaces: a responder-only or inert-commander build accepts
  a schedule whose delays are not multiples of the declared base or shorter than the frame (the spec wording of V-12 is role-agnostic).
* **Implemented checks that the spec does not state**: `timeout_unit_us` at most 65535, `hardware` at most 254, `baud` 1..1000000 and an integer, `idle_timeout_ms` at most 3 600 000, `time_base_ms` at most 10^6,
  time base, jitter and delay at most 10^6 ms, numbers of more than 40 characters or with an exponent beyond 30, a schedule with no slots, a schedule with more than 254 slots even when no commander uses it,
  Node_attributes for the master or for an unknown node, a repeated patch name, "no real interface", "at most one inert interface", `time_base_ms` on a responder (this one is V-13 in the spec).
* V-17 and the exactness of "an integer multiple of 1/60 s": the exact rational test is implemented. A decimal period can never equal k/60 s unless 3 divides k, so the 1/60 s rule fires only for periods that are multiples of 50 ms
  (row "period 50 ms" fires with "an integer multiple of 16.6667 ms"; the rows with 16.667 ms and 16.6667 ms, the closest decimals to 1/60 s, are accepted). With a time base of 1.0833 ms (itself an approximation of 13/12 ms)
  the exact test gives no protection against a period within a hair of 20 ms or 50 ms.
* V-18: the gap of exactly 1000/9 ms is not a terminating decimal, so `>` against `>=` is unobservable for any LDF (the mutant "gap >= limit" is equivalent). Constructible gaps: 111.1 ms (T = 0.1 ms) accepted,
  **111.11 ms accepted (needs T = 0.041 ms, 2710 ticks: no valid slot exists at 0.01 ms)**, 111.12 ms refused, 111.2 ms refused; frames twice in `Op`, wrap-around gap (121 ms refused, 111 ms accepted),
  `Op` without one of the two frames (the other is still checked), `OP` and `op` not checked (the gate is the exact names `Ver`, `Init`, `Op`).

## 2. Rows, per validator

The Markdown below is the output of `python3 -I tests/review/c1/validator_matrix.py --md FILE`. "sev" is the severity the spec gives (E stops generation, W warns, I only with `--verbose`).
For W and I rows the message column shows the matching warning or info line; for E rows the exception text.

### Rows that differ from the first review's expectations (9)

| validator | case | expected | result | message printed |
|---|---|---|---|---|
| V-11 | baud written as the float 19200.0 (spec: equals 19200) | OK | REFUSED | `gen.toml:5: baud must be an integer in 1..1000000` |
| V-19 | responder idle_timeout_ms = 10000 | OK | REFUSED | `gen.toml:9: V-19: idle_timeout_ms 10000 at timeout_unit_us 500 is 20000 ticks and realises the interval (10000 ms, 10000.5 ms] of bus inacti` |
| V-15 | 255 signal flags | E | WRONG LINE | `gen.toml:5: V-15: 255 signal flags exceed the core's 8-bit flag offsets (at most 254); set signal_flags = "none" or "subscribed", or use few` |
| V-15 | 253 LDF schedules + 2 built-in = 255 tables | E | WRONG LINE | `bus.ldf:23: V-15: 255 schedule tables (at most 254; the two built-in ones, LIN_NULL_SCHEDULE and GOTO_SLEEP_SCHEDULE, count for every comman` |
| V-17 | schedule Op, period 21 ms | OK | WARNED | `bus.ldf:28: V-17: schedule 'Op' repeats every 21 ms, within one time base (1 ms) of 1 x 20 ms (J3068 8.5.1.2: the period must not be a multi` |
| V-17 | one slot of 16.667 ms (T_decl 16.667 ms, whole microseconds): not a multiple of 1/60 s | OK | WARNED | `bus.ldf:28: V-17: schedule 'Op' repeats every 16.667 ms, within one time base (16.667 ms) of 1 x 20 ms (J3068 8.5.1.2: the period must not b` |
| V-17 | one slot of 16.6667 ms (T_decl 16.6667 ms: closest decimal to 1/60 s; not a whole number of microseconds) | OK | WARNED | `bus.ldf:28: V-17: schedule 'Op' repeats every 16.6667 ms, within one time base (16.6667 ms) of 1 x 20 ms (J3068 8.5.1.2: the period must not` |
| V-18 | Op: both status frames twice, period 161 ms, gaps 80/81 ms | OK | WARNED | `bus.ldf:28: V-17: schedule 'Op' repeats every 161 ms, within one time base (1 ms) of 8 x 20 ms (J3068 8.5.1.2: the period must not be a mult` |
| V-17 | T_decl 1 ms, T_act 1.0526315789 ms ... as decimal 1.05: declared 20 ms lasts 21 ms (no V-17); declared 19 ms lasts 19.95 ms | OK | WARNED | `bus.ldf:28: V-17: schedule 'Op' repeats every 21 ms, within one time base (1.05 ms) of 1 x 20 ms (J3068 8.5.1.2: the period must not be a mu` |

#### V-01

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| node name used by Master and a slave | E | `bus.ldf:7: node 'M' is declared more than once` | bus.ldf:7 | refused |
| signal declared twice | E | `bus.ldf:12: signal 'SigA' is declared more than once (first at line 10)` | bus.ldf:12 | refused |
| frame declared twice | E | `bus.ldf:20: frame 'FrameA' is declared more than once (first at line 14)` | bus.ldf:20 | refused |
| schedule declared twice | E | `bus.ldf:28: schedule table 'Norm' is declared more than once (first at line 24)` | bus.ldf:28 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) a frame with a signal's name (separate name spaces) | accepted |

#### V-02

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| scalar signal size 0 | E | `bus.ldf:10: scalar signal 'SigA' has size 0 (1..16 bits; byte arrays use { })` | bus.ldf:10 | refused |
| scalar signal size 17 | E | `bus.ldf:10: scalar signal 'SigA' has size 17 (1..16 bits; byte arrays use { })` | bus.ldf:10 | refused |
| byte array of 7 bits | E | `bus.ldf:10: byte array 'SigA' has size 7 (8, 16, ... 64 bits)` | bus.ldf:10 | refused |
| byte array of 72 bits | E | `bus.ldf:10: byte array 'SigA' has size 72 (8, 16, ... 64 bits)` | bus.ldf:10 | refused |
| byte array of 0 bits | E | `bus.ldf:10: byte array 'SigA' has size 0 (8, 16, ... 64 bits)` | bus.ldf:10 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) scalar size 16 | accepted |
| (non-firing) scalar size 1 | accepted |
| (non-firing) byte array of 64 bits | accepted |
| (non-firing) byte array of 8 bits (braces, not a scalar) | accepted |

#### V-03

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| initial value 256 in 8 bits | E | `bus.ldf:10: initial value 256 of signal 'SigA' does not fit in 8 bits` | bus.ldf:10 | refused |
| initial value 65536 in 16 bits | E | `bus.ldf:10: initial value 65536 of signal 'SigA' does not fit in 16 bits` | bus.ldf:10 | refused |
| byte array of 16 bits with one initial byte | E | `bus.ldf:10: byte array 'SigA' of 16 bits needs 2 initial bytes, found 1` | bus.ldf:10 | refused |
| byte array element 256 | E | `bus.ldf:10: byte array 'SigA' has an initial byte outside 0..255` | bus.ldf:10 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) initial value 255 in 8 bits | accepted |
| (non-firing) byte array elements 1 and 255 | accepted |

#### V-04

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| signal publisher not a node | E | `bus.ldf:10: signal 'SigA': unknown publisher node 'Ghost'` | bus.ldf:10 | refused |
| signal subscriber not a node | E | `bus.ldf:10: signal 'SigA': unknown subscriber node 'Ghost'` | bus.ldf:10 | refused |
| frame publisher not a node | E | `bus.ldf:14: frame 'FrameA': unknown publisher node 'Ghost'` | bus.ldf:14 | refused |
| signal without a publisher (grammar: exactly one publisher is syntax, not a validator) | E | `bus.ldf:10: expected ',' but found ';'` | bus.ldf:10 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) publisher also listed as subscriber (spec silent) | accepted |

#### V-05

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| frame id 60 | E | `bus.ldf:14: frame 'FrameA': id 60 is outside 0..59 (60 is the go-to-sleep command)` | bus.ldf:14 | refused |
| frame id 61 | E | `bus.ldf:14: frame 'FrameA': id 61 is outside 0..59 (60 is the go-to-sleep command)` | bus.ldf:14 | refused |
| frame id 64 | E | `bus.ldf:14: frame 'FrameA': id 64 is outside 0..59 (60 is the go-to-sleep command)` | bus.ldf:14 | refused |
| frame id 255 | E | `bus.ldf:14: frame 'FrameA': id 255 is outside 0..59 (60 is the go-to-sleep command)` | bus.ldf:14 | refused |
| duplicate frame id | E | `bus.ldf:17: frame 'FrameB': id 1 is already used by frame 'FrameA' (line 14)` | bus.ldf:17 | refused |
| frame size 0 | E | `bus.ldf:14: frame 'FrameA' has size 0 (1..8 bytes)` | bus.ldf:14 | refused |
| frame size 9 | E | `bus.ldf:14: frame 'FrameA' has size 9 (1..8 bytes)` | bus.ldf:14 | refused |
| frame named MasterReq | E | `bus.ldf:14: frame name 'MasterReq' is reserved for the diagnostic frames` | bus.ldf:14 | refused |
| frame named SlaveResp | E | `bus.ldf:14: frame name 'SlaveResp' is reserved for the diagnostic frames` | bus.ldf:14 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) frame id 59 | accepted |
| (non-firing) frame id 0 | accepted |
| (non-firing) frame id 0x3B written in hex | accepted |
| (non-firing) frame size 1 | accepted |
| (non-firing) frame size 8 | accepted |

#### V-06

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| frame lists an unknown signal | E | `bus.ldf:15: frame 'FrameA': unknown signal 'Nope'` | bus.ldf:15 | refused |
| signal published by another node than the frame's | E | `bus.ldf:16: frame 'FrameA' is published by 'M' but signal 'SigB' is published by 'S1'` | bus.ldf:16 | refused |
| signal one bit past the end of a 2-byte frame | E | `bus.ldf:15: signal 'SigA' (8 bits at bit 9) does not fit in the 2-byte frame 'FrameA'` | bus.ldf:15 | refused |
| two signals share bit 7 | E | `bus.ldf:17: signal 'SigC' overlaps signal 'SigA' in frame 'FrameA'` | bus.ldf:17 | refused |
| same signal twice in one frame | E | `bus.ldf:16: frame 'FrameA' lists signal 'SigA' twice` | bus.ldf:16 | refused |
| byte array not on a byte boundary | E | `bus.ldf:15: byte array 'SigA' must start on a byte boundary (bit 4)` | bus.ldf:15 | refused |
| negative offset (syntax: the lexer has no negative integer) | E | `bus.ldf:15: expected integer (signal offset) but found '-'` | bus.ldf:15 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) signal ends on the last bit of the frame | accepted |
| (non-firing) adjacent signals, no shared bit | accepted |
| (non-firing) byte array on byte 1 | accepted |
| (non-firing) the same signal in two frames of the same publisher (LP-5.4) | accepted |

#### V-07

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| schedule slot names an undeclared frame | E | `bus.ldf:25: schedule table 'Norm': unknown frame 'Ghost'` | bus.ldf:25 | refused |
| schedule command MasterReq (unsupported construct, section 5 of ldf-subset) | E | `bus.ldf:25: unsupported (outside the LIN-CP profile): schedule command MasterReq` | bus.ldf:25 | refused |
| schedule command SlaveResp (unsupported construct, section 5 of ldf-subset) | E | `bus.ldf:25: unsupported (outside the LIN-CP profile): schedule command SlaveResp` | bus.ldf:25 | refused |
| schedule command AssignNAD (unsupported construct, section 5 of ldf-subset) | E | `bus.ldf:25: unsupported (outside the LIN-CP profile): schedule command AssignNAD` | bus.ldf:25 | refused |
| LDF declares LIN_NULL_SCHEDULE | E | `bus.ldf:28: schedule table name 'LIN_NULL_SCHEDULE' is supplied by the stack` | bus.ldf:28 | refused |
| LDF declares GOTO_SLEEP_SCHEDULE | E | `bus.ldf:28: schedule table name 'GOTO_SLEEP_SCHEDULE' is supplied by the stack` | bus.ldf:28 | refused |
| schedule with no slots (spec silent) | E | `bus.ldf:28: schedule table 'Empty' has no slots` | bus.ldf:28 | refused |

#### V-08

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| response_error names an undeclared signal | E | `bus.ldf:23: node 'S1': response_error signal 'Nope' is not declared` | bus.ldf:23 | refused |
| response_error signal of 2 bits | E | `bus.ldf:25: node 'S1': response_error signal 'E2' must be a 1-bit scalar` | bus.ldf:25 | refused |
| response_error signal published by another node | E | `bus.ldf:25: node 'S1': response_error signal 'E1' is published by 'M'` | bus.ldf:25 | refused |
| Node_attributes for the master | E | `bus.ldf:22: Node_attributes: 'M' is the master, attributes apply to slave nodes` | bus.ldf:22 | refused |
| response_error is a byte array | E | `bus.ldf:25: node 'S1': response_error signal 'E8' must be a 1-bit scalar` | bus.ldf:25 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) response_error: 1-bit scalar published by that slave | accepted |

#### V-09

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| signal name starts with LI0_ | E | `bus.ldf:10: V-09: signal 'LI0_SigA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:10 | refused |
| signal name starts with LI1_ | E | `bus.ldf:10: V-09: signal 'LI1_SigA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:10 | refused |
| signal name starts with l_ | E | `bus.ldf:10: V-09: signal 'l_SigA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:10 | refused |
| signal name starts with lin_ | E | `bus.ldf:10: V-09: signal 'lin_SigA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:10 | refused |
| signal name starts with LIN_ | E | `bus.ldf:10: V-09: signal 'LIN_SigA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:10 | refused |
| frame name starts with LI0_ | E | `bus.ldf:14: V-09: frame 'LI0_FrameA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:14 | refused |
| frame name starts with lin_ | E | `bus.ldf:14: V-09: frame 'lin_FrameA' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:14 | refused |
| schedule name starts with LIN_ | E | `bus.ldf:24: V-09: schedule table 'LIN_Norm' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:24 | refused |
| schedule name starts with l_ | E | `bus.ldf:24: V-09: schedule table 'l_Norm' starts with a prefix reserved for generated names (LI0_, LI1_, l_, lin_, LIN_)` | bus.ldf:24 | refused |
| signal A in frames FrameA and FrameB (names A_FrameA, A_FrameB) and another signal named SigA_FrameB | E | `bus.ldf:18: generated name 'l_u8_rd_LI0_SigA_FrameB' collides with the one from line 21` | bus.ldf:18 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) signal name LI2_x (near a reserved prefix) | accepted |
| (non-firing) signal name Li0_x (near a reserved prefix) | accepted |
| (non-firing) signal name LINx (near a reserved prefix) | accepted |
| (non-firing) signal name lin1 (near a reserved prefix) | accepted |
| (non-firing) signal name lx (near a reserved prefix) | accepted |
| (non-firing) signal name LI0 (near a reserved prefix) | accepted |
| (non-firing) signal name L_x (near a reserved prefix) | accepted |
| (non-firing) signal name li0_x (near a reserved prefix) | accepted |

#### V-10

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| interface node not in the LDF | E | `gen.toml:6: node 'Ghost' is not declared in bus.ldf (Nodes at line 5)` | gen.toml:6 | refused |
| commander on a slave node | E | `gen.toml:3: node 'S1' is a slave in bus.ldf (line 5); it cannot be a commander; the master is 'M'` | gen.toml:3 | refused |
| responder on the master node | E | `gen.toml:7: node 'M' is the master in bus.ldf (line 5); it cannot be a responder` | gen.toml:7 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) commander on the master, responder on a slave | accepted |

#### V-11

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| baud 9600 | E | `gen.toml:5: baud 9600 does not match the LDF's LIN_speed (19200, bus.ldf line 4); the profile is 19200` | gen.toml:5 | refused |
| baud 19201 | E | `gen.toml:5: baud 19201 does not match the LDF's LIN_speed (19200, bus.ldf line 4); the profile is 19200` | gen.toml:5 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) baud 19200 | accepted |
| baud written as the float 19200.0 (spec: equals 19200) | REFUSED |

#### V-12

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| delay 10.5 ms with a 1 ms time base (not a multiple) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 10.5 ms of frame 'FrameA' is not a multiple of the 1 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| delay one nanosecond off a multiple (10.000001 ms) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 10.000001 ms of frame 'FrameA' is not a multiple of the 1 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| delay 0 ms | E | `bus.ldf:25: schedule table 'Norm': slot delay of 'FrameA' must be positive and at most 1000000 ms` | bus.ldf:25 | refused |
| delay 256 ms, 1 ms base (n = 256) | E | `bus.ldf:25: schedule 'Norm': delay of 'FrameA' is 256 time bases (1..255)` | bus.ldf:25 | refused |
| N=8 frame, delay 9 ms (9 ms < 9.0417 ms) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 9 ms of frame 'FrameA' is not longer than its maximum frame time plus jitter (9.04167 ms at 19200 bit/s); the smallest valid slot at 1 ms is 10 time bases` | bus.ldf:25 | refused |
| 0.125 ms base, N=4: n = 49 (49 x 0.125 = 6.125 ms = T_Frame_Maximum exactly) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 6.125 ms of frame 'FrameA' is not longer than its maximum frame time plus jitter (6.125 ms at 19200 bit/s); the smallest valid slot at 0.125 ms is 50 time bases` | bus.ldf:25 | refused |
| 0.125 ms base, N=4: n = 48 (6.0 ms) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 6 ms of frame 'FrameA' is not longer than its maximum frame time plus jitter (6.125 ms at 19200 bit/s); the smallest valid slot at 0.125 ms is 50 time bases` | bus.ldf:25 | refused |
| jitter 0.875 ms + 6.125 ms = 7 ms: n = 7 (equality) invalid | E | `bus.ldf:25: V-12: schedule 'Norm': delay 7 ms of frame 'FrameA' is not longer than its maximum frame time plus jitter (7 ms at 19200 bit/s); the smallest valid slot at 1 ms is 8 time bases` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 10.099, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 10.099 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 10.1, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 10.1 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 10.101, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 10.101 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 9.901, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 9.901 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 9.9, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 9.9 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |
| T_decl 10 ms, time_base_ms 9.899, delay = T_act (not a multiple of T_decl: refused by the spec) | E | `bus.ldf:25: V-12: schedule 'Norm': delay 9.899 ms of frame 'FrameA' is not a multiple of the 10 ms time base declared in the LDF (bus.ldf line 6)` | bus.ldf:25 | refused |

| nearest case that must not fire | result |
|---|---|
| delay 255 ms, 1 ms base (n = 255) | accepted |
| N=8 frame, delay 10 ms (valid, smallest) | accepted |
| 0.125 ms base, N=4: n = 50 (6.25 ms) | accepted |
| jitter 0.875 ms: n = 8 valid | accepted |
| T_decl 1 ms, time_base_ms 1.0833, delay 10 ms: n = 10, TIME_BASE_US = 1083, go-to-sleep slot 9 ticks | accepted ticks/us/wire ms/gts ticks/macro = (10, 1083, 10.833, 9, 1083) (expected (10, 1083, 10.833, 9, 1083)) |
| T_decl 1 ms, time_base_ms 1.0835, delay 10 ms: n = 10, TIME_BASE_US = 1084, go-to-sleep slot 9 ticks | accepted ticks/us/wire ms/gts ticks/macro = (10, 1084, 10.835, 9, 1084) (expected (10, 1084, 10.835, 9, 1084)) |
| T_decl 1 ms, time_base_ms 1.0834, delay 10 ms: n = 10, TIME_BASE_US = 1083, go-to-sleep slot 9 ticks | accepted ticks/us/wire ms/gts ticks/macro = (10, 1083, 10.834, 9, 1083) (expected (10, 1083, 10.834, 9, 1083)) |
| T_decl 1 ms, time_base_ms 1.0005, delay 10 ms: n = 10, TIME_BASE_US = 1001, go-to-sleep slot 10 ticks | accepted ticks/us/wire ms/gts ticks/macro = (10, 1001, 10.005, 10, 1001) (expected (10, 1001, 10.005, 10, 1001)) |
| T_decl 1 ms, time_base_ms 0.9, delay 11 ms: n = 11, TIME_BASE_US = 900, go-to-sleep slot 11 ticks | accepted ticks/us/wire ms/gts ticks/macro = (11, 900, 9.9, 11, 900) (expected (11, 900, 9.9, 11, 900)) |

#### V-12/V-13

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| time_base_ms = 1.0833 against a declared 1 ms, delay 10 ms (spec: accepted, n = 10, one V-13 warning) | W | `gen.toml:5: V-13: LI0: the actual time base 1.0833 ms differs from the 1 ms the LDF declares (bus.ldf line 6) by more than 1 %; slots will last 1.0833 times as long as the LDF says` | gen.toml:5 | warned x1 |
| time_base_ms = 1.08 (whole microseconds), delay 10 ms (spec: n = 10, lasts 10.8 ms; old rule: 10/1.08 not an integer) | W | `gen.toml:5: V-13: LI0: the actual time base 1.08 ms differs from the 1 ms the LDF declares (bus.ldf line 6) by more than 1 %; slots will last 1.08 times as long as the LDF says` | - | warned x1 |

#### V-13

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| time_base_ms on a responder | E | `gen.toml:9: V-13: time_base_ms only applies to a commander interface (a responder has no time base)` | gen.toml:9 | refused |
| two commanders with different actual time bases | E | `gen.toml:10: V-13: LI0 and LI1 are both commanders with different time bases (1 ms, 2 ms); one timer ticks both` | gen.toml:10 | refused |
| T_decl 10 ms, time_base_ms 10.101 (1.01 % above), delay 10 ms | W | `gen.toml:5: V-13: LI0: the actual time base 10.101 ms differs from the 10 ms the LDF declares (bus.ldf line 6) by more than 1 %; slots will last 1.0101 times as long as the LDF says` | gen.toml:5 | warned x1 |
| T_decl 10 ms, time_base_ms 9.899 (1.01 % below), delay 10 ms | W | `gen.toml:5: V-13: LI0: the actual time base 9.899 ms differs from the 10 ms the LDF declares (bus.ldf line 6) by more than 1 %; slots will last 0.9899 times as long as the LDF says` | gen.toml:5 | warned x1 |
| both interfaces commanders, time_base_ms 1.02 on both (> 1 %): one warning naming both interfaces | W | `gen.toml:5: V-13: LI0, LI1: the actual time base 1.02 ms differs from the 1 ms the LDF declares (bus.ldf line 6) by more than 1 %; slots will last 1.02 times as long as the LDF says` | gen.toml:5 | warned x1 |

| nearest case that must not fire | result |
|---|---|
| (non-firing) two commanders, equal time_base_ms written 1 and 1.0 | accepted |
| T_decl 10 ms, time_base_ms 10 (0), delay 10 ms | accepted |
| T_decl 10 ms, time_base_ms 10.099 (0.99 % above), delay 10 ms | accepted |
| T_decl 10 ms, time_base_ms 10.1 (exactly 1 % above), delay 10 ms | accepted |
| T_decl 10 ms, time_base_ms 9.901 (0.99 % below), delay 10 ms | accepted |
| T_decl 10 ms, time_base_ms 9.9 (exactly 1 % below), delay 10 ms | accepted |

#### V-14

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| data_section differs between LI0 and LI1 | E | `gen.toml:10: V-14: data_section differs between LI0 (line 5) and LI1: the core defines the frame table, buffers and state as one array over all interfaces, so they cannot be split between sections` | gen.toml:10 | refused |
| const_section only on LI0 | E | `gen.toml:6: V-14: const_section differs between LI0 (line 5) and LI1: the core defines the frame table, buffers and state as one array over all interfaces, so they cannot be split between sections` | gen.toml:6 | refused |
| const_tables differs | E | `gen.toml:6: V-14: const_tables differs between LI0 (line 5) and LI1: the core defines the frame table, buffers and state as one array over all interfaces, so they cannot be split between sections` | gen.toml:6 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) both interfaces use the same placement | accepted |
| (non-firing) placement on LI0 and LI1 inert | accepted |

#### V-15

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| 255 signal flags | E | `gen.toml:5: V-15: 255 signal flags exceed the core's 8-bit flag offsets (at most 254); set signal_flags = "none" or "subscribed", or use fewer signals` | gen.toml:5 (expected gen.toml:1) | WRONG LINE |
| 253 LDF schedules + 2 built-in = 255 tables | E | `bus.ldf:23: V-15: 255 schedule tables (at most 254; the two built-in ones, LIN_NULL_SCHEDULE and GOTO_SLEEP_SCHEDULE, count for every commander interface)` | bus.ldf:23 (expected gen.toml:1) | WRONG LINE |
| 255 slots in one schedule | E | `bus.ldf:24: schedule table 'Big' has 255 slots (at most 254)` | bus.ldf:24 | refused |
| idle ticks 65536 (responder 4653 ms, timeout_unit_us 71) | E | `gen.toml:11: V-15: idle_timeout_ms 4653 needs 65536 ticks of 71 us (at most 65535)` | gen.toml:11 | refused |

| nearest case that must not fire | result |
|---|---|
| 254 signal flags (signal_flags = all) | accepted |
| 252 LDF schedules + 2 built-in = 254 tables (one commander) | accepted |
| 254 slots in one schedule | accepted |
| idle ticks 65535 (responder 4784 ms, timeout_unit_us 73) | accepted |
| all 60 ids on both interfaces (122 frame entries: the 254 limit is unreachable; 480 buffer bytes: 65535 unreachable) | accepted |

#### V-16

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| responder node with response_error | I | `bus.ldf:25: V-16: LI1: response_error signal 'E1' of node S1 is not wired to the core on track A (accepted deviation G-1)` | bus.ldf:25 | info x1 |

#### V-17

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| schedule Op, period 20 ms | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 20 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| schedule Op, period 40 ms | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 40 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| schedule Op, period 50 (= 3/60 s) ms | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 50 ms, an integer multiple of 16.6667 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| schedule Op, period 60 ms | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 60 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| schedule Op, period 100 ms | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 100 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| schedule Op, period 20 ms, profile_checks = warn | W | `bus.ldf:28: V-17: schedule 'Op' repeats every 20 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | warned x1 |
| schedule named Ver (gate) with period 20 ms | E | `bus.ldf:28: V-17: schedule 'Ver' repeats every 20 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |
| T_decl 1 ms, T_act 2 ms: declared 10+10 ms lasts 40 ms: V-17 fires on the wire time (period 40 = 2 x 20) | E | `bus.ldf:28: V-17: schedule 'Op' repeats every 40 ms, an integer multiple of 20 ms (J3068 8.5.1.2: the period must not be a multiple of 20 ms or of 1/60 s)` | bus.ldf:28 | refused |

| nearest case that must not fire | result |
|---|---|
| schedule Op, period 21 ms | WARNED |
| schedule Op, period 30 ms | accepted |
| schedule Op, period 110 ms | accepted |
| period 20 ms in a schedule named Norm only (no Ver/Init/Op: V-17 not applied) | accepted |
| schedule named OP (not the gate): period 20 ms is not checked | accepted |
| one slot of 16.667 ms (T_decl 16.667 ms, whole microseconds): not a multiple of 1/60 s | WARNED |
| one slot of 16.6667 ms (T_decl 16.6667 ms: closest decimal to 1/60 s; not a whole number of microseconds) | WARNED |
| T_decl 1 ms, T_act 1.0833 ms, Op of 52 declared ms: lasts 56.33 ms, passes V-17 (spec vector of model.md section 2) | accepted |
| T_decl 1 ms, T_act 1.0833 ms: declared period 20 ms is 21.666 ms on the wire: the check uses the wire time (no V-17) | accepted |
| T_decl 1 ms, T_act 1.0526315789 ms ... as decimal 1.05: declared 20 ms lasts 21 ms (no V-17); declared 19 ms lasts 19.95 ms | WARNED |

#### V-18

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| Op: gap 112 ms | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 112 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op: gap 111.12 ms (T 0.02 ms, N = 1) | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 111.12 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op: gap 111.2 ms (T 0.1 ms) | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 111.2 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op: starts at 0, 20 ms, period 141 ms: wrap-around gap 121 ms | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 121 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op without EvStatus; SeStatus gap 151 ms | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 151 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op without SeStatus; EvStatus gap 151 ms | E | `bus.ldf:28: V-18: in schedule 'Op' frame 'EvStatus' has a gap of 151 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | refused |
| Op, both frames once, gap 151 ms, profile_checks = warn: two warnings | W | `bus.ldf:28: V-18: in schedule 'Op' frame 'SeStatus' has a gap of 151 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second) \|\| bus.ldf:28: V-18: in schedule 'Op' frame 'EvStatus' has a gap of 151 ms between starts, more than 111.111 ms (J3068 8.5.1.3: at least nine times per second)` | bus.ldf:28 | warned x2 |

| nearest case that must not fire | result |
|---|---|
| Op: SeStatus and EvStatus gap 110 ms (T 1 ms) | accepted |
| Op: gap 111 ms | accepted |
| Op: gap 111.1 ms (T 0.1 ms) | accepted |
| Op: gap 111.11 ms (T 0.041 ms, 2710 ticks) | accepted |
| Op: both status frames twice, period 161 ms, gaps 80/81 ms | WARNED |
| Op: starts at 0, 20 ms, period 131 ms: wrap-around gap 111 ms (both frames) | accepted |
| Op with neither status frame, period 151 ms (frames exist but are not scheduled in Op) | accepted |
| schedules named OP and op (not Op): gap 151 ms is not checked | accepted |

#### V-19

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| responder idle_timeout_ms = 3999 | E | `gen.toml:9: V-19: a responder goes to sleep after 4000..10000 ms of bus inactivity (ISO 17987-2 5.4); 3999 ms is outside that range` | gen.toml:9 | refused |
| responder idle_timeout_ms = 10001 | E | `gen.toml:9: V-19: a responder goes to sleep after 4000..10000 ms of bus inactivity (ISO 17987-2 5.4); 10001 ms is outside that range` | gen.toml:9 | refused |
| commander idle_timeout_ms = 1 | E | `gen.toml:5: V-19: a commander does not sleep on bus inactivity (J3068 10.1.1.2); idle_timeout_ms must be 0 (disabled), not 1` | gen.toml:5 | refused |
| single commander on a stock core: one warning | W | `gen.toml:1: V-19: LI0: a commander must not sleep on bus inactivity (J3068 10.1.1.2) but the stock open core's idle supervision cannot be switched off (gap G-9); the counter is set to its maximum, 65535 ticks = 32.7675 s. Apply patches/0001-commander-no-idle-sleep.patch and list it in core.patches to close the gap` | gen.toml:1 | warned x1 |
| two commander interfaces: still one warning, naming both | W | `gen.toml:1: V-19: LI0, LI1: a commander must not sleep on bus inactivity (J3068 10.1.1.2) but the stock open core's idle supervision cannot be switched off (gap G-9); the counter is set to its maximum, 65535 ticks = 32.7675 s. Apply patches/0001-commander-no-idle-sleep.patch and list it in core.patches to close the gap` | - | warned x1 |
| unknown patch name | E | `gen.toml:2: unknown core patch 'nope' (known: commander-no-idle-sleep, commander-flag-after-data, s12-build-adaptations, driver-event-guards, sleep-and-idle, commander-bus-activity, no-tl-descriptor, idle-through-timeouts)` | gen.toml:2 | refused |

| nearest case that must not fire | result |
|---|---|
| responder idle_timeout_ms = 4000 | accepted |
| responder idle_timeout_ms = 10000 | REFUSED |
| (non-firing) commander idle_timeout_ms = 0 | accepted |
| core.patches = [commander-no-idle-sleep]: no warning | accepted |
| responder only: no warning | accepted |

#### V-20

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| LI0 and LI1 on hardware instance 0 | E | `gen.toml:8: V-20: LI0 and LI1 use the same hardware instance 0 (line 4)` | gen.toml:8 | refused |

#### V-21

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| inert interface with hardware | E | `gen.toml:9: V-21: an inert interface takes no 'hardware' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with baud | E | `gen.toml:9: V-21: an inert interface takes no 'baud' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with time_base_ms | E | `gen.toml:9: V-21: an inert interface takes no 'time_base_ms' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with idle_timeout_ms | E | `gen.toml:9: V-21: an inert interface takes no 'idle_timeout_ms' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with data_section | E | `gen.toml:9: V-21: an inert interface takes no 'data_section' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with const_section | E | `gen.toml:9: V-21: an inert interface takes no 'const_section' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with const_tables | E | `gen.toml:9: V-21: an inert interface takes no 'const_tables' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| inert interface with signal_flags | E | `gen.toml:9: V-21: an inert interface takes no 'signal_flags' (spec/config.md section 4); it needs only ldf, node and role` | gen.toml:9 | refused |
| two inert interfaces | E | `gen.toml:1: no real interface: at least one interface must not be inert` | gen.toml:1 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) inert interface with node, role and ldf only | accepted |

#### V-22

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| signal mapped to no frame | W | `bus.ldf:12: signal 'SigC' is not mapped to any frame; no accessors are generated` | bus.ldf:12 | warned x1 |

| nearest case that must not fire | result |
|---|---|
| (non-firing) all signals mapped | accepted |

#### V-23

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| responder node without response_error | I | `bus.ldf:7: V-23: LI1: responder node S1 has no response_error attribute and cannot meet LP-7.2 (accepted deviation)` | bus.ldf:7 | info x1 |

#### §5

| firing case | sev | message printed (exact) | line | result |
|---|---|---|---|---|
| canonical text: sporadic frames (Sporadic_frames) | E | `bus.ldf:13: unsupported (outside the LIN-CP profile): sporadic frames (Sporadic_frames)` | bus.ldf:13 | refused |
| canonical text: event-triggered frames (Event_triggered_frames) | E | `bus.ldf:13: unsupported (outside the LIN-CP profile): event-triggered frames (Event_triggered_frames)` | bus.ldf:13 | refused |
| canonical text: node composition (Node_composition) | E | `bus.ldf:9: unsupported (outside the LIN-CP profile): node composition (Node_composition)` | bus.ldf:9 | refused |
| canonical text: signal groups (Signal_groups) | E | `bus.ldf:29: unsupported (outside the LIN-CP profile): signal groups (Signal_groups)` | bus.ldf:29 | refused |
| canonical text: Channel_name postfix (Channel_name) | E | `bus.ldf:5: unsupported (outside the LIN-CP profile): Channel_name postfix (Channel_name)` | bus.ldf:5 | refused |
| canonical text: schedule command MasterReq | E | `bus.ldf:25: unsupported (outside the LIN-CP profile): schedule command MasterReq` | bus.ldf:25 | refused |
| canonical text: LIN_protocol_version "2.0" (accepted: "2.1", "2.2") | E | `bus.ldf:2: unsupported (outside the LIN-CP profile): LIN_protocol_version "2.0" (accepted: "2.1", "2.2")` | bus.ldf:2 | refused |
| canonical text: LIN_language_version "2.0" (accepted: "2.1", "2.2") | E | `bus.ldf:3: unsupported (outside the LIN-CP profile): LIN_language_version "2.0" (accepted: "2.1", "2.2")` | bus.ldf:3 | refused |
| canonical text: LIN_speed 10 kbps (accepted: 19.2 kbps) | E | `bus.ldf:4: unsupported (outside the LIN-CP profile): LIN_speed 10 kbps (accepted: 19.2 kbps)` | bus.ldf:4 | refused |

| nearest case that must not fire | result |
|---|---|
| (non-firing) LIN_speed written 19.20 kbps | accepted |
