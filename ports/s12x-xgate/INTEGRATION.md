<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12X port with XGATE: integration guide

How to build this port into an application for an MC9S12XE part (XET256 as the example) and how to check it. The design is in [`DESIGN.md`](DESIGN.md); the facts about the
part are in [`../../docs/platforms/s12-s12x.md`](../../docs/platforms/s12-s12x.md); the general route for any MCU is [`../../docs/PORTING.md`](../../docs/PORTING.md).

**What has been shown.** On the host, the port's real engine runs every bench scenario against register-level models of the SCI, the PIT and the XGATE
(`tests/ports/s12x-xgate/`). The port and the open core build and link with the HC12 and XGATE compilers of the CodeWarrior for S12(X) 5.2 tool chain. The bench build of 2026-12-20, whose
images ran on a part (section 6), compiled and linked with 0 errors; three of its warnings come from a port file: C4443, "Undefined Macro 'LINP_RAISED' is taken as 0", at lines 69,
78 and 81 of `linp_engine.c`, where an `#if` tests `defined(LINP_RAISED) && LINP_RAISED` and this port does not define `LINP_RAISED` (C4443: a macro an `#if`
names is not defined and is read as 0). On an XET256 with a LIN transceiver, against a reference LIN node, it ran an hour with every error counter at 0 (section 6); sleep and wake worked in both
directions (the record, with the bus captures: [`../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`](../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md); an early build of the port). The port's present files ran on an XET256 as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node, each an hour in Op at version 2 with every error counter at 0
(section 6; [commander](../../tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md), [responder](../../tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md)); they have not run sleep and wake on a part. What is not shown is listed in section 7. Status words as in [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md): **tested** means run on a part, **builds**
means compiled and linked, **host-simulated** means run against the models only.

Tags: **[RM]** the reference manual, **[HOST]** shown by the host models, **[PART]** measured on a part, **[BUILD]** from a compile or link, **[ASSUMED]** an expectation to confirm.

## 1. What you get

```
ports/s12x-xgate/include/     linp_hal.h
ports/common/engine/include/  linp_config.h  linp_shared.h  linp_proto.h  linp_engine.h  linp_diag.h   (the shared byte engine, ../common/)
ports/common/hal/             linp_sci_v5.h
ports/s12x-xgate/src/         CPU side (HC12 compiler):  linp_isr_s12x.c          XGATE side (XGATE compiler): linp_xgate_threads.c
ports/common/engine/src/      CPU side (HC12 compiler):  linp_cpu.c  linp_seam.c  linp_data.c     XGATE side (XGATE compiler): linp_engine.c
```

* `linp_cpu.c`: the 17 `LIN_DRV_*` functions the core calls (success is 0), the hand-off from the engine to the core's callback, the tick, the node-state variable and the
  diagnostics (`LINP_DiagGet`, `LINP_DiagTrace`, `LINP_DiagClear`; `ports/common/engine/include/linp_diag.h`).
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
   `linp_cpu.c linp_seam.c linp_data.c linp_isr_s12x.c`, include directories `ports/s12x-xgate/include`, `ports/common/engine/include`, `ports/common/hal`, in that order.
4. **The port, XGATE side**, with the XGATE compiler (`-CPUXG2 -F2`): `linp_engine.c` and `linp_xgate_threads.c`, the same include directories. In a CodeWarrior project a
   file ends in `.cxgate` to be compiled by the XGATE compiler: two one-line wrappers (`#include "linp_engine.c"`, `#include "linp_xgate_threads.c"`) keep the port's sources
   untouched. **Give both compilers the same `-D` options**: the structure layout is checked at compile time on both sides (`LINP_CHECK_SIZE`), and a different SCI mask would not link.
   **The part's header** (both sides). A target build includes your project's `derivative.h` (`#include "derivative.h"`, which includes the toolchain's header of the part:
   `mc9s12xet256.h` for the MC9S12XET256, used where CodeWarrior installs it, `lib/hc12c/include`). Put your project's directory that holds it on the include path of
   **both** compilers. The port reaches every register by the header's name (`SCI0BDH` and the SCI sets, `ECT_TCNT`, `XGMCTL`, `XGSWT`, `XGIF_0F_00`, `PITCFLMT` and
   the PIT registers, `INT_XGPRIO`, `INT_CFADDR`, `INT_CFDATA0`). The part you select there decides which SCIs exist: an enabled SCI the part does not have stops the
   build with `LINP_SCIn_ENABLED: SCIn is not on the part that derivative.h selects`, and so does a part without the XGATE, PIT channel 0, the ECT's TCNT or the
   interrupt router. Link the part's device source with it (`mc9s12xet256.c` in `lib/hc12c/src`, as a project made by the toolchain's wizard does): it
   defines the register objects the header declares, and without it the linker makes them at no fixed address (L1823). The port's own offsets, bits and XGATE channel numbers are the reference manual's (the host models use them); `tools/check_part_header.py` compares
   them with the header (`tools/part_header/s12x-xgate.toml`).
5. **Per-build definitions.** `ports/common/engine/include/linp_config.h` lists every one with its default; set them before the port's header is included, or with `-D`:

   | macro | value | meaning |
   |---|---|---|
   | `LINP_SCI0_ENABLED`, `LINP_SCI1_ENABLED`, `LINP_SCI2_ENABLED` | 1 for each SCI that carries a LIN interface, else 0 | the generator's `hardware` index is the SCI number. An SCI that is not enabled costs nothing: no block, no thread, no vector |
   | `LINP_BUS_HZ` | the bus clock in Hz (48000000UL by default: the part can run a 48 MHz bus) | define it from the one place that sets the clock; a second number is a wrong baud rate, and so is the default on a board whose bus is not 48 MHz (an S12X run at 24 MHz must define it). `LIN_DRV_Init` computes the divisor (156 at 48 MHz, 78 at 24 MHz) and refuses an instance whose divisor misses 19.2 kbit/s by more than 0.5 % (commander) or 1.5 % (responder) |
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
   `XGVBR`, `XGISP74` and `XGISP31` are **one register address**, and `XGISPSEL` picks which of them an access reaches ([RM] XGATE chapter; the part's header defines the three names
   as the same object). Write each one after its `XGISPSEL` value, with `XGE` clear, and leave `XGISPSEL` at 0 (`XGVBR`). Three plain assignments put all three values into one
   register: the vector base is then wrong, both stacks stay unset, and the first XGATE request (the port's first command) starts the XGATE at a wrong address.
   Whether `XGFRZ` (freeze in debug) is wanted is yours: PIT0 keeps running when the XGATE is halted, and the port counts the PIT time-outs that merged because of it (`tick_merged`).
   The port routes its channels itself, in the first `LIN_DRV_Init` that succeeds, which also clears its blocks and starts PIT0; an Init that fails touches none of them (section 10).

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
  [`../../docs/compilers.md`](../../docs/compilers.md) section 4. Do not add a field to `ports/common/engine/include/linp_shared.h` without reading the comment there.

## 6. Diagnostics and bring-up checks

Instruments: `LINP_DiagGet(sci, &d)` (counters, mode, node state, `INT_XGPRIO`, decision latency, thread time) and `LINP_DiagTrace(ring, idx, &e)` (ring 0 is the engine's, ring 1 the CPU side's;
an entry is `{TCNT, tick low byte, kind|SCI<<4, a, b}`; `TCNT` is the ECT counter at 24 MHz, 41.67 ns, which wraps in 2.73 ms, and with the tick byte the time is unambiguous over 128 ms).
Print them through whatever console you have.

* The frame totals `brk`, `rx_ok`, `tx_ok` and `dec_n` are 32 bit (`unsigned long`: print with `%lu`); every other counter saturates at 65535.
* All are zeroed once, by the first `LIN_DRV_Init` that succeeds after a reset, and are **cumulative from then on**: a `LIN_DRV_Deinit` and `LIN_DRV_Init` pair does not clear them, so a criterion is a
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

**Measured on a part, the present files** (an XET256 node with a LIN transceiver on a J3068 pilot wire against a J3068 reference node, 2026-12-20; the records, with the node's block reads and their decode, are [`../../tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md`](../../tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md) and [`../../tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md`](../../tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md)):

* As a J3068 SE, the commander: Op at version 2 2.0 s after its schedule started, held for a 63-minute soak at 88.76 slots a second; as a J3068 EV, a responder: the SE had reached Op at version 2 with it 6 s after its start, held for a 63-minute soak. In both, the engine's `fe, ovr, nf, csum, rdbk, berr, hdr, shrt, orphan, evdrop, stale` and the CPU side's `cmd_drop, tick_lost, tick_merged` were 0 in every one of 379 reads, and the five ids of the Op table each moved within one of each other.
* `thr_max`, the longest XGATE thread run, 234 ticks (9.8 us) in both roles.
* The commander's break 675.0 to 675.6 us on the wire (12.96 to 12.97 nominal bit times; section 10).
* The XGATE set-up of item 7 of section 2: the first image of the bench application wrote `XGVBR`, `XGISP74` and `XGISP31` without `XGISPSEL` and hung at the XGATE's first request; with the set-up fixed, and the port's files unchanged, both runs above passed.
* Not done on a part: a 10 hour soak, idle sleep by bus silence, `LINP_FIRST_HEADER_LOST` 1, and sleep and wake of the present files (the sleep and wake above is the early build's).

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

## 10. The three port tests of spec revision 7 [HOST]

Spec revision 7 gives a port three tests: `T:port_uninitialised_instance_safe` (LP-11.10), `T:commander_break_length` (LP-2.3) and `T:idle_window_from_transition` (LP-8.3, LP-11.9). All three run
on the host models (`tests/ports/s12x-xgate/c/port_bench.c`, `port_own.py`); none has run on a part.

**`T:port_uninitialised_instance_safe`.** LP-11.10 asks that every `LIN_DRV_*` call on an instance whose `LIN_DRV_Init` failed or was never called returns an error and has no other effect (no
hardware, ring or counter). Every refusal of `LIN_DRV_Init` (null pointers, an instance the part or the build does not have, `XGE` or `XGIE` off, blocks at an odd address, an instance not on a bus on
the host, a baud rate no divisor gives within the tolerance) is decided before the one-time setup, and the setup (blocks cleared, tick and trigger channels routed, PIT0 started) runs only for the
first Init that is going to succeed. `LIN_DRV_Deinit`, `EnableIRQ` and `DisableIRQ` return `LIN_ERROR` on an instance that is not initialised (or already shut down), `InstallCallback` returns no
callback and stores none, and `GetCurrentNodeState` says `UNINIT`; every other call already refused. The core is not affected: it installs its callback after a successful Init only and calls neither
`Deinit` nor the interrupt calls on such an instance; an application that silences the SCI with `(void)LIN_DRV_Deinit(sci)` (section 4) ignores the result. The scenario runs the whole `LIN_DRV_*` list
on a cold port, beside running instances and after failed Inits, and checks that the instance's block is unchanged byte for byte, that no thread ran and that no register or the PIT was touched.

**`T:commander_break_length`: a known deviation.** A commander's break SHOULD be 13 nominal bit times or more (677.08 us at 19200 bit/s) and at most 26.6. The S12 SCI sends 13 of **its own**
bit times (`SCISR2.BRK13`, `SCICR2.SBK`; the other choice is 10) and its bit is 16 * SBR / f_bus: at 48 MHz with the divisor 156 that is 52.000 us against 52.083 us nominal, so the break is
**676.0 us, 12.98 nominal bit times, 1.08 us (0.16 %) short**. This build keeps the 13-bit break: it does not set `LINP_BREAK_BITS`, so it never sets the 9-bit frame around the break
(the shared S12SCIV5 sequences, `ports/common/hal/linp_sci_v5.h`, also have a 14-bit break, `LINP_BREAK_BITS` 14, which the S12 SCI builds can select; a longer low sent as a byte at a slower
rate would need a second divisor and its own read-back), so the port records the shortfall as a known deviation (LP-2.3) and does not try to remove it. The scenario derives the figure from the divisor the engine programmed (read back from
the SCI model) and the bus clock the port was built for, fails only if the break is shorter than the commander's divisor tolerance allows (0.5 %) or longer than 26.6 nominal bit times, and prints the
numbers. The models' bus carries the nominal bit, so the wire's figure is a scope's: section 6 gives 674 to 675 us on a part; a reading with the edges at 40 % of the supply, as ISO 17987-6 PT-CT 4
takes them, is not done yet.

**`T:idle_window_from_transition`: `L`, `E`, the tick, and one result that fails.** The test measures from the last transition of the bus, for the eight kinds of last event of ISO 17987-6 PT-CT 64
and 65 (a complete frame; a wake-up pulse of 5 bit times then recessive; the same then the bus held dominant for 10 s, then a wake-up pulse 1 ms after it ends, which must wake the node; a break and
sync then recessive, and then dominant; a frame cut off after its third data byte then recessive, and then dominant; a power-up then a wake-up pulse after 100 ms), at 4000, 5000 and 9999 ms and at
four phases of the 500 us tick, and requires 4 s < t < 10 s. The models have `sim_inject_dominant` for it: a dominant level only the SCI's receiver sees, reported at 10 bit times as the break detector
does, which the bus model's pulses (delivered at their end) cannot show. For this build:

* **`L` (late):** the delay from the last transition to the event that restarts the idle count, the smallest over the four tick phases (the largest adds up to 0.4 ms of tick phase):
  a complete frame 0.04 ms after the last byte's end (the stop bit already counted), a pulse of 5 bit times 0.24 ms after its end, a power-up pulse 0.10 ms, a break and sync then recessive 0,
  a frame cut off after three data bytes 0.61 ms, a bus held dominant 0.65 ms (the break is reported 10 bit times, 0.52 ms, after the level starts). With patch 0008
  (`patches/0008-idle-through-timeouts.patch`) the core's own header and response timeouts no longer restart the count, so **`L` is at most 0.65 ms**, and the node sleeps at most 1.0 ms after the
  configured time (`IDLE_L_MAX_US` = 12 ms in the test is a loose bound).
* **`E` (early):** 0 for these kinds: a held dominant level is measured from its start and the break is reported 0.52 ms after it; a byte is reported at 9.5 bit times. The S12 SCI never reports a pulse at
  its start (it reports at 9.5 or 10 bit times): for a wake-up pulse of 5 ms (LP-8.5) the break detector fires 4.48 ms before the pulse ends, which is `E` for that case; it is not a kind of the idle test.
* **The tick source:** PIT0 counts the bus clock, from the same crystal as the baud rate; its accuracy is the crystal's and is **not measured here**. The LP-8.3 margins assume 50 ppm (0.5 ms over 10 s);
  the board's tolerance is yours to confirm.
* **Results:** 5000 ms and 4000 ms pass the strict window for every kind and every phase (asleep 0 to 1.0 ms after the configured time, never before it). **9999 ms (0.5 ms short of 10 s)
  fails the upper bound in two of the 32 combinations, both with the bus held dominant** (the pulse then dominant at tick phase 0; break and sync then dominant at tick phase 250 us): asleep
  10.000 s after the last transition. Every other combination passes. That is the result LP-8.3 foresees for a configuration whose margin is below the port's `L`; the test records the two
  combinations (`IDLE_OVER_10S` in `port_own.py`) and fails if they change.
