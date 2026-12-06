<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12X port with XGATE: design

How the port is built and why: who runs what, the XGATE C subset the engine is written in, the shared data and the hand-off between the XGATE and the CPU, the SCI register by register, sleep and wake,
instrumentation and memory. The build and the bring-up checks are in [`INTEGRATION.md`](INTEGRATION.md); the facts about the part are in [`../../docs/platforms/s12-s12x.md`](../../docs/platforms/s12-s12x.md).

Sources: the public MC9S12XE-Family Reference Manual Rev. 1.25 (cited as **RM** with chapter and section: SCI 20, XGATE 10, INT 6, PIT 17, MMC 3, device overview 1), the profile
[`../../spec/lincp-profile.md`](../../spec/lincp-profile.md) (LP-n.m), the contract of [`../../docs/BENCH.md`](../../docs/BENCH.md) ("The `LIN_DRV_*` contract", items 1 to 8), and the core's
`upstream/mcux-lin_stack/include/lin_driver.h` and `upstream/mcux-lin_stack/lowlevel/lin.c`.
Tags: **[RM]** a register or behaviour the manual states, **[HOST]** shown by the host models (they model the registers; they are not the part), **[BUILD]** from a compile or link.

## 1. Who runs what

| Context | Runs | Priority / level | Notes |
|---|---|---|---|
| XGATE thread `linp_engine_sci(p)`, one per SCI | the byte engine: SCI flags, break, sync, PID, response bytes with read-back, framing/overrun/noise/bit errors, wake-up pulse in and out, sleep | XGATE priority 1 (channels 0x45 SCI2, 0x6B SCI0, 0x6A SCI1) | run to completion; bounded loop (6 passes) |
| XGATE thread `linp_engine_cmd()` | takes the CPU's commands for every SCI (software trigger 0, channel 0x39) | XGATE priority 1 | clears the trigger first (3.3) |
| XGATE thread `linp_engine_tick()` | acknowledges PIT0, counts the 500 us tick, asks for the CPU's tick (channel 0x3D) | XGATE priority 1 | lossless counter |
| CPU `LIN_DRV_*` | everything the core calls: Init, header, send, receive, abort, sleep, idle, wake-up, state, timeout counter, timeout service | the caller's: `l_sch_tick` in the RTI (level 1), the core's callback (the hand-off), the main loop | command producers (3.2) |
| CPU hand-off interrupts | turn the engine's events into the core's callback; ordering against the tick (3.6) | `INT_XGPRIO` = 1 = the RTI's level (3.7) | vectors 0xD6, 0xD4, 0x8A, 0x72 |
| CPU tick interrupt | one `lin_lld_timeout_service` per tick the engine counted | same level | vector 0x7A |

All of the port's CPU contexts run at the RTI's level. Interrupts of a higher level (an application's console SCI at level 4, say) preempt them; the port neither uses such interrupts nor delays them by more than
a hand-off of a few hundred cycles. The XGATE threads never wait for the CPU.

## 2. The XGATE C subset (what the engine is written in)

The engine is one translation unit, `src/linp_engine.c`, plus the shared protocol helpers `include/linp_proto.h` (parity and checksum, also used by the CPU's seam functions so the engine's checksum *is* `LIN_MakeChecksumByte`).
Rules, checked on the host by `tests/ports/s12x-xgate/check_xgate_subset.py` (on the C preprocessor's output with the S12X hardware layer, so that a macro's body is looked at where it is used, and on the XGATE compiler's
own listing and the linker's map when a build has written them) and by a C90-pedantic compile of the engine; the XGATE compiler's own verdict is in section 2.1:

* types `unsigned char` and `unsigned short` only (`linp_u8`, `linp_u16`); no `int`, `long`, `float`, `signed`; no bit-fields (HC12 rule LP-12.2 as well);
* no divide, no remainder and no multiply: the XGATE has none of the three instructions [RM 10.8.2.2: ADD, SUB, AND, OR, shifts, bit-field operations]; sizes of ring entries are 12 and 14 bytes and indexed by the compiler's shift-and-add (`h * 14` is two shifts and a subtract); a product of two constants is folded by the compiler and passes the check;
* no 32-bit arithmetic (no integer constant above 65535, no `L` suffix): a frame total is two 16-bit halves (`linp_u32` is a structure `{hi, lo}`, `inc32` adds with a carry); a shift count is an integer constant below 16 (the XGATE shifts by an immediate or by RS[3:0], and a variable count can become a lookup in constant data the XGATE cannot read); no structure assignment (the compiler calls a block-copy routine); every loop has a constant bound (`for (i = 0U; (i < n) && (i < 8U); i++)`, a `while` with a guard counter): the engine's and the checksum's loops carry one;
* no `switch`, no function pointers, no recursion (the call graph is acyclic), no library calls, no static locals, no initialised local arrays; every loop has a constant bound;
* register access only through the `LINP_*` macros of `include/linp_hal.h` (so the same engine compiles for the XGATE, for a CPU interrupt, and for the host models); data only through the named shared blocks `linp_glob`, `linp_sci0..2`
  and the pointer the thread passes (all addresses are XGATE-view addresses of the *same* named objects; the adjustment `XG_RAM_ADJ` = 0xC000 is needed only for pointers the CPU hands over, and the port hands over none);
* shared data is mutable RAM in `SHARED_NEAR_DATA`; the engine has no `const` data. The XGATE reads flash only through a window that maps the first 30 KB of flash block B1S (local 0x0800..0x7FFF to global 0x78_0800.., RM 3.4.2.4.1); all other flash (for example a project's near flash in block B0) is not visible;
  that is why no table of the engine or of the generated configuration that it reads is `const` (and why the engine reads none: it never touches the frame tables, only its own blocks).

### 2.1 What the XGATE compiler accepts [BUILD]

Built with the XGATE compiler of CodeWarrior for S12(X) 5.2 (V-5.0.12, Build 15249), `-CPUXG2 -F2`; [`../../docs/compilers.md`](../../docs/compilers.md) sections 4 and 5 collect what follows.

* **The subset above is accepted as written**: `linp_engine.c` (2798 bytes of code in the module statistics) gives 0 errors, 0 warnings, 0 information messages, and so do the thread entries and the vector table; no message comes from any port file in a whole-project build. In the listing there is no MUL or DIV and no call to a library routine: every `JAL` goes to a function of the file; two `SIF`.
* **What the XGATE compiler reports and the host compilers do not:** `do { } while (0)` in a macro and a constant condition (C4001, "Condition always FALSE": the saturating-counter macro is a function, the build-time choice of the first-header behaviour is `#if`); a `#pragma CODE_SEG` placed after the prototypes of the functions it then defines (C4200: the pragma goes before the includes); an unused `interrupt` parameter (C5703: `(void)dataptr`).
* **Structure layout differs from the HC12 compiler's.** The XGATE compiler pads a structure to an even size and aligns a 16-bit member to an even offset; the HC12 compiler packs. A link without the rule fails (L1827: `linp_sci0` 290 bytes in the XGATE object and 282 in the CPU object, because of the 13-byte event entry). Every structure of `linp_shared.h` has an even size and its 16-bit members at even offsets; `LINP_CHECK_SIZE` makes a difference a compile error on each compiler.
* **A load or store reaches 0 to 31 bytes from its pointer in one instruction**; further out it costs an extra `ADDL`. The hot fields of `linp_inst_t` are the first 26 bytes (the rings last), local pointers (`e = &p->evt[h]`) replace repeated `p->evt[h].x`, one function reports an error to the trace and the CPU (`err_ev`), one function counts (`sat_inc`): together these took the engine from 3142 to 2798 bytes (a first version that used macros was 3232).
* **Named objects are relocated to their XGATE address by the linker** ([`../../docs/compilers.md`](../../docs/compilers.md) section 4): code that names `linp_sci0` loads the address CPU + 0xC000 without any adjustment in the source. `#pragma DATA_SEG SHARED_NEAR_DATA` around the `extern` declarations (push/pop) is what tells the XGATE compiler where the object is; `#pragma CODE_SEG XGATE_CODE` is what puts the code into `RAM_FC`.
* **The calling convention** is the compiler's: a function saves what it uses on the XGATE stack (`R6`, the return address register, and up to two more registers, then its locals) and returns with `JAL R6`; a thread entry ends with `RTS`. The deepest call chain of the engine is 76 bytes of stack of the 126 each XGATE stack has.

## 3. Shared data and the hand-off protocol

### 3.1 Contexts and the one rule

Three CPU contexts touch the core (profile LP-10): the RTI interrupt (`l_sch_tick`), the hand-off (the core's callback) and the main loop. All of the port's CPU interrupts (the four hand-off vectors and the tick) run at the
level `INT_XGPRIO` [RM 6.3.2.2: the shared level of every XGATE-to-CPU interrupt, reset value 1] and that level must equal the RTI's (also the reset level 1). Then the RTI, the hand-offs and the tick never preempt each other (RM 6.4.2: a request
must have a level *greater* than the running one), which is the single-context assumption the core makes for its non-atomic state (gap G-4); only main-loop calls (`l_sch_set`, signal writes) can still be preempted (G-4b). An interrupt of level 4 (a console SCI, say) may preempt
all of them and is not delayed by them for more than a hand-off (the callbacks take microseconds; the RTI pass of one example application was measured to hold off interrupts for 193 us). `LINP_DiagGet` reports `INT_XGPRIO` so a changed level is visible.
This single-context assumption is argued from the manual and read on a part through `INT_XGPRIO`; **the host models do not test it**: they have no CPU interrupt level, so a hand-off, the tick and the RTI never nest in them (RV-F-08).
The testpoints interleave the XGATE with the CPU's producers, and `LINP_TESTPOINT` is the place to add more.

**The rule** (`include/linp_shared.h`): every shared field has one writer, tagged `W:CPU`, `W:XG` or `W:INIT`. The CPU never writes a field of the engine; the engine never writes a field of the CPU. The tool `check_single_writer.py` (static, type-aware) and the host models' ownership check
(dynamic, at every XGATE thread boundary: the two regions of the block are compared) enforce it. The static check reads all six source files with the port's own macros expanded and refuses, besides an assignment, the *address* of a field or ring entry of the other side (a pointer can write it from anywhere: only a reader that takes a const pointer may be handed one), a cast of a shared block to a byte pointer, a library call that writes memory, and a store that is out of order (a ring's index before its entry is complete, a slot freed before its command ran, the software trigger cleared after the drain or set before the command is published): the models run a thread to completion between two CPU instructions, so no host scenario can see the last kind. Exceptions, both hardware protocols and both documented: the software-trigger flag (3.3) and the one-time clearing of the block by the CPU before
any channel of the port is routed (3.5).

### 3.2 Two rings per SCI, by value

* **commands, CPU to engine** (`cmd[8]`, 12 bytes each): `op, a, n, ep, d[8]`. The CPU writes the whole entry, then moves `cmd_head` (`W:CPU`); the engine takes entries at `cmd_tail` (`W:XG`) and frees a slot only after it has copied what it needs. Payload (the response bytes of a SEND) travels in the entry:
  no pointer to the core's buffers ever reaches the XGATE.
* **events, engine to CPU** (`evt[8]`, 14 bytes each: 13 and a pad byte, see 2.1): `ev, id, n, ep, tk, d[8]`. The engine writes the entry, then `evt_head`; the CPU serves entries at `evt_tail`. A received response travels by value in the RX_COMPLETED entry (so the engine can already receive the next frame into its own buffer: the
  hazard of gaps G-4 and G-8, a frame buffer read while written, cannot arise). A full ring drops the *new* event (only the CPU may move the tail) and counts it (`evdrop`): a CPU held off for more than a few frames loses events, visibly.
* The core's own buffers (`response_buffer`, the frame data buffer, the state arrays that `lowlevel/lin.c` defines outside `SHARED_NEAR_DATA`) are **never** touched by the XGATE. Only the port's blocks are in `SHARED_NEAR_DATA`.
* Several CPU contexts may queue commands (RTI, hand-off, main loop): the producer side runs under the CPU's interrupt mask (`LINP_IRQ_SAVE/RESTORE`: `tpa; staa; sei` / `ldaa; tap`), which is the critical-section pair LP-10.3/LP-11.8 asks for. A full command ring is waited on for at most
  `LINP_CMD_SPIN` (4096) passes, then the call fails with an error and counts `cmd_drop`.

### 3.3 The software trigger

CPU to XGATE: `XGSWT = 0x0101` sets trigger 0 with one 16-bit write that cannot disturb the other seven [RM 10.3.1.9: the upper byte masks the lower]; the thread's first act is `XGSWT = 0x0100` (clear), then it drains the rings. A command queued after the clear sets the trigger again; one queued before the clear
is seen by the drain; at worst one empty run. The flag has two writers by the hardware's own protocol (set by the requester, cleared by the handler) and no field of the port depends on which wrote last. Channel 0x39 must be routed to the XGATE (`INT_CFDATA` RQST = 1, XGATE priority 1) and its CPU leg (vector 0x72) is the hand-off after a command
that produced an event (e.g. `EnableIRQ`).

### 3.4 The decision, without a spin

The core decides inside the callback for PID_OK whether to send, receive or ignore the response (`docs/BENCH.md`, contract item 4). The engine does not wait for it:
1. At the PID the engine posts `PID_OK` (with the frame sequence `fseq`) and goes on listening; bytes that arrive meanwhile are held in the engine's `pend[9]`.
2. The CPU's hand-off runs the callback. `LIN_DRV_SendFrameData` / `ReceiveFrameData` / `AbortTransferData` queue SEND / RECV / IGNORE with that `fseq`; if the callback made no call the hand-off queues IGNORE itself (contract item 4: "no call means no response").
3. The engine acts when the command arrives: SEND starts the response (checksum added by the engine); RECV completes at once if the whole response is already in `pend`; IGNORE returns to idle. A decision whose `fseq` no longer matches (the next break came first) is dropped and counted (`stale`).
4. **Measured:** the time from the PID event to the decision reaching the engine is `dec_last`/`dec_max` (TCNT ticks). An engine that instead busy-waits on a hardware semaphore for the CPU to fill the response buffer holds every other XGATE channel for the length of the wait (the dual-interface hazard of that design); here nothing in the engine waits.

**No hardware semaphore is used.** SSEM/CSEM/XGSEM [RM 10.4.4] protect a resource two threads modify; every field here has one writer and the rings are single-producer single-consumer, so the semaphore would add a wait the design avoids. The host models do not implement the semaphore register and the port defines no option for it (RV-F-08): a change that introduces a two-writer field must add both.

**Epochs** keep the CPU and the engine from disagreeing after a forced change. Every mode-forcing command (INIT, DEINIT, ABORT, SLEEP, IDLE, WAKEUP) carries a new `epoch`; every command carries the CPU's epoch at its time and the engine adopts it as it takes the command; every event carries the engine's epoch. The CPU drops events of an older epoch (`LINP_T_STALE`),
so an event posted just before a sleep or an abort cannot undo it (the sleep-in-the-callback hazard: a sleep requested inside a TX or RX-complete callback must not be undone by what the driver does after the callback; `docs/reviews/parts/d1-report.md`).

### 3.5 Start-up

An Init that fails leaves no trace (LP-11.10, revision 7): every refusal below is decided before `setup_once()` runs, and `Deinit`, `EnableIRQ`, `DisableIRQ` and `InstallCallback` on an instance that is not initialised return an error (no callback) and do nothing else (`T:port_uninitialised_instance_safe`, INTEGRATION.md section 10).
`setup_once()` (first `LIN_DRV_Init` that is going to succeed): the CPU clears the shared blocks and sets their `W:INIT` fields (SCI base addresses), routes channels 0x3D (PIT0) and 0x39 (software trigger 0) to the XGATE at XGATE priority 1 [RM 6.3.2.4: INT_CFADDR/INT_CFDATA, RQST in bit 7], and only then starts PIT0
(`PITMTLD0 = 0`, `PITLD0 = bus / 2000 - 1` = 23999 at 48 MHz: 500 us [RM 17.4.1]). `LIN_DRV_Init` then routes the instance's SCI channel and queues INIT; the **engine** programs the SCI. After this the CPU never reads or writes an SCI register (the host models count it: zero).
`LIN_DRV_Init` refuses (non-zero, LP-11.10) when the XGATE is not enabled (`XGMCTL.XGE`, bit 7, RM 10.3.1.1), when its interrupts to the CPU are not (`XGMCTL.XGIE`, bit 0: every event, every command's hand-off and the tick reach the CPU as an XGATE channel interrupt, and "this will result in a CPU interrupt ... if the XGIE and channel RQST bits are set", RM 6.4.3.1; with XGIE clear the engine runs and counts and the CPU never hears it, and nothing says why: `d.xgie` shows it), when a shared block is at an odd address (3.11), when the instance is not part of the build, or when the divisor misses 19200 bit/s by more than 0.5 % (commander) or 1.5 % (responder) (LP-2.1; `T:baud_divisor_tolerance`: 156 at 48 MHz, 78 at 24 MHz).
The application's XGATE set-up (vector table base, both initial stacks, `XGMCTL` with **both** XGE and XGIE: `0xFBC1` is XGE|XGFRZ|XGIE) must have run, and its XGATE vector table must contain the five entries of INTEGRATION.md section 3.

### 3.6 Time: one tick counter, lossless, and the order against events

PIT0 interrupts the XGATE every 500 us; the thread acknowledges it (`PITTF` write-1-to-clear, RM 17.3.0.6), increments `linp_glob.tick` and raises the CPU's tick interrupt (SIF on the thread's own channel: the CPU vector 0x7A, RM 6.4.3.1). If the CPU is held off the SIFs coalesce, **the counter does not lose a tick** (the counter counts interrupts the thread served; a thread that itself starts more than a period late is dealt with below):
the CPU tick interrupt computes `d = tick - tick_seen` and runs `lin_lld_timeout_service` `d` times (at most `LINP_TICK_REPLAY_MAX`, 16; more is counted in `tick_lost`). Two rules keep that correct when the CPU is late (shown by host runs at 150 us to 1.5 ms of CPU latency):
* events are stamped with the engine's tick (`tk`); before each replayed tick the CPU serves the events older than it, so **a response that was complete on the wire before the core's deadline is never turned into a timeout** by a late interrupt;
* a tick the engine counted before the core armed a response timeout (`LIN_SetTimeoutCounter` stores the tick count) does not count against it.

**A late XGATE tick thread.** The PIT's time-out flag is one bit: if the thread starts more than a period (500 us) after the time-out, the next time-out merges into the flag already set and one interrupt stands for two (RV-F-11). `linp_engine_tick` keeps a time stamp of when the tick it serves was due (the first run is the reference; a run that finds itself earlier moves the reference down to it) and compares it with ECT TCNT (24 MHz: 12000 counts a period); every whole period it is behind is a merged time-out, counted in `glob.tick_merged` (at most four a run: TCNT wraps every 2.7 ms). They are **not** added to `tick`: the core's timeouts then run slow by that many ticks, and `LINP_DiagGet` reports them in `tick_lost` ("the core's timeouts run slow by this many") and in `tick_merged`, so the loss is not silent and `tick + tick_lost` accounts for the elapsed time. Counting them in `tick` as well would make the timeouts right, but would also hide a PIT that is configured wrong; the port leaves that choice open.
The core's convention is kept (contract item 6): `LIN_DRV_TimeoutService` decrements while the state is RECV_DATA or SEND_DATA and expires on tick n+1 (`T:timeout_phase_sweep`: 63 parameter sets, no timeout at any phase).
Idle supervision (LP-11.9): the engine counts every byte, break, pulse and bit error in `activity`; `LIN_DRV_TimeoutService` turns a change since the last tick into a no-op event (`LIN_NO_EVENT`, flag clear), which restarts the core's idle count: within 500 us of any bus activity, with no per-byte CPU interrupt.
`TIME_OUT_UNIT_US` of the generated configuration must be 500 (`LINP_TICK_US`; a compile-time check).

### 3.7 Interrupt levels, priorities, stacks

All port channels are XGATE priority 1; nothing is routed above 1: priorities 1 to 3 share one initial stack (`XGISP31`), 4 to 7 the other (`XGISP74`). Only a request of level 4 to 7 interrupts a running thread of level 1 to 3 (RM 10.4). The choice of 1 is right for its own reasons: at one level nothing preempts a port thread, and nothing is routed to 4 to 7, so the one stack of the low group is all the port ever uses. Same-priority threads run to completion, one after the other, so
the engine has no concurrency inside it: a thread's longest run is recorded (`thr_max`, TCNT ticks; one SCI event costs well under 100 us even on the slowest XGATE path) and is the only latency one SCI imposes on another. The engine's deepest call chain is six functions (`linp_engine_sci` -> `on_byte` -> `rx_complete` -> `err_ev` -> `ev_post` -> `sat_inc`): 76 bytes of the 126 an XGATE stack has (computed from the compiler's listing). CPU levels: section 3.1.

### 3.8 The node-state variable (LP-11.2) and the event order (LP-11.3)

`lin_state_t.currentNodeState` belongs to the **CPU side** (written only by `linp_cpu.c`): it changes where the CPU commands the engine and where an event reports what happened, *before* the callback, so a call made inside the callback (sleep, send, receive) is never undone afterwards
and `LIN_DRV_GetCurrentNodeState` is right the instant `LIN_DRV_GoToSleepMode` returns. The engine's mode (`LINP_M_*`) is internal and published for diagnostics. Per frame the CPU delivers, in this order: BREAK_OK (the node's own break included: it comes back through the SCI's break detector), SYNC_OK, PID_OK or PID_ERROR / SYNC_ERROR,
then one of TX_COMPLETED, RX_COMPLETED, CHECKSUM_ERROR, READBACK_ERROR, FRAME_ERROR, a short response (LAST_RESPONSE_SHORT_ERROR: a break that cuts a partly received response), or the timeout (LIN_NO_EVENT with `timeoutCounterFlag`), as the host bench's contract requires. `LIN_RX_OVERRUN` is raised for a lost byte
(the frame goes on). Returns are 0 for success (LP-11.1).

### 3.9 The SCI, register by register [RM 20]

| What | How | RM |
|---|---|---|
| bit rate | `SCIBDH/BDL` = round(bus / (16 x 19200)) = 156 at 48 MHz, 78 at 24 MHz; 19230.8 bit/s, +0.16 % | 20.3.2.1, 20.4.4 |
| frame | `SCICR1` = 0: 8 data bits, no parity, no loop (M = 0, 10 bits a byte) | 20.3.2.2 |
| alternate registers | `SCISR2.AMAP` = 1 from INIT on, so that `SCIASR1/ACR1/ACR2` stay visible; the engine never needs BDH/BDL/CR1 again | 20.3.2.8 |
| break out | `SCISR2.BRK13` = 1, then `SCICR2.SBK` set and cleared (written whole, never read-modified): one break of 13 bit times then at least one recessive bit | 20.4.5.3 |
| break in | `SCIACR2.BKDFE` + `SCIACR1.BKDIE`; `SCIASR1.BKDIF` (write 1 to clear). The detector fires after **10** consecutive dominant bits (8-bit frames), not the standard's 11 (slave) or 13 (commander): the port accepts a break of 10 bit times or more, a shorter low reads as a byte of zeros with a framing error | 20.3.2.3-5, 20.4.5.3 |
| read-back | `SCIACR2.BERRM` = 2 (sample at the 13th time tick of the bit; 1 = 9th), `SCIACR1.BERRIE`; `BERRIF` aborts the transmission and holds the transmitter until it is cleared; the engine also compares every echoed byte with what it sent | 20.4.5.5 |
| status before data | `SCISR1` is always read before `SCIDRL`: the flags set at the status read are the ones the data read clears; a dummy `SCIDRL` read when only `OR` is set | 20.3.2.7 |
| interrupts | only `RIE` (RDRF, OR), `BKDIE`, `BERRIE`: one SCI interrupt per event, no TDRE/TC interrupt (transmission is echo-driven, one byte in flight) | 20.5.3 |
| wake-up pulse out | one byte `0x80` (start bit and seven zeros: 8 bit times = 417 us, inside 250 us to 5 ms) | ISO 17987-2 5.3.1, LP-8.5 |
| wake-up in | a received byte whose low nibble is zero (a dominant pulse of more than 4.5 bit times = 234 us arrives as 0xF0 .. 0x00), or a break. A pulse of 10 bit times (521 us) or more is a break to the detector | 20.4.6.3 (sampling at RT8-10), 20.4.5.3 |

Echo-driven transmission: the engine writes one byte, waits for its echo (the RDRF of the same byte), compares, then writes the next. At most one byte is in flight, so a bit error never leaves a second byte queued, and the gap between bytes is the interrupt latency (a fraction of a bit time): inside the standard's
`T_Header_Maximum` / `T_Response_Maximum` (40 % margin). The header goes out as break, (echo) sync, (echo) PID, (echo) `PID_OK`: the commander receives its own header through the receive path (LP-11.5).

### 3.10 Sleep and wake (LP-8, LP-11.6)

`LIN_DRV_GoToSleepMode`: CPU state SLEEP at once, engine mode SLEEP (receiver stays on to hear a pulse or a break); a sleeping node reports nothing but the wake-up. `LIN_DRV_MasterSendHeader` **works from sleep**: the commander's own break comes back through the detector and is reported as its wake-up (WAKEUP, then BREAK_OK), exactly one event.
After a wake-up by a break the header that follows is **processed** by default (`LINP_FIRST_HEADER_LOST` = 0; both outcomes are conformant, ISO 17987-2 5.3.2, and the host bench runs both settings; the switch is a run-time function on the host). `l_ifc_init` from SLEEP returns the node to idle with receiver and transmitter enabled.
`LIN_DRV_EnableIRQ`/`DisableIRQ` mask the hand-off and the tick of one instance (LP-10.3's critical-section pair for the application); they do not stop the engine. They only set a flag: they do not mask `l_sch_tick` (the RTI), so the profile's gap G-4b (a call from the main loop that the RTI can preempt) stays open and is the application's to avoid.

### 3.11 Alignment of the shared blocks (RV-F-03)

The XGATE's word loads and stores (`LDW`, `STW`: the tick, the time stamps, every 16-bit counter, the trace entries) need an even address; a misaligned word access is an access error that the MMC signals to the XGATE, which stops with `XGMCTL.XGSWEF` [RM 10.8.1, 3.4.3.1]. The layout checks (`LINP_CHECK_SIZE`) make every 16-bit member sit at an even *offset* inside its structure on both compilers, but the HC12 compiler packs objects, so the *address* of `linp_glob` and of each `linp_sci<n>` is what the linker makes it. Three layers:
1. **By construction, in the linker parameter file.** The RAM regions are declared with `ALIGN 2[1:1]` (objects larger than a byte are word-aligned, "for XGATE access"); `SHARED_NEAR_DATA` is placed in them. **That line is a requirement of the port** (INTEGRATION.md section 2 item 6): with it, an object of the application's own at an odd address in front of the port's cannot move the port's.
2. **Checked at the first init.** `setup_once` tests the address parity of every block of the build; an odd one stops the port before anything is cleared, routed or started: every `LIN_DRV_Init` returns an error (LP-11.10, the interface is unusable but safe) and `LINP_DiagGet` reports `shared_even` 0. The host models move the blocks by a byte to show it (`shared_blocks_at_odd_addresses_are_refused`).
3. **Linted in the map.** `tests/ports/s12x-xgate/port_map_lint.py` reads the linker map: every block at an even address, in `SHARED_NEAR_DATA`, of the size `linp_shared.h` gives, and no XGATE function that uses a library routine.

A dedicated section for the blocks, first in its region, is an alternative that is not used: it needs a new `PLACEMENT` line in the parameter file and the XGATE compiler needs the section name to reach the object (2.1), so it would change the project's linker file for what layer 1 already guarantees; a project may still add it.

## 4. Instrumentation

`include/linp_diag.h`, `LINP_DiagGet/LINP_DiagTrace/LINP_DiagClear`, readable without the LIN stack: per SCI the counters `brk, fe, ovr, nf, csum, rdbk, berr, hdr, shrt, wake, rx_ok, tx_ok, evdrop, stale, orphan` (`brk`, `rx_ok`, `tx_ok` and `dec_n` are 32 bit: an hour at 100 frames a second is 360,000 and a 16-bit total reads 65535 after ten minutes (RV-F-01); the others saturate at 65535; `orphan` counts only a byte with no frame in progress, not the response bytes of a frame this node answered IGNORE for, so "all error counters 0" holds on a bus with a third node), the decision latency (`dec_n/last/max`) and the XGATE thread run time (`thr_max`) in TCNT ticks; CPU-side `cmd_drop`, `evt_stale`, `handoffs`, `hand_max`, `tick_replayed`, `tick_lost` (including the merged PIT time-outs), `tick_merged`, `lag_max`; the mode, the node state, the epoch, `INT_XGPRIO`, `xgie` and `shared_even` (the two things `LIN_DRV_Init` refuses for). The totals are read whole by the CPU (high, low, high again until the high words agree; a read that lands between the two stores of a carry can still be off by 65536, once in 65536 counts); the 16-bit counters are single loads and exact. Two trace rings (engine, CPU side), 16 entries each of 6 bytes `{TCNT, tick low byte, kind|SCI, a, b}`; **time source:** ECT TCNT
(register 0x0044, 24 MHz as the port assumes, `LINP_TCNT_PER_TICK`, wraps every 2.73 ms) with the low byte of the 500 us tick: unambiguous over 128 ms. Fault injection and a scope heartbeat pin are not built (INTEGRATION.md section 9).

## 5. Memory

The blocks: `linp_inst_t` is **300** bytes per SCI (8 commands of 12, 8 events of 14, state, counters, the four wide totals, `ign` and its pad), `linp_glob` **104** bytes with the 16-entry trace (including the tick's time stamp and merge count), the CPU side's own state about 195 bytes for the build (`linp_cpu.o` RAM [BUILD]). Two SCIs: 704 bytes in `SHARED_NEAR_DATA`.
The XGATE image lives in `RAM_FC` (3840 bytes, shared with the vector table and any other XGATE code of the application): the engine is 2798 bytes, the five thread entries 40 (module statistics [BUILD]); INTEGRATION.md section 5 has the table and the figure that decides whether it fits. `LINP_XG_TRACE=0` is the fallback (the engine's trace ring off).

## 6. Alternatives considered

* The CPU callback on the XGATE: impossible (the core is flash code; the XGATE cannot execute it or read its tables).
* A semaphore and spin for the response buffer: rejected, 3.4.
* PIT0 as a CPU interrupt: the engine's ticks would be lost whenever the CPU is held off; the XGATE counter is lossless and the replay (3.6) keeps the core's timeouts at the right rate.
* TDRE-driven transmission (two bytes in flight): faster by about one bit per byte, but a bit error leaves a queued byte and the read-back state machine doubles; not needed (LIN allows the gap).
* An engine-level header timeout: the core's own (`frame_timeout_cnt`) ends a header that does not complete (bench scenario `lost_sync_byte_returns_to_idle`); a second one would only shorten the ~9.5 ms a node woken by a pulse of 10 bit times or more spends waiting for a sync byte.

## 7. The same engine from CPU interrupts

The engine, the CPU side and the seam of this port also run from CPU interrupts, with no XGATE, for the MC9S12XET256 with the XGATE out of the loop and for the MC9S12G96 (which has none): that is
[`../s12-sci/`](../s12-sci/) (design: [`../s12-sci/DESIGN.md`](../s12-sci/DESIGN.md)). It compiles this directory's engine, CPU side and seam through one-line wrappers, with no change in behaviour. What was changed here to allow it, every change a move or a hook:
the three register sequences of the engine on the SCI are macros of `include/linp_sci_v5.h` (they were inline in `linp_engine.c`; the XGATE image is unchanged), the SCI constants stay in `linp_hal.h`, `src/linp_cpu.c` has hooks for what differs
(`#if LINP_ENGINE_ON_XGATE` gives this port's own values), `linp_shared.h` and `linp_data.c` name `SHARED_NEAR_DATA` only when the engine is on the XGATE.

This port does not cover other UARTs (LPUART, FLEXCOMM, STM32 USART: start from [`../template/`](../template/) and [`../../docs/PORTING.md`](../../docs/PORTING.md)) or auto-baud (the profile has none, LP-2.1).
