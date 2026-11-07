<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lin-cp-lite: design of the lite core

The lite core is the minimal LIN-CP core for parts with little RAM (for example two commander interfaces on an 8 KB part, or an 8-bit part). This file is its design: files, contexts and state, entry points, the schedule runner, data atomicity, the frame state machine, the declared differences from the open core, time, the C subset, the measured budgets and the binding of a port's engine to the seam. `spec/lite-core.md` is the contract; this file says how `lite/` meets it.
Sources: `spec/lite-core.md` (the contract), `spec/lincp-profile.md` (every LP), `spec/interface-names.md`, `spec/model.md`, `spec/config.md`,
`ports/s12x-xgate/include/linp_shared.h` (the engines' vocabulary), `docs/footprint.md` (the RAM numbers), `docs/BENCH.md` and `tests/bench/` (the oracle's
shape), `upstream/mcux-lin_stack/include/lin_common_api.h` (public names only). **The lite core is an independent implementation: nothing here or in `lite/src` comes from the
open core's protocol sources** (`lowlevel/lin.c`, `coreapi/*.c`, `transport/` and `diagnostic/` of `upstream/mcux-lin_stack`). The open core is a black-box oracle in the tests.
Tags: **[SPEC]** a requirement of the spec, **[CHOICE]** a design choice where the spec leaves the matter open, **[MEASURED-HOST]** a measurement on the host,
**[MEASURED-VM]** a measurement with the target's own compiler and linker (HC12 or HCS08), section 9.

## 1. Files

| File | What |
|---|---|
| `lite/include/lite_types.h` | `l_u8`, `l_u16`, `l_bool`, `l_ifc_handle`, `l_schedule_handle` |
| `lite/include/lite_seam.h` | **the seam**: events up (`lite_event`, `lite_timeout_tick`), operations down (`lite_port_*`), the critical-section pair (`lite_cs_enter/leave`) |
| `lite/include/lite_api.h` | the application interface: `l_sys_init`, `l_ifc_init`, `l_sch_set`, `l_sch_tick`, `l_ifc_wake_up`, `l_ifc_read_status`, node state, status masks, what the accessor macros call |
| `lite/include/lite_core.h` | the types of the generated tables and of the mutable state |
| `lite/src/lite_core.c` | the core, one file |
| `tests/lite/` | hand-written fixtures, the seam driver model for the bench, scenarios, the differential run |

## 2. Contexts, state, sizes

**Contexts [SPEC LP-10, lite-core 5].** Three: the **bus context** (`lite_event`, called from the port's interrupt or CPU leg), the **timer context** (`l_sch_tick` at `T_act`,
`lite_timeout_tick` at `U`), the **main loop** (`l_sch_set`, signals, flags, `l_ifc_*`). **[CHOICE]** the first two do not preempt one another (the S12X port's
hand-off, tick and RTI run at one level, `ports/s12x-xgate/DESIGN.md` 3.1; the S08 has one level): this removes every lock between them. The main loop *can* be preempted
by both, so everything the main loop calls takes `lite_cs_enter/leave` for as few instructions as it can. (If a port runs the contexts at different levels it supplies a pair that masks
them all, and the core is correct for any order of the three, except that it must not be re-entered by itself.)

**The core owns the node state and the idle count** [SPEC]. Per interface, two structures (`lite/include/lite_core.h`), no other mutable object but the frame data and the flags:

| Object | Bytes | Fields |
|---|---|---|
| `lite_com_t` (both roles) | 5 | `node` (the node state), `status` (LP-7.4: bits 0, 1, 3, 4), `fidx` (frame in progress), `tmo` (the count k still to run of the header, no-start or partial-response timeout), `pend` (one bit used: commander activity) |
| `lite_cstate_t` (commander) | **10** (the budget: at most 16) | `lite_com_t` + `sched`, `slot`, `count`, `req`, `req_entry` |
| `lite_rstate_t` (responder) | **8** (host, natural alignment; 7 with 8-bit fields on a 16-bit target when `idle` is 2 bytes and `lite_com_t` 5; the budget: at most 9) | `lite_com_t` + `idle` (u16: the idle count k still to run) |
| frame data | the application's signals at their lengths (176 for the J3068/2 LDF) | one buffer per interface, all ones with the initial values packed over it [SPEC LP-5.7], statically initialised |
| frame flags | `3 * ceil(F / 8)` (9 for 22 frames; the budget allows one byte per frame, 22) | three bit planes: set, new-since-test, tested (section 5) |

**Constants (flash).** Per interface a `lite_ifc_t` (26 bytes on a 16-bit target: role, hardware instance, counts, the idle count k, the go-to-sleep slot, pointers to the id index, the tables and the state), a frame table
(8 bytes per frame: id, length, direction, flag byte and mask, buffer offset; **the last entry is the go-to-sleep command, id 60**), a 64-byte **id index** (identifier to table entry or 255: one load; ids 61 to 63 and the ids the node does not know are absent), slot and schedule tables (2 bytes per slot, 2 per schedule), the response_error carriers (4 bytes each), and
three shared items: the header timeout count `LITE_TMO_HDR`, `lite_tmo_resp[9]`, the partial-response timeout counts by length, and `lite_tmo_nostart[9]`, the no-start abort counts by length (all are the counts k of section 7). **No** identifier-list copy, **no** configuration copy, **no** transport
descriptor, **no** backup buffer [SPEC lite-core 6]. Schedule handles: 0 = `LIN_NULL_SCHEDULE`, 1 = `GOTO_SLEEP_SCHEDULE`, 2 + index = the LDF's, in the order of `model.md` section 5.

## 3. Entry points

| Entry | Context | What it does |
|---|---|---|
| `l_sys_init`, `l_ifc_init(ifc)` | main | clear the interface's state; `lite_port_init`; node IDLE, full idle window; commander: schedule NULL, request cleared, **`count` left alone** (LP-3.3), activity cleared (LP-7.4 f). A refused init leaves node UNINIT and every later call a no-op (LP-11.10) |
| `l_sch_tick(ifc)` | timer | the schedule runner (section 4) |
| `l_sch_set(ifc, sched, entry)` | main | under the critical section: `req` and `req_entry` (LP-10.3: the lite core calls the pair) |
| `l_ifc_wake_up(ifc)` | main | `lite_port_wake_pulse`; leave sleep; full idle window; commander: activity pending (the node's own pulse counts, LP-7.4 c, LP-11.9) |
| `l_ifc_read_status(ifc)` | main | read and clear under the critical section (LIN 7.2.5.8) |
| `lite_sig_rd/wr`, `lite_flg_tst/clr/take` | main (and timer) | section 5 |
| `lite_event(ifc, ev, id, n, data)` | bus | the frame state machine (section 6) |
| `lite_timeout_tick()` | timer | timeouts and the idle window, all interfaces (section 7) |

## 4. The schedule runner (LP-3)

`count` is the ticks left of the slot in progress. Every `l_sch_tick`: `if (count) count--; if (count == 0) { entry point }`. At an entry point the pending request is taken (under the critical section, so `l_sch_set` is atomic
against the tick, LP-10.3) and then the next slot of the active schedule starts: header of its frame, `count = n`, `slot++` (wrapping at the end of the schedule, LP-3.3). Nothing ever writes `count` except the
tick: a switch waits for the slot in progress, and `LIN_NULL_SCHEDULE` and the go-to-sleep schedule keep it running (it stands for "the last slot has run out" when it is 0) [SPEC LP-3.3, G-11]. NULL starts nothing; a request made
after the last slot has run out starts at the next tick. The go-to-sleep schedule has one slot of `gts_ticks` (LP-8.2) carrying id 60 once, and then the schedule becomes NULL at the next entry point: **one command, no repeat**.
Return value (LP-3.6): the 1-based number of the next entry if the next call is an entry point (`count <= 1`) and an entry starts there, else 0. A header the port refuses is a lost slot (no retry within the slot).

## 5. Data atomicity, flags (LP-5.2, LP-6, LP-10.2)

* **Signal read/write.** `lite_sig_wr` is a read-modify-write of one to three bytes of the frame buffer inside `lite_cs_enter/leave`: a writer from the timer context and one from the main loop cannot lose each other's update, and
  the bus context never sees half a value when it copies the frame for `lite_port_send` (it runs outside any writer's critical section). `lite_sig_rd` takes the section only when the signal spans bytes. No per-frame staging buffer
  is needed: that is the "no single-writer rule" of LP-10.2 at the price of a few instructions with the interrupts masked.
* **A received frame** is copied into the buffer **and its flag set inside one critical section, data first**, at the completion event. So "a set flag implies readable data" [SPEC LP-6.1], and at the commander's tick data and flag are
  there together. **[CHOICE]** the core does not hold the data back to the tick (that needs 9 bytes of staging per commander interface for no requirement of LP-6.1, which allows the earlier moment); the differential run
  compares at ticks.
* **Flags** are bit-packed: three planes of `ceil(F/8)` bytes (9 bytes for 22 frames against 22 for a byte per frame: **within the allowance** of one byte per frame, `lite-core.md` sections 2 and 4, so the two-plane `tst`/`clr` pair is allowed; **[MEASURED]** in section 9). Plane S is the flag. `tst` returns S and, if set, marks "tested" (plane T) and clears "new" (plane N);
  `clr` clears S unless N shows a frame completed since the `tst`, in which case S stays and T and N are cleared; a `clr` with no `tst` before it clears S unconditionally. A completion sets S and N. So **what the pair does:** the **old pair `l_flg_tst`/`l_flg_clr` loses
  no frame** that completes between them (the clear leaves the flag set for the next test: LP-6.2 only requires the take and calls the pair racy; this is safer, and costs no RAM beyond the allowance), and `lite_flg_take` (`l_flg_take_LIx_F_flag`, a name of `interface-names.md` section 2) does test and clear in one critical section [SPEC LP-6.2].

## 6. The frame state machine (`lite_event`) [SPEC LP-11.3, LP-11.5, LP-7, LP-8]

Node states: UNINIT, SLEEP, IDLE, HEADER (break seen), RECV_WAIT (response asked for, no byte yet), RECV (bytes arriving), SEND. Every event except in SLEEP restarts a responder's idle window (LP-11.9), including ignored ones.
In SLEEP only `WAKEUP` and `BREAK_OK` act (they wake the node: IDLE, full window). A commander records activity for every event except `ACTIVITY` (LP-7.4 b); `l_sch_tick` turns the record into status bit 4 [SPEC LP-7.4].

* `BREAK_OK`: node HEADER, `tmo = LITE_TMO_HDR` (k). `SYNC_ERROR`, `PID_ERROR`: IDLE (a header with an error is ignored, LP-2.5).
* `PID_OK(id)`: **the decision, inside the call** (LP-11.5, within 6 bit times of the event: the path is one table load, a direction test and one operation): the frame is found by **one load of the id index**, then publish: `send` from the buffer, subscribe: `receive`, anything else, an id outside the
  index (also 61, 62, 63 and a foreign id), the node's own direction `ignore`: no state, flag or table is touched for it (LP-11.3). Id 60 is the table's last entry (direction GTS): a responder receives eight bytes (the go-to-sleep command, LP-8.1), a commander sends the constant command
  only when its own tick started it. `tmo = lite_tmo_resp[len]` (k).
* `RX_COMPLETED(n, data)`: copy, flag, status SUCCESS (section 5); id 60 with first byte 0 on a responder: status GO_TO_SLEEP_SET **at the same event**, `lite_port_sleep`, node SLEEP, no later event needed (LP-7.4: readable while asleep).
  Any other first byte: ignored.
* `TX_COMPLETED`: flag, status SUCCESS; a response_error carrier clears the signal in **all** carriers [SPEC LP-7.2]; the commander's own id 60 with first byte 0: `GO_TO_SLEEP_SET`, sleep, whatever schedule is active [SPEC LP-8.2, G-14].
* `FRAME_ERROR`, `READBACK_ERROR`, `CHECKSUM_ERROR`, `SHORT_RESPONSE`: if the event **names a frame this node takes part in** (or names none and a frame is in progress), status ERROR_IN_RESPONSE, and **a responder sets response_error in every carrier right here**
  (LP-7.2: any error in a frame received or transmitted, never for no response: **no gap G-1**); if that frame is the one in progress the node goes IDLE; an error in the header state (a stop bit, a bit of the node's own header) ends the header, and **on a commander that has no response awaited an error event sets no status bit** (a `READBACK_ERROR` naming the id being sent is a mismatch in the node's own break, sync or identifier; the slot is dropped, there is no response; the event was activity). `RX_OVERRUN` is an error **at once** (the byte is lost; the frame goes on and ends with its own event) but only for the frame in progress. No data reaches a signal, no flag is set (LP-5.3).
  An id that names no frame of the node is ignored (LP-11.3).
* Status word (LP-7.4): bit 0 error, bit 1 transfer, bit 3 go-to-sleep, bit 4 bus activity; **the last-PID byte and bit 2 (overrun) are not kept** (a build that wants them adds them; the differential run does not compare them). A commander's bit 4 is set at the tick for every event but `ACTIVITY`, for a header the port **took**, and for its own wake-up pulse; a refused header is not activity. A responder sets bit 4 on the events of a header. `l_ifc_init` clears the
  pending activity (LP-7.4 f) and not the sticky word.
* `l_sch_set`: the request is taken at the next entry point; **an entry beyond the last of an LDF schedule is ignored** (LIN 7.2.4.2, the open core does the same) while the null and the go-to-sleep schedule take any entry, so a request to park or to sleep is never lost (the open core ignores NULL with
  entry 1 or more, declared). Entry 0 and 1 are the beginning.
* The commander's tick asks the port for the header; **if the port refuses while a response is still awaited** (a partial one from a node that stopped), the frame of the slot that has just ended is over: the response is dropped (an error if bytes had arrived) and the header asked for **once** more; a second refusal loses the slot (no status bit, no activity, no retry loop).

## Declared differences from the open core (reported by the differential run, never hidden; `tests/test_lite_diff.py`)

Each difference has an id `DD-n`; the differential run reports the ones it counts under that id.

| # | Difference | Why |
|---|---|---|
| DD-1 | `response_error`: the lite core sets and clears it (bit 1 of id 16's byte 0 on the wire, the readable signal, the checksum) | LP-7.2; the open core has gap G-1 |
| DD-2 | a received frame reaches the signals and the flag at the **completion event**, the open core's commander at the next tick; a re-initialisation between the two loses the frame in the open core | LP-6.1 allows the earlier moment; saves 9 bytes per commander |
| DD-3 | a commander's response is read when the identifier is complete, the open core's when the tick sends the header | LP-5.2 allows both |
| DD-4 | the null and go-to-sleep schedules take any entry (the open core ignores NULL with entry 1 and GTS with entry 2) | a request to park or sleep is never lost |
| DD-5 | an overrun is an error at once; a frame cut short by a sleep, a re-initialisation or a muted node is ended at other instants than the open core ends it | LP-7.2 "as soon as"; the timeouts differ |
| DD-6 | after a partial or short response (a fault, a stopped node) the lite core always reports the error (LP-7.1); the open core does not always, and when it does it is up to a few ticks earlier or later | the open core's timeout runs from the identifier, the lite core's from the tick that saw the first byte: both are no earlier than `T_Response_Maximum` after the response started (LP-11.4 c) |
| DD-7 | the lite core has no `l_ifc_goto_sleep`; a responder's status word is set as the standard says (not compared for the responder beyond bit 3; bits 0 and 1 are report-only everywhere) | `interface-names.md` does not carry it over |
| DD-8 | the open core counts the timeout of a **partial** response as bus activity in a commander's word; the lite core does not (LP-7.4 e: a response timeout is not activity) | an observation about the open core: the patch 0006 scenarios test only a timeout without bytes |
| DD-9 | a foreign master's response of the wrong length for an id the commander subscribes to: the open core takes it for the frame of its own last header (an error, no data); the lite core looks the frame up by its identifier | not exercised by the differential run (two masters) |
| DD-10 | a muted node (a transmitter that accepts and sends nothing) believes it sent: the lite core times the response out and counts an error, the open core's model stays silent | only the commander is muted by the run, and not together with wake-up calls, sleeping or lost bytes |
| DD-11 | an echo mismatch of the commander's **own header** (`lite-core.md` section 5): the lite core sets **no** status bit 0, the open core does; all 1501 report-only differences of the differential run (1320 traces) are this one | the standard has no response in that slot |
| DD-12 | the status word has no last-PID byte and no overrun bit | not required (`lite-core.md` section 4) |

## 7. Time (LP-11.4, LP-8.3): the counter convention

A counter **armed with k expires at the k-th following `timeout_tick()`** (`if (tmo > 1) tmo--; else expire`), so the elapsed time lies in ((k-1)·U, k·U] whatever the tick phase [SPEC lite-core.md section 5]. The generator emits **k = floor(T / U) + 2**:
`LITE_TMO_HDR` = 6 for `T_Header_Maximum` and `lite_tmo_resp[N]` for `T_Response_Maximum(N)` (15 for N = 8) at U = 500 µs, never early and at most two ticks late; **`lite_tmo_nostart[N] = max(k_response(N), floor((23.6 + 4 (N + 1)) · T_Bit / U) + 3)`** (RV-L-22: 6, 6, 7, 9, 10, 12, 13, 15 for N = 1..8 at 500 µs) for the no-start abort. **Header:** armed at `BREAK_OK`; expiry: `lite_port_idle`, IDLE, no status bit.
**Response:** armed at the decision with `lite_tmo_nostart[N]` (the core sees a response only after its first byte has completed, and the standard lets a response start up to 13.6 + 4 (N + 1) bit times after a nominal header, so a legal late response of N = 1 would be lost to `k_response(N)`: `T:no_start_timeout_never_early`) and **re-armed with `lite_tmo_resp[N]` at the first tick at which `lite_port_rx_count` (data bytes, at most n) reads above 0** (the response has started: the node is RECV, so `T_Response_Maximum` counts from there, LP-11.4 c, and a response still arriving is never cut, LP-11.4 a); a timeout in RECV with bytes is a partial response:
ERROR_IN_RESPONSE (and response_error on a responder), `lite_port_abort`; a response of the node's own that does not complete is aborted and counted. **A response that never starts is not an error (LP-7.3). [SPEC]** the core aborts it quietly at the no-start timeout (`k_response(N)` ticks after the decision) and returns to IDLE, no status bit; the idle window runs on meanwhile (`T:response_never_starts_goes_idle`). **Idle window:** a responder in **any awake state** (the window runs whatever the node is waiting for, so a response that never comes cannot delay the sleep) counts `idle` down once per tick and sleeps (`lite_port_sleep`, **no** status bit) at the
k-th tick after the last restart, k = n + 1 with n = ceil(T_cfg/U) (V-19: the realised window is (n·U, (n+1)·U]); restarted by every event including `ACTIVITY`, by the node's own wake-up pulse, by leaving sleep and by `l_ifc_init`, **not** by a timeout. A commander has no idle window (LP-8.4, no gap G-9). Both ticks may come from one timer or two (LP-9.4).

## 8. C subset, build

C90 (`-std=c90 -pedantic`), `/* */` comments, no `inline`, no declaration after a statement, no `stdint.h`/`stdbool.h`, 16-bit `int` safe (every narrowing is cast: `-Wconversion` clean), **no 32-bit arithmetic anywhere**
(times come from tables), no recursion, no function pointers, no library calls, no `switch` over a non-constant range that a compiler turns into a table in the XGATE sense (the core does not run on the XGATE). Per-byte paths do not exist in the core:
the only per-frame loops are the response_error carrier list (at most a handful of entries) and an at most 8-byte copy (the table search of a `PID_OK` is the id index, one load). Host gates: `-std=c90 -pedantic -Wall -Wextra -Wconversion -Werror` on `lite/`, ASan and UBSan in the tests.

## 9. Measured budgets

**[MEASURED-HOST] (64-bit host, natural alignment):** `sizeof(lite_com_t)` 5, `lite_cstate_t` **10**, `lite_rstate_t` 8 (7 on a 16-bit target without alignment padding; the HCS08 map says 7), `lite_frame_t` 8, `lite_ifc_t` 80 (26 on a 16-bit target: pointers are 2 bytes). The per-interface core state is therefore **10 bytes
(commander) and 7 to 8 (responder)** against the budget's at most 16 and 9 (an earlier form of the core: 28 and 20; stretch 20 and 14). The unit test (`tests/lite/core_unit.c`, `tests/test_lite.py`) builds the core with `-std=c90 -pedantic -Wall -Wextra -Wconversion -Werror` under gcc/clang and runs against a mock port under ASan and UBSan.

**[MEASURED-VM] (CodeWarrior HC12 and HCS08 compilers, 2026-10-21):** the core, the generated tables and a **stub seam adapter** (every operation does nothing and holds no variable; stub interrupt routines for the SCI and the tick call `lite_event` and `lite_timeout_tick`) are compiled and linked into a scratch copy of an example application's project, under the file names the project already lists; the tables are the generator's `core.kind = "lite"` output for example configurations of one and two commanders. The figures are what the linker allocated (the map's OBJECT-ALLOCATION table) for the core's module and the tables' module; the **port's own RAM is not in them** (the stub has none).

| Build | RAM, core + tables | of which | code, core + tables | const (flash) |
|---|---|---|---|---|
| G96 (MC9S12G96), **two commanders** | **390** | buffers 352 (2 x 176), flags 18 (2 x 9), core state 20 (2 x 10) | 2909 + 437 = **3346** | 1242 (tables 882, initial values of the buffers 352, GTS data 8) |
| G96, **one commander** | **195** | 176 + 9 + 10 | 2911 + 214 = **3125** | 634 |
| XET256 (two commanders on SCI2 and SCI0, the engine on the CPU) | **390** | the same | 2908 + 437 = **3345** | 1242 |
| MC9S08PA32 (**HCS08 compiler**), **one responder** of the J3068 LDF | **184** | 168 + 9 + 7 | **4557** (stub and anchor included) | 300 + 168 initial values |

**Against the targets of `lite-core.md` section 2** (per component; the port's figures are the published ones, **[CALC]**: 180 bytes per interface for the engine block with rings 2/4, counters on, plus 8 of adapter state, and 21 shared; the lite core owns the state `cpu[]` kept, so `cpu[]` is not added):

| Row | Target / stretch | Measured core + tables | With the port **[CALC]** | Verdict |
|---|---|---|---|---|
| G96, two commanders, everything LIN | at most 810 / 720 | 390 | 390 + 2 x 180 + 21 = **771** (679 with the diagnostic counters off) | target **met**, stretch met only with counters off |
| G96, one commander | at most 420 / 370 | 195 | 195 + 180 + 21 = **396** (350 with counters off) | target **met**, stretch only with counters off |
| core state per interface (data, flags and the port's block excluded) | at most 16 commander, 9 responder (an earlier stretch of 20 / 14 is met too) | **10** commander (`lite_st_LIx` in the map), **7** responder (HCS08 map) | | **met** |
| S08PA, one responder (the J3068 LDF's 168-byte buffer) | at most 317 / 270, with direct-call mode and counters off | **184** | 184 + engine block 58 + shared 21 + adapter 8 = **271** with direct-call mode and counters off (target met by 46; stretch 270 missed by 1); **339 with the engine as built** (rings 2/4, counters off: a miss of 22 against 317, reported as the spec asks) | target met only with the engine change |
| core code, two commanders, HC12 (indicative, not a gate) | about 2000 | **3346** (G96), **3345** (XET256); the core alone 2909 / 2908 | | **above the indicative figure by 1346**; the open core is 4199 (-20 %) |

**On the code figure.** The HC12 compiler (with the options of the example application) turns the core's byte arithmetic through pointers into long sequences; the 38 functions of the core are largest in `lite_event` (494 bytes), `decide` (208), `entry_point` (167), `lite_flg_clr` (159), `rx_done` (153), `timeout_ifc` (139), `lite_sig_wr` (130), `tx_done` (115), `start_header` (112) and `lite_sig_rd` (111); the tables' module adds 437 on two commanders (the per-signal write functions). The id index took 176 bytes of code out (the table search and the go-to-sleep special cases) for 64 + 8 bytes of flash per interface. Levers, **[CALC]** (not built): the generic `lite_sig_rd`/`lite_sig_wr` (241 bytes) replaced by emitted straight-line code for byte-aligned signals saves about 150 of them and costs about 6 per accessor, a loss for 40 or more signals; neither reaches 2000. The code figure is indicative, not a gate; **flash is not the constraint on these targets**: the G96 build of the example application has 25 224 bytes of near flash free with everything of the application in it, and the S08PA parts have 16 to 60 kilobytes (4557 bytes of code on the HCS08 against 2405 for an existing stack on the example application [`lite-core.md` section 2] is +2152; that application's image is about 23 kB, so about 25 kB with the lite core: it fits a PA32 (32 kB), not a PA16 (16 kB), which the design of an S08PA port must weigh).

**HCS08 build (exists, no port).** An HCS08 project can carry the lite core without an S08PA port: a scratch project of the MC9S08PA32 holds, in one translation unit, the generated tables for **one responder interface of the J3068 LDF**, the core and the stub, plus one call of an anchor in `main` so that the linker keeps the whole core. The core compiles clean with the HCS08 compiler (C90, 16-bit int; 0 errors). The linker warns `L1981: No copydown created for initialized object lite_buf_LI0` when the project's own start-up code does no copy-down: the lite buffers carry the LDF's initial signal values as initialised data (168 bytes of flash image in the other builds). A project without copy-down needs the core to write the initial values itself (a const table copied by `l_ifc_init`: same flash, no change in RAM).

**What the table does not cover.** The port's RAM is the published figure of the XGATE and CPU-engine ports, not a lite port's (the stub has none); the code figures are those of the example application's compiler options (the G96 and the XET256 builds give the same core within 1 byte); the stack depth of the chain interrupt, event, core, operation is not measured (reported, not budgeted; a hardware measurement).

## 10. Binding an engine to the seam

The seam (`lite_seam.h`) is the engines' vocabulary, so `ports/s12x-xgate` and `ports/s12-sci` change only in their CPU leg (the translation of `LIN_DRV_*` into commands and of events into the core's callback); the engines do not change.

| Seam | Engine | Notes |
|---|---|---|
| `lite_port_init(ifc, hw, 19200, role)` | `LINP_OP_INIT` (divisor from the clock, tolerance check LP-2.1) | non-zero if refused (XGATE not enabled, divisor out of tolerance, instance not in the build): LP-11.10; the adapter keeps the `ifc` to hardware map |
| `lite_port_header(ifc, id)` | `LINP_OP_HEADER` | refused (non-zero) while a frame is on the bus; **from sleep it must work** (LP-11.6) and the own break then raises `LITE_EV_WAKEUP` before `BREAK_OK` |
| `lite_port_send(ifc, n, data)` | `LINP_OP_SEND`, `a` = the frame sequence of the PID event the adapter just delivered, `d` = a copy of `data` | `data` is valid only during the call (it points into the frame buffer, called with the critical section held) |
| `lite_port_receive(ifc, n)`, `lite_port_ignore(ifc)` | `LINP_OP_RECV`, `LINP_OP_IGNORE`, same `a` | the core always decides inside the `PID_OK` call (it ignores what is not its); the adapter's "no call: queue IGNORE" stays as a safety net |
| `lite_port_abort`, `lite_port_idle`, `lite_port_sleep`, `lite_port_wake_pulse` | `LINP_OP_ABORT`, `LINP_OP_IDLE`, `LINP_OP_SLEEP`, `LINP_OP_WAKEUP` | the port is awake after the pulse (the pulse also leaves sleep); no operation calls `lite_event` from inside itself |
| `lite_port_rx_count(ifc)` | the engine's `rx_cnt` (data bytes received of the response asked for with `receive`, **at most n**, the checksum not counted; 0 when none is awaited) | listed among the operations in `lite-core.md` section 5; read-only, from the tick |
| `lite_cs_enter()` / `lite_cs_leave(saved)` | `LINP_IRQ_SAVE` / `LINP_IRQ_RESTORE` (CCR on the HC12, PS on the HCS08) | must nest; the core holds it for a signal write, a flag take, a copy of at most 8 bytes and `lite_port_send` |
| `lite_event(ifc, ev, id, n, data)` | the CPU leg, for every ring entry in bus order | event numbers are the engines' `LINP_EV_*`; `RX_COMPLETED` carries the bytes in `data` (by value from the ring entry); `NOTIFY` is ignored; an event naming no frame has `id = LITE_ID_NONE` (header-phase errors); a response error names the frame; **no event for a byte the node ignores except `LITE_EV_ACTIVITY` (= `LINP_EV_NONE`) once per tick that saw one** (the engine's `activity` counter, as `LIN_NO_EVENT` in the S12 CPU leg) |
| `lite_timeout_tick()` | the CPU leg's tick: once per 500 µs the engine counted (replayed if the CPU was late, serving events older than the tick first, as DESIGN 3.6 of the XGATE port) | `l_sch_tick` is the application's timer, not the port's |

What goes away from the CPU leg: the `lin_state_t` and the node-state variable, the timeout counter and its arming, the response buffer, `LIN_DRV_GetReceiveStatus` bookkeeping; the core owns them (10 bytes per commander, 8 per responder). What stays: the rings and the epochs (a stale event must still be dropped before the core sees it), the engine blocks, the tick replay. **Context rule (section 2):** `lite_event`, `lite_timeout_tick` and `l_sch_tick` must not preempt one another, i.e. the adapter's interrupts run at the level of the application's timer (the XGATE port's `INT_XGPRIO` = the RTI's level), or the adapter's critical-section pair masks all three.

## 11. Tests by topic

| Topic | Behaviour | Tests |
|---|---|---|
| status word | bits 0, 1, 3, 4 only; no last-PID byte, no `pid_of`, no bit 2 (the state is 1 byte smaller, the code 100 bytes) | `core_unit.c` t_revision2, bench `status_word_bits` (adapted), the differential compare (mask 0x0018 mandatory) |
| timeout counts | the generator emits k = floor(T/U) + 2 (header 6, response by length 4..15, idle n + 1); a counter armed with k expires at the k-th tick; the core's tick is `if (tmo > 1) tmo--; else expire` | `test_lite_gen.py` (independent computation), `core_unit.c` t_timeouts / t_idle_window, bench `timeout_phase` sweep |
| id index and the go-to-sleep entry | the frame table ends with id 60 (direction GTS); a 64-byte const index gives the entry in one load; there is no `find_frame` and no special case of id 60 in the event paths (176 bytes of code less than a table search) | `test_lite_gen.py` `test_id_index_and_the_go_to_sleep_entry`, bench `table_properties` (lite version), `core_unit.c` t_revision2 |
| own-header echo | a `READBACK_ERROR` (or any error) on a commander with no response awaited sets no status bit; the event stays activity (DD-11) | `core_unit.c` t_revision2; the differential run counts the open core's bit 0 as report-only |
| generator validators | `signal_flags` other than "none" is an error for lite; V-14 lifted; V-15 with lite limits (254 frames incl. go-to-sleep, 254 schedules, 254 slots, idle k <= 65535); V-16 not emitted, V-23 a warning | `test_lite_gen.py` `test_signal_flags_is_an_error_and_v14_is_lifted` |
| seam rules | the model refuses a recursive `event()` (a delivery inside a delivery fails the run); ACTIVITY is delivered before the tick, restarts the idle count and sets no status bit; ids are meaningful per event as the spec's table says (the model passes the id only where it applies) | `lite_uart.c` guard; `core_unit.c` |
| differential tolerance table | the compare follows `lite-core.md` section 8: bits 0 and 1 report-only (counted per side), mask 0x0018 mandatory, carrier masked including the carrier frame's checksum byte, sampling at tick instants; the window is 10 bit times + 3U = 2.1 ms | `tests/test_lite_diff.py` |
| no-start count | the generator emits `lite_tmo_nostart[9]`; the receive paths of `decide` arm it, the first byte seen re-arms `lite_tmo_resp[N]` | `test_lite_gen.py` (independent computation), `core_unit.c` t_revision2, bench `no_start_timeout_never_early` (sweep: 25 tick phases x 3 response spaces up to the latest legal start; fails with `k_response`) |
| responder header timeout | armed at `BREAK_OK` for both roles | `core_unit.c` t_timeouts (LI1), bench `lost_sync_byte_returns_to_idle` (`T:responder_lost_sync_returns_idle`) |
| `rx_count` | data bytes only, at most n (the model counts so; the core tests for non-zero) | `lite_uart.c` |
| response that never starts | aborted quietly at its no-start timeout; the idle window runs whatever the node waits for; a responder's bit 4 is set on header events only; the 6-bit-time decision bound is a property of the code path (one load, one direction test, one operation) and a hardware measurement for a port | bench `response_never_starts_goes_idle` (`T:response_never_starts_goes_idle`), `core_unit.c` |
| scenario classification | `tests/lite/README.md`: 44 unchanged, 11 adapted, 6 replaced, none excluded, of the 61 of `bench_pair.c` (and the 12 others); two lite-only scenarios, `response_never_starts_goes_idle` and `no_start_timeout_never_early` | `tests/test_lite_bench.py` |
