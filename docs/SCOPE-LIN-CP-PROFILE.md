<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Scope: the LIN-CP profile, and what it lets the stack drop

LIN over Control Pilot (SAE J3068) needs only what an LDF with unconditional frames and schedule tables describes: no diagnostic or transport protocol. Neither the generator nor the
stack therefore has to be a general LIN implementation. This page gives the evidence from the standards, the profile that follows, the two ways to build a core for it, the properties
that become tests, and what two LIN interfaces on one MCU require.

## 1. Evidence

**The standard.** SAE J3068 (Sep 2024), read for this purpose (SAE copyright: cited by section, not reproduced):

| Clause | What it fixes |
|---|---|
| 8.1.1.1 | LIN is implemented per ISO 17987-2 §5 and ISO 17987-3 §§1–5, with exceptions given in J3068. **Checked against the tables of contents of the 2016 ISO editions:** 17987-2 §5 is *network management* (node communication states, commander- or responder-generated wake-up, go-to-sleep); 17987-3 §§1–5 are scope and definitions, the node concept, and *protocol requirements* (signals, frames and frame types, schedule tables, the master/slave task state machines, status management). **Not pulled in:** 17987-3 §6 (node configuration and identification), 17987-2 §6–§7 (network and transport layer) and the diagnostic-class requirements. |
| 3.x / 8.2 | All frames have 8-byte payloads. Header has parity; response has a checksum; a node discards data on checksum error and sends no response on header parity error. Signal/frame/schedule **names are not sent on the wire**. |
| 8.4.1.1 | The frame type of **all** frames is "unconditional". Data frame IDs are 0–59; **60 is the go-to-sleep command**; 61–63 are not used. |
| 9.4.1.4 | The SE communicates at **19.2 kbps nominal**. |
| 10.1 | LIN sleep and wake-up: EV requests sleep with a signal (`EvAwake`); the SE stops its schedule, sends go-to-sleep commands, resets signals to start values, sleeps; either side wakes the other (wake-up signal from the EV; headers from the SE); after sleep the system **restarts with schedule `Ver`**. |
| 10.7 | `TnoLIN` (2 s) no-header / no-response supervision — a behaviour *above* the LIN driver, in the application. |
| ISO 17987-3 "status management" (via a note at ~8.3) | `response_error`-style status per frame/node is needed. |

## 2. The profile

**In:** LIN 2.1 LDF subset — header block (`LIN_protocol_version`, `LIN_speed`), `Nodes`, `Node_attributes`
(parsed, mostly ignored), `Signals` (scalar and, if J3068 needs them, byte arrays), `Frames` (unconditional),
`Schedule_tables` (frame slots with delays); both roles (commander = SE, responder = EV; a node may be responder on one
interface and commander on another); up to two interfaces; fixed baud (no auto-baud, no re-synchronisation);
enhanced checksum, header parity; response-error status and per-signal update flags; go-to-sleep command (frame 60),
wake-up signal, restart-from-`Ver` semantics.

The LDF subset accepts `LIN_protocol_version` and `LIN_language_version` 2.1 and 2.2 (LIN 2.2 differs from 2.1 by errata). The application API the profile needs is small: `l_sys_init`,
`l_ifc_init`, `l_sch_set`, `l_sch_tick` and `l_ifc_wake_up`, the signal accessors `l_<type>_rd/wr` and the frame flags; there is no `ld_*` call and no `l_bytes_*` access
(`spec/interface-names.md`).

**Out, and rejected loudly:** transport layer (`ld_*`), diagnostic services and node configuration, J2602, sporadic and
event-triggered frames, node composition, signal groups, auto-baud, multi-frame messages. A construct outside the
profile makes the generator stop with `file:line: unsupported (outside the LIN-CP profile): <construct>`; it is never
silently ignored. `Diagnostic_*` sections and `Signal_encoding_types` are accepted and ignored when no schedule uses
them. Widening the profile is a spec change with a test, not a flag.

## 3. What the profile reduces

| Piece | In this repository |
|---|---|
| Generator input | an LDF in the LIN-CP subset (`spec/ldf-subset.md`) and a small TOML configuration: interfaces, node, role, baud, time base, hardware instance, core kind (`spec/config.md`) |
| Application-facing names | generated from the LDF (`spec/interface-names.md`) |
| Port interface | the 19 symbols of the open core's seam (17 functions and 2 helpers: the table in [`BENCH.md`](BENCH.md)), or the lite core's seam (below) |
| Stack | the general-purpose BSD core with its unused features switched off, or the lite core: see the two tracks |

## 4. Two tracks for the core

| | **A: trim the BSD core** | **B: `lin-cp-lite`, a minimal core** |
|---|---|---|
| What | Vendor `upstream/mcux-lin_stack`; set `SUPPORT_TRANSPORT_LAYER`, `SUPPORT_DIAG_*`, `SUPPORT_PROTOCOL_J2602` off; implement the 19 symbols of the seam per MCU | Written to `spec/lincp-profile.md` and `spec/lite-core.md`: static tables from the generator, driven by events from the port, unconditional frames only |
| Provenance | BSD-3 with NXP notices retained | this repository's own; no NXP-derived code |
| Size / RAM | the generic engine still carries event-triggered and sporadic paths and per-interface state sized for the full feature set: 171 bytes of core state per interface ([`footprint.md`](footprint.md)) | 10 bytes of core state per commander interface and 7 to 8 per responder; `lite/src/lite_core.c` is about 960 lines of C ([`footprint.md`](footprint.md) section 3) |
| Port work | 19 symbols, with the state machine of an LPUART driver behind them | 11 operations down, 2 entry points up and a critical-section pair (`lite/include/lite_seam.h`), each small enough to test exhaustively on a host |
| Risk | inherits upstream behaviour and bugs; upstream is young and written around one UART driver, the LPUART | the repository owns correctness: it needs a conformance suite for the profile (`tests/lite/`, `tests/test_lite*.py`) |
| Mergeability with NXP's repository | high | none, by design |

**Both exist.** The open core (A) is the choice when the part has the RAM; the lite core (B) when it does not. A is also the lite core's **differential oracle**: both run on the same
virtual bus with the same generated configuration and must give the same on-wire behaviour (`tests/test_lite_diff.py`); since A is BSD this costs nothing in provenance.

**The lite core's port hooks** (`lite/include/lite_seam.h`, `spec/lite-core.md` section 5): operations down, each returning 0 on success: `lite_port_init(ifc, hw, baud, role)`, `lite_port_deinit`,
`lite_port_header(ifc, id)` (break, sync and protected identifier, each byte read back, also from sleep), `lite_port_send`, `lite_port_receive`, `lite_port_ignore`, `lite_port_abort`,
`lite_port_idle`, `lite_port_sleep`, `lite_port_wake_pulse` and `lite_port_rx_count`; events up from the interrupt or coprocessor thread, `lite_event(ifc, ev, id, n, data)` (break, sync, PID,
completion, framing error, overrun, read-back mismatch, checksum error, short response, wake-up, activity) and the driver tick `lite_timeout_tick()`; the critical-section pair
`lite_cs_enter` / `lite_cs_leave`. The engine adds the checksum and the identifier's parity; the schedule runner, signal packing, flags and sleep and wake sequencing are the portable core.

## 5. Verifiable properties (become tests)

Frame IDs/PIDs match the standard's table; buffer/flag offsets equal each frame's own signals; every schedule slot fits
its delay at the chosen time base; sleep→wake restarts at `Ver` with start values; header parity error → no response;
checksum error → data discarded and status set; read-back mismatch detected on transmit; both cores agree on a
randomised bus trace; generated C compiles with gcc/clang `-std=c99 -Wall -Wextra` and with the C90 subset of the HC12 compiler.

## 6. Dual interfaces (dual commander, dual responder)

Two LIN interfaces on one MCU are part of the profile and are where a general-purpose stack is hardest to get right. Each point below is a requirement on the core, the generator or the port
(`spec/lincp-profile.md` LP-9 to LP-11):

* **An EVSE side can have two commanders (`LI0`, `LI1`); an EV side two responders.** The role is a property of the node on an interface and may be decided at run time, and may differ
  between the two interfaces of one MCU. The core therefore takes the role per interface, not per build.
* **No shared mutable state between interfaces.** A single global receive index shared by both channels corrupts both
  buffers silently; response buffers, node descriptors, flags, timeouts and the schedule runner are all indexed by interface.
* **The mapping from logical interface to hardware is data**, not code (`LI0`/`LI1` map to SCI0, SCI1, SCI2 or SCI4 depending on the build, for example when the application uses one SCI for
  something else), and a compile-time "channel A only" mode must leave channel B built but inert.
* **One time base serves both interfaces:** the two schedule runners share one actual period `T_act` and the two timeout services share one driver tick `U`; they may be one timer or two (`spec/lincp-profile.md` LP-9.4), each tick having a single period that the generator knows.
* **XGATE:** on S12X the per-byte work for both channels runs on the coprocessor; priorities above the byte handler's
  preempt it onto a shared stack and corrupt it; a CPU↔XGATE semaphore handshake, where a design uses one, can hang the engine if the CPU side
  does not release it (the S12X port of this repository uses none); everything the XGATE touches must live in XGATE-visible RAM (not flash `const`). Design consequence
  for track B: the **byte engine is a separate, tiny translation unit written to the XGATE C subset** (16-bit,
  no function pointers across cores, no divide), with the frame/schedule layer on the CPU. On other MCUs the same engine
  runs from the ISR.
* **One LDF serves both interfaces:** the generator accepts the same LDF on both (`LI0` and `LI1` must use different hardware instances, V-20), so a dual build needs no second copy.
* Generated names carry the interface (`LI0_…`/`LI1_…`), and the frame-ID tests run for each interface separately.

Additional tests: two interfaces receiving concurrently with independent fault injection (no cross-talk); role
mix (commander on LI0, responder on LI1); channel-B-inert build; XGATE-compiler build of the byte engine (S12X port).
