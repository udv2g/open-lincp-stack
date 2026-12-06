<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Porting the stack to another MCU or SoC

This guide is for someone who has a UART-based LIN interface (or a LIN SoC) and wants to run this stack on it. It tells you what to
write, what the core expects of it, how to build it and how to prove it works. The reference for each point is named, so you can read the
source of truth: this page is the route through it. The rules a port is held to, each with the check that enforces it, are in
[`PORT-CONTRACT.md`](PORT-CONTRACT.md); a new port is written against the shared skeleton of [`../ports/common/`](../ports/common/) and checked with
`python3 -I tools/check_port.py <port>`.

## 1. What a port is

Two cores can run on a port. Both reach the hardware through one small interface (a *seam*); a port is the code behind that seam.

| Core | Where | Seam you implement |
|---|---|---|
| **Open core**: NXP's BSD-3-Clause `mcux-lin_stack`, vendored unchanged in `upstream/`, plus our patches in `patches/` | `upstream/`, `patches/` | the `LIN_DRV_*` functions of `upstream/mcux-lin_stack/include/lin_driver.h`: **17 functions plus 2 helper symbols, 19 in all** (the table is in [`BENCH.md`](BENCH.md), "The `LIN_DRV_*` contract") |
| **Lite core** (`lin-cp-lite`), ours, for small RAM | `lite/` | `lite/include/lite_seam.h`: operations down (`lite_port_init`, `_deinit`, `_header`, `_send`, `_receive`, `_ignore`, `_abort`, `_idle`, `_sleep`, `_wake_pulse`, `_rx_count`), events and ticks up (`lite_event`, `lite_timeout_tick`), and the critical-section pair `lite_cs_enter` / `lite_cs_leave` |

You never edit `upstream/`, and you never write `lin_cfg.c` / `lin_cfg.h` by hand: they come from the generator in `src/lingen`
([`GENERATOR.md`](GENERATOR.md)). Everything a port does falls into four jobs:

1. **Bytes**: a UART engine that sends and receives break, sync, PID, data and checksum, and reports what happened.
2. **Time**: one periodic tick that drives timeouts and idle supervision.
3. **Atomicity**: critical sections around state that several contexts touch.
4. **A few static facts**: 19200 baud, the tick period, which interface instance maps to which UART.

Start from `tests/stubs/lin_port_stub.c`: it defines exactly the 19 symbols with empty bodies and is checked by a test against the
contract. The skeleton `ports/template/` is the same thing split into a hardware layer with TODO hooks and a port layer.

## 2. What your hardware must provide

| Need | Notes |
|---|---|
| UART, 19200 baud, 8N1, receiver and transmitter in interrupts or DMA | A byte takes about 521 us at 19200 8N1 (ten bits of 52.08 us); the next byte must be taken in time. Check the baud-rate error from your clock: the S12 ports refuse an interface that misses 19.2 kbit/s by more than 0.5 % as commander or 1.5 % as responder (LP-2.1, test `T:baud_divisor_tolerance`; the generator does not know your clock, so the port states it). |
| Send a break of at least 13 bit times, then the delimiter | A peripheral with a 13-bit break does it directly. Otherwise use the baud-rate switch: send a zero byte at a lower baud rate so that the dominant time is at least 13 bit times of the real baud rate, then switch back. |
| Detect a break | A break detector, or a framing error on a zero byte. The standard asks a responder to recognise a break of 11 bit times and a commander sends 13; the profile accepts a port that detects from 10 up (`spec/lincp-profile.md` LP-2.3, test `T:break_detect_threshold`), which is what the S12 SCI detector does. |
| Read back your own transmission | The receiver must see the node's own bytes (break, sync, PID, response) so a bit error becomes `LIN_READBACK_ERROR`. The commander also receives its own header this way: `LIN_PID_OK` fires on the node that sent the header. |
| Wake-up pulse out, wake-up pulse and break in | A dominant pulse of 250 us to 5 ms out (LP-8.5). In: a pulse of 250 us or more must wake a sleeping node, one under 150 us should not (`T:wake_pulse_thresholds`). |
| A periodic tick of `TIME_OUT_UNIT_US` | 500 us by default; set by the `timeout_unit_us` key of the generator configuration (`spec/config.md`). Call `LIN_DRV_TimeoutService` (open core) or `lite_timeout_tick` (lite core) once per tick. |
| A free-running counter (optional) | The S12 engine stamps events with a 16-bit counter to detect a tick that ran late; a port without it can skip this. |
| Critical sections | Mask the interrupts that can reach the core (section 4). The application or the port supplies the pair `l_sys_irq_disable` / `l_sys_irq_restore` (LIN 2.x API; LP-10.3) for the open core, `lite_cs_enter` / `lite_cs_leave` for the lite core. |

Hardware facts that every port has to settle (break generation, read-back, tick, wake-up and idle behaviour, the transceiver's
dominant-timeout) are listed in [`HARDWARE-MATRIX.md`](HARDWARE-MATRIX.md).

## 3. The contract, rule by rule

The executable form is `tests/bench/vbus.c` (a reference driver model on a virtual bus) and the symbol list in
[`BENCH.md`](BENCH.md). The text form is `spec/lincp-profile.md` section 11 (LP-11.1 to LP-11.12). In practice:

1. **Success is 0.** `lowlevel/lin.c` compares driver results with 0 although `lin_status_t` names `LIN_SUCCESS` as 2. A port that
   returns `LIN_SUCCESS` makes `l_ifc_init` fail.
2. **State.** The driver owns the `lin_state_t` it is given in `LIN_DRV_Init` and keeps `currentNodeState` current (`IDLE`,
   `SLEEP_MODE`, `RECV_SYNC`, `RECV_PID`, `RECV_DATA`, `SEND_DATA`, ...). The timeout service switches on it.
3. **Events, in this order per frame.** Set `currentEventId` and `currentId` (the 6-bit id, not the PID) and call the installed
   callback `void (*)(uint32_t instance, void *linState)`: first `LIN_RECV_BREAK_FIELD_OK`, then `LIN_PID_OK` (or `LIN_PID_ERROR` or
   `LIN_SYNC_ERROR`), then exactly one of `LIN_TX_COMPLETED`, `LIN_RX_COMPLETED`, `LIN_CHECKSUM_ERROR`, `LIN_READBACK_ERROR`,
   `LIN_FRAME_ERROR`, or a timeout (`LIN_NO_EVENT` with `timeoutCounterFlag` set). The core ignores an event that names an id the node
   does not own (LP-11.3).
4. **`LIN_PID_OK` decides the response, inside the callback.** The core answers with `LIN_DRV_SendFrameData` (it publishes the frame),
   `LIN_DRV_ReceiveFrameData` (it subscribes) or `LIN_DRV_AbortTransferData` (it ignores). No call means no response.
5. **Checksums.** `SendFrameData` appends the checksum and `ReceiveFrameData` checks it: enhanced (PID included) for ids 0 to 59,
   classic for 60 and 61.
6. **Timeouts.** `LIN_SetTimeoutCounter(n)` arms a counter that `LIN_DRV_TimeoutService` decrements each tick while a response is
   being sent or received. Expire on tick **n+1**, as the core does (`cnt-- > 0` before expiry): expiring on tick n lets a one-byte
   response outlast its timeout depending on the tick phase. On expiry call the callback with `LIN_NO_EVENT` and `timeoutCounterFlag`
   set, then go idle. A response that has not started is not an error; a partial one is (LP-11.4).
7. **Partial responses.** `LIN_DRV_GetReceiveStatus` returns the data bytes still missing; the core raises its no-data timeout only
   if at least one byte arrived.
8. **Sleep and wake.** `LIN_DRV_GoToSleepMode` sets `SLEEP_MODE`; a sleeping node ignores bytes until a wake-up pulse or a break
   (`LIN_WAKEUP_SIGNAL`). Report the wake-up on the first break after sleep and be ready for frames within 100 ms; a port may process
   or lose that first header. **`LIN_DRV_MasterSendHeader` must work from sleep** (LP-11.6): the commander's own break wakes it and
   the bus.
9. **Report every bus event** (LP-11.9). The idle count restarts on every byte received or transmitted and every edge the port
   recognises while idle (break, wake-up pulse). From the last bus transition a node must sleep between 4 s and 10 s later
   (ISO 17987-6 PT-CT 64 and 65, test `T:idle_window_from_transition`).
10. **A failed `LIN_DRV_Init` is safe** (LP-11.10): every later `LIN_DRV_*` call on that instance returns an error and touches no
    hardware, ring or counter.
11. **The configuration is read-only** (LP-11.12): never write through the `lin_user_config_t` pointer you are given.
12. **Define the seam helpers and link the J2602 file.** A port defines `LIN_ProcessParity`, `LIN_MakeChecksumByte` and
    `LIN_AutoBaudCapture` (a port without auto-baud returns "not supported"), and `lin_j2602_proto.c` must be compiled and linked in
    every build, also with J2602 switched off (LP-11.11).

## 4. Execution models and atomicity

The contract does not say where the byte engine runs. The repository holds three designs and one reference model:

| Design | Engine runs on | Read |
|---|---|---|
| `ports/s12-sci/` | CPU interrupts (one SCI interrupt per byte), S12 SCI v5 (MC9S12XET256, MC9S12G96) | `DESIGN.md`, `INTEGRATION.md` |
| `ports/s12x-xgate/` | a coprocessor (S12X XGATE) with a command ring and an event ring between engine and CPU | `DESIGN.md`, `INTEGRATION.md` |
| `lite/` | the lite core, with adapters from an engine's operations and events to `lite_seam.h` | `lite/DESIGN.md`, `spec/lite-core.md` |
| `tests/bench/vbus.c` | a virtual LIN bus and a driver model for the host | its header comment |

The rules that carry over to any MCU (`spec/lincp-profile.md` section 10):

* **Contexts.** Three contexts reach the core: the tick interrupt (`l_sch_tick`), the bus interrupt or coprocessor thread (the byte
  engine) and the main loop (schedule switching, application). `l_sch_set` must be atomic against `l_sch_tick` on the same interface:
  use the critical-section pair.
* **One writer per shared field.** If an engine and the CPU side share state, give each field exactly one writer and tag it. The S12
  ports do this and check it with `tests/ports/s12x-xgate/check_single_writer.py`.
* **The core runs at one interrupt level.** Interrupts at one level do not preempt each other; if your MCU nests interrupts, either keep
  every caller of the core at one level, or let a higher-level engine interrupt do only engine work and hand over to the core's level
  (the S12 SCI port calls this a doorbell and makes the level a build option).
* **Queues beat shared flags** when an engine and the core run on different cores: a single-producer, single-consumer command ring and
  event ring need no lock (`ports/s12x-xgate/DESIGN.md`).
* **Time stamps and lateness.** If the tick can be held off by other interrupts, count the missed ticks and replay them, or the core's
  timeouts stretch.

## 5. Choosing the core

* Use the **open core** when you have the RAM: it is NXP's full LIN 2.1 and J2602 stack and the generator emits its tables.
* Use the **lite core** when RAM is tight (a 2 KB to 8 KB part, or two commanders on a small device). It implements the LIN-CP profile
  only and is written from `spec/`; its seam is smaller. Numbers per interface and per object are in [`footprint.md`](footprint.md).

The generator picks the core with `core.kind` (`"open"` or `"lite"`) in its configuration (`spec/config.md`).

## 6. Build integration

* **Patches.** Apply `patches/*.patch` in name order to a copy of `upstream/mcux-lin_stack` with `patch -p1` (`patches/README.md`); tell
  the generator which ones the core carries (`core.patches`). Why each patch exists: [`core-gaps-and-patches.md`](core-gaps-and-patches.md).
* **C dialect.** Old embedded compilers matter: C90 only, `/* */` comments, no `inline`, no declarations after statements, bit-field members of
  type `int` or `unsigned int`, no dependence on `<stdbool.h>` / `<stdint.h>` (supply them: `ports/shims/hc12/` is an example), and
  declare the core's API before calling it, or a compiler with implicit declarations passes 8-bit arguments as 16-bit words
  (LP-12.2, [`compilers.md`](compilers.md)). Everything in the repository also builds with gcc and clang `-std=c99`.
* **Generated configuration.** `python3 -m lingen --ldf bus.ldf --config gen.toml --out build/lin/` writes `lin_cfg.h`, `lin_cfg.c`,
  `lin_app_names.h` and `frames.json`; the macros your port reads are `TIME_OUT_UNIT_US`, `LIN_LIx_HARDWARE_INSTANCE` and
  `LIN_LIx_IS_COMMANDER` ([`GENERATOR.md`](GENERATOR.md)).
* **Files.** Each port's `MANIFEST.toml` lists the files a project needs from it.
* **RAM and sections.** If your engine runs on a coprocessor, every object it touches must sit in memory it can reach and never in
  read-only memory (LP-10.5).

## 7. Prove it in three steps

1. **Link.** `tests/test_port_contract.py` compiles the core and a generated configuration against the stub and requires no undefined
   and no duplicate symbol. Swap your port in for the stub and link the same way: the 19 symbols are all the core needs.
2. **Host simulation.** Write a register-level model of your UART and timer and drive it from the bench's virtual bus. The bench programs
   in `tests/bench/` run unmodified against an external driver when the bus model is built without its own (`-DVB_EXTERNAL_DRIVER`);
   `tests/ports/s12-sci/sim/` and `tests/ports/s12x-xgate/sim/` are worked examples (UART, timer and coprocessor models), and
   `tests/ports/*/` show the checks, the scenarios and the build. The properties covered are in [`BENCH.md`](BENCH.md), "Which
   properties it covers".
3. **Hardware.** Use a LIN analyzer or oscilloscope and a known-good peer; never put two untested nodes on one bus. The ladder and the
   pass criteria are in [`PORT-AND-TEST-LADDER.md`](PORT-AND-TEST-LADDER.md). Bring-up checks, in order:
   1. read-back: the node's own break, sync and PID come back with no `LIN_READBACK_ERROR`;
   2. on the wire: a break of at least 13 bit times (about 677 us at 19200), sync `0x55`, correct PID parity, response and checksum;
   3. as responder against a known commander: answers, absent and partial responses, timeouts at several tick phases (expiry on tick n+1);
   4. sleep and wake: the go-to-sleep frame, idle supervision between 4 s and 10 s from the last transition, a pulse of 250 us wakes,
      one under 150 us does not, a header from sleep;
   5. errors: injected framing, overrun and noise give the right events and counters;
   6. soak: hours of traffic with the framing, overrun and read-back counters flat.

   Keep a record of each run (`tests/results/README.md` gives the format): board or simulator, tool versions, commit, pass or fail, raw log.

## 8. Pitfalls (each was a defect found once)

* Returning `LIN_SUCCESS` instead of 0 (rule 1).
* Expiring a timeout on tick n instead of n+1 (rule 6).
* Refusing `LIN_DRV_MasterSendHeader` while asleep, so a schedule started after a long park stalls (rule 8).
* Not reporting a received byte or an edge while idle, so a node falls asleep too early (rule 9).
* Reporting an event for an id the node does not own without the core's guard, or touching hardware after a failed init (rules 3, 10).
* Writing through the configuration pointer (rule 11).
* Leaving `lin_j2602_proto.c` out when J2602 is off (rule 12).
* Calling the core's API without a prototype on a compiler with implicit declarations (section 6).
* An interrupt priority that holds a byte off for longer than its 521 us.
* Reading a two-byte field that another context writes without a critical section.

The defect register [`reviews/DEFECTS.md`](reviews/DEFECTS.md) names the reproducer of each one under `tests/review/`.

## 9. Contributing a port

Put it under `ports/<name>/` with the same layout as the S12 ports (`README.md`, `DESIGN.md`, `INTEGRATION.md`, `MANIFEST.toml`,
`include/`, `src/`), its host tests under `tests/ports/<name>/`, and label what you proved: **tested** on silicon, **builds**, or
**host-simulated** only (`HARDWARE-MATRIX.md`). See `CONTRIBUTING.md`.
