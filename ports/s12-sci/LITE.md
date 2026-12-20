<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# The S12 SCI port's lite build: two commanders on an MC9S12G96 (the EVSE side)

How the S12 SCI port runs **two commander interfaces of the lite core** (`lite/`) on two SCIs of an MC9S12G96, over the shared byte engine of
[`../common/`](../common/) in direct-call form and the shared lite adapter: where the build lives, how one adapter that serves one SCI serves two, the instances and
the tick, where a target build takes its register addresses, and the RAM it needs against the budget of [`RAM-STRATEGY.md`](RAM-STRATEGY.md). The open-core build of
this port ([`DESIGN.md`](DESIGN.md)) is unchanged by it.

Tags: **[HOST]** shown by the host models; **[BUILD]** from a compile or link of the HC12 compiler; **[CALC]** arithmetic on such figures; **[INFERRED]** a reading.

## 1. What it is

| | |
|---|---|
| core | the lite core, two interfaces (LI0, LI1), each a commander (the engine keeps both roles, but this build's suite runs commanders only) |
| engine | `ports/common/engine/src/linp_engine.c` with `LINP_DIRECT_CALL` 1, `LINP_ROLE_SET` both, `LINP_ONE_INSTANCE` 0 (one block per SCI), `LINP_COUNTERS` 1 by default, `LINP_TRACE_DEPTH` 0 |
| seam | `ports/common/engine/src/linp_adapt_lite.c` with `LINP_LITE_INTERFACES` 2: one adapter for both interfaces (section 3) |
| hardware layer | this port's `include/linp_hal_s12sciv5.h` as it is (the S12SCIV5 registers, the sequences of `ports/common/hal/linp_sci_v5.h`, the critical section), plus `lite/include/linp_hal.h` (section 5) |
| part | MC9S12G96, bus 24 MHz (divisor 78, +0.16 %), named by the application (`LINP_BUS_HZ`, no default: section 10); the build refuses another part table |
| interfaces | SCI0 and SCI1 by default; any one, two or three of SCI0 to SCI2 (`LINP_SCIn_ENABLED`); the generator's `hardware` index is the SCI number |
| tick | TIM channel 0 (`LINP_TICK_TIM_CH`) as an output compare, 500 us |
| interrupt model | one level: the G96's interrupt module has no priority registers, and direct-call mode requires one level |

## 2. Where it lives, and what changes in `ports/s12-sci`

The build is a subdirectory, **`ports/s12-sci/lite/`**, with its own `include/`, `src/` and `MANIFEST.toml`, and its host suite is in `tests/ports/s12-sci/`
(`sci_lite_tests.py`, entry point `tests/test_port_s12_sci_lite.py`, portspec `tests/ports/s12-sci/portspec-lite.toml`). Why a subdirectory and not files beside the
open-core build's, and not a new port:

* **The open-core build must not change** (the port check's identity, levels 1 and 2): every file the open-core manifest vendors stays byte for byte, and the
  integrator build of this port compiles every file of `ports/s12-sci/src`, so a new source there would be a new unit of that build. Nothing in `include/`, `src/` or
  `MANIFEST.toml` of `ports/s12-sci` changes.
* **One manifest is one core.** The port check reads the core of a build from its manifest (`core = "open"` here), the interrupt routines from the manifest's
  directory, and the seam it checks from the core; the lite build needs a manifest that says `core = "lite"`.
* **It is the same port.** The lite build uses this port's hardware layer and part table unchanged: one SCI register model, one table of the G96's addresses, one
  register model for the host. A new port directory would have to copy them or name another port's directory on its include path (contract P4). The subdirectory's
  include path names only this port's directories: `ports/s12-sci/lite/include`, `ports/s12-sci/include`, `ports/common/engine/include`, `ports/common/hal`,
  `ports/common/engine/src`. Its `linp_hal.h` comes first, so the shared sources get the lite build's layer; it guards with the same `LINP_HAL_H`, so the open-core
  build's `linp_hal.h` is never read in a lite build.

What the lite build adds (all new files): `lite/include/linp_s12l_config.h` (the configuration), `lite/include/linp_hal.h` (the layer, section 5),
`lite/src/linp_engine_s12l.c`, `linp_data_s12l.c`, `linp_adapt_lite_s12l.c` (wrappers of the engine, its blocks and the lite adapter), `linp_hal_s12l.c` (the tick),
`linp_isr_s12l.c` (the interrupt routines). `README.md` and this file say that the build exists. Nothing in `ports/common/` changes.

## 3. Two interfaces on the shared adapter

The shared lite adapter (`ports/common/engine/src/linp_adapt_lite.c`) serves the lite core's two interfaces itself with `LINP_LITE_INTERFACES` 2, which
`lite/include/linp_s12l_config.h` sets (contract R9). This build compiles it once, through the wrapper `lite/src/linp_adapt_lite_s12l.c`, and adds nothing to it but the
start of the tick:

* `lite_port_init(ifc, hw, baud, role)` binds interface `ifc` to SCI `hw` if the build enables it; an SCI bound to the other interface, or an interface already bound
  to another SCI, is refused. The adapter's checks stand (rate 19200 bit/s, the divisor within 0.5 % for a commander, the role). Every accepted init calls
  `LINP_LITE_TICK_START()`, which the wrapper defines as the hardware layer's `linp_hal_tick_start(0U)` (it starts the tick unless it runs).
* Every other operation goes to the block of the interface's SCI; an interface no init bound is refused (lite seam rule 5).
* The engine's events (`linp_dc_deliver(p, ...)`) become the lite core's `lite_event` under the interface the block's SCI is bound to; a block no interface is bound to
  tells nothing.
* The tick routine calls `linp_adapt_lite_tick()`: each bound interface's activity event, then `lite_timeout_tick()` once, after every activity event (lite core spec,
  section 5).
* `lite_cs_enter`, `lite_cs_leave`: the hardware layer's critical section, once for the node.

**Costs.** RAM: two bytes (the adapter's `linp_lite_bound`, the SCI of each interface). Code: one adapter for every enabled SCI (section 9). **Rules kept:** an
operation never delivers an event from inside itself (the engine's rule, unchanged); the two interfaces' engines have no shared state (`linp_glob` exists only with
the trace, which is off); events and operations of one interface never reach the other's block (the host bench's two-bus scenarios, section 7).

## 4. Instances, interrupts, the tick

* **SCIs.** S12SCIV5 on the G96, three instances (SCI0 at 0x00C8, SCI1 at 0x00D0, SCI2 at 0x00E8; vectors 0xD6, 0xD4, 0xC2) [DESIGN.md 1.1, 1.2]. The EVSE side's build uses
  SCI0 and SCI1 by default (an application that keeps SCI1 for its own UART enables SCI2 instead).
* **Interrupt routines** (`lite/src/linp_isr_s12l.c`): `LINP_isr_sci0` to `LINP_isr_sci2` call `linp_engine_sci()` on their block, which delivers its events to the
  lite core before it returns; `LINP_isr_tick` acknowledges the timer (`linp_hal_tick_ack`) and calls `linp_adapt_lite_tick()`. They touch no register and no field
  themselves (contract L3), and none clears the I bit: the S12SINTV1 serves requests in vector order and never nests them, so the two SCIs' engines, the lite
  core's events, its timeout service and the application's scheduler tick never preempt one another. The vector table names the routines, or a project defines
  `LINP_VEC_*` (as for the open-core build, INTEGRATION.md section 3).
* **The break.** The commander's break is 13 bit times (SCISR2.BRK13) unless the build sets `LINP_BREAK_BITS` 14: the break sequence then sets SCICR1.M (the
  9-bit frame) before it toggles SBK, so the SCI sends a break character of 14 bit times, and every byte written to the transmitter clears M first, so the sync
  byte and everything after it are 8 data bits (`ports/common/hal/linp_sci_v5.h`). 13 is the standard's minimum, sent exactly: at 19 231 bit/s (divisor 78 at
  24 MHz) it is 675.8 us, 0.2 % short of 13 bit times at a nominal 19 200 bit/s. 14 gives one bit of margin (728 us) and lengthens the header by one bit, inside
  the header's limit. Any other value stops the build. The host suites run both lengths (the `...Break14` classes; five scenarios that pin the 13-bit break's
  times are left out of them or limited, each with its reason). [CALC]; both lengths were observed on a part (no published
  record). In a 14-bit build each byte written to the transmitter
  read-modify-writes SCICR1 with the alternate registers hidden, so the lite adapter runs the wake-up pulse, the one byte written from the main loop, with
  interrupts masked: a header sent from the tick's interrupt cannot fall inside it.
* **An init and the schedule.** The SCI's init (`lite_port_init`) also hides the alternate registers for a few writes and runs from the main loop unmasked, in
  either break length. Nothing else reaches the SCI in that time: `l_ifc_init` makes the interface UNINIT under the core's critical section before it calls
  the port's init, the scheduler tick sends nothing for an UNINIT interface, and INIT's first write turns the SCI's own interrupts off. A caller of
  `lite_port_init` other than the lite core keeps the same order: no header for that interface may overlap its init.
* **The tick.** The G96 has no PIT: TIM channel `LINP_TICK_TIM_CH` (default 0) is an output compare with its pin disconnected, advanced by `LINP_TCNT_PER_TICK`
  counts of TCNT (`LINP_BUS_HZ` / 2000 with TCNT at the bus clock: 12000 at 24 MHz; section 10) from its own last value at every interrupt, moved on by whole periods (at most five) when the interrupt ran a period late; the flag is cleared by a plain
  store of its bit. The same sequence as the open-core build's (`src/linp_hal_s12sci.c`), written in the derivative header's names (section 5). Every accepted
  init starts it unless it runs (its channel's interrupt is enabled), so no RAM flag is needed and a tick that a reset of the timer stopped starts again; a
  running tick keeps its phase. `TSCR1.TEN` and the prescaler are the application's.
* **Latency.** A response decision is taken inside the PID event in the SCI interrupt, so the response starts without leaving it, as in the S08PA port. A byte is
  521 us; the longest pass of one SCI's engine (with the core's decision and the copy of 8 bytes) delays the other SCI's byte by that much. Two commanders at 19.2
  kbit/s receive at most one byte per SCI per byte time; one pass shorter than a byte time loses nothing [INFERRED; the host models have no instruction time].

## 5. Register addresses in a target build: the project's derivative header

A target build (`LINP_TARGET_HOST` not defined) **includes the project's `derivative.h`**, which includes the toolchain's header of the part, used in place from the
toolchain's installation (never copied into this repository; the manifest lists it as toolchain-supplied). The project selects the part there. Every register the
build reaches is then named as that header names it:

* the base of SCI*n* (the engine's `p->base`, set at init) is the address of the header's `SCInBDH`; the engine's offsets from it are the S12SCIV5's, which are the
  same on every part of the family (DESIGN.md 1.2);
* the time stamp is the header's `TCNT`;
* the tick (`lite/src/linp_hal_s12l.c`) uses the header's `TIOS`, `TIE`, `TFLG1`, `OCPD` and `TC<n>`.

**A missing instance stops the build** with an `#error` that names it: `SCI2 is not on the part that derivative.h selects (its header has no SCI2BDH)`, likewise for
SCI0, SCI1, a TIM without the five registers, and a tick channel whose `TC<n>` the header lacks. The part's own name cannot be printed: the selection is the header.

**The port's own table** (`include/linp_part_g96.h`) stays for the host model, which has no header, and is checked against the target build's link map: every
one of the table's 16 register objects (SCI0 to SCI2 and the TIM) must be in the map at the table's address, every other SCI register object the map places
must sit at its SCI's base plus the S12SCIV5 offset the engine adds, and the map's object dependencies must show each SCI routine using only its own SCI's engine
block and the adapter's init reaching every enabled SCI's registers (a reading of the map that the build's record keeps). The map cannot show which SCI number gets which base (the adapter takes the number at run time), so the host suite
compiles this branch against a stand-in `derivative.h`, its register names variables, and checks each enabled SCI's base for every SCI set (`LiteTargetBases`). The check cannot be
made by the compiler: the HC12 compiler does not take the address of a register object that its part header places as a constant expression (C1096 on a
compile-time comparison), as the HCS08 compiler does not either [BUILD].

**A request for an instance the build does not serve** (`LINP_SCI3_ENABLED` to `LINP_SCI7_ENABLED`) stops the build too: on the part as missing from the
header (`SCI3 is not on the part that derivative.h selects (its header has no SCI3BDH)`), or, on a part that has it, as not served (the engine has blocks for SCI0
to SCI2); on the host as not served.

## 6. RAM against the budget

**The budget** is [`RAM-STRATEGY.md`](RAM-STRATEGY.md) section 2's: 962 bytes for the whole LIN stack in the example application (8192 bytes of RAM, 7230 of them
the application's, its 2048-byte stack included), before the application's own state for a second channel. The open core needs 1300 bytes there (338 short); the
target of this build is to fit with room for that second channel's state.

| item | per interface | for two | source |
|---|---:|---:|---|
| engine block `linp_sci<n>` (direct call, both roles, not one instance): frame state 8, latch 5, header id and sleep flag 2 and a pad 1, two response buffers 18, base, SCI and slot 4 | 38 | 76 | [HOST, the engine's size check] |
| the common counter set in the block (`LINP_COUNTERS` 1: frame totals and eight error counters) | 28 | 56 | [HOST]; 0 with `LINP_COUNTERS` 0 |
| the adapter's interface table (`linp_lite_bound`) | | 2 | [CALC] |
| `linp_glob` (the engine's trace) | | 0 | the trace is off |
| the lite core and the generated tables, two commanders of the example LDF: frame buffers 2 x 176, flags 18, core state 20 | | 390 | [BUILD, `docs/footprint.md` section 3] |
| **LIN in all** | | **524** | [CALC]; **468** without counters |
| **free of the 962** | | **+438** (45 %) | +494 without counters |

Against the open core's 1300 bytes this is 776 bytes less; the 438 bytes left are for the second channel's application state and any stack the two SCIs' interrupt
chain adds. **Not counted:** the stack (the chain SCI interrupt, engine, delivery, adapter, lite core, an operation, adapter, engine; the adapter's lookup of an interface's block adds a leaf call [INFERRED]; measured on a part, not here), and the application's second channel. **Code** (flash, not the budget's concern: the
G96 has 61 440 bytes of banked and 32 512 of near flash, RAM-STRATEGY.md section 2): the lite core and tables are 3346 bytes of code and 1242 of constants for two
commanders [BUILD, footprint.md]; the engine, its wrappers, the adapter and the tick come on top, measured by the target build.

## 7. Verification

* **Host** (`tests/ports/s12-sci/sci_lite_tests.py`, an MC9S12G96 register model at 24 MHz): the lite bench's pair program with its commander on the port (on SCI2 as
  the bench's fixture has it, on SCI0 and on SCI1) and its responder on the bench's model, every scenario, both first-header settings, engine latencies 0, 25 and
  100 us, the parameter sweeps; the dual-commander program with **both commanders on the port**, each on its own bus (SCI0 and SCI1, SCI1 and SCI0, SCI2 and SCI0):
  both interfaces scheduling at once, faults on one bus, different faults on each, one interface asleep; the same with the register model's TIM channel as the tick
  (the port's own tick routine) instead of the bench's timer; plain and with the sanitizers. In every run the test driver also checks the shared tick: each
  interface on the port that saw bus traffic got its activity events, and each tick ran the core's timeout service once, after them.
* **Contract**: `tools/check_port.py s12-sci --spec tests/ports/s12-sci/portspec-lite.toml` (manifest, layering, interrupt model, counters, seam link against the
  three generated configurations, the suite), and `tools/check_port.py s12-sci` for the open-core build.
* **Identity**: the open-core build of this port and the other three ports' builds compile to the same tokens, and their vendored trees are the same bytes.
* **Target**: a compile and link for the MC9S12G96 with the HC12 compiler, the toolchain's own G96 header in place, the port's vendored tree, the lite core and its
  generated configuration for two commanders; the map's RAM and code against section 6, the table-against-map check of section 5, and a build with an SCI the part
  lacks that stops at the `#error` (section 9).

## 8. What this build does not do

Two real lines on a part. Bench images of this build have run on an MC9S12G96, and one run has a published record:
[`tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/`](../../tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md), a 62-minute soak as the LIN commander
on a J3068 pilot wire with four (three captured) sleep-and-wake cycles, with the second interface in the SCI's loop mode; its verdict is FAIL on one line as written
(`ports/s12-sci/lite/INTEGRATION.md` section 4 lists what was observed). The build's status stays builds and host-simulated, not tested (`README.md`). Also not done: an XET256 lite build (the XET256 has the open-core build, and a lite build there would need the PIT tick in the derivative
header's names); the raised interrupt model (refused by direct-call mode and impossible on the G96); more than two interfaces (the lite core has two handles).

## 9. As built

**Host** [HOST]: every scenario of section 7 passes; the scenarios that do not apply to a commander on this port are `NOT_ON_A_PORT` of
`tests/ports/s12-sci/sci_lite_tests.py`, each with its reason (an auto-baud event; an init that fails because the model has no bus attached, run instead with an
SCI the port does not have; a header the model refuses on a dominant line). Three scenarios pin the commander's own bytes to the model's timing and run at the
latencies they hold at: `model_header_timing` and `rx_data_bytes_are_events` at 0 us (each byte the commander sends is written from the previous byte's
interrupt, so its header ends twice the latency late, and so does its checksum after the last data byte), `partial_timeout_upper_bound` at 0 and 25 us. In
`idle_window_cut_response` a second publisher of the frame answers 4 bit times after the PID, as the bench's scripted one does.

**Target** [BUILD]: CodeWarrior for S12(X) 5.2, the HC12 compiler with `-CpuHCS12 -Ms`, the toolchain's `mc9s12g96.h`, `mc9s12g96.c`, `start12.c` and
`ansis.lib` in place; the lite core and two commanders of the bench LDF (`tests/fixtures/bus.ldf`) on SCI0 and SCI1. 0 errors; no message from a file of the
port or of the shared sources (the lite core gives one warning, `lite_core.c` C2705, and eight informational C5907). The lite adapter's wrapper turns the compiler's C4001
("condition always false") off for its own unit: the shared adapter's role test, hardware refusal and edge poll are constants in this configuration, as the S08PA
wrapper does for C4000. Record: `tests/results/s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/`. From the map:

| | RAM | code | constants |
|---|---:|---:|---:|
| engine (`linp_engine_s12l.c`) | | 2014 | |
| engine blocks `linp_sci0`, `linp_sci1` (`LINP_COUNTERS` 1) | 132 | | |
| the lite adapter for both interfaces (`linp_adapt_lite_s12l.c`) | 2 | 655 | |
| the tick and the interrupt routines | | 70 + 21 | |
| **the port** | **134** | **2760** | |
| the lite core | 0 | 2363 | 8 |
| the tables of the bench LDF (frame buffers 2 x 26, flags 2 x 3, core state 2 x 10) | 78 | | 350 |

The port's RAM is section 6's 134 bytes; the core state is 10 bytes per commander, as `docs/footprint.md` has it. **With the example application's LDF**
(frame buffers 2 x 176, flags 18, core state 20: 390 bytes [BUILD, footprint.md]) **LIN needs 524 bytes of the 962: 438 free.** Code: the shared adapter
for two interfaces is 708 bytes less than the earlier build's two per-SCI copies of it and its seam layer (1363 bytes).

The map places SCI0, SCI1, SCI2, TCNT, TIOS, TIE, TFLG1, OCPD and TC0 to TC7 at the part table's addresses (16 of 16, none missing), the 18 other SCI
register objects at base plus offset, each SCI routine reaches only its own SCI's block, and the adapter's init the bases of the SCIs the build enables. A build with `LINP_SCI3_ENABLED=1` (on the build with the per-SCI copies; the hardware layer is unchanged since) stops
in every unit that includes the hardware layer with `SCI3 is not on the part that derivative.h selects (its header has no SCI3BDH)`.

**Not shown:** the image on a part, the stack depth, a build in the banked memory model, the example application's own LDF (it is the application's).

## 10. The bus clock and the baud tolerance

**No default.** `LINP_BUS_HZ` is the bus clock the application sets up (its oscillator, its PLL and the PLL's lock) before the interfaces' init; the build gives no
default and stops with an `#error` that names the constant when the application does not define it (`LiteBusClockNamed` in `tests/ports/s12-sci/sci_lite_tests.py`;
`tools/check_port.py` K4). A default that is not the board's clock would be a wrong baud rate that no build stops (`docs/PORT-CONTRACT.md` K4).

**24 MHz.** The build is written for a 24 MHz bus (`LINP_BUS_HZ` 24000000UL), for example the PLL locked to a 12 MHz crystal. The divisor is computed from
`LINP_BUS_HZ` (78 at 24 MHz), and so is the tick's count of TCNT per 500 us (`LINP_TCNT_PER_TICK`, section 4): `LINP_BUS_HZ` / 2000, which is 500 us with
TCNT at the bus clock (the timer's prescaler at 1, the application's `TSCR2.PR` 0). A bus clock that is not a whole number of counts per 500 us, or one whose
count does not fit 16 bits, stops the build; an application whose TCNT runs at another rate names `LINP_TCNT_PER_TICK` itself (its TCNT rate / 2000). The
part's limit is 25 MHz (`linp_part_g96.h`).

**Baud tolerance** against LP-2.1 (a commander within 0.5 % of 19 200 bit/s, a responder within 1.5 %), calculated, not measured:

| clock source | divisor's error | the clock's own error | worst case | how |
|---|---|---|---|---|
| PLL on a crystal or an external oscillator, 24 MHz bus | +0.16 % (divisor 78: 19 230.8 bit/s) | the crystal's tolerance, drift over temperature and ageing, from the application's crystal data sheet: for example a crystal held to 100 ppm (0.01 %) in all from -40 to +85 °C | +0.15 % to +0.17 % from -40 to +85 °C: inside both limits | calculated: the divisor from the SCI's baud formula (bus / (16 x 78)); the crystal figure is an example bound, the application states its own |
| the same, the limit | +0.16 % | at most 0.34 % in all for a commander (1.34 % for a responder) over the product's temperature range | 0.5 % (1.5 %) | calculated |
| the internal reference | | not stated | not claimed | the build does not claim LP-2.1 on the internal clock; an application that runs the PLL from it states its own figure over its temperature range |

The PLL's short-term jitter is not counted (it averages over the 1250 bus cycles of a bit; not measured here). The first run on a part measures the bit time on the
wire (`lite/INTEGRATION.md`, check 3).

