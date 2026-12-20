<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12 SCI port (byte engine from CPU interrupts): integration guide

How to build this port into an application for an S12(X) part that runs the byte engine from CPU interrupts: an MC9S12XET256 with the XGATE out of the loop, or an MC9S12G96
(no XGATE at all). The design is in [`DESIGN.md`](DESIGN.md), which also compares the SCI block versions of the part families; the facts about the parts are in
[`../../docs/platforms/s12-s12x.md`](../../docs/platforms/s12-s12x.md); the general route for any MCU is [`../../docs/PORTING.md`](../../docs/PORTING.md). The engine, the CPU side and the seam are the
shared sources of [`../common/`](../common/) that the XGATE port compiles too ([`../s12x-xgate/INTEGRATION.md`](../s12x-xgate/INTEGRATION.md)); read that guide's sections 2, 4 and 6 first.

**Status.** Built and host-simulated, and run on a part as bench images: on an MC9S12XET256, as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node,
each an hour in Op at version 2 with every error counter of the port at 0 and no sleep and wake ([commander](../../tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md),
[responder](../../tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md); the commander record's verdict is FAIL on one line as written); not yet **tested** in the sense
of [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md). The lite build's run on an MC9S12G96 is in [`lite/INTEGRATION.md`](lite/INTEGRATION.md). The host tests (`tests/ports/s12-sci/`) run every scenario of the bench against register-level models of the S12SCIV5, the interrupt
module, the PIT and the TIM of **both parts**. The port, the shared sources and the generated configuration build and link for both parts with the HC12 compiler of the CodeWarrior for S12(X) 5.2 tool
chain with no message from any of their files (section 8). Status words as in [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md).

Tags: **[HOST]** shown by the host models (they are not the part), **[BUILD]** from a compile or link, **[INFERRED]** a reading to confirm on a part, **[RM]** a reference manual.

## 1. What you get

```
ports/s12-sci/include/      linp_s12sci_config.h  linp_hal.h  linp_hal_s12sciv5.h  linp_part_xet256.h  linp_part_g96.h
ports/s12-sci/src/          linp_hal_s12sci.c  linp_isr_s12sci.c  linp_engine_s12sci.c  linp_cpu_s12sci.c  linp_seam_s12sci.c
ports/common/engine/include/  linp_config.h  linp_shared.h  linp_proto.h  linp_engine.h  linp_diag.h          (shared)
ports/common/hal/             linp_sci_v5.h                                                            (shared with the XGATE port)
ports/common/engine/src/      linp_engine.c  linp_cpu.c  linp_seam.c  linp_data.c                      (shared)
```

* `linp_engine_s12sci.c`, `linp_cpu_s12sci.c`, `linp_seam_s12sci.c`: one-line wrappers that include `linp_s12sci_config.h` and then the shared source (the engine; the 17 `LIN_DRV_*` calls, the hand-off, the tick and the
  diagnostics; the three seam functions and the shared blocks). They compile for the HC12 compiler, not the XGATE compiler: **there is no XGATE side**.
* `linp_isr_s12sci.c`: the interrupt routines `LINP_isr_sci0/1/2`, `LINP_isr_tick` and, in a raised build, `LINP_isr_doorbell`.
* `linp_hal_s12sci.c`: the tick timer, the interrupt module's configuration and the doorbell, one function set per part (`LINP_PART_*`).
* **Include path, in this order: `ports/s12-sci/include`, `ports/common/engine/include`, `ports/common/hal`, and `ports/common/engine/src` for the wrappers.** No other port's directory is on it:
  `ports/s12x-xgate/include` has a `linp_hal.h` of its own, and the wrappers refuse a build that finds it first (`#error`).

## 2. Building with it

The core (every patch of `patches/`), the generated configuration and the include directories are as in [`../s12x-xgate/INTEGRATION.md`](../s12x-xgate/INTEGRATION.md) section 2 items 1 to 3: the same files and the
same options (`-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA -Dinline=` for the XET256; your project's own for the G96). Then:

1. **The port's files, all HC12**: the five of `src/` of this port plus `linp_engine.c`, `linp_cpu.c`, `linp_seam.c`, `linp_data.c` of `ports/common/engine/src` (the wrappers include them). **No `.cxgate` file.**
   If your project still names a previous LIN stack's XGATE engine, its vector-table entries are simply not routed; a project without that code needs nothing.
2. **Per-build definitions** (`-D` in the compiler options. The macros of `linp_config.h` can also be defined in a header that comes first, but `LINP_PART_*`, `LINP_SCI_VERSION` and the levels belong to
   `linp_s12sci_config.h`, which gives them `#ifndef` defaults: define them before it, never after, or the compiler reports a redefinition. `ports/s12-sci/include/linp_s12sci_config.h` lists them,
   `ports/common/engine/include/linp_config.h` has the rest):

   | macro | value | meaning |
   |---|---|---|
   | `LINP_PART_XET256` or `LINP_PART_G96` | exactly one | the part; `#error` otherwise |
   | `LINP_BUS_HZ` | the bus clock in Hz (48 MHz is typical on an XET256 board, 24 MHz on a G96); **required on a G96** (no default: the build stops with an `#error` that names it); an XET256 build that leaves it out gets 48 MHz | one definition from the place that sets the clock; the part's limit is checked (`#error`) and `LIN_DRV_Init` refuses a divisor that misses 19.2 kbit/s by more than 0.5 % (commander) or 1.5 % (responder) |
   | `LINP_SCI0_ENABLED`, `LINP_SCI1_ENABLED`, `LINP_SCI2_ENABLED` | 1 for each SCI that carries a LIN interface | the generator's `hardware` index is the SCI number. A disabled SCI costs nothing |
   | `LINP_SCI_IRQ_LEVEL`, `LINP_TICK_IRQ_LEVEL` | 1 (default) | the CPU interrupt level of the LIN SCIs and of the tick: **XET256 only**; section 4 |
   | `LINP_RTI_IRQ_LEVEL` | 1 (default) | the level the application's periodic interrupt (the one that calls `l_sch_tick`, where the core runs) has; only a raised build uses it |
   | `LINP_CMD_DEPTH`, `LINP_EVT_DEPTH`, `LINP_TRACE_DEPTH`, `LINP_XG_TRACE`, `LINP_FIRST_HEADER_LOST`, `LINP_BERRM` | as in the XGATE port | ring depths (powers of two, at least 2), the traces (0 turns them off), what a sleeping node does with the header after the break that woke it, the bit-error sample point |
   | `LINP_VEC_SCI0/1/2`, `LINP_VEC_TICK`, `LINP_VEC_DOORBELL` | empty (default) | where the compiler puts a routine's vector: a project whose vectors come from the routines (`interrupt VectorNumber_Vsci0 void ...`) defines them and includes the derivative's header before `linp_isr_s12sci.c` |
   | `LINP_TICK_TIM_CH` | 0 (default) | G96 only: the TIM channel of the tick |

3. **Segments.** None of the port's own. The shared blocks (`linp_glob`, `linp_sci<n>`) need no section in a CPU build (`SHARED_NEAR_DATA` is named only when the engine is on the XGATE); the interrupt routines are in
   the non-banked segment (`#pragma CODE_SEG __NEAR_SEG NON_BANKED`), everything else in the default code segment (banked: the routines call the engine through far calls).
4. **Linker**: unchanged. The even-address alignment of the XGATE port is not needed here (the CPU has no alignment rule; `LIN_DRV_Init` does not test it).
5. **Start-up order** (XET256): the XGATE set-up for the LIN SCIs should not run; if it still does, nothing is lost: `LIN_DRV_Init` writes each LIN vector's configuration (`INT_CFDATA`, RQST clear, the level) and takes
   back a route the XGATE port's set-up made. `l_sys_init` / `l_ifc_init` start the tick timer at the first `LIN_DRV_Init`. **On the G96 the application must have `TSCR1.TEN` set and `TSCR2.PR` = 0 (TCNT at 24 MHz); the
   port programs its own timer channel only** (`TIOS`, `TIE`, `OCPD`, `TC0`, `TFLG1`: one `BSET` each, the flag by a plain store).

## 3. Vectors, interrupts, levels

The routines are named in your CPU vector table (XET256) or placed by the compiler (G96, `LINP_VEC_*`). Channel = vector address / 2.

| source | MC9S12XET256 vector (routine) | MC9S12G96 vector (routine) |
|---|---|---|
| SCI0 | 0xD6 `LINP_isr_sci0` | 0xD6 `LINP_isr_sci0` |
| SCI1 | 0xD4 `LINP_isr_sci1` | 0xD4 `LINP_isr_sci1` |
| SCI2 | **0x8A** `LINP_isr_sci2` | **0xC2** `LINP_isr_sci2` |
| the 500 us tick | 0x7A `LINP_isr_tick` (PIT channel 0) | 0xEE `LINP_isr_tick` (TIM channel 0; $EE - 2 x channel) |
| the doorbell (raised build only) | 0x78 `LINP_isr_doorbell` (PIT channel 1) | none |

[RM-XE interrupt vector table, RM-G interrupt vector table.] Levels: the XET256 gives every vector a level (`INT_CFDATA`, S12XINTV2): the port writes `LINP_SCI_IRQ_LEVEL` for each LIN SCI at its `LIN_DRV_Init` and
`LINP_TICK_IRQ_LEVEL` for the tick; the diagnostics report the SCI's level as `d.xgprio`. The G96 has no levels (`d.xgprio` is 0).

## 4. The CPU interrupt priority: what to decide and how to raise it

**Default: the level of the application's periodic interrupt (1), the pure comparison.** The LIN SCI interrupt waits for a pass of that interrupt in progress (an ISR that clears I to allow nesting still holds off a
request that is not *above* the processing level, [RM-XE] interrupt chapter). A byte is 521 us; one application's periodic pass was measured to hold off interrupts for 193 us. **A pass longer than about 521 us beyond the first byte
it delays overruns the next byte** (`d.xg.ovr`, the frame fails, the link recovers): [HOST] 600 us costs nothing, 1100 us loses a byte. The tick is held off the same way: one held-off period is merged by the PIT
and counted (`d.tick_merged`, part of `d.tick_lost`: the core's timeouts ran slow by that many); a hold-off of 1.36 ms or more aliases in the engine's 16-bit detector and is not counted.

**To raise it (XET256 only).** Define `LINP_SCI_IRQ_LEVEL` and `LINP_TICK_IRQ_LEVEL`: **2 or 3**, above the periodic interrupt's 1 and below the level of any console or tunnel SCI of yours (an equal level does not
preempt, so a level equal to theirs would hold them off the LIN ISR and the LIN ISR off them). Add the doorbell: the vector table names `LINP_isr_doorbell` at 0x78 (PIT channel 1; it must be free). Effect: with
nesting allowed in the periodic interrupt the LIN SCI interrupt preempts its pass, the engine runs inside it and loses no byte; **the core's callbacks and the timeout service wait for the doorbell, whose level is the
periodic interrupt's**, so the response to a PID that arrives during a pass starts when the pass ends (the engine holds the response bytes and the decision meanwhile) and the core never runs on top of `l_sch_tick`.
Cost: one more nested frame on the periodic interrupt's deepest path, the engine's run time added to the pass for each byte that arrives in it, a PIT channel. **The G96 cannot be raised** (S12SINTV1 has no
priority registers): the build refuses it.

Which one to use is your application's choice. The host tests run both; a part has run neither.

## 5. Sizes

Bytes, from the linker's maps of whole-project builds of two example applications (XET256 and G96); they move with the compiler, its options and your LDF. Every build: 0 errors and **no message from a file of the
port, of the shared sources or of the generated configuration** (the warnings are the core's `lin.h` and the application's own, as for the XGATE port). `tests/ports/s12x-xgate/port_map_lint.py` reports 0 problems.

### 5.1 MC9S12XET256, the XGATE out of the loop

Two commanders or two responders, this port against the XGATE port built from the same tree:

| | two commanders | two responders |
|---|---|---|
| near RAM, XGATE port | 1778 (core and tables 879, port 899) | 1572 (673 + 899) |
| near RAM, this port | **1778** | **1572** |
| port, RAM / code | 899 / 6194 (the CPU side and the engine, together) | 899 / 6183 |
| XGATE port: RAM / CPU code / XGATE code | 899 / 3614 / 2838 | |
| core and tables: RAM / code / const | 879 / 5499 / 2117 | 673 / 4460 / 622 |
| whole stack with this port: RAM / code / const | 1778 / 11693 / 2117 | 1572 / 10643 / 622 |

* **What dropping the XGATE saves against the XGATE port**: the XGATE RAM region (`RAM_FC`) **2950 bytes** (the engine and its thread entries) and the same 2944 bytes of flash that the start-up copies there;
  `SHARED_NEAR_DATA` **698 bytes** (the blocks leave the section and stay in near RAM); and about **258 bytes of code** (the CPU-side objects 6194 against 3614 + 2838). **Near RAM does not shrink**: the rings are the
  seam between the CPU side and the engine and cost what they cost on the XGATE port, 704 bytes of blocks plus 195 of CPU-side state for two SCIs.
* The port's objects: the CPU side with the engine 195 RAM / 5916 code, the seam, the shared blocks and the part's register code 704 / 245, the interrupt routines 0 / 33: **899 / 6194 / 0**.
* XGATE code is quoted as 2838 bytes (module statistics for two SCIs, the engine and its thread entries) and as about 2950 (the section `XGATE_CODE` of the XGATE port's later build with the 32-bit totals and the merged-tick count): they are two builds.
* The code of the core is larger here (4460 to 5499) than in the stub-port links of [`../../docs/footprint.md`](../../docs/footprint.md) section 4 because a real port reaches the callback paths that a stub lets the linker drop.
* **The doorbell build** (`LINP_SCI_IRQ_LEVEL` 2): near RAM unchanged, banked flash +45 bytes (`LINP_isr_doorbell` 13 B in the non-banked segment, the PIT channel 1 set-up and the two doorbell functions).

### 5.2 MC9S12G96, one SCI

8 KB of RAM, with a 2 KB stack and the application's own objects in it. In the example application **962 bytes were available for LIN**.

| configuration of the port | link | near RAM, core and tables + port | port RAM (inst + glob + CPU side) | banked flash | const |
|---|---|---|---|---|---|
| **default** (rings 8 and 8, traces 16) | **fails: L1102 "out of allocation space in segment RAM"**, short by 25 | 444 + 543 = 987 | 543 (300 + 104 + 139) | about 10 830 (computed) | 1062 |
| `LINP_CMD_DEPTH=2U LINP_EVT_DEPTH=4U` | links, 103 bytes free | 444 + 415 = **859** | 415 | about 10 830 | 1062 |
| the same and `LINP_TRACE_DEPTH=0U` | links, 297 bytes free | 444 + 221 = **665** | 221 | about 10 510 | 1062 |

* The shortfall of the default is computed from the two links that succeed (rings 8 and 8 are 128 bytes more than 2 and 4): the linker stops before it can print a map. **A build on this part needs one of the two lighter
  configurations.** Neither costs behaviour: a CPU build empties the command ring before `cmd_post` returns (depth 2 holds the one command), and the event ring holds what one interrupt posts between two hand-offs (depth 4
  holds three); the host runs the whole bench, the dual-interface and idle classes and every own scenario of this port on **both** (`SciBenchPairG96SmallRings`, `SciBenchPairG96SmallRingsNoTrace`,
  `SciOwnScenariosG96SmallRings`: `evdrop` 0, `cmd_drop` 0). The traces are the bring-up instrument: keep them for the first runs and turn them off for a shipping build if the application grows.
* The core and tables are 444 RAM / 5278 code / 1058 const for one commander. The code is banked: the engine and the CPU side are in one banked page, and about 28 KB of banked flash stay free.
* **Two commanders on this part** need 1300 bytes of LIN RAM at the smallest configuration against the 962 available in that application: [`RAM-STRATEGY.md`](RAM-STRATEGY.md) lists the levers, and
  [`../../docs/footprint.md`](../../docs/footprint.md) gives the lite core's figures.

## 6. Bring-up checks

Same instruments as the XGATE port (`LINP_DiagGet(sci, &d)` and `LINP_DiagTrace(ring, idx, &e)`, [`../s12x-xgate/INTEGRATION.md`](../s12x-xgate/INTEGRATION.md) section 6). What reads differently here:
`d.xgprio` is the SCI vector's CPU level (G96: 0), `d.xgie` is 1, `d.xg.thr_max` is the longest run of the engine in an interrupt, `d.xg.dec_max` is the callback's own run time (the response starts inside the interrupt of the PID),
and the trace's time source is `TCNT` (24 MHz on both parts). Expected values are [HOST] unless marked.

| # | Check | Expect | If not |
|---|---|---|---|
| 1 | Link and map | no XGATE object of the port; the shared blocks `linp_glob`, `linp_sci<n>` in near RAM; the interrupt routines in the non-banked segment; RAM and flash as in section 5; an XET256 image carries no `XGATE_CODE` of the port | `L1102` on the G96: RAM; section 5 says which options |
| 2 | `l_sys_init`, `l_ifc_init` return | 0 and 0; `d.node_state` IDLE, `d.mode` `LINP_M_IDLE` within 1 ms; `d.xgprio` is the level (XET256) or 0 (G96); `d.xgie` 1; **`d.tick` advances 2000 a second** | `l_ifc_init` fails: part, clock (the divisor), SCI mask. `d.tick` constant: the tick timer is not running (G96: `TSCR1.TEN`, the vector placement; XET256: the PIT, the vector table entry 0x7A), or the vector's `INT_CFDATA` still routes it to the XGATE (RQST must be 0) |
| 3 | First header, in or out | engine ring: `BREAK`, `SYNC`, `PID`, then `RXDONE` or `TXDONE`, `MODE` entries between; CPU ring: one `HANDOFF` per event; the core sees BREAK_OK, SYNC_OK, PID_OK before the response event | a missing `PID_OK`: no response follows (`hdr`, `fe`) |
| 4 | Frame table and PID | a bus monitor's decode equals the generator's frame table; `xg.brk` one per frame, `rx_ok + tx_ok` the frames the node took part in | |
| 5 | Checksums | `xg.csum` 0; classic for 0x3C and 0x7D, enhanced otherwise | |
| 6 | **Response space and the hold-off of the periodic interrupt** (the check that decides the priority question) | the response starts inside the PID's interrupt: response space on the scope about the callback's run time [INFERRED: well under the XGATE port's 149 to 206 us]; `d.xg.thr_max` [INFERRED: under 40 us]; **`d.xg.ovr` 0 and `d.tick_merged` 0 over a soak**: if either moves, a pass of the periodic interrupt or another interrupt of the level kept a LIN interrupt waiting more than a byte or a tick: raise the level (XET256) or shorten the pass | `ovr` > 0 at level 1: try the raised build |
| 7 | Version negotiation | core and application | |
| 8 | Sleep and wake against a reference peer | as check 8 of the XGATE port: `d.node_state` SLEEP_MODE (1) after the go-to-sleep frame, one `WAKEUP` then `BREAK_OK` for the commander's own break, `xg.wake` +1 for a responder woken by a pulse of 250 us to 5 ms or by a break; the header after a break is processed (default) | |
| 9 | Idle sleep of a responder | `d.tick` 2000 a second; every byte, break, pulse and bit error restarts the idle count; asleep 4 to 10 s after the last activity | never sleeps or sleeps at 32 s: the tick (`TIME_OUT_UNIT_US` must be 500) |
| 10 | Soak | `fe ovr nf csum rdbk berr hdr shrt orphan evdrop stale` and `cmd_drop evt_stale tick_lost tick_merged` all 0; `tick_replayed` 0 at level 1 (nothing is replayed without a coprocessor: a CPU that is late merges), a few in a raised build; `brk = rx_ok + tx_ok` to within the frame in progress | any non-zero: the trace rings at that moment |

**On the G96** (a commander on one SCI, SCI0): checks 3, 5, 8 and 10 as a commander; check 2's `d.tick` is the sign that **TIM channel 0 and `TSCR1.TEN` are right** (`TFLG1` is shared with the
application's other channels; the port clears only its own flag).

## 7. What the host models cannot show, and the profile tests

Not shown (the models implement the registers and flags the port touches from the manuals; they are not the parts): the SCI's real timing, the break detector's threshold on a real line, the sampling of a wake-up
pulse, `BERRM` against the transceiver; **instruction time**: the interrupt latency, the engine's run time, the callback's run time, a pass of the periodic interrupt (all read 0 or are settings on the host); the
stack depth of the nested case; the **interrupt module's real behaviour** (that the I bit is set on entry and an ISR that clears it is preempted exactly by a request above its level: the manual says so, the model follows it);
the TIM's behaviour when `TSCR1.TEN` or the prescaler is not what the application is said to leave; anything on a board. **The tick merge detector's 1.36 ms limit.**

Profile and bench tests, run on **both parts** (`tests/ports/s12-sci/`): `T:baud_divisor_tolerance` (`SciBaudDivisor`: 156 at 48 MHz, 78 at 24 MHz, refusal at 20.1216 MHz for a commander only and at 9.984 MHz for both);
`T:break_detect_threshold` (`break_length`: 9 bits is not a break, 10 and up is); `T:wake_pulse_thresholds` (`wake_pulse_uart`, 100 us to 6 ms; and the bench's with the rising-edge assertion left out, its reason in the
tests README); `T:idle_window_from_transition` (the bench's `responder_idle_sleep_window`: a complete frame, a pulse of 5 bit times then recessive, the same then dominant, a break and sync then recessive and dominant,
a frame cut after its third data byte then recessive and dominant, a power-up then a pulse after 100 ms; at the configured value and at several tick phases, and the 4000 and 9999 ms configurations);
`T:timeout_phase_sweep`; `T:port_uninitialised_instance_safe` and `T:failed_init_safe`; `T:port_contract_symbols`; the dual-interface classes.

## 8. The compiler

The HC12 compiler of the CodeWarrior for S12(X) 5.2 tool chain; no XGATE side here ([`../../docs/compilers.md`](../../docs/compilers.md)).

* **No message from any file of the port, the shared sources or the generated configuration** in the final builds. (The first builds gave two: C2705 "possible loss of data" on `~0x02U` in the HAL, and C4001 "condition always"
  twice in `LIN_DRV_Init` where a constant `!LINP_XGATE_RUNNING()` stood; both are fixed, the second by moving the whole condition into a hook, `LINP_INIT_REFUSED_*`.)
* The XGATE port's image is unchanged by the refactor that shares the engine.
* `TFLG1` and `PITTF` clear by writing 1: the HAL writes them with a plain store (a bit operation on `TFLG1` clears every other pending flag); a lint (`tests/ports/s12-sci/check_layering.py`) refuses a bit operation on either.
* HC12 on the G96 (no S12X instructions): `tpa; staa; sei` and `ldaa; tap` are the same on both cores (the CCR's low byte; the S12X's IPL is in the high byte and not touched).

## 9. Notes for a project

* The core's `#include <stdint.h>` and `<stdbool.h>` use angle brackets: if your project's access paths are searched for `"..."` only, put `ports/shims/hc12` among the system include paths. Add `-Dinline=` to the HC12
  options ([`../../docs/compilers.md`](../../docs/compilers.md) section 2).
* On the XET256, the application's CPU vector table names `LINP_isr_sci0/1/2` and `LINP_isr_tick` where it named another stack's routines (and `LINP_isr_doorbell` at 0x78 with the raised build).
* The generated configuration claims every patch of the core (`core.patches`), as for the XGATE port. The application includes `lin_app_names.h`, and a node-state test uses `LIN_NODE_STATE_SLEEP_MODE`.
* Do not run the XGATE port's set-up for a LIN SCI in a CPU-engine build (nothing is lost if it runs: section 2 item 5).

## 10. Limits and options

* The SCI block versions that could not be read from a manual are listed in `DESIGN.md` section 1; a part with another SCI version provides the small hardware-layer contract of its section 1.4.
* The G96's tick is TIM channel 0 (`LINP_TICK_TIM_CH`). Its second and third SCI are supported by the part table and the host tests; the builds measured in section 5 use one SCI.
* The tick merge detector (section 4) cannot count a hold-off of 1.36 ms or more.
* The items shared with the XGATE port (the first header after a wake-up, the 10-bit break detector, the application's own tick against the LDF's time base) are in [`../s12x-xgate/INTEGRATION.md`](../s12x-xgate/INTEGRATION.md) section 9.
