<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# RAM budget and levers for a small part: two commanders on an MC9S12G96, and a note on the S08PA

How to budget the RAM of a LIN node on a part with very little of it, with the S12 ports as the worked example: an MC9S12G96 (8192 bytes of RAM, a 2048-byte stack inside them) that has to run **two LIN interfaces as commanders** of an LDF of 22 frames
in an example application. [`../../docs/footprint.md`](../../docs/footprint.md) has the general cost model (what one interface costs, the levers in short, the lite core, the open core linked); this page adds what is specific to the S12 SCI port: the measured budget of the example,
the levers with the identifiers that sources and patches cite (a) to (f), their cost in this port, and what they add up to.

Tags: **[BUILD]** a link map of the HC12 compiler (CodeWarrior for S12(X) 5.2) for a whole-project build of the example application, nothing on a part; **[CALC]** arithmetic on measured sizes; **[INFERRED]** a reading of code that was not built.

## 1. The result

* **The smallest stack that two commanders need with this port is 1300 bytes of RAM [BUILD]** (rings 2/4, trace off, `cpu[]` sized to the SCIs of the build; both interfaces, all generated tables, the core's state). The example application has **962 bytes** for the whole LIN stack (8192 minus the application's non-LIN RAM of 7230, the 2048-byte stack included in that figure): **338 bytes short**, before the application's own state for a second channel.
* One commander fits with the open core after the levers below (665 bytes, 297 free [BUILD]); with the port's default rings and trace it does not link (987 bytes, 25 short; 1043 and 81 short before the `cpu[]` lever [BUILD]).
* **Levers built in the S12 ports:** ring depths, the trace and the `cpu[]` sizing. **Levers built elsewhere in the repository:** no transport-layer descriptor (patch 0007, 122 bytes for two interfaces) and const identifier and configuration tables (`const_tables`, 66 bytes). **Levers not built:** diagnostics off (92 bytes) and direct-call mode (148 bytes). **All of them together reach 872 bytes [CALC], 90 under the budget** of the example: not margin for a second channel's application state.
* **What would make room:** the lite core (`lite/`, lever (e); [`../../docs/footprint.md`](../../docs/footprint.md) section 3), which saves about 215 to 230 bytes per interface (section 5), about 840 bytes for two commanders with today's port block and fewer with the port levers on top; and the stack's high-water mark: `STACKSIZE 0x800` is 2048 of the 8192 bytes, and every 100 bytes of it that is never touched is 100 bytes without a line of LIN change (section 4).

## 2. The budget [BUILD]

**Method.** Link the application's own project with the port, the core, the generated tables and a given port configuration, and read the linker map. Give the linker file a second RAM segment, so that a build that does not fit still links and gives its map; the budget line then shows a
negative free RAM. List every variable of the LIN modules in the map (`linp_*`, the state arrays of `lin.c`, the generated `lin_cfg.c`) to get the per-object table below. For two commanders the second LIN interface is a real commander on SCI1; in the example the application's own use of SCI1 and the LIN SCI1 vector are not reconciled, so that image is for sizing, not for a part: the RAM and the code are the stack's.
A map is also what [`INTEGRATION.md`](INTEGRATION.md) section 6 check 1 and `tests/ports/s12x-xgate/port_map_lint.py` read.

| the 8192 bytes | bytes | |
|---|---|---|
| application, all of it that is not LIN, stack included | 7230 | 8273 used with the port's default one-commander build, minus its LIN 1043 |
| of which the stack (`STACKSIZE 0x800`) | 2048 | |
| of which the application's variables | 5182 | |
| **available to LIN** | **962** | |

| build | LIN stack, bytes | free of the 962 | links |
|---|---|---|---|
| 1 commander, port defaults (rings 8/8, trace 16) | 987 (1043 before the `cpu[]` lever) | −25 (−81) | no |
| 1 commander, rings 2/4 | 859 | +103 | yes |
| 1 commander, rings 2/4, trace 0 | **665** | **+297** | yes |
| 2 commanders, port defaults | 1750 (1778 before the `cpu[]` lever) | −788 (−816) | no |
| 2 commanders, rings 2/4 | 1494 | −532 | no |
| 2 commanders, rings 2/4, trace 0 | **1300** | **−338** | no |

Code is not the problem: the two-commander build of the last row uses 34 636 of 61 440 bytes of banked flash and 8650 of 32 512 of near flash (the const tables and the runtime library). Every map passes the port's map lint.

### Where the 1300 bytes are (2 commanders, rings 2/4, trace 0) [BUILD]

The same split as [`../../docs/footprint.md`](../../docs/footprint.md) section 1, with the names to look for in a map:

| object | per interface | shared | for 2 | what |
|---|---|---|---|---|
| port block `linp_sciN` | 172 | | 344 | 92 B of state, counters and buffers + command ring 2 x 12 + event ring 4 x 14 |
| `linp_glob` | | 8 | 8 | tick counters (trace ring 0) |
| `cpu[]` (CPU side's per-SCI state) | 28 | | 56 | one entry per SCI index up to the highest SCI of the build |
| the CPU side's statics | | 13 | 13 | tick bookkeeping |
| `lin.c`: `s_lin_state_array` 36, `g_lin_tl_descriptor_array` 61, `g_lin_protocol_state_array` 23, `g_lin_master_data_array` 22, `lin_lld_response_buffer` 10, timeouts 2 + 16 and a flag 1 | 171 | | 342 | the core's per-interface state (G-5: `lin.c` defines it) |
| `lin_schedule_start_entry` | 9 | | 18 | the commander's schedule bookkeeping |
| `g_lin_frame_data_buffer` | 176 | | 352 | the signal data: the 22 frames of the LDF at their lengths, per interface |
| frame flag + updating flag tables | 46 (23 + 23) | | 92 | one byte each per frame |
| `s_lin_ids_LIx` 24, `s_lin_user_config_LIx` 9 | 33 | | 66 | RAM copy of the identifiers, the driver configuration |
| `g_buffer_backup_data` 8, `g_lin_flag_handle_tbl` 1 | | 9 | 9 | |
| **total** | **635** | **30** | **1300** | marginal cost of an interface 635 B; one commander is 665 |

Per interface the port is 200 bytes (31 %); the core's state and the generated tables are 435 (69 %), of which 176 are signal data that any core needs and 259 (41 %) are the core's own per-interface state (171 + 9 + 46 + 33). Two commanders' core and tables are 870 bytes,
which is 90 % of the 962 available, before the port has a byte. No port lever alone can fit this.

## 3. The levers, with what each saves and costs

Saved bytes are for the two-commander build unless said; "built" means in this repository and tested. [`../../docs/footprint.md`](../../docs/footprint.md) section 2 lists the same levers without the port details.

| lever | saves | what it takes in this port | state |
|---|---|---|---|
| **(c) ring depths** `LINP_CMD_DEPTH=2U`, `LINP_EVT_DEPTH=4U` (default 8/8) | 128 per interface: 256 [BUILD, 1494 against 1750] | nothing for the CPU engine: the command ring is emptied inside the critical section before `cmd_post` returns (depth 2 holds the one command), the event ring is drained right after the engine and holds three entries. **Depth 2 on the event ring does not work**: with one usable entry the bench scenario `model_first_header_switch` loses a break event (the scenario fails on `LIN_RECV_BREAK_FIELD_OK` counted 0). 4 is the minimum | built; the host suites run both depths |
| **(b1) trace off** `LINP_TRACE_DEPTH=0U` (default 16) | 194 once: `linp_glob` 96 + the CPU trace ring 96 + 2 [BUILD: 859 to 665] (also 315 B of code) | the bring-up instrument `LINP_DiagTrace`: nothing to read when a frame goes wrong. Counters stay | built |
| **(c2) `cpu[]` sized to the SCIs of the build** | 28 per SCI index the build does not have above its highest: 56 for one commander on SCI0, 28 for two on SCI0 and SCI1 [BUILD: one commander 1043 to 987 and 915 to 859; two commanders 1778 to 1750] | none; an instance above the highest is refused. The XGATE port keeps 3 entries, the XET256 builds of this port have SCI2 and keep 3: **no size of an existing build changes** | built (`ports/s12x-xgate/src/linp_cpu.c`, `LINP_NSCI`) |
| **(b2) diagnostics counters off** (`cnt`, 46 B of `linp_xgcnt_t`, and the code of the 22 counting sites) | 46 per interface: 92 [CALC] and about 100 B of code | the field instruments of `LINP_DiagGet` (error counters, `dec_max`, `thr_max`): nothing to read at a soak. **The bench reads them in about 40 checks** (`tests/ports/s12x-xgate/c/port_bench.c`), so a build without them is not what the shipped bench proves: those checks would have to be split off into a counter-only class first; the layout checks and `LINP_DiagGet` become conditional in shared files | not built |
| **(b3) frame totals 16-bit** (`brk`, `rx_ok`, `tx_ok`, `dec_n` from 32 to 16 bits) | 8 per interface: 16 [CALC] | an hour of traffic wraps them: RV-F-01 made them 32-bit on purpose | **not recommended** |
| **(a) direct-call mode** (no ring storage: commands as an argument, events handed to the CPU side from the engine's own frame) | the command ring 24 + the event ring 56 = 80 per interface, less 12 B for one staging command: 148 [CALC] | 42 B of stack (three events of 14 bytes in the interrupt's frame), engine and CPU-side changes in shared sources (an `LINP_EVT_SLOT`/`LINP_CMD_SLOT` hook; the XGATE build must stay byte for byte), and a re-entrancy review: the core's callbacks run after the engine today, not inside it | not built |
| **(d1) ids and user configuration in flash** | 33 per interface: 66 [CALC] | the core's pointers are `l_u8 *` / non-const, so this holds only because the core never writes them: it writes the identifier list only in its diagnostic services (compiled out with `SUPPORT_DIAG_SERVICE 0`) and reads the driver configuration only, and a port never writes through the configuration pointer (profile LP-11.12) | built: generator `const_tables` (`spec/config.md`, `T:ids_and_user_config_const`) |
| **(d2) core patch: no `g_lin_tl_descriptor_array` when `SUPPORT_TRANSPORT_LAYER` is 0** | 61 per interface: 122 [CALC] | the array is defined by `lowlevel/lin.c` whatever the switch (G-5); the patch compiles it and its users out; the generator already writes `SUPPORT_TRANSPORT_LAYER 0` for this build | built: patch 0007 (`docs/core-gaps-and-patches.md`, `T:no_tl_descriptor_without_transport`) |
| (d3) a frame subset per interface | 8 B of data and 2 of flags per frame the interface does not use (flash: 11 more) | the LDF is the same file on both interfaces; if one interface needs fewer frames the generator needs a per-interface frame filter | not built |
| (d4) bit-packed frame and updating flags | 46 B to 6 B per interface (23 frames at 1 bit each, two tables): 80 [CALC] | the core indexes the tables by byte and the generated accessors by name; a core change, only reasonable in the lite core | folded into (e) |
| **(f) the stack** (`STACKSIZE 0x800`) | the high-water mark is not known; every byte below 2048 that it never touches | none for LIN; the CPU engine adds the engine's and the drain's frames to the interrupt that a vendor driver's routine had (not measured), the routine runs at the one level of the RTI, so one frame deep | the application's to measure: fill the stack with a pattern, run the soak, read the untouched bytes |
| **(e) a lite core** | about 215 to 230 per interface, section 5 | the lite core, `lite/`, with a differential run against the open core | built as a core; since then adapted to the shared CPU engine and run on a part, on the G96 (`LITE.md`); no adapter for the XGATE engine yet (`lite/DESIGN.md`) |

### What the levers add up to (two commanders)

| step | LIN stack | free of the 962 |
|---|---|---|
| rings 2/4, trace 0, `cpu[]` (built, measured) | 1300 | −338 |
| + direct-call mode (a) | 1152 | −190 |
| + diagnostics off (b2) | 1060 | −98 |
| + no transport-layer descriptor (d2) | 938 | +24 |
| + identifiers and configuration in flash (d1) | **872** | **+90** |
| the same with a lite core (e) instead of (d1), (d2) | about 840 with today's port, about 600 with (a) and (b2) as well | about +120, about +360 |

The upper rows are [CALC] on measured sizes: (d1) and (d2) are built since, and the sums have not been re-measured with them. None of the sums includes a second channel's application RAM or any extra stack.

## 4. Closing a gap, in this order

1. **Measure what costs nothing to change in LIN**: the stack's high-water mark with a soak and the console running (lever f), and what the application needs on a second channel (a second instance of its LIN-CP code, the second channel's signal copies): the 962 shrink by that. The stack alone can close a gap of the size seen here.
2. **Size the application against the configuration the built levers give**: rings 2/4, trace 0 and the `cpu[]` lever (1300 bytes for two commanders in the example).
3. **If that is not enough, take the levers that cost something.** The port levers (a) and (b2) are 240 bytes together at the price of a bench split and a re-entrancy review; the generator and core levers (d1), (d2) are 188 bytes together. Together they leave 90 bytes, which is not a second channel. A lite core is the only thing in the list that makes room by design rather than by removal.
4. Do not shrink the event ring below 4, the command ring below 2, or the frame totals below 32 bits; each has a test that says why (the bench scenario of lever (c), RV-F-01).

## 5. What a lite core would not need per interface [INFERRED]

This estimate was made before the lite core was built; the measured figures of the lite core are in [`../../docs/footprint.md`](../../docs/footprint.md) section 3 (10 bytes of core state per commander interface, below the 20 to 25 estimated here).
The core's state in section 2 is what a commander of the open core needs for the whole LIN 2.2 / J2602 / diagnostics feature set. A commander that sends a schedule of unconditional frames, receives responder frames, and sleeps and wakes needs, per interface:

| | open core, per interface | lite, per interface |
|---|---|---|
| `lin.c` state arrays (state 36, transport-layer descriptor 61, protocol state 23, master data 22, response buffer 10, timeouts 19) | 171 | about 20 to 25 (state, current slot, current frame, tick, two flags: the port's `cpu[]` entry 28 is its own state and the two merge) |
| schedule bookkeeping | 9 | in the 20 |
| frame and updating flags | 46 | 23 (one flag byte per frame, no updating table: the lite core writes a frame buffer under its own lock, `T:frame_flag_take_no_loss`) or 6 packed |
| identifier copy and user configuration | 33 | 0 (const) |
| `cpu[]` entry (port) | 28 | merged with the core's state |
| **saved** | | **about 215 to 230** (171 + 9 + 23 + 33 + part of 28, less the 20 to 25 kept) |

For two commanders that is about 440 to 460 bytes, **1300 to about 840** with today's port block (172 per interface) unchanged, and the lite core's `lin_state_t`-free seam is what lets the port block shrink too. The frame data buffer (176 per interface) is the application's signals and is the same on any core.

## 6. What these figures do not cover

* They are one application's budget: another application has another non-LIN RAM and another stack, so recompute section 2 with the method above (the per-object costs of section 2 carry over, the 962 does not).
* Nothing is measured on a part: the builds are link maps, the sums of section 3 are [CALC], and no sum includes a second channel's application RAM or any extra stack.
* The stack's depth in a nested case (the interrupt chain of SCI interrupt, hand-off, core and operation, and a raised build's doorbell) is not measured; the engine's own XGATE stack figure (76 of 126 bytes) is in [`../s12x-xgate/DESIGN.md`](../s12x-xgate/DESIGN.md) 3.7.
* The code figures are the HC12 compiler's and move with its options.

## 7. The S08PA (reference only; no port is started)

**Figures.** An old LIN stack for one responder interface on this family (MC9S08PA16 and PA32) took **317 bytes of RAM, 2405 of code and 313 of const**; the parts have **2048 bytes of RAM (PA16) and 4096 (PA32 and PA60)**: 15 % and 8 % of the RAM.
([`../../docs/footprint.md`](../../docs/footprint.md) section 5 has the same figures.)

**The SCI is not the S12SCIV5** (the PA60 reference manual, chapter 15, three SCI modules): no alternate register map and no bit-error detect (no `BKDFE`/`BERRM`, so the read-back of the commander's own header and responses is done in software: the engine's echo comparison already counts a mismatch, the BERRIF path is replaced by a compare in the receive interrupt); the break is detected by `LBKDE`/`LBKDIF` (`BRK13` also exists), the wake edge by `RXEDGIF`; `SBNS`, `RXINV` and `RWUID` exist. The register layer is a new `linp_hal_s08pa.h` of the version-selected HAL ([`DESIGN.md`](DESIGN.md) 1.4); the engine is shared as for the S12 parts.

**What a port design has to answer first**, in this order:

1. **The RAM it would add against 317 bytes.** One responder interface of this port at rings 2/4, no trace, no counters (b2): block 46 + 24 + 56 = 126, port statics 28 + 13 + 8 = 49, plus the core's responder state (about 140: `lin.c` without the master data, 171 − 22 − 9 for the schedule entry) and the generated tables (frame data and flags, about 10 bytes per frame, and 33 for identifiers and configuration) is **about 350 bytes plus 10 per frame [INFERRED from the G96 figures]**, above the old stack's 317 on a part that has 2048. The first question is the application's free RAM on the PA16; the second, whether a lite core (section 5) is the only way to be at or under 317.
2. **Can the engine be compiled for an HCS08**: it is written to the XGATE's 16-bit C subset and needs 16-bit integers and no library calls; the S08 compiler and the route to it are open.
3. **The tick and the interrupt level**: one timer channel for the 500 us tick (TPM or MTIM), and the SCI interrupt at the only level the CPU has (the I bit): the length of the application's longest interrupt against a byte of 521 us at 19.2 kbaud, as `an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised` shows for the S12 parts (the S08 cannot be raised).
4. **Where the shared block lives**: the HCS08's direct page (the first 256 bytes) makes byte access cheap; a block of about 130 bytes is a large share of it.
5. **The S08PA's break and wake behaviour as a profile question**: with `LBKDE` at 10 bits the question of F1-08 (`docs/reviews/parts/f1-spec-rev5-6-vs-standards.md`: the S12 SCI's 10-bit detector, conformant by LIN's condition, not by ISO's literal one) comes back; how `BRK13` and `LBKDE` set the detection length is for the manual's chapter, and is not guessed here.
