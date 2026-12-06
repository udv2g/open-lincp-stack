<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# `lin-cp-lite`: the minimal LIN-CP core (track B)

**Status:** revision 2 (2026-10-21), amended 2026-11-03 to match revision 15 of `lincp-profile.md` (RV-B-14): the idle count runs in every mode but sleep (section 5); the differential run is against the open core with patch 0008, which has the same count (section 8). Facts, requirements and tables; no code.
The lite core is built for the tight-RAM targets; the open core serves the rest. Inputs: `docs/footprint.md` (measured budgets), `docs/SCOPE-LIN-CP-PROFILE.md` section 4, `lincp-profile.md` (the behaviour, which this core must meet), `interface-names.md`, and the byte engines (`ports/common/engine/include/linp_shared.h`).
Figures come from the measurements in `docs/footprint.md` and from the linker map of an existing stack on an S08PA build; where a figure is an estimate it says so.

## 1. Why, and for which targets

The open core (track A) serves the MC9S12XET256 parts and a one-commander G96 (`docs/footprint.md`). It does **not** fit **two commanders on the MC9S12G96** (8192 bytes of RAM in all: 1300 bytes of LIN stack against 962 available, 338 short; 872 bytes with every lever, nothing left for the second channel's application), and it is the wrong shape for **S08PA** parts
(MC9S08PA16: 2048 bytes of RAM, MC9S08PA32 and PA60: 4096 bytes, one responder interface, 317 bytes of RAM for an existing stack on a PA32 build of an example application). Per interface the open core's own state and the tables around it are **259 of 635 bytes (41 %)**: `lowlevel/lin.c` state 171 + schedule bookkeeping 9 + frame and updating flags 46 + identifier copy and configuration 33
(the 69 % quoted in `docs/footprint.md` adds the 176 bytes of signal data, which any core needs). The lite core removes the 259 by design and, because it owns the node state, lets the port's CPU leg shrink with it.

| Target | Core | Why |
|---|---|---|
| MC9S12XET256, with or without XGATE | **open core** (track A) | fits, measured, on hardware; keeps the BSD core as the reference |
| MC9S12G96, one commander | open core | fits with the port's levers (665 bytes, 297 free) |
| **MC9S12G96, two commanders** | **lite** | does not fit otherwise |
| **MC9S08PA16/PA32/PA60** | **lite** | RAM class; also the 8-bit CPU |
| any new target | decided per target; lite is the default for parts with under 8 KB of RAM | |

## 2. Budgets (targets, to be confirmed by measurement; a missed target is reported, not hidden)

**Stated per component, with the levers each total relies on** (RV-L-05, 06). Bytes of RAM, J3068/2 LDF (22 frames of 8 data bytes per interface), the S12 ports' engine blocks included. "Port" is the engine block of one interface (172 bytes with rings 2/4, counters on, trace off) plus 8 bytes of adapter state (frame sequence, decided flag, epoch: the adapter's, not the core's); "shared" is `linp_glob` 8 + the CPU statics 13 = 21.

| Component (per interface unless said) | Commander | Responder | Note |
|---|---|---|---|
| signal data (the LDF's frames at their lengths) | 176 | 176 | the same on any core |
| frame flags: one byte per frame (the byte may carry the flag, a tested bit and a new bit) | 22 | 22 | 3 bytes if packed at one bit per frame, 9 for three planes: the accessors hide it |
| **core state** (everything the core keeps per interface, flags and data excluded) | **at most 16** | **at most 9** | an itemised count gives 11 (commander), 7 (responder) with 8-bit fields; 16-bit counters give 16 to 18 |
| port: engine block + adapter | 180 | 180 | rings 2/4, counters on, trace 0 |
| shared (port) | 21 per build | 21 | |

| Build | Open core today | **Target** | Stretch | What the stretch relies on |
|---|---|---|---|---|
| G96, two commanders, everything LIN | 1300 (smallest open build) | **at most 810** (2 x (176 + 22 + 16 + 180) + 21 = 809; leaves 150 for the second channel's application) | **720** | diagnostic counters off (92 bytes; **a field build may run without them**) |
| G96, one commander | 665 | at most 420 (415) | 370 | counters off (46) |
| S08PA, one responder, the J3068 LDF's 168-byte frame buffer | 317 (an existing stack, from the map of an example S08PA application: the eight LIN modules) | **at most 317 with direct-call mode and counters off** (168 + 21 flags + 9 + engine block 58 + shared 21 + adapter 8 = 285) | 270 | direct-call mode (no rings: an engine change not yet built, about 68 bytes on the S08PA and 148 on the G96; `docs/footprint.md` section 2) and counters off; **with the engine as built (rings 2/4, counters off) the same sum is 353 and is reported, not hidden** |

* **Code:** the measurement of revision 2 (`lite/DESIGN.md` section 9, [MEASURED-VM], 2026-10-21) is **3340 bytes for two commanders on the HC12 compiler** (3346 in the later build of `lite/DESIGN.md` section 9) against the open core's 4199: a 20 % saving, not the 52 % the indicative 2000 asked. **The code target is withdrawn** (it had no derivation and the G96 is not code-limited: 34 kB of banked flash used of 61 kB with the lite core). **Reported, not a gate**; on the HCS08 the core is 4516 bytes for one responder against 2405 for an existing stack on the example S08PA application, which the design of an S08PA port must weigh against the part's flash (PA16 16 kB, PA32 32 kB; that application's image is already about 23 kB).
* **Stack:** the chain engine, event, core, operation, callback runs inside one interrupt on parts with a single level; its depth is **reported** by the real-compiler build and is in no total above.
* A measured build may move these figures; the measurement says by how much and why.

## 3. Where it sits

```
application  ──  generated names header (lin_app_names.h: l_sys_init ... accessors, flags)      same names as the open core (interface-names.md)
                    │
              lin-cp-lite core ── generated tables (const: frames, id index, schedules, timeout counts, carriers)
                    │            the seam of section 5: operations down, events up
              byte engine / port ── ports/s12x-xgate, ports/s12-sci, later ports/s08pa (an adapter binds the engine to the seam)
```

* **Independent.** No code, comment or table is taken from the open core or from any vendor package. The lite core is written from this file, `lincp-profile.md`, `interface-names.md`, the public standards the spec quotes and the engine vocabulary. It **may run the open core as a black-box oracle in tests** (section 8) and read its *public API header* for the names the application sees,
  but **does not read the open core's protocol sources while it is written**. **Stated exception, so that a similarity comparison of `lite/` with `upstream/` has a baseline (RV-L-20):** the **event names** of section 5 are the public `lin_event_id_t` names of the open core's BSD header (and the engines' own `LINP_EV_*`, which use the same words) and the **frame table's fields** length, direction and buffer offset are the public frame structure's fields: functional, public, not a breach.
* **The application sees the same interface** as with the open core: `interface-names.md` sections 1 and 2, with the header contract of section 1a: **`lin_app_names.h` is the one header for the API and the names**, and after it alone every function the build's roles provide has its prototype in scope (`model.md` section 9). Source compatibility for the application is the first requirement.
* **One core, role per interface** (LP-1.2); a build may mix them; an `inert` interface keeps its names and costs no RAM.

## 4. Behaviour: what the core must do

**Every requirement of `lincp-profile.md` applies**, as written, with the readings below. The tests are the same `T:` names. Where the open core has a gap (profile section 13) the lite core has **no gap**.

| LP | Lite core |
|---|---|
| **LP-1** (roles) | role per interface from the generated table; commander and responder paths in one core; at most two interfaces |
| **LP-2** (wire) | the engine owns break, sync, parity, checksum and read-back; the core's consequences: a responder **receives id 60** (the go-to-sleep command, LP-8.1) and a commander **sends it**, so **the frame table carries the go-to-sleep entry** (as the model's layout puts it last); ids 61 to 63 are ignored **by absence from the table** (LP-4.2, LP-2.4) |
| **LP-3** (schedule runner) | one `T_act` per build via `l_sch_tick`; slot counts, the two built-in schedules, switching at the next entry point, start latency (the slot countdown is never cleared and keeps running while NULL or the go-to-sleep schedule is active), the return value (LP-3.6). **An `entry` beyond the last of an LDF schedule is ignored (LIN 7.2.4.2); for the two built-in schedules any entry is taken, so a request to park is never lost.** |
| **LP-4** (responder) | answers the frames it publishes, receives the ones it subscribes to, ignores the rest; **no schedule API in a build with no commander interface** (`interface-names.md` section 1a) |
| **LP-5, LP-6** (signals, flags) | bit-exact packing; **uncovered bits are 1** (LP-5.7); atomic read and write (LP-5.2). **Frame data and flag of a received frame: the data are copied and the flag is set at the completion event, inside one critical section, data first** (LP-6.1 requires the order and a latest moment, the next tick after the maximum frame length, and says earlier only makes the data available sooner; so there is no staging buffer, 9 bytes per commander saved). **The atomic take** `l_flg_take_LIx_<F>_flag()` (new carried-over name, `interface-names.md` section 2) returns the flag and clears it in one critical section and loses nothing (LP-6.2, `T:frame_flag_take_no_loss`); the `tst`/`clr` pair stays for source compatibility; the core may make it safer than LP-6.2 requires (a tested bit and a new bit per frame) if that costs no RAM, and says what it does (`lite/DESIGN.md` section 5) |
| **LP-7** (status) | bit 0 (error in response), bit 1 (successful transfer), bit 3 (go-to-sleep command received, a responder) and bit 4 (bus activity, a commander as LP-7.4 defines it; **a responder's bit 4 is not required by the profile; the lite core sets it by the events of a header only (`BREAK_OK`, `SYNC_ERROR`, `PID_OK`, `PID_ERROR`, `WAKEUP`), not by the completion or error of a response and not by `ACTIVITY`. This is not the open core's rule: the open core sets a responder's bit 4 with the result of a frame the node takes part in (with bit 0 or bit 1) and never for a header alone, so the two cores differ there by design (RV-LC-35)**), one byte per interface; **the last-PID byte (bits 8..15) and bit 2 (overrun) are not required and are dropped (one byte and a few instructions saved; a build that keeps them says so and the differential run does not compare them)**; **`response_error` natively** (LP-7.2: set on any error in a frame the node received or transmitted, cleared when a carrying frame is transmitted successfully, never set for no response; **no gap G-1**; carriers listed by the generator, section 6) |
| **LP-8** (sleep, wake) | the go-to-sleep command and slot; a commander sleeps after its own **successful** command whatever schedule is active (LP-8.2); a responder sleeps on the command or after the realised idle window (V-19: **the core owns the idle count**; section 5 says what restarts it); no idle sleep for a commander; wake by pulse or break; a commander sends a header from sleep (LP-11.6) |
| **LP-9** (dual) | all state per interface, no shared mutable object; independence tests as for the open core |
| **LP-10** (contexts) | **signal writes and flag operations are done in place under the core's critical section** (`cs_enter`/`cs_leave`, section 5); there is no staging buffer (writes are at most 8 bytes); `l_sch_set` is atomic against `l_sch_tick` by the same pair (LP-10.3: the lite core **does** use it, unlike the open core, G-4b) |
| **LP-11** (port contract) | replaced by the seam of section 5 (the event order, timeouts in time and the idle-event duty carry over); **LP-11.11's three symbols do not exist for lite** |
| **LP-12** | capacity as written; C dialect as LP-12.2 (**C90, no `inline`, no declaration after a statement, no `stdint.h`/`stdbool.h`**); HC12 and **HCS08** compilers (CodeWarrior for Microcontrollers V6.3) and gcc/clang `-std=c99`; 16-bit `int`; **no 32-bit arithmetic on a path that runs per byte** (the S08 is an 8-bit CPU) |

## 5. The seam: operations down, events up

The seam is **derived from the byte engines' vocabulary** (`ports/common/engine/include/linp_shared.h`: `LINP_OP_*`, `LINP_EV_*`) and **an adapter** in each port binds an engine to it. The adapter is not empty (RV-L-07): it keeps the engines' frame sequence and epoch (the engine drops a decision made for a stale frame), turns `init(ifc, hw, baud, role)` into the engine's divisor, and synthesises `ACTIVITY` from the engine's activity counter. The engines do not change, **except** that direct-call
delivery (no ring in a CPU-only build, direct-call mode, `docs/footprint.md` section 2) is an engine and CPU-leg change that a port makes separately; until then the adapter delivers `event()` from its CPU leg. The C names are those of `lite/include/lite_seam.h`.

**Operations (core to port).** Each returns 0 on success, non-zero if the port refuses (section below). Callable from the tick, the application's context and **from within `event()`**; the port makes them safe against its own interrupt (LP-10.3).

| Operation | Meaning | Engine op |
|---|---|---|
| `init(ifc, hw, baud, role)` / `deinit(ifc)` | configure and silence the interface: `hw` the hardware instance the generator emitted (V-20), `baud` the nominal 19200, `role`; **the port computes the divisor and checks the tolerance** (LP-2.1, `T:baud_divisor_tolerance`); non-zero leaves the interface unusable and safe (LP-11.10) | `INIT`, `DEINIT` |
| `header(ifc, id)` | commander: break (13 bit times), sync, protected identifier, each byte read back; works from sleep (LP-11.6). **Non-zero if a frame, a wake-up pulse or a sleep transition is in progress** | `HEADER` |
| `send(ifc, n, data)` | respond: `n` data bytes (1..8); the engine adds the checksum (classic for ids 60 and 61, enhanced otherwise, LP-2.4), each byte read back | `SEND` |
| `receive(ifc, n)` | expect `n` data bytes and a checksum | `RECV` |
| `ignore(ifc)` | the response that follows is not this node's | `IGNORE` |
| **`rx_count(ifc)`** | response bytes received so far: **at most `n`** (the engine's `rx_cnt` counts the data bytes and stops at `n`; the core uses only "zero or not" and "all `n` or not"), 0 before the first; **read by the core at every driver tick while it waits for a response**; the engines have it (`rx_cnt`) | (read of `rx_cnt`) |
| `abort(ifc)` / `idle(ifc)` | drop what is in progress and go idle (unless asleep) / leave it and go idle | `ABORT`, `IDLE` |
| `sleep(ifc)` / `wake_pulse(ifc)` | enter bus sleep / send the wake-up pulse | `SLEEP`, `WAKEUP` |

**Services the core needs from the port or the application (not operations on an interface).** `cs_enter()` returns the saved interrupt mask and `cs_leave(saved)` restores it: **nestable, usable inside an interrupt, supplied by the port or the application** (LIN's `l_sys_irq_disable`/`restore` are not used because the open core's declarations do not nest and are not carried over, `interface-names.md` section 1).

**Events (port to core).** Delivered by `event(ifc, ev, id, n, data)` from the port's interrupt or CPU leg; the core's reaction is short and bounded (no loop over frames: the lookup of section 6 is an index). The port copies received bytes into `data` (at most 8) before the call.

| Event | Meaning | `id` meaningful |
|---|---|---|
| `WAKEUP` | a wake-up pulse or a break seen while asleep (also the node's own break when `header()` is called from sleep) | no |
| `BREAK_OK`, `SYNC_ERROR`, `PID_ERROR` | header progress and faults (a header with a parity or sync error is ignored, LP-2.5) | no |
| `PID_OK(id)` | the header is complete (also the commander's own header read back): **the core decides** by calling `send`, `receive` or `ignore` **within 6 bit times (312 µs at 19.2 kbit/s) of the event's delivery**, so that the first response byte starts within 8 bit times of the PID's stop bit (LP-11.5; the slack of an N = 1 frame is 21.6 bit times, LIN 2.3.2); the engines hold the response's bytes until the decision | yes |
| `TX_COMPLETED`, `RX_COMPLETED(n, data)` | a response was sent / received without error | yes |
| `FRAME_ERROR`, `READBACK_ERROR`, `CHECKSUM_ERROR`, `RX_OVERRUN`, `SHORT_RESPONSE` | the response had that error (LP-7.1, LP-2.6); **`READBACK_ERROR` is also raised for a mismatch in the node's own break, sync or PID echo** (then `id` is the id being sent): the core aborts the slot (as for a refused header below), sets no status bit (there is no response) and counts it as activity | yes |
| `ACTIVITY` | **at least once per driver tick `U` in which any byte or any dominant/recessive edge occurred, in every mode but sleep, delivered before that tick's `timeout_tick()`** (LP-11.9; the adapter synthesises it from the engine's activity counter, as the S12 ports' CPU leg already does with `LIN_NO_EVENT`; at most one tick of coalescing is within V-19's margin). It **restarts the idle count and sets no status bit**: it is not a counted event for a commander's bit 4 (LP-7.4) | no |

**Order (RV-L-03, LP-11.3, LP-11.4 a).** Events are delivered **in bus order**; **an event the port has seen before a tick is delivered before that tick's `timeout_tick()` and `l_sch_tick()`** (a port that cannot deliver at once queues and drains before it calls the core's tick, as the S12X CPU leg does). **An event that predates an operation that forced the engine's mode (`abort`, `idle`, `sleep`, `deinit`, a new `header`) is not delivered** (the engine's epoch rule: the port drops it). Orders to expect: a header from sleep gives `WAKEUP`, then `BREAK_OK`, then the header events; a responder woken by a pulse gives `WAKEUP` alone, by a break `WAKEUP` and then, depending on the build's first-header setting (LP-8.5), `BREAK_OK` and the header events or nothing.
**Operations from within `event()`:** the port guarantees that an operation the core calls from within `event()` for the same interface takes effect **in order** with the port's other operations and that events the operation causes are **queued until `event()` returns** (the port never calls `event()` recursively). A port whose engine runs on the same CPU does the work before `event()` returns; **a port whose engine runs on another core (the XGATE: a command ring) only guarantees the order, and the core must not depend on the engine having acted when `event()` returns** (it depends on the order only; RV-L-25).

**Time.** Two entry points called by the application or port: `l_sch_tick(ifc)` at `T_act` (commanders) and `timeout_tick()` at the driver tick `U` (`core.timeout_unit_us`, 500 µs). One timer or two (LP-9.4); merging the two entry points when `T_act` equals `U` is not specified. The core never reads a hardware timer. **Counter convention (RV-L-02):** a counter armed with `k` expires at the **k-th following `timeout_tick()`**, so the elapsed time lies in `((k-1)·U, k·U]` whatever the phase. **The generator emits `k`** (section 6):
`k_header = ⌊T_Header_Maximum / U⌋ + 2` (`T_Header_Maximum = 1.4 · 34 · T_Bit`), `k_response(N) = ⌊T_Response_Maximum(N) / U⌋ + 2` (`T_Response_Maximum(N) = 1.4 · 10 · (N+1) · T_Bit`), **`k_nostart(N) = max(k_response(N), ⌊(23.6 + 4·(N+1)) · T_Bit / U⌋ + 3)`** (the no-start timeout, below), `k_idle = n + 1` with `n = ⌈T_cfg / U⌉` (V-19), so the realised idle time is `(n·U, (n+1)·U]` as V-19 computes it. At `U` = 500 µs: `k_header` = 6, `k_response(8)` = 15 (elapsed in (7.0 ms, 7.5 ms] against 6.5625 ms).
* **Header timeout (both roles, RV-L-23):** a **commander** arms it when `header()` is accepted, a **responder** at `BREAK_OK` (so a lost sync or PID byte leaves the header state); cleared by `PID_OK` or any header fault; on expiry the core calls `abort`, the node goes IDLE (a commander's slot is lost), no status bit is set. Counted from `BREAK_OK` the responder's timeout is never early (the break is already over).
* **Response timeout:** armed at the **first tick at which `rx_count` reads above 0** (the response started no later than that tick, so the timeout is never early; LP-11.4 (c) measures from the response's start, not from the break); on expiry **with** bytes received: the same error as `SHORT_RESPONSE` (status bit 0, `response_error`, data discarded), then `abort`; a response that never starts is **not** an error (LP-7.3), **but the core does not wait for it for ever**: at the **no-start timeout, `k_nostart(N)` ticks after the decision** (the call of `receive`). **It must not be earlier than the latest legal sighting of a response (RV-L-22):** after a nominal header a response may start up to `13.6 + 4·(N+1)` bit times later (the frame's slack, LIN 2.3.2: 21.6 bit times for N = 1, 49.6 for N = 8), the core sees it only when its first byte has completed (10 bit times later) and at the next tick, and a node MUST NOT reject a frame for a reason of length (LP-2.7); so `k_nostart` counts `⌊(23.6 + 4·(N+1)) · T_Bit / U⌋ + 3` ticks, or `k_response(N)` if that is larger (N = 1 at 500 µs: 6 ticks, expiry after more than 2.5 ms against a latest sighting of 2.15 ms; N = 3 at 1 ms: 5 ticks), the core **aborts quietly** (`abort`), the node goes IDLE and **no status bit is set**. Waiting on would keep the node out of IDLE and stop the idle window of LP-8.3 (no transitions for 4 s to 10 s must put a responder to sleep whatever it was waiting for). The engine's own `SHORT_RESPONSE` (raised when the next break cuts a response) and this timeout are **one error counted once** (a timeout aborts the engine, so the second never comes).
* **A response still awaited at the next entry point (commander):** the core drops it (an error if bytes had arrived, nothing if none) and issues the next header; a refused `header()` is retried **once** in the same slot after that drop, and if refused again the **slot is lost** (no status bit, no activity counted, no retry loop): LP-3.2 makes every slot longer than the longest frame, so a refusal means a fault or a foreign frame.
* **What restarts the idle count** (a responder; LP-11.9): every event delivered, including `ACTIVITY`, the node's own wake-up pulse, and leaving sleep for any reason; **a timeout does not** (it is the absence of a transition; the bytes before it did). **Nothing pauses the count: it runs in every mode but sleep (RV-B-14)**, so a header or a response that is cut off and waited for does not delay the sleep. The open core's count paused outside IDLE and restarted at a response timeout (gap G-20); **core patch 0008** gives it the same behaviour, so the window of V-19 is the same on both cores for every kind of last event. Scenario: `T:idle_window_after_cut_frame` (profile section 14) on the lite core too.

**Node state.** The **core owns the node state** (the open core's driver owns it, LP-11.2; here it is the core's, which removes a copy). It provides the carried-over node-state query and the sleep constant and `lin_lld_set_low_power_mode(ifc)` as a harmless compatibility function. `l_ifc_goto_sleep` is not provided (not in `interface-names.md`): the application selects `LIx_GOTO_SLEEP_SCHEDULE`.

## 6. What the generator emits for `core.kind = "lite"`

The generator writes, per build, **const** tables in flash and a minimal set of mutable objects. The content is the spec's; the C names are not part of this spec (they are those of `lite/` and of the lite emitter, `src/lingen/emit_lite.py`).

* **Frame table (const), per interface:** per frame: id, length, direction (publish, subscribe), buffer offset, flag index; **the go-to-sleep entry (id 60)**; **an id index** (64 const bytes, id to table index or none) so that the lookup in `event()` is one load. The protected identifier is not stored (the engine derives it). **Schedule tables (const):** per schedule the slots (frame index, `n` ticks of `T_decl` already validated by V-12) and the two built-in schedules; the go-to-sleep slot's tick count (LP-8.2).
* **Per-interface constants:** role, hardware instance, **the timeout counts of section 5 (`k_header`, `k_response(1..8)`, `k_idle`)**, the time-base numbers (`LIN_LIx_TIME_BASE_US`), `k_nostart(1..8)`, handle values (`inert`: 255, names present), and **the `response_error` carrier table** (for each carrier frame: frame index, byte, bit mask; for J3068/2 two carriers, `EvResponseError` in two EV frames; the same value in all, cleared by any successful carrier: LP-7.2).
* **Mutable:** the frame data buffer of each interface (all ones, with the initial values packed over it: LP-5.7), one flag byte per frame (or packed), the core's per-interface state (section 2). **No** identifier-list copy, **no** user-configuration copy, **no** transport-layer descriptor, **no** backup buffer.
* **`lin_app_names.h`:** same names, macros, per-frame accessors and flags as for the open core, plus the API prototypes (`model.md` section 9) and `l_flg_take_...`; `LIN_LIx_TIME_BASE_US` is the generator's, not an application interface (`interface-names.md` section 3).
* **Configuration for `"lite"`:** `core.patches` empty and `core.state_in_cfg` an error. `.signal_flags = "subscribed"` or `"all"`: **an error** (no lite meaning; the default `"none"` is the only value). `.const_tables`: `true` (default) tables const; `false` makes the frame and schedule tables mutable in `data_section` (for a port that needs them in RAM, at the RAM cost). `.data_section` / `.const_section` / `section_style` apply as today; the lite core runs on the CPU only (section 7).
* **Validators for lite (`model.md` section 7):** V-01..V-13, V-17, V-18, V-20..V-22 unchanged. **V-12:** `n` is an 8-bit count by the lite core's own choice. **V-14 is lifted** (lite state is per interface: the placement keys may differ per interface). **V-15** uses the lite core's own limits: frames per interface at most 254 (index width), schedules at most 254 counting the built-in ones, slots per schedule at most 254, `k_idle` at most 65535, flag and carrier indices within their width. **V-16 is not emitted** (lite wires `response_error`). **V-19:** the commander row has nothing to emit (no 65535-tick warning), the responder rule is as written with `k_idle = n + 1`. **V-23 is a warning** (a responder without `response_error`: LIN 9.2.2.2, and lite could wire it).
* **The seam adapter** for each port is **not** generated.

## 7. Dual interfaces, XGATE and the 8-bit CPU

* **XGATE parts:** the engine runs on the XGATE and hands events to the CPU leg through the rings; the CPU leg calls `event()`; **the lite core runs on the CPU only**. Nothing the XGATE reads may be in flash (LP-10.5).
* **S12G (no XGATE) and S08PA:** the engine runs from the SCI interrupt and calls `event()`; the core and the engine share the interrupt context (the S08 has one interrupt level: the core's reaction per event is part of the application's longest interrupt; `an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised` in the S12 port's tests is the model).
* **S08PA specifics (for an S08PA port):** RAM is **2048 bytes on the MC9S08PA16** (`MC9S08PA16RM`) and **4096 on the PA32 and PA60** (`MC9S08PA60RM`, which covers both). The SCI has no bit-error detect, so the read-back of the node's own bytes is a compare in the receive interrupt (an engine matter); the break detector is `LBKDE` (break detect at 11 bit times with `M = 0`, `SBNS = 0`, which is the profile's LP-2.3), `BRK13` sends a 13-bit break; **the manual says framing error and `RDRF` are prevented from setting while `LBKDE` is set**: read literally that stops byte reception while break detection is on, which the design of the port must resolve on hardware. The engine is C written for 16-bit integers: the HCS08 compiler must accept it. **8-bit costs:** two loads for a 16-bit signal access, a variable shift loop for packing at an arbitrary offset, the five parameters of `event()` on an 8-bit stack, a per-tick loop over interfaces.

## 8. Verification

* **The bench is the oracle for behaviour.** `tests/bench` runs scenarios through the open core's `LIN_DRV_*` contract. For the lite core there is **a second driver model** (the same virtual bus, fault injection and recorded frames, speaking the seam of section 5) and runs **every scenario that does not depend on the open core's own structure**. **The classification** of the 61 scenarios of `bench_pair.c` (those that use `g_lin_*`, `l_ifc_goto_sleep`, injected driver events or the driver's timeout events need a lite equivalent or are excluded with a stated reason) is in `tests/lite/README.md`, which gives the class of each scenario and why (RV-L-19). The scenarios that are strict expected-fail on the open core for its gaps (response_error, the flag take) become **passing requirements** on the lite core.
* **Differential run** (the open core with the patches of `patches/`, 0001 to 0008, against lite, same virtual bus, same generated configuration, randomised schedules and fault injection): **every frame slot carries identical bytes on the wire, with the carrier mask below**. The comparison rules:

| Item | Rule |
|---|---|
| idle sleep instant | both inside `(n·U, (n+1)·U]` from the last event and `|t_open − t_lite| ≤ U` ("the LP-8.3 window" of six seconds is not a tolerance); **including after a header or a response cut off, which needs the open core's patch 0008 (G-20); against a core without it the open core is later by up to X and the `≤ U` comparison is left out for such traces** |
| timeout expiry (header, response) | the error and the abort fall in `[T_Response_Maximum after the response start, + 10 bit times + 3U]` (the response timeout is armed after the first byte has completed, 10 bit times, and at the next tick: 4.83 U at U = 250 µs); compare statuses only at the first tick after the slot's end, **never mid-slot** |
| `response_error` carriers on the wire | the lite core sets the carrier bit, the open core never does: **mask the carrier bit and the checksum byte of the carrier frame in the compare** (the checksum covers the bit) or use an LDF without the carrier (V-23); declared |
| flag and data between a completion and the next tick | sample **after each `l_sch_tick` call** only: equal; before it `flag_lite ≥ flag_open` and the data equal where the flag is set |
| status word | mask `0x0018` (bits 3 and 4) mandatory, except a responder's bit 4: the two cores set it by different rules (section 4), so it is a declared difference, counted on its own and not held equal; bits 0 and 1 report-only (**a commander's bit 0 for an echo mismatch of its own header: the open core sets it and the lite core does not, G-19**); the rest unchecked |
| commander bit 4 on a stray byte or on a partial response's timeout | excluded from the compare while the open core deviates (G-16) |
| first header after a wake-up break, under both first-header models | compare every frame except the first after the break; both require frames flowing within `T_wake` (LP-8.5) |
| slot start times | exactly equal in steady state; the first slot after `l_sch_set`, `l_ifc_init`, NULL or go-to-sleep within one `T_act`; `l_sch_tick`'s return value exactly equal |
| a refused `header()`, an echo mismatch of the commander's own header | scenarios excluded until both cores are fed the same refusal by the bench model, then wire bytes of later slots equal |
| events the lite seam lacks (`SYNC_OK`, `BAUDRATE_ADJUSTED`, a timeout as an event) | the scenarios that depend on them are classified in `tests/lite/README.md` |
| observation order inside one tick | bus, then timer, then tick, in both models (LP-11.4 a) |

  **Declared differences** (reported, never hidden): `response_error` (lite implements, the open core does not: G-1), the atomic flag take, and the open core's gaps G-16 to G-19 (profile section 13: a commander's bit 4 on a partial response's timeout, `l_sch_set(NULL, entry ≥ 1)` ignored, a responder's error not always reported for a cut response, a commander's bit 0 for an echo mismatch of its own header). Test names: `T:lite_matches_open_core_on_the_wire`, `T:lite_matches_open_core_flags_and_status`, `T:lite_idle_window_realised` (which includes the cut header and cut frame kinds of `T:idle_window_after_cut_frame`).
* **RAM and code are tests, not claims.** `T:lite_ram_budget` builds the targets of section 2 with the target compilers (HC12 for the G96, HCS08 for the S08PA) and fails if a target is missed without a recorded reason; the report is the table of section 2 with measured numbers and the tag [MEASURED-VM] (`lite/DESIGN.md` section 9); the S08PA row is reported both with direct-call mode and with the engine as built.
* **Quality gates:** sanitizers and strict-flag builds on the host, `-std=c90 -pedantic` and the HC12 compile with no message from the lite core's files, a similarity comparison against `upstream/` (nothing copied beyond the stated exception of section 3), a mutation test of the bench against the lite core (kill rate reported), and the hardware tests of a port.

## 9. What exists

| Part | Where |
|---|---|
| the core and the seam | `lite/src/lite_core.c`, `lite/include/` (`lite_seam.h` is the seam of section 5); design in `lite/DESIGN.md` |
| the generator's emitter (section 6) | `core.kind = "lite"`, `src/lingen/emit_lite.py`, `docs/GENERATOR.md` |
| the bench's seam driver model, the scenarios and the differential run (section 8) | `tests/lite/`, `tests/test_lite_bench.py`, `tests/test_lite_diff.py` |
| the measured budgets (section 2) | `lite/DESIGN.md` section 9 |

Not built or not measured: a port adapter that binds an engine to the seam (section 5, `lite/DESIGN.md` section 10), direct-call delivery in the engines, an S08PA port, and measurements on hardware.
