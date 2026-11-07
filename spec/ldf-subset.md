<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# LDF subset accepted by the generator

**Status:** revision 8, 2026-11-06 (one sentence added in section 3, item 1, for LP-1.5: ISO 17987-2 version strings were already unsupported and no rule changed). Revision 7, 2026-10-20 (content unchanged since revision 4: revisions 5 to 7 change no LDF rule; changes listed in `lincp-profile.md` sections 16 to 19; the rules of section 7 are new as a list, not new as requirements). Spec-author output. Grammar source: LIN Specification Package 2.2A, chapter 9 (the *Configuration Language*,
public); "LIN 9.x" below means that chapter. Behaviour source: `lincp-profile.md`. A census of our own 48 distinct LDFs (whole history,
2016..2026) found none using a section or schedule command of §5, and only protocol versions 2.1 and 2.2 at 19.2 kbps; `Channel_name`
was not part of the census and every file has not been run through the generator's parser.

## 1. Lexical rules (our choice, consistent with LIN 9.x examples and our LDFs)

Comments `/* ... */` and `// ...`. Identifiers `[A-Za-z_][A-Za-z0-9_]*`, case-sensitive; keywords are exact. Integers decimal or `0x` hexadecimal;
`real_or_integer` accepts a decimal point. Strings in double quotes. Every diagnostic carries `file:line`. **Outside comments and strings only ASCII is valid, and digits are the ASCII `0`-`9`:** any other character (a non-ASCII digit, a Unicode space or line separator) is
`unexpected character` at its line (RV-C1-04); inside comments and strings the text is not interpreted.

## 2. File structure

LIN 9.2 fixes the order of the top-level sections ("shall"). The subset keeps the order and the mandatory/optional status; **a section out of order, a repeated section and a missing mandatory section (`LIN_language_version`, `Nodes`, `Signals`, `Frames`,
`Node_attributes`, `Schedule_tables`) are syntax errors** (section 7):

```
LIN_description_file ;
LIN_protocol_version = "2.1"|"2.2" ;
LIN_language_version = "2.1"|"2.2" ;
LIN_speed = 19.2 kbps ;
[ Channel_name = ... ; ]                      -> unsupported (§5)
Nodes { Master: <node>, <time_base> ms, <jitter> ms ; Slaves: <node> {, <node>} ; }
[ Node_composition { ... } ]                  -> unsupported
Signals { { <signal>: <size>, <init>, <publisher> {, <subscriber>} ; } }
[ Diagnostic_signals { ... } ]                -> accepted, ignored (§4)
Frames { { <frame>: <id>, <publisher>, <size> { { <signal>, <offset> ; } } } }
[ Sporadic_frames { ... } ]                   -> unsupported
[ Event_triggered_frames { ... } ]            -> unsupported
[ Diagnostic_frames { MasterReq: 60 {...} SlaveResp: 61 {...} } ]   -> accepted, ignored (§4)
Node_attributes { { <slave> { ... } } }       -> accepted, only response_error is used (§3.6)
Schedule_tables { { <schedule> { { <frame> delay <ms> ms ; } } } }
[ Signal_groups { ... } ]                     -> unsupported
[ Signal_encoding_types { ... } ]             -> accepted, ignored (§4)
[ Signal_representation { ... } ]             -> accepted, ignored (§4)
```

## 3. Sections the profile uses

1. **Version and speed.** `LIN_protocol_version` and `LIN_language_version` MUST each be `"2.1"` or `"2.2"` (the two behave identically in the
   profile: LIN 2.2 differs from 2.1 by errata; 27 of our LDFs say 2.1 and 21, the older Annex D line, say 2.2). Any other value is
   unsupported, **the ISO 17987-2 string `"ISO17987:2015"` included** (LP-1.5): it is refused with the canonical text of section 5 and never read as 2.2. `LIN_speed` MUST be `19.2 kbps` (J 9.4.1.4; LIN 9.2.1.3 allows 1..20 kbps in general).
2. **Nodes.** `Master: name, time_base ms, jitter ms ;` (real numbers allowed, e.g. `0 ms`) and `Slaves: a, b ;`, each exactly once (a second `Master:` or `Slaves:` line is a syntax error). Names are unique across both.
   The master's `time_base` and `jitter` feed `lincp-profile.md` LP-3.1/LP-3.2. In the generated configuration an interface's node is the master
   (commander) or one of the slaves (responder) (`model.md` V-10).
3. **Signals.** `name: size, init, publisher {, subscriber} ;`. Scalar: size 1..16, `init` an integer that fits. Byte array: size 8, 16, ..., 64
   (whole bytes), `init` a brace list `{b0, b1, ...}` with exactly size/8 elements 0..255; the braces are what distinguish a byte array from a
   scalar of size 8 or 16 (LIN 9.2.3.1). Element order: `lincp-profile.md` LP-5.6. Exactly one publisher; subscribers may be empty.
4. **Frames (unconditional only).** `name: id, publisher, size { signal, offset ; ... }`: `id` 0..59 and unique; `size` 1..8 bytes; `offset` is the
   LSB position in bits (LIN 9.2.4.1), 0..8·size−1; every signal listed is published by the frame's publisher, lies inside the frame, does not
   overlap another and appears at most once in the frame; a byte array starts on a byte boundary. A signal may appear in several frames (same
   publisher by construction): `lincp-profile.md` LP-5.4. A signal mapped to no frame is a warning (no accessors). The names `MasterReq` and `SlaveResp`
   are reserved.
5. **Schedule tables.** `name { frame delay D ms ; ... }`. Every listed name is a declared unconditional frame (a command such as `MasterReq`
   is unsupported, §5). `D` is a real number of milliseconds and MUST satisfy `lincp-profile.md` LP-3.2 against the interface's actual time base
   (V-12). Slot order is kept. The names `LIN_NULL_SCHEDULE` and `GOTO_SLEEP_SCHEDULE` are reserved (the generator adds them, LP-3.4).
6. **Node attributes.** The grammar makes the section mandatory (LIN 9.2.2.2). Per slave the subset parses `LIN_protocol`, `configured_NAD`,
   `initial_NAD`, `product_id`, `response_error`, `fault_state_signals`, `P2_min`, `ST_min`, `N_As_timeout`, `N_Cr_timeout` and `configurable_frames { ... }`
   with the LIN 9.2.2.2 syntax and **ignores all of them except `response_error`**, which names a one-bit scalar signal published by that slave (V-08).
   Any other keyword is a syntax error, a second entry for the same node is a syntax error, and an attribute repeated inside one entry is a syntax error. A responder without `response_error` is allowed (LIN 9.2.2.2 makes it mandatory for a LIN 2.x slave, but track A cannot wire it, LP-7.2, G-1) and draws only the informational
   V-23 (printed with `--verbose`); an attribute other than `response_error` that is missing is not reported (they are not used).

## 4. Accepted and ignored

Ignored sections are checked for syntax only, never for meaning: **each is parsed with its LIN 9.2 production** (`Diagnostic_signals` 9.2.3.2, `Diagnostic_frames` 9.2.4.4, `Signal_encoding_types` 9.2.6.1, `Signal_representation` 9.2.6.2) and a statement
that does not match is a syntax error with `file:line` (RV-C2-07). If one of our own LDFs ever fails that check, the production is relaxed in the spec, not the rule.

| Section | Why it can be ignored |
|---|---|
| `Signal_encoding_types`, `Signal_representation` | LIN 9.2.6: "additional information that does not change the behavior of the LIN cluster", for bus-snooping tools, all optional. Present in the six LDFs of the current firmware tree. **Confirmed (question B7).** |
| `Diagnostic_signals`, `Diagnostic_frames` | The two reserved diagnostic frames (ids 60 and 61) and their byte signals; present in every LDF we have, referenced by no schedule. If a schedule uses `MasterReq` or `SlaveResp` it is unsupported (§5) |

The ignore rule is conditional on no schedule using them; if one does, the generator reports the schedule command, not the section.

## 5. Unsupported constructs

Reported at the line of the construct, the generator then stops and writes nothing:

```
<file>:<line>: unsupported (outside the LIN-CP profile): <construct>
```

| `<construct>` (canonical text) | Cause |
|---|---|
| `sporadic frames (Sporadic_frames)` | section present |
| `event-triggered frames (Event_triggered_frames)` | section present |
| `node composition (Node_composition)` | section present |
| `signal groups (Signal_groups)` | section present |
| `Channel_name postfix (Channel_name)` | declaration present: it renames every object, and no firmware uses it |
| `schedule command <name>` | `<name>` one of `MasterReq`, `SlaveResp`, `AssignNAD`, `ConditionalChangeNAD`, `DataDump`, `SaveConfiguration`, `AssignFrameIdRange`, `FreeFormat`, `AssignFrameId` |
| `LIN_protocol_version "<v>" (accepted: "2.1", "2.2")` | other value, in particular `"2.0"` (different checksum and diagnostics) |
| `LIN_language_version "<v>" (accepted: "2.1", "2.2")` | other value |
| `LIN_speed <n> kbps (accepted: 19.2 kbps)` | other speed |

These strings are canonical: tests compare them. Widening the profile means a spec revision with a test, never a flag.

## 6. Semantic rules and where they live

Validator IDs are defined in `model.md` §7 (V-01..V-23; V-12 has the parts a, b and c): unique names (V-01), sizes and initial values (V-02, V-03), publishers and subscribers
(V-04), frame ids and sizes (V-05), signals inside frames (V-06), schedule contents and reserved names (V-07), `response_error` (V-08),
generated-name collisions including the per-frame names of multi-frame signals (V-09). Interface-level rules need the configuration as well
and are in `model.md` V-10 onward and `config.md`.

## 7. Syntax rules stated here, and what happens when they are broken

Answers RV-C1-07, -08, -09, RV-C2-06, -07. Every row is an **error** at the line of the offending text, written as `<file>:<line>: syntax error: <what>` (the wording is free; tests match the file, the line and the word `syntax`).
Nothing is written. Test names: `T:ldf_section_order_and_mandatory`, `T:ldf_unknown_attribute_error`, `T:ldf_duplicate_node_attributes_error`, `T:ldf_repeated_nodes_line_error`, `T:ldf_ignored_sections_syntax`.

| Rule | Source | Severity |
|---|---|---|
| top-level sections appear in the LIN 9.2 order, each at most once | LIN 9.2 (overall syntax is normative) | error |
| `LIN_language_version`, `Nodes`, `Signals`, `Frames`, `Node_attributes`, `Schedule_tables` are present | LIN 9.2 (not in parentheses in the production) | error |
| exactly one `Master:` and one `Slaves:` line in `Nodes` | LIN 9.2.2.1 | error |
| a keyword in a slave's attributes that section 3.6 does not list | section 3.6 | error |
| two `Node_attributes` entries for one node; an attribute repeated inside an entry | LIN 9.2.2.2 (one definition per node) | error |
| an ignored section that does not match its LIN 9.2 production | section 4 | error |
| a responder without `response_error` | LIN 9.2.2.2; G-1 | informational V-23 |
| a signal mapped to no frame | section 3.4 | warning V-22 |
| `Channel_name`, node composition, sporadic and event-triggered frames, signal groups, schedule commands, other versions or speeds | section 5 | `unsupported`, canonical text |
| an attribute of `Node_attributes` other than `response_error` that is missing or has a value the generator does not use | not used | ignored |
