<!--
SPDX-License-Identifier: BSD-3-Clause
Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware
-->
# S12 SCI port, lite build (two lite-core commanders on an MC9S12G96): integration guide

The design is [`../LITE.md`](../LITE.md); the open-core build's guide is [`../INTEGRATION.md`](../INTEGRATION.md). This guide says how an application builds the
lite build, what to check first on a part, with the numbers to expect, and what the host cannot show.

**Tags.** `[MEASURED-HOST]` measured by the host suite (`tests/test_port_s12_sci_lite.py`, the register model of `tests/ports/s12-sci/sim/` at 24 MHz).
`[MEASURED-BUILD]` measured on a target build with the HC12 compiler (the record named in section 2). `[CALC]` arithmetic from the manuals and the
configuration. `[INFERRED]` expected, not measured: a run on a part confirms or corrects it. `[PART, no published record]` observed on an MC9S12G96 running a bench
image of this build (two commanders, SCI0 on a LIN line and SCI2 in loop mode, 24 MHz bus); no record of that run is published, so these rows give no
figures and cannot be checked from this repository.

## 1. Building with it

* **Files.** The manifest's `[[files]]` (`MANIFEST.toml`): the build's two headers, the S12 SCI port's hardware layer and G96 part table, the shared engine's headers,
  the S12SCIV5 register sequences, the build's five sources and the three shared sources they include. The lite core (`lite/`) and its generated configuration
  are the application's. The toolchain's `mc9s12g96.h` (through the project's `derivative.h`) and `Start12.c` are used in place.
* **Include path, in this order:** `port/include` holding the lite build's `linp_hal.h` before the open-core build's (the build stops with an `#error` that
  names the order otherwise), then the lite core's `include` and the generated configuration.
* **Defines** (compiler `-D`): `LINP_PART_G96=1`; **`LINP_BUS_HZ`, the bus clock the application sets up** (no default: the build stops with an `#error`
  that names it, [`../LITE.md`](../LITE.md) section 10); `LINP_SCI0_ENABLED` to `LINP_SCI2_ENABLED` (default SCI0 and SCI1); optionally `LINP_TICK_TIM_CH`
  (default 0), `LINP_COUNTERS` (default 1), `LINP_BREAK_BITS` (the commander's break: 13 bit times, the default, or 14: [`../LITE.md`](../LITE.md)
  section 4) and `LINP_TCNT_PER_TICK` (the tick's TCNT counts per 500 us: by default `LINP_BUS_HZ` / 2000, TCNT at the bus clock; named only when TCNT runs
  at another rate).
* **Compiler.** CodeWarrior for S12(X) 5.2, the HC12 compiler, `-CpuHCS12 -Ms -Dinline= -DLINP_PART_G96=1 -DLINP_BUS_HZ=24000000UL` [MEASURED-BUILD]. The
  small memory model only: a banked build was never made (section 4).
* **Vectors.** The four `[[isr]]` of the manifest: `Vsci0` -> `LINP_isr_sci0`, `Vsci1` -> `LINP_isr_sci1`, `Vsci2` -> `LINP_isr_sci2` (each only when its SCI is
  enabled), `Vtimch0` -> `LINP_isr_tick` (the TIM channel of `LINP_TICK_TIM_CH`). The routines sit in the non-banked segment. A project that fills its vector
  table by `interrupt` numbers defines `LINP_VEC_SCI0` .. `LINP_VEC_TICK`.
* **Clock, the application's.** Before the interfaces' init the application has the bus at `LINP_BUS_HZ` and the timer running: for the build as written, a
  **24 MHz bus** (for example the PLL at 48 MHz locked to a 12 MHz crystal, the bus half of it, the lock awaited), **`TSCR1.TEN` 1 and `TSCR2.PR` 0** (TCNT at
  the bus clock: the tick's `LINP_BUS_HZ` / 2000 counts, 12000 at 24 MHz, are 500 us). The port writes no clock register and waits for no lock (contract K2).
* **Init.** `lite_port_init(ifc, hw, 19200, role)` for interface 0 and 1, `hw` the SCI number. It refuses an interface other than 0 or 1, an SCI the build
  does not enable, an SCI the other interface holds, an interface bound to another SCI, a rate other than 19200 and a bus clock without a divisor within 0.5 %
  (commander). The first accepted init starts the tick. An init runs from the main loop with interrupts enabled and hides the SCI's alternate registers for a
  few writes; `l_ifc_init` stops the interface's schedule first (UNINIT under the critical section), so no header overlaps it. Code that calls `lite_port_init`
  itself keeps that order ([`../LITE.md`](../LITE.md) section 4).

## 2. As built

[MEASURED-HOST] Every scenario of [`../LITE.md`](../LITE.md) section 7, plain and sanitized, at engine latencies 0, 25 and 100 us; the clock rules
(`LiteBusClockNamed`). [MEASURED-BUILD] The target build's record (`tests/results/s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/`): RAM and code of the
port, the register addresses against the part table, the four vectors read back from the image against the manifest's `[[isr]]`, the image's sha256.

## 3. The first ten bring-up checks

The lite build has no diagnostic call: the engine's blocks `linp_sci0` .. `linp_sci2` (in the map) hold the common counter set (`LINP_COUNTERS` 1: `brk`,
`rx_ok`, `tx_ok`, `fe`, `ovr`, `nf`, `csum`, `rdbk`, `hdr`, `shrt`, `wake`) and the mode; read them with the debugger's memory view or over BDM without
halting. A scope or a LIN bus monitor on each line does the rest. A BDM halt of more than a moment trips the COP if the application runs it: read, don't halt.

| # | Check | Expect | If not |
|---|---|---|---|
| 1 | **Image and vectors** | the map holds `linp_sci0`, `linp_sci1` (66 bytes each, near RAM) and the adapter's 2 bytes: **134 bytes** of RAM, **2760 bytes** of code for the port [MEASURED-BUILD]; the vector table's `Vsci0` (0xFFD6), `Vsci1` (0xFFD4), `Vsci2` (0xFFC2) and `Vtimch0` (0xFFEE) hold the routines' addresses [MEASURED-BUILD, section 2] | a vector holds the default handler: the project's vector table or `LINP_VEC_*` |
| 2 | **Init** | `lite_port_init` returns 0 for interface 0 on SCI0 and interface 1 on the second SCI; a third interface, SCI3, or interface 0 again on interface 1's SCI returns non-zero [MEASURED-HOST]; the tick channel's interrupt enable is set after the first accepted init [MEASURED-HOST] | non-zero for a good call: the SCI is not enabled in the build, or `LINP_BUS_HZ` gives no divisor (it is checked at build time, so this is the build's configuration) |
| 3 | **Bit time on the wire** | **52.00 us** a bit (19 230.8 bit/s, divisor 78 at 24 MHz, +0.16 %) [CALC]; a commander's break of 13 bits **676 us** [CALC]; with `LINP_BREAK_BITS` 14, **728 us** [CALC]; both lengths observed [PART, no published record]; within 0.5 % (51.74 to 52.26 us) for a commander [CALC] | 104 us or 26 us: the bus is 12 or 48 MHz, not 24 (the PLL is not set up or not locked, or `LINP_BUS_HZ` is not the clock); off by a few %: the crystal or the PLL's settings |
| 4 | **The 500 us tick** | the tick channel interrupts **2000 times a second**; `TC0` advances 12000 counts per interrupt [MEASURED-HOST, the model]; a schedule slot configured as 10 ms puts its breaks 10.0 ms apart, within one tick (0.5 ms) [INFERRED] | no tick: `TSCR1.TEN` 0 or the vector; a tick of 1 ms or 250 us: `TSCR2.PR` is not 0, or TCNT is not at 24 MHz |
| 5 | **First header** | break (676 us), delimiter, sync 0x55, PID; `brk` +1 for each header sent; `hdr` 0 [MEASURED-HOST] | no break: the SCI's TXD route or the transceiver's enable (the application's pins) |
| 6 | **Frames and checksums** | a bus monitor's decode equals the generator's frame table; `csum` 0; classic checksum for 0x3C and 0x7D, enhanced otherwise; `rx_ok + tx_ok` counts the frames that had a response [MEASURED-HOST] | `csum` moving: the LDF's checksum model against the peer's |
| 7 | **Two buses at once** | each interface schedules its own bus; each SCI's block counts only its own bus's frames; no event of one interface reaches the other [MEASURED-HOST: the two-commander classes] | counts on the wrong block: the SCI numbers given to `lite_port_init` against the generator's `hardware` index |
| 8 | **Response and the other SCI** | the response space a responder leaves is the peer's; the commander's own header ends about twice the interrupt latency late [MEASURED-HOST: 50 us at 25 us latency]; **`ovr` 0 on both SCIs** while both buses run [INFERRED: one engine pass is shorter than a byte, 521 us] | `ovr` moving on one SCI: an interrupt of the application or the other SCI's pass held it off longer than a byte |
| 9 | **Sleep and wake** | after the go-to-sleep frame (0x3C, first data byte 0) the interface reports sleep; a wake-up pulse of 250 us to 5 ms from the peer, or the commander's own wake, gives `wake` +1 and the next header is sent [MEASURED-HOST] | never wakes: the SCI's receiver is not enabled in sleep (the engine's mode) |
| 10 | **Soak** | over an hour of both schedules: `fe`, `ovr`, `nf`, `csum`, `rdbk`, `hdr`, `shrt` all **0**; `brk` equals the headers scheduled, to within the frame in progress [INFERRED] | any non-zero counter: the moment it moved, against the scope |

## 4. What the host cannot show

Each row names the scenario that shows it (a bring-up check of section 3, or a host scenario) or NOT RUN. Rows 1, 2, 3, 7 and 10 were observed on a part in
a bench image of this build; no record of that run is published (the tag `[PART, no published record]` at the top). A later run of a bench image of this build
has a published record: [`tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/`](../../../tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md), a 62-minute
soak as the LIN commander on a J3068 pilot wire with the second interface in the SCI's loop mode and four (three captured) sleep-and-wake cycles; its verdict is FAIL
on one line as written. It gives figures for rows 1, 2, 3 (the 14-bit break, the delimiter and the bit rate), 7 and 10 (the stack over the soak). The rest has not
run on a part.

| # | Not shown by the host | Shown by | State |
|---|---|---|---|
| 1 | The image running on a part: start-up, the vectors reached, the routines entered | check 1 (vectors read back from the image), check 2 | the image started and served both SCIs and the tick [PART, no published record]; vectors read back from the image [MEASURED-BUILD] |
| 2 | The bus clock really 24 MHz (the application's PLL and its lock) | check 3, check 4 | the tick and the PLL's lock observed [PART, no published record] |
| 3 | The SCI's real timing: bit time, break length, inter-byte space | check 3, check 5 | the bit time, the 13-bit break and its delimiter, and with `LINP_BREAK_BITS` 14 the 14-bit break, observed [PART, no published record]; inter-byte space NOT RUN |
| 4 | The break detector's threshold on a real line (10 bit times and up) | check 5; host `break_length` [MEASURED-HOST] | NOT RUN on a part |
| 5 | The TIM's behaviour when `TSCR1.TEN` or the prescaler is not what the application is said to leave | check 4 | NOT RUN |
| 6 | Instruction time: interrupt latency, an engine pass, the delay one SCI's pass gives the other's byte | check 8 | NOT RUN |
| 7 | Two buses scheduling at once on a part | check 7 | both interfaces scheduling at once, one on a LIN line and one in the SCI's loop mode [PART, no published record]; two real lines NOT RUN |
| 8 | The sampling of a wake-up pulse on a real line | check 9; host `wake_pulse_thresholds` [MEASURED-HOST] | NOT RUN on a part |
| 9 | A read-back error against a real transceiver (a bit error on the line) | check 10 (`rdbk`); host read-back scenarios [MEASURED-HOST] | NOT RUN on a part |
| 10 | The stack depth (one level: nothing nests) | a stack paint | a stack paint in a run of the bench image [PART, no published record]; over a 62-minute soak, 160 of 512 bytes at most (the 2026-12-11 record above) |
| 11 | A build in the banked memory model | none planned | NOT RUN |
| 12 | The tick-merge detector's 1.36 ms limit | none planned | NOT RUN |
| 13 | The application's own LDF (frame buffers, schedules) | check 6 with that LDF | NOT RUN (the application's) |
| 14 | The baud tolerance over temperature ([`../LITE.md`](../LITE.md) section 10) | check 3 at the range's ends | NOT RUN (calculated only) |
