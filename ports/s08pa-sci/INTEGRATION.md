<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S08PA SCI port (lite core, one responder): integration guide

How to build this port into an application for an MC9S08PA16 (or a PA32 or PA60, which have the same SCI and MTIM0 addresses and vectors). The design is in
[`DESIGN.md`](DESIGN.md); the shared engine and the lite adapter are those of [`../common/`](../common/); the contract the port was checked against is
[`../../docs/PORT-CONTRACT.md`](../../docs/PORT-CONTRACT.md), version 1.

**Status.** The one status statement is the port's [`README.md`](README.md); section 6 says what each kind of evidence shows and what none has
shown yet. Tags: **[MEASURED-HOST]** (also **[HOST]**) shown by the host model (it is not the part), **[MEASURED-BUILD]** (also **[BUILD]**) measured in
a build with the HCS08 toolchain, **[MEASURED-PART]** measured on a part running a bench image that contains the port (section 6: three runs, records
`tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/`, `tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/` and `tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/`), **[RM]** the MC9S08PA16 Reference Manual, Rev. 3, **[INFERRED]** a reading to confirm on a part.

## 1. What you get

```
ports/s08pa-sci/include/      linp_s08pa_config.h  linp_hal.h  linp_board.h
ports/s08pa-sci/src/          linp_hal_s08pa.c  linp_isr_s08pa.c  linp_engine_s08pa.c  linp_adapt_lite_s08pa.c  linp_data_s08pa.c
ports/common/engine/include/  linp_config.h  linp_shared.h  linp_inst_dc.h  linp_proto.h  linp_engine.h     (shared)
ports/common/engine/src/      linp_engine.c  linp_adapt_lite.c  linp_data.c                             (shared, included by the wrappers)
```

* Compile the five files of `src/`; the three wrappers include the shared sources by base name. Do not compile the shared `.c` files on their own.
* **Include path, in this order: `ports/s08pa-sci/include`, `ports/common/engine/include`, `ports/common/engine/src`, and the lite core's `lite/include`.** No
  other port's directory is on it: each wrapper refuses a build whose `linp_hal.h` is another port's (`#error`).
* The lite core (`lite/src/`) and its generated configuration (`lite_cfg.c`) are the application's, as for every lite-core port. The responder's interface must
  name the same SCI as the port (`hardware = 1` for SCI1); `lite_port_init` refuses another, and any interface other than the first.

## 2. Configuration

Set these with `-D` (or in a header included before `linp_s08pa_config.h`):

| macro | value | meaning |
|---|---|---|
| `LINP_BUS_HZ` | the bus clock in Hz; **required** | the clock the application sets up before the LIN interface is initialised (out of reset, the FLL's 512 x the trimmed internal reference with `BDIV` 2: 8000000UL on a PA16 at 31.25 kHz, 8388608UL on a PA32/PA60 at 32.768 kHz; see "Clock" in section 3). The baud divisor and MTIM0's prescaler and modulo are constants of it, checked at compile time (19200 bit/s within 1.5 %, the tick within 0.5 %); at most 20 MHz |
| `LINP_S08PA_SCI` | 1 (default) or 0 | the SCI of the interface. Do not set `LINP_SCIn_ENABLED`: the port refuses it |
| `LINP_COUNTERS` | 0 (default), 1, 2 | the engine's counters: none, the common set (28 bytes more), the full block |
| `LINP_S08PA_CRYSTAL` | 0 (default) or 1 | the bus clock is from a crystal or resonator; only then may `LINP_CUT_FRAME` be `LINP_CUT_FE00` (`DESIGN.md` section 3.3) |
| `LINP_BOARD_HAS_PHY_HOOK` | 0 (default) or 1 | the board has a transceiver enable under software control: the port then calls `linp_board_lin_phy` (section 4) |

The engine's form is fixed by the port (`linp_s08pa_config.h`): the engine on the CPU, direct-call mode, the responder role only, one interface, no trace. With
these the engine's block is 22 bytes and is the port's only RAM (50 with `LINP_COUNTERS` 1); the lite adapter and the port keep no state of their own. [HOST]

## 3. Selecting the part and the SCI; vectors, start-up, clock

* **The part.** The project selects it in its `derivative.h`, which includes the toolchain's header of the part (`#include <MC9S08PA16.h>` for the PA16),
  used where the toolchain installs it, never copied. In a target build the port includes `derivative.h` and reaches every register by the name that
  header gives it (`SCI1_S1`, `MTIM0_SC`, `SCG_C3` and so on, the reference manual's names). An SCI, MTIM0 or a clock-gate register that the selected
  part does not have stops the build with an `#error` that names the instance (for example `LINP_S08PA_SCI 2: SCI2 is not on the part that derivative.h
  selects`). The port's own addresses (`DESIGN.md` section 2), which the host build uses on the model, are not compared with the header's at
  compile time: the header places each register as an object at its address, and the HC08 compiler does not take such an address as a constant.
  A build's link map lists those objects at their addresses; that is where they were compared (section 6).
* **The SCI.** `LINP_S08PA_SCI` (section 2): 0 or 1 on the PA16. 2 is refused on every part: a part without an SCI2 says so; a part with one is told
  that the port has no facts for it yet.

* **Vectors.** The application's vector table names the port's two routines: the receive vector of the SCI (`Vsci1rxd` at 0xFFC8 for SCI1, `Vsci0rxd` at 0xFFCE
  for SCI0) to `LINP_isr_sci1` or `LINP_isr_sci0`, and `Vmtim0` (0xFFD8) to `LINP_isr_mtim0` [RM table 4-1]. The routines are declared `interrupt`. The SCI's error
  and transmit vectors are not used: their enables stay 0.
* **Start-up.** The toolchain's start-up file and the part's header are used where the toolchain installs them (the manifest's `[[toolchain_supplied]]`); the port
  includes the part's header only through the project's `derivative.h`. The project also links, from the same installation, the part's device source
  (`lib/hc08c/device/src/mc9s08pa16.c`, the register objects) and the compiler's run-time library for `-Cs08`, the small memory model and no
  floating point (`lib/hc08c/lib/ansiis.lib`): the port calls three of its routines. Nothing of the port needs a copy-down beyond what the lite core's configuration needs (`lite/DESIGN.md` section 9).
* **Clock.** The application sets up the internal clock source and its trim, and waits for the FLL, before `l_ifc_init`. The port never writes the clock
  registers or the clock gates: it reads `SCG_C1` and `SCG_C3` at init and refuses (`lite_port_init` returns non-zero) when the gate of MTIM0 or of its SCI is off.
  With the trimmed internal clock the bit rate meets the responder's 1.5 % from 0 to 70 °C at a fixed supply voltage only (`DESIGN.md` section 3.1).
  **The bus clock depends on the part's reference.** FLL engaged internal gives 512 x the trimmed internal reference / `BDIV`. The PA16 data sheet gives
  31.25 kHz: 16000000UL at `BDIV` 1. The PA32/PA60 data sheet's table gives 32.768 kHz (its revision history says 31.25 kHz, so measure the clock on the
  part before a build ships): 16777216UL at `BDIV` 1, where 16000000UL would be 4.86 % off and fail LP-2.1. At 16777216UL the divisor is 55, -0.70 %, and
  with the clock's 1 % that is up to 1.70 %, outside LP-2.1's 1.5 %; at 8388608UL (out of reset) the divisor is 27, +1.14 %, up to 2.14 %. So no
  internal-clock build of a PA32/PA60 at 32.768 kHz meets LP-2.1; trimming the reference to 31.25 kHz (below) gives 16000000UL and 0.16 %. A reference
  trimmed to 32.4 kHz gives 16588800UL at `BDIV` 1, 864 x 19 200: the divisor is 54 and exact, and only the clock's own error remains.
  **A stored trim.** The part never loads a trim stored at 0xFF6E/0xFF6F. The application copies it (`NV_ICSTRM` into `ICS_C3`, `NV_FTRIM`'s bit 0 into
  `ICS_C4[SCFTRIM]`) before the FLL wait, and only when it was made for the reference `LINP_BUS_HZ` assumes: a programmer may trim to another frequency in
  the trim range, and some tools keep a temporary value there (RM 8.2.1.3). The port's host cases run at 8, 16 and 20 MHz, at
  8388608UL and 16777216UL (the PA32/PA60 at 32.768 kHz) and at 16588800UL (a reference trimmed to 32.4 kHz).

## 4. The board hook

The application implements `linp_board_lin_pins(unsigned slot)` (`include/linp_board.h`): the port calls it at every init of the interface (slot 0), before the
SCI is touched. It routes the SCI's TxD and RxD to the pins the board wires to the LIN-CP transceiver and sets up those pins; a board with nothing to route
defines it empty. A transceiver whose RxD output is open-drain needs a pull-up: on the board, or the part's own pull-up on the RxD pin, turned on here (the
port's `PTxPE` bit). The port never sets it. Reserve the application's own deepest stack use plus 148 bytes for the port's routines (`DESIGN.md` section 8.1). An inverting path, if a board has one, is set here too (`TXINV`, `RXINV`): the port keeps both bits as the hook leaves them.

`linp_board_lin_phy(unsigned slot, unsigned on)` is called only when `LINP_BOARD_HAS_PHY_HOOK` is 1: on = 1 at the end of the init sequence, on = 0 when the
interface is switched off. A transceiver whose enable is tied high needs neither the definition nor the macro.

## 5. One interrupt level

The SCI's routine (the engine, the lite core's events and its decision), MTIM0's routine (the activity event and the core's timeout service) and the lite core's
critical sections (`lite_cs_enter`: the CCR saved and `SEI`; `lite_cs_leave`: `CLI` only if the saved I bit was clear) run at the HCS08's one level. Neither
routine clears the I bit, and an application routine must not either while the LIN interface is up. The receive routine must start within about one character
time (521 µs) of `RDRF` or a byte is lost, which the port reports (`LITE_EV_RX_OVERRUN`); the application's longest routine plus the port's longest pass must stay
below that (`DESIGN.md` section 5). The port's longest pass is measured on a part, not here. The tick routine's pass (MTIM0's routine: the acknowledge, the edge poll and the core's timeout service) delays a byte the same way; the bench images timed it on the part at 107.2 µs at most (2026-12-11) and 82.0 µs at most (2026-12-12) (section 6).

MTIM0 is the port's: the port sets it up at the interface's init and its routine drives the lite core's timeout service, for the whole core. An application tick
belongs on another timer.

## 6. What the host, the build and the part show, and what they do not

[MEASURED-HOST] `tests/ports/s08pa-sci/`: every scenario of the lite bench with the responder on this port over the model's SCI1 and MTIM0, at 0, 25 and 100 µs of
interrupt latency, plain and with the sanitizers; and the port's own cases on the model's bit-level line at 8, 16 and 20 MHz, at 8.388608 and 16.777216 MHz (divisor
errors +1.14 % and -0.70 % against the other node's 19 200 bit/s) and at 16.5888 MHz (divisor 54, exact), on SCI0 and SCI1, with and without the common counter set. The model takes the conservative reading of each open point of the manual (`DESIGN.md` section 10).

[MEASURED-BUILD] The port, the lite core and a one-responder configuration (SCI1) compile with the HC08 compiler of CodeWarrior for Microcontrollers V6.3
(`-Cs08`) and the installation's MC9S08PA16 header, and link with SmartLinker V-5.0.37, the toolchain's start-up, device source and `ansiis.lib`, for
the MC9S08PA16 memory map, with no message from a port file (record: [`tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/`](../../tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/RECORD.md)); the
image's vectors, read back from it, name the routines of the manifest's `[[isr]]`. The adapter's wrapper (`linp_adapt_lite_s08pa.c`) turns the compiler's information C4000 (condition always true) off for its own unit: the shared adapter's role test is a constant in a responder-only build. The port's code is 2957 bytes (the engine 2398, the lite adapter 438, the hardware layer 103, the routines 18) and its RAM
is 22 bytes; `DESIGN.md` section 8 has the whole budget. In the link map the 19 register objects of SCI0, SCI1, MTIM0, `SCG_C1` and `SCG_C3` sit at
the addresses of the port's own table. With `LINP_S08PA_SCI` 2 every port unit stops with the `#error` of section 3.

[MEASURED-PART] Three runs on a part. The first is one bench run of a bench image that contains this port (the port's sources, the lite core and a one-responder configuration on SCI1,
with the common counter set and a serial console, built for `LINP_BUS_HZ` 16588800UL, divisor 54) on a LIN-CP evaluation board whose part reads the
PA32/PA60 class's device id and whose stored trim sets the internal reference to 32.4 kHz (the image copies it, section 3: 512 x 32.4 kHz = 16 588 800 Hz
= 864 x 19 200 at `BDIV` 1, so 16 588 800 / (16 x 54) = 19 200.0 bit/s before the clock's own error), answering the board's own commander in place, at room temperature: five power-ups, the commander's schedule only. In it the
port answered all 115 headers of its published frame with a complete response and a good enhanced checksum; its bit rate was **19 217.7 bit/s**, **−0.064 %**
against the commander's 19 229.9 (LP-2.1 allows 1.5 %); the response space had a median of 7.27 bit times (largest 8.90), the space between response
bytes a median of 2.00 bit times (1.97 to 3.03), and the whole frame 147.75 bit times (146.98 to 149.00) against the 173.6 allowed; the echo compare
counted 0 read-back errors, and the checksum, framing, overrun, sync and short-response counters stayed 0; the console reported 182 to 196 bytes of stack
used; the line read about 1.1 V dominant and 9.3 V recessive. That run's record is [`tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/`](../../tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md).

[MEASURED-PART] The second and third runs, on 2026-12-11 and 2026-12-12, put a bench image of this port (one responder on SCI1, with a counter block
and a serial console) on a LIN-CP board with a PA32-class part, as a J3068 EV under an EVSE controller with its own firmware, a commander that is not ours,
at room temperature. In the first of them the board negotiated version 2, completed Init and held Op for an hour, answering every header with every
error counter of the port at 0, then ran three sleep-and-wake cycles, on a part started from the debugger; its record's verdict is FAIL on one line as written,
torn counter reads by the bench's own reader, and its interrupt-time line is not judged ([`tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/`](../../tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/RECORD.md)).
The second repeats it with four changes, among them a start by a power cycle and the idle-sleep line: the 10-minute scenario set, the three
sleep-and-wake cycles and the idle sleep pass, and the wake-up pulse on the wire was not captured in that boot. Its record's verdict is FAIL on one line
as written: the SCI1 receive routine's longest run from the first Op was 294.5 µs against a line of half a byte time (250 µs), and its cause is open
([`tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/`](../../tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md)).
The port's status in `README.md` says "run on a part three times" and rests on these three records, and on nothing more.

Each point the host cannot show, and each reading of `DESIGN.md` section 10, against the bench rung that settles it. Rung 2 is the port's image on the part,
answering a commander that is not ours in place (the three runs above are its scenarios so far); rung 3 is both nodes ours on one bus, with a soak of 1 to 10 hours.
**NOT RUN** means no run has shown it yet.

| point | what settles it | state |
|---|---|---|
| instruction time: the response space and the spaces between response bytes on the part | rung 2, the response timing of a published frame | [MEASURED-PART] median 7.27 and 2.00 bit times, the frame 147.75 bit times (the first run above); the commander's schedule only |
| instruction time: the port's longest pass (section 5's budget against one character time) | rung 2 with a timing pin, or a cycle count of the image | **NOT RUN** against section 5's budget; [MEASURED-PART] the bench images timed the SCI1 receive routine on the part: 294.5 µs at most, FAIL as written against the 2026-12-12 record's line of half a byte time (250 µs), its cause open |
| instruction time: the tick routine's pass (MTIM0's routine with `lite_timeout_tick()`, against the same character time) | rung 2 with a timing pin, or a cycle count of the image | **NOT RUN** against section 5's budget; [MEASURED-PART] the bench images timed the tick routine on the part: 107.2 µs at most (2026-12-11), 82.0 µs at most (2026-12-12) |
| stack depth | rung 2, the stack read back from the part | [MEASURED-PART] 182 to 196 bytes in the bench image, with its console (the first run above); at most 290 bytes in the 2026-12-11 and 2026-12-12 bench images; the reservation of section 4 is not yet re-derived from it |
| the image running on a part | rung 2 | [MEASURED-PART] the bench images of the three runs above; the image of this tree, and a field build without counters or console, have not run |
| a build on SCI0 | a target build with `LINP_S08PA_SCI` 0, then rung 2 on SCI0 | **NOT RUN** (the host cases run on SCI0) |
| analog behaviour of the line: levels | rung 2, the line's levels | [MEASURED-PART] about 1.1 V dominant, 9.3 V recessive (the first run above); 1.14 V and 9.35 V under the EVSE controller (2026-12-11 and 2026-12-12) |
| analog behaviour of the line: edge times, the transceiver's dominant timeout | rung 2 with the scope's edge measurement | **NOT RUN** |
| the bit rate over the board's temperature range | rung 2 or 3 in a chamber | **NOT RUN** (room temperature only; `DESIGN.md` section 3.1) |
| the wake-up pulse, sleep and wake, a break that meets the pulse (LP-8.5, LP-8.9) | rung 3, both nodes ours | **NOT RUN** at rung 3; [MEASURED-PART] at rung 2, under the EVSE controller, three sleep-and-wake cycles in each of the 2026-12-11 run (its part started from the debugger; one wake-up pulse captured, 412.4 µs) and the 2026-12-12 run (its part started by a power cycle; the pulse on the wire not captured) |
| the tick (500 µs) and the core's timeouts on the part | rung 3, a header with no response and a response cut short | **NOT RUN** |
| an hour of traffic with every error counter at 0 | rung 3, the soak | **NOT RUN** at rung 3; [MEASURED-PART] at rung 2, an hour in Op under the EVSE controller with every error counter of the port at 0, in the 2026-12-11 run and the 2026-12-12 run (both records FAIL as written on another line) |
| A1: `LBKDE` set during a low already on the line | rung 2's self-loop on an isolated rig (a cut frame, the pulse meeting a break at d = 0) | **NOT RUN** |
| A2: no `0x00` with `FE` for the rest of a break once `LBKDE` is cleared | rung 2's self-loop (a break with the detector cleared at d = 0, 4 and 8.5 bit times) | **NOT RUN** |
| A3: `LBKDIF` at 10 bit times with `LBKDE` 0 | rung 2's self-loop (a `0x00` data byte in the frame window) | **NOT RUN** (the port does not depend on it: section 3.7 of the design) |
| A4: a character lost while `FE` is still set | rung 2's self-loop (a cut frame) | **NOT RUN** (a count only) |
| A5: a data write without the `SCIx_S1` read first is not sent | not tested on purpose: the port always reads `SCIx_S1` first; every response of the first run above was sent | **NOT RUN** |
| A6: the order of a preamble, a break and a byte queued together | not tested: the port never queues two | **NOT RUN** |
| A7: the edge search after a stop bit read 0 with `LBKDE` 1 | rung 2's self-loop (a break that starts in the pulse's stop bit, d = 9) | **NOT RUN** |

## 7. The first ten bring-up checks, with the numbers to expect

For the first run of an image of this port on a part, in this order; each check names what to read and what passes. The numbers in brackets are the
run of section 6 [MEASURED-PART], at `LINP_BUS_HZ` 16588800UL on a bus of about 16.604 MHz; the expected values are [INFERRED] from the build and the
design unless tagged.

1. **The image is the one built.** Read the reset vector (0xFFFE) and the two vectors of the port back from the part: the SCI's receive vector
   and MTIM0's must hold the addresses the link map gives the port's two routines (section 3 names them); the device id
   register reads 0x042 on a PA16 and 0x040 on a PA32 or PA60. [the run: the image verified after programming, 0xFFFE read back as built, id 0x040]
2. **The clock is the one `LINP_BUS_HZ` names.** If the application copies a stored trim (section 3), read `ICS_C3` and `ICS_C4` after the copy; the bus
   clock must be within 0.5 % of `LINP_BUS_HZ`, since the divisor's own error comes on top. [the run: the stored trim copied as expected, the bus 0.09 %
   above 16588800]
3. **Every header is taken.** The headers the port counts equal the headers on the line, with 0 sync errors. [the run: 93 headers per power-up, 0 sync
   errors; the commander's break 12.98 bit times]
4. **Every published frame is answered.** Each header of a frame the node publishes gets a complete response with a good enhanced checksum. [the run:
   115 of 115]
5. **Every subscribed frame is received.** The frames received grow by one per schedule entry, with no checksum error. [the run's commander sent the
   board's published frame only: received and sent counts both 23 per power-up]
6. **The bit rate.** The response's bit rate from same-polarity edge pairs, against the commander's sync rate: within 1.5 % (LP-2.1). Expected
   `LINP_BUS_HZ` / (16 × divisor) on the measured bus: 19 220 bit/s at 16588800UL. [19 217.7 bit/s, −0.064 %]
7. **The response timing.** Response space at most about 9 bit times with the port's send path (median about 7.3), the space between response bytes
   about 2 bit times, and a frame of 8 data bytes within 173.6 bit times (1.4 × nominal). [median 7.27, largest 8.90; 2.00; 147.75]
8. **No read-back error.** The echo compare's error count (the engine's `bit` counter in a bench build) stays 0 with no other node driving the line;
   checksum, framing, overrun and short-response counts stay 0. [0 in every power-up]
9. **The stack.** The stack used, read back from a filled pattern, is within the reservation of section 4 (the application's deepest use plus 148
   bytes). [182 to 196 bytes for the bench image as a whole, console included]
10. **The line.** Dominant below 0.2 × the supply and recessive above 0.8 × the supply at the transceiver's bus pin (LIN 2.2A's receiver thresholds,
    read with the supply the board gives). [about 1.1 V and 9.3 V]
