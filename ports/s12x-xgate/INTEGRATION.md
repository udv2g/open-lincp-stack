<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12X port with XGATE: integration guide

How to build this port into an application for an MC9S12XE part (XET256 as the example) and how to check it. The design is in [`DESIGN.md`](DESIGN.md); the facts about the
part are in [`../../docs/platforms/s12-s12x.md`](../../docs/platforms/s12-s12x.md); the general route for any MCU is [`../../docs/PORTING.md`](../../docs/PORTING.md).

**What has been shown.** On the host, the port's real engine runs every bench scenario against register-level models of the SCI, the PIT and the XGATE
(`tests/ports/s12x-xgate/`). The port and the open core build and link with the HC12 and XGATE compilers of the CodeWarrior for S12(X) 5.2 tool chain, with no message from
a port file. On an XET256 with a LIN transceiver, against a reference LIN node, it ran an hour with every error counter at 0 (section 6); sleep and wake worked in both
directions (the record, with the bus captures: [`../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`](../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md); an early build of the port). What is not shown is listed in section 7. Status words as in [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md): **tested** means run on a part, **builds**
means compiled and linked, **host-simulated** means run against the models only.

Tags: **[RM]** the reference manual, **[HOST]** shown by the host models, **[PART]** measured on a part, **[BUILD]** from a compile or link, **[ASSUMED]** an expectation to confirm.

## 1. What you get

```
ports/s12x-xgate/include/   linp_config.h  linp_shared.h  linp_hal.h  linp_sci_v5.h  linp_proto.h  linp_engine.h  linp_diag.h
ports/s12x-xgate/src/       CPU side (HC12 compiler):  linp_cpu.c  linp_seam.c  linp_data.c  linp_isr_s12x.c
                            XGATE side (XGATE compiler): linp_engine.c  linp_xgate_threads.c
```

* `linp_cpu.c`: the 17 `LIN_DRV_*` functions the core calls (success is 0), the hand-off from the engine to the core's callback, the tick, the node-state variable and the
  diagnostics (`LINP_DiagGet`, `LINP_DiagTrace`, `LINP_DiagClear`; `include/linp_diag.h`).
* `linp_seam.c`: `LIN_ProcessParity`, `LIN_MakeChecksumByte`, `LIN_AutoBaudCapture`, the three symbols of the contract that are not `LIN_DRV_*` functions.
* `linp_data.c`: the shared objects `linp_glob` and `linp_sci0` to `linp_sci2`, in the section `SHARED_NEAR_DATA`.
* `linp_isr_s12x.c`: the five CPU interrupt routines (`LINP_isr_sci0/1/2`, `LINP_isr_swt0`, `LINP_isr_tick`) that run the XGATE-to-CPU legs.
* `linp_engine.c`: the byte engine (break, sync, PID, response with read-back, errors, wake-up in and out, sleep), in the XGATE C subset ([`../../docs/compilers.md`](../../docs/compilers.md)
  section 5), with no register access outside `linp_hal.h`.
* `linp_xgate_threads.c`: the five XGATE thread entries (`LINP_xg_sci0/1/2`, `LINP_xg_cmd`, `LINP_xg_tick`).

## 2. Building with it

1. **The core.** The copy of `upstream/mcux-lin_stack` with **every** patch of `patches/` applied in name order (`patch -p1`): `coreapi/*.c`, `transport/*.c`, `diagnostic/*.c`,
   `lowlevel/lin.c`. **Not** `lowlevel/lin_driver.c`: it wraps an SDK driver that is not in the snapshot, and the port replaces it. The generated configuration must claim every
   patch (`core.patches` in the generator configuration, `spec/config.md`), or the patched core refuses to compile. Include directories: the core's `include`, `coreapi`
   and `transport`, the generated directory, `ports/shims/hc12` (the HC12 compiler has neither `stdint.h` nor `stdbool.h`) and one directory with an `fsl_common.h` (the core's
   headers include it; `tests/stubs/fsl_common.h` is ours and is enough). The core's `#include <stdint.h>` uses angle brackets: if your project searches its access paths for
   `"..."` only, put the shims among the system include paths. Add `-Dinline=` to the HC12 options ([`../../docs/compilers.md`](../../docs/compilers.md) section 2).
2. **The generated configuration** (`lin_cfg.c`, `lin_cfg.h`, `lin_app_names.h`): unchanged. `TIME_OUT_UNIT_US` must be 500, which is checked at compile time against
   `LINP_TICK_US`. The engine reads none of the core's tables (it holds no pointer to any), so the generator's `data_section` is **not needed** for this port; only the
   port's own blocks are shared with the XGATE.
3. **The port, CPU side**, with your HC12 options (a banked-flash XET256 build: `-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA`, and `-Dinline=` as for the core):
   `linp_cpu.c linp_seam.c linp_data.c linp_isr_s12x.c`, include directory `ports/s12x-xgate/include`.
4. **The port, XGATE side**, with the XGATE compiler (`-CPUXG2 -F2`): `linp_engine.c` and `linp_xgate_threads.c`, include directory `ports/s12x-xgate/include`. In a CodeWarrior project a
   file ends in `.cxgate` to be compiled by the XGATE compiler: two one-line wrappers (`#include "linp_engine.c"`, `#include "linp_xgate_threads.c"`) keep the port's sources
   untouched. **Give both compilers the same `-D` options**: the structure layout is checked at compile time on both sides (`LINP_CHECK_SIZE`), and a different SCI mask would not link.
5. **Per-build definitions.** `include/linp_config.h` lists every one with its default; set them before the port's header is included, or with `-D`:

   | macro | value | meaning |
   |---|---|---|
   | `LINP_SCI0_ENABLED`, `LINP_SCI1_ENABLED`, `LINP_SCI2_ENABLED` | 1 for each SCI that carries a LIN interface, else 0 | the generator's `hardware` index is the SCI number. An SCI that is not enabled costs nothing: no block, no thread, no vector |
   | `LINP_BUS_HZ` | the bus clock in Hz (48000000UL by default) | define it from the one place that sets the clock; a second number is a wrong baud rate. `LIN_DRV_Init` computes the divisor (156 at 48 MHz, 78 at 24 MHz) and refuses an instance whose divisor misses 19.2 kbit/s by more than 0.5 % (commander) or 1.5 % (responder) |
   | `LINP_TICK_US` | 500 | the PIT0 tick; must equal `TIME_OUT_UNIT_US` |
   | `LINP_FIRST_HEADER_LOST` | 0 (default) or 1 | what a sleeping node does with the header that follows the break that woke it: 0 processes it, 1 loses it (both conformant, ISO 17987-2 5.3.2; the bench runs both) |
   | `LINP_XG_TRACE` | 1 (default) or 0 | the engine's own trace ring; 0 makes the XGATE code about 270 bytes smaller (section 5) |
   | `LINP_BERRM` | 2 (default) | the SCI's bit-error sample point ([RM] SCI chapter, `BERRM`): 2 is the 13th time tick of the bit, 1 the 9th; confirm on a scope against your transceiver |

6. **Linker.** The XGATE's word accesses fault on an odd address and the HC12 compiler packs objects, so **the RAM regions of your linker parameter file must align objects larger
   than a byte to 2** (`ALIGN 2[1:1]` in the CodeWarrior linker). That is what keeps `linp_glob` and `linp_sci<n>` at even addresses. `LIN_DRV_Init` checks the addresses at its first call and
   refuses every interface if one is odd (`d.shared_even` reads 0), and `tests/ports/s12x-xgate/port_map_lint.py` checks a map. The port uses these sections: `SHARED_NEAR_DATA`
   (the blocks, never `const`), `XGATE_CODE` (the engine and the thread entries: `#pragma CODE_SEG XGATE_CODE` in the two XGATE files; place it in the XGATE-visible RAM at the end of
   the XGATE vector table and copy it from flash at start-up), the XGATE vector table, and the two XGATE stacks. The five CPU interrupt routines go to the non-banked segment by
   `#pragma CODE_SEG __NEAR_SEG NON_BANKED`. The engine uses no other XGATE section: it has no constant and no private data.
7. **Start-up order.** Your XGATE set-up (vector table base, both initial stacks, `XGMCTL`) runs **before** `l_sys_init()` and `l_ifc_init()`. `LIN_DRV_Init` returns an error (the interface
   stays unusable but safe, profile LP-11.10) when `XGMCTL.XGE` is clear, when `XGMCTL.XGIE` is clear (the XGATE's interrupts to the CPU: without them the engine runs and counts and the CPU never hears
   an event or a tick; bit 0 of `XGMCTL`, [RM] XGATE chapter) and when a shared block is at an odd address. **Set both enables**; `XGMCTL = 0xFBC1` (XGE, XGFRZ, XGIE) does.
   Whether `XGFRZ` (freeze in debug) is wanted is yours: PIT0 keeps running when the XGATE is halted, and the port counts the PIT time-outs that merged because of it (`tick_merged`).
   The port routes its channels itself, in the first `LIN_DRV_Init`, which also clears its blocks and starts PIT0.

## 3. Vectors, channels, priorities

All port channels are routed to the XGATE at **priority 1** by `LIN_DRV_Init` and nothing above ([`../../docs/platforms/s12-s12x.md`](../../docs/platforms/s12-s12x.md) section 5). Both tables must name them
([RM] interrupt chapter: a channel interrupt that the XGATE raises with `SIF` arrives at the CPU vector of the same channel). XET256 values:

| source | XGATE channel | **XGATE vector table** entry | **CPU vector** | CPU routine (`linp_isr_s12x.c`) |
|---|---|---|---|---|
| SCI2 | 0x45 | `{LINP_xg_sci2, 0x45}` | 0x8A | `LINP_isr_sci2` |
| SCI0 | 0x6B | `{LINP_xg_sci0, 0x6B}` | 0xD6 | `LINP_isr_sci0` |
| SCI1 | 0x6A | `{LINP_xg_sci1, 0x6A}` | 0xD4 | `LINP_isr_sci1` |
| PIT0, the 500 us tick | 0x3D | `{LINP_xg_tick, 0x3D}` | 0x7A | `LINP_isr_tick` |
| XGATE software trigger 0 (CPU to XGATE: commands) | 0x39 | `{LINP_xg_cmd, 0x39}` | 0x72 | `LINP_isr_swt0` |

The data word of an entry is not used (the blocks are named objects; the second word may stay the channel number). Entries of an SCI the build does not use stay on your error handler.
The port owns channel 0x39: remove any smoke-test handler on it. Another LIN stack's XGATE engine and its handlers are replaced by these five entries.

**CPU levels.** The five CPU vectors run at `INT_XGPRIO` ([RM] interrupt chapter, reset value 1), and that level **must equal the level of the interrupt that calls `l_sch_tick`** (here
the RTI, also 1): then the schedule tick, the hand-offs and the PIT tick never preempt one another, which is the single-context assumption the core makes for its state. Do not give these
vectors a CPU priority above 1 and do not change `INT_XGPRIO`. Interrupts of higher level (a console SCI at level 4, say) may preempt them. `LINP_DiagGet(sci, &d)` reports `d.xgprio`.

**XGATE.** Same-priority threads run to completion one after the other ([RM] XGATE chapter). Priorities 1 to 3 share one initial stack, so the port never routes above 1; only a request of
level 4 to 7 interrupts a thread of level 1 to 3, and the high group has its own stack. Do not route a channel to 4 to 7 without a stack for it. The engine's deepest call chain is six
functions, 76 bytes of the 126 an XGATE stack has [BUILD, the compiler's listing].

## 4. The names around the port

| name the application (or the core) uses | provided by | note |
|---|---|---|
| `l_sys_init`, `l_ifc_init`, `l_sch_set`, `l_sch_tick`, `l_ifc_wake_up`, the signal and flag macros, `LIN_NULL_SCHEDULE`, `LIx_GOTO_SLEEP_SCHEDULE` | the core and the generator ([`../../spec/interface-names.md`](../../spec/interface-names.md)) | the port supplies the driver beneath them |
| `lin_lld_get_state`, `lin_lld_set_low_power_mode`, `LIN_NODE_SLEEP_MODE` | the core (`lowlevel/lin.c`, `lin_driver.h`) | the node state is the core's `lin_node_state_t`; the CPU side keeps it, and `LIN_DRV_GetCurrentNodeState` is right the instant `LIN_DRV_GoToSleepMode` returns |
| the 17 `LIN_DRV_*` functions, `LIN_ProcessParity`, `LIN_MakeChecksumByte`, `LIN_AutoBaudCapture` | **this port** (`linp_cpu.c`, `linp_seam.c`) | the 19-name table of [`../../docs/PORTING.md`](../../docs/PORTING.md); none returns the core's `LIN_SUCCESS` (2): success is 0 |
| the five CPU routines and five XGATE thread entries | **this port** | section 3: your two vector tables name them |
| the XGATE routing call of the NXP-style driver (`lin_lld_setup_xgate`) | **this port**, inside `LIN_DRV_Init` | do not call it |
| silencing the LIN SCI (writing the control register to 0) | **application** | call `(void)LIN_DRV_Deinit(sci)` instead (the instance number is the SCI number). The engine clears TE, RE, RIE and also the break and bit-error detectors with their interrupts, which a plain `0xEC` would leave on; the SCI stays silent until the next `l_ifc_init`, which works from this state and from sleep |
| a flag array set when the go-to-sleep command arrives (`lin_goto_sleep_flg[]` in some generated configurations) | **not provided** | use the node state (`lin_lld_get_state(...) == LIN_NODE_STATE_SLEEP_MODE`, set when the core handles the command before the callback returns; note that 4 to 10 s of bus silence gives a responder the same state, LP-8.3) or bit 3 of the status word (`l_ifc_read_status`; read-reset, so it needs a latch in the application) |
| the raw node-state number printed by a console | **the core's numbers** (IDLE 2, SLEEP_MODE 1, ...) | another stack numbers them differently; print a name |
| `l_sys_irq_disable` / `l_sys_irq_restore` | not provided (not used) | the port's critical section is internal; `LIN_DRV_EnableIRQ` / `DisableIRQ` mask the hand-off and the tick of one instance |
| handle values `LI0`, `LI1` | the generator | |

## 5. Sizes

Measured on an XET256 build with two SCIs enabled, the core with every patch, a two-interface generated configuration and a minimal application: bytes as the linker's
module statistics give them. They move with the compiler, its options and your LDF; use them to see the shape, and read your own map.

| object | RAM | code | what |
|---|---:|---:|---|
| port, CPU side | 195 | about 3460 (banked flash) | the commands, the hand-off, the tick and its replay, the node state, the diagnostics, the seam symbols and the five interrupt routines (44 bytes, in the non-banked segment) |
| port, shared data (`SHARED_NEAR_DATA`) | 104 + 300 per enabled SCI | | `linp_glob` and one block per SCI: 704 for two, 404 for one |
| XGATE engine and thread entries | | about 2950 (XGATE RAM) | with the trace. `LINP_XG_TRACE=0` gives back about 270. One SCI: about 24 less |
| XGATE vector table | | about 450 | for a table that names every channel down to the lowest one the project uses; yours may differ |
| the open core and generated tables | see [`../../docs/footprint.md`](../../docs/footprint.md) section 4 | | with the generated tables in near RAM when the engine must read them: not needed for this port |

* **The XGATE's RAM region is the figure to watch.** On the XET256 the XGATE's code and vector table live in `RAM_FC` (3840 bytes). The port's engine, thread entries and a table of
  about 450 bytes use about 3400 of them, which leaves about 440 for any other XGATE code of your own; without the trace about 710. Read `XGATE_CODE`, the vector table, the free bytes of `RAM_FC` and
  `PAGED_RAM` (it must not spill) in your map.
* **Near RAM** for the whole LIN stack is the core and tables of [`../../docs/footprint.md`](../../docs/footprint.md) plus the port's 195 and 704 above, about 1.5 to 1.75 KB for two interfaces on a 16 KB part.
  A build with every generated table mutable in RAM does not fit a part with much less.
* **Flash.** The port's CPU side is banked code; the near (non-banked) flash the port adds is its five routines, 44 bytes.
* **The XGATE compiler's layout and reach** (every structure of even size, 16-bit members at even offsets, hot fields in the first 26 bytes of a structure) are why the layout looks as it does:
  [`../../docs/compilers.md`](../../docs/compilers.md) section 4. Do not add a field to `include/linp_shared.h` without reading the comment there.

## 6. Diagnostics and bring-up checks

Instruments: `LINP_DiagGet(sci, &d)` (counters, mode, node state, `INT_XGPRIO`, decision latency, thread time) and `LINP_DiagTrace(ring, idx, &e)` (ring 0 is the engine's, ring 1 the CPU side's;
an entry is `{TCNT, tick low byte, kind|SCI<<4, a, b}`; `TCNT` is the ECT counter at 24 MHz, 41.67 ns, which wraps in 2.73 ms, and with the tick byte the time is unambiguous over 128 ms).
Print them through whatever console you have.

* The frame totals `brk`, `rx_ok`, `tx_ok` and `dec_n` are 32 bit (`unsigned long`: print with `%lu`); every other counter saturates at 65535.
* All are zeroed once, by the first `LIN_DRV_Init` after a reset, and are **cumulative from then on**: a `LIN_DRV_Deinit` and `LIN_DRV_Init` pair does not clear them, so a criterion is a
  **delta over a window**, not an absolute value after a re-initialisation.
* `orphan` counts a byte that arrives with no frame in progress (the rest of a frame in progress when a responder was initialised, up to 10 bytes): it reads non-zero from boot and is zero from the formed
  link on. `dec_max` is a maximum since boot, and the first frames can arrive while the application still holds interrupts off, so read it after the link has formed.
* `d.xgie` must read 1 and `d.shared_even` 1; otherwise `l_ifc_init` has refused (check 2).

| # | Check | Expect from this port | If not |
|---|---|---|---|
| 1 | Link and image map | `linp_glob` and one `linp_sci<n>` per enabled SCI in `SHARED_NEAR_DATA`, **none `const`**; `XGATE_CODE` in the XGATE RAM right after the vector table; no linker message about a structure's size differing between the two compilers (the layout checks make it a compile error first); the free XGATE RAM as in section 5 | an XGATE-read object in flash or outside XGATE RAM: stop |
| 2 | `l_sys_init`, `l_ifc_init` return | 0 and 0; `d.node_state` is the core's IDLE (2), `d.mode` is `LINP_M_IDLE` (1) within 1 ms of the init; `d.xgprio` 1; `d.xgie` 1; `d.shared_even` 1 | `l_ifc_init` fails: XGATE not enabled (`XGMCTL.XGE`), its interrupts not enabled (`XGIE`), a shared block at an odd address (the linker file's alignment), `LINP_BUS_HZ` giving 19.2 kbit/s outside 0.5 % / 1.5 %, or the instance not in the SCI mask |
| 3 | First header, in or out | engine ring: `BREAK(1)`, `SYNC(2)`, `PID(3)`, then `RXDONE(4)` or `TXDONE(5)`, with `MODE(7)` entries between; CPU ring: one `HANDOFF(10)` per event. The core sees `LIN_BREAK_OK`, `LIN_SYNC_OK`, `LIN_PID_OK` before the response event (LP-11.3) | a missing `PID_OK`: no response follows (`xg.hdr` counts sync and PID errors, `xg.fe` framing errors) |
| 4 | Frame table and PID | a bus monitor's decode equals the generator's frame table. One `xg.brk` per frame on the bus (the node's own break included); `xg.rx_ok + xg.tx_ok` equals the frames the node took part in; `xg.hdr` 0 | one id different: generator or configuration |
| 5 | Checksums | `xg.csum` 0 on a clean bus; the engine sends the classic checksum for PIDs 0x3C and 0x7D and the enhanced one for all others (`LIN_MakeChecksumByte`) | `csum` counting against a reference peer: the PID/checksum rule or the data |
| 6 | Response space and timing | `dec_last` / `dec_max` (TCNT ticks) is the time from the PID event to the core's decision reaching the engine; the response starts after it. [PART] 101 to 274 us, thread time 9 us; [ASSUMED] for your build: a few hundred to a few thousand ticks (10 to 200 us) with higher-level interrupts quiet; **more than 24000 (1 ms) means the hand-off is held off** (`lag_max`, `hand_max`); `thr_max` (longest XGATE thread run) under 1000 ticks (41 us) | timeouts at some phases of the tick only: the expiry convention (the core expires on tick n+1) |
| 7 | Version negotiation | core and application | |
| 8 | Sleep and wake against a reference peer | commander: `d.node_state` is SLEEP_MODE (1) once the go-to-sleep frame (id 60) has left, `d.mode` is `LINP_M_SLEEP` (2); a wake-up by the commander's own break gives exactly one `WAKEUP` then `BREAK_OK` and `xg.wake` +1 (LP-11.6); responder: a pulse of 250 us to 5 ms, or a break, wakes it (`xg.wake` +1) and the header after a break is processed (default) | a commander that does not start the next schedule after a long park: patch 0001 missing |
| 9 | Idle sleep of a responder | `d.tick` advances 2000 per second; every byte, break, pulse and bit error restarts the core's idle count within 500 us; asleep 4 to 10 s after the last activity | never sleeps, or sleeps at 32 s: the tick is not running (`d.tick` constant: PIT0 or channel 0x3D not routed) or `TIME_OUT_UNIT_US` is not 500 |
| 10 | Soak | the engine's `fe, ovr, nf, csum, rdbk, berr, hdr, shrt, orphan, evdrop, stale` and the CPU side's `cmd_drop, evt_stale, tick_lost` all 0; `tick_replayed` small (the CPU was late and caught up: nothing lost); `lag_max` a few. `tick_lost` includes PIT time-outs that merged because the XGATE's tick thread started more than a period late (`tick_merged`): any non-zero means the core's timeouts ran slow. `brk = rx_ok + tx_ok` (to within the frame in progress) stays checkable all along | any non-zero: read the trace rings (16 entries) at the moment of the first non-zero |

**Measured on a part** (an XET256 node with a LIN transceiver against a reference node, one hour of traffic at 91 frames a second; the record, with the captures and a decoder to check the frame counts, is [`../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`](../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md), a run of an early build of the port):

* 331 748 valid frames in 3628 s, **every id answered as often as it was asked** (31 595 or 31 596 of each of nine ids, 15 797 or 15 798 of the three that come on every second pass): not one response missing in an hour; every error counter 0 in all 120 samples taken every 30 s; `tick_replayed` 3, `lag_max` 2 ticks.
* Break 674 to 675 us (13 bit times), bit time 52.00 us (19231 bit/s, +0.16 %); a response started 149 to 206 us after the end of the PID.
* Sleep: the node reached SLEEP_MODE within 1 s of the go-to-sleep frame, then 11 s of silence; a wake-up from the node itself is one byte `0x80` before the commander's next header and the engine's `wake` counter stays 0 (a node's own pulse is absorbed by design); a wake-up by the commander's break gave `wake` 1 and IDLE, with the header after it processed.
* Not done on a part: a 10 hour soak, idle sleep by bus silence, `LINP_FIRST_HEADER_LOST` 1.

## 7. What the host models cannot show

The models implement the registers and flags the port touches, from the reference manual; they are not the part. Not shown, and the first things a bench may show:

* **The SCI's real timing.** The break detector's threshold (10 dominant bits for an 8-bit frame, [RM] SCI chapter; the standard asks a responder for 11, so a 10-bit low is accepted as a break, profile LP-2.3), the
  receiver's sampling of a wake-up pulse (the model uses the RT8 to RT10 majority and a byte whose low nibble is 0 for a pulse of 4.5 bit times or more), `BERRM` against the transceiver's delay,
  noise flags on a real line, the baud error of 0.16 % over a long frame.
* **The XGATE's real behaviour:** the thread start latency and run time (the host runs set 0 to 25 us and 150 us to 1.5 ms of CPU latency; `thr_max` and `dec_max` measure the real ones), run-to-completion at
  one priority and the shared stack (from the reference manual), RAM wait states, whether `SIF` raises the CPU vector at the level `INT_XGPRIO` exactly as the manual says (the model does), the
  software-trigger clear-first protocol on the real flag, and whether the XGATE compiler keeps the store order of the ring producers (it does in the listing: the entry's bytes are stored, then the head index).
* **Interaction with your other interrupts:** a higher-level console SCI holding off a hand-off (`lag_max`, `tick_replayed`, `tick_lost` count it; the model shows the port survives 1.5 ms of CPU latency with no timeout).
* **The wire:** the real transceiver, its TXD-dominant time-out, a LIN analyser's view, EMC.
* **Memory:** the XGATE RAM region in a real project with other XGATE code and the paged-RAM spill check.

## 8. The XGATE compiler

What it accepted, what it refused and the layout differences are in [`../../docs/compilers.md`](../../docs/compilers.md) (sections 4 and 5): the C subset, the pragma placement that draws
C4200 and C4001, structure layout, the reach of a load or store, the relocation of named objects, and the store order of the ring producers. The engine's listing has no multiply, no divide and no library call;
`tests/ports/s12x-xgate/check_xgate_subset.py` checks the subset on the host and `port_map_lint.py` checks a linker map. A linker that lists XGATE functions by name prefixes them `__X_`
(`__X_LINP_xg_sci0`); the vector table references the thread entries, so they need no explicit entry.

## 9. Limits, options and what is not built

* **The 10-bit break detector** is accepted as a break (profile LP-2.3).
* **The first header after a wake-up** is processed by default and loses it with `LINP_FIRST_HEADER_LOST 1`.
* **The port's own tick is the 500 us PIT0**; the application's schedule tick (`l_sch_tick`, the schedule's time base) is separate and need not be a multiple of it.
* **Not built:** a debug operation that injects a fault (corrupt the next checksum, delay a response, mute the node), a scope heartbeat pin at thread entry and exit (the entry and exit of `linp_engine_sci`
  are the two places), the generator's debug-name table, and a retained-RAM hook for the core's `DEV_ASSERT` (the stub header makes it a no-op; the host builds run it live with `LIN_STUB_LIVE_ASSERT=1`
  and no assertion fires under the port).
* **The engine in CPU interrupts instead of on the XGATE** is the other port, `ports/s12-sci/`, which also serves parts without an XGATE (MC9S12G).
