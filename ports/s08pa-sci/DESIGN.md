<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S08PA SCI port (lite core, one responder): design

**Status:** as the port's [`README.md`](README.md) states it, with a record for each word. The port is built on the shared port skeleton (`ports/common`: the byte engine in direct-call, responder-only, one-instance form and
the lite adapter) and runs against the register-level model of the part's SCI and tick timer (`tests/ports/s08pa-sci/`): every lite bench scenario with the
responder on the port, and the port's own cases on the model's bit-level line. Section 6 says what was built against each item of this design; section 8 has the
RAM as built. Status words as in [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md).

**Sources.** MC9S08PA16 Reference Manual, Rev. 3, 04/2020 ("RM"): chapter 4 (memory map), 6.6 (device id), 8 (clocks, gating), 13 (MTIM), 15 (SCI); the MC9S08PA16
data sheet (bus clock, internal clock accuracy); the MC9S08PA60 Reference Manual (for the PA32 and PA60, where a bench unit may come from) for the device id and the
addresses this design relies on. The profile is `spec/lincp-profile.md` (LP-*), the core and its seam `spec/lite-core.md` and `lite/DESIGN.md`.
Tags: **[RM]** read in the manual; **[CALC]** arithmetic on figures named next to it; **[MEASURED]** a build figure published in
`lite/DESIGN.md` section 9; **[BUILD]** a figure of this port's own link for the PA16 map; **[A*n*]** a reading of the RM that only a part can settle (section 10).

## 1. What the port is

* **One LIN-CP responder interface** of the lite core (`lite/`), in **direct-call mode**: the byte engine runs in the SCI's receive interrupt and hands each event to
  `lite_event()` at once; the core's decision for a header (`send`, `receive` or `ignore`) is made inside that call, before the next byte can arrive. There are no command
  or event rings, no hand-off interrupt and no replayed ticks. No commander, no second interface.
* **Built and budgeted for the MC9S08PA16 memory map**: 2048 bytes of RAM, 16 384 bytes of flash at 0xC000 to 0xFFFF. Code built for that map runs unchanged on the
  PA32 and PA60, which have the same SCI0, SCI1 and MTIM0 addresses and vectors (MC9S08PA60 RM, tables 4-1 and 4-4) and more memory; so a bench rung may run the
  PA16 image on a PA32-class part. **The record of any run names the part by its device id** (`SYS_SDIDH`/`SYS_SDIDL`: 0x042 on the PA16, 0x040 on the PA32 and PA60;
  the upper bits of `SYS_SDIDH` are reserved), and the PA16 fit is shown from the link map, never from the part that ran.
* **The physical layer is a LIN-CP transceiver** on the SCI's TxD and RxD at logic level (section 7): a separate LIN-CP transceiver board, or the transceiver of a
  LIN-CP evaluation board that carries the part. A standard LIN transceiver on the node's board is not used.
* **What the port provides** is the lite seam (`lite_port_*`, the two entry points it calls, the critical-section pair), the two interrupt routines (SCI receive,
  MTIM0 overflow) and a board hook for the transceiver's enable. The application provides the vector table entries (the toolchain's derivative header names them)
  and the start-up code.

## 2. The part, as the port uses it

Every row is typed from the RM; the rows that name a model constant are compared with `tests/ports/s08pa-sci/sim/s08pa_model.h` by
`tests/ports/s08pa-sci/s08_model_tests.py` (`test_the_register_facts_of_the_design_are_the_models`), so the design and the model cannot drift apart.

| fact | model constant | value | RM |
|---|---|---|---|
| first byte of RAM | `S08M_RAM_FIRST` | `0x0040` | 4.1, figure 4-1 |
| last byte of RAM (2048 bytes) | `S08M_RAM_LAST` | `0x083F` | 4.1 |
| last byte of the direct page (192 bytes of RAM in it) | `S08M_DIRECT_PAGE_LAST` | `0x00FF` | 4.3 |
| first byte of flash (16 384 bytes) | `S08M_FLASH_FIRST` | `0xC000` | 4.1 |
| first reserved flash byte (trim, back-door key, protection) | `S08M_NV_FIRST` | `0xFF6E` | table 4-5 |
| last reserved flash byte | `S08M_NV_LAST` | `0xFF7F` | table 4-5 |
| first vector | `S08M_VECTORS_FIRST` | `0xFFB0` | table 4-1 |
| SCI0 receive vector (`Vsci0rxd`) | `S08M_VEC_SCI0_RX` | `0xFFCE` | table 4-1 |
| SCI0 error vector (`Vsci0err`) | `S08M_VEC_SCI0_ERR` | `0xFFD0` | table 4-1 |
| SCI0 transmit vector (`Vsci0txd`) | `S08M_VEC_SCI0_TX` | `0xFFCC` | table 4-1 |
| SCI1 receive vector (`Vsci1rxd`) | `S08M_VEC_SCI1_RX` | `0xFFC8` | table 4-1 |
| MTIM0 vector (`Vmtim0`) | `S08M_VEC_MTIM0` | `0xFFD8` | table 4-1 |
| SCI0 registers (8 bytes: BDH, BDL, C1, C2, S1, S2, C3, D) | `S08M_SCI0_BASE` | `0x3080` | 15.3 |
| SCI1 registers | `S08M_SCI1_BASE` | `0x3088` | 15.3 |
| `SCIx_S2` LIN break detect enable | `S08M_S2_LBKDE` | `0x02` | 15.3.6 |
| `SCIx_S2` LIN break detect flag (write 1 to clear) | `S08M_S2_LBKDIF` | `0x80` | 15.3.6 |
| `SCIx_S2` 13-bit break | `S08M_S2_BRK13` | `0x04` | 15.3.6 |
| `SCIx_S2` RxD active edge flag (write 1 to clear) | `S08M_S2_RXEDGIF` | `0x40` | 15.3.6 |
| `SCIx_BDH` break detect interrupt enable | `S08M_BDH_LBKDIE` | `0x80` | 15.3.1 |
| `SCIx_S1` receive data register full | `S08M_S1_RDRF` | `0x20` | 15.3.5 |
| `SCIx_S1` framing error | `S08M_S1_FE` | `0x02` | 15.3.5 |
| `SCIx_S1` overrun | `S08M_S1_OR` | `0x08` | 15.3.5 |
| MTIM0 status and control (in the direct page) | `S08M_MTIM0_SC` | `0x0018` | 13.6 |
| MTIM0 modulo | `S08M_MTIM0_MOD` | `0x001B` | 13.6.4 |
| clock gate register with MTIM0 (reset 0xA3: on) | `S08M_SCG_C1` | `0x300C` | 8.7.1 |
| clock gate register with SCI0, SCI1 (reset 0x36: on) | `S08M_SCG_C3` | `0x300E` | 8.7.3 |
| device id of the PA16 | `S08M_SDID_PA16` | `0x042` | 6.6.3 |
| device id of the PA32 and PA60 | `S08M_SDID_PA60` | `0x040` | PA60 RM 6.6.3 |

Also [RM]: the bus clock is at most 20 MHz; out of reset the internal clock source runs FLL engaged and the bus divider `ICS_C2[BDIV]` divides by 2; the factory trim is
loaded at reset, except a reset into BDM (a power-on with BKGD low, or a debugger's reset), which leaves `SCTRIM` 0x80 and `SCFTRIM` 0, untrimmed; a trim
that a programmer stored at 0xFF6E/0xFF6F (`NV_FTRIM`, `NV_ICSTRM`) is used only when the application copies it into `ICS_C4` and `ICS_C3` (RM chapter 4 at
table 4-5, 8.2.1.3, 8.6.3). The trimmed internal clock deviates by up to 1 % from 0 to 70 °C at a fixed supply voltage and 2 % over the full voltage and temperature range (data sheet).
The SCI's baud rate is BUSCLK / (16 x BR) with a 13-bit BR (RM 15.3.1, 15.4.1). The HCS08 has one interrupt level, the I bit of the CCR; an interrupt
routine runs with I set and is not interrupted unless it clears I.

**There is no bit-error detect** on this SCI: no flag in `SCIx_S1` or `SCIx_S2` reports that a bit read back differs from the bit sent (the S12 SCI's `BERRIF`/`BERRM`
and `BKDFE` have no counterpart). The read-back of the node's own response is therefore done in software (section 3.4).

## 3. The SCI use

### 3.1 Configuration

8 data bits, no parity, one stop bit (`M` = 0, `PE` = 0, `SBNS` = 0), 19 200 bit/s (LP-2.1). BR is the nearest integer to BUSCLK / (16 x 19 200):

| BUSCLK | BR | baud | error [CALC] |
|---|---:|---:|---:|
| 8 MHz (the reset clock with a 16 MHz FLL) | 26 | 19 230.8 | +0.16 % |
| 16 MHz | 52 | 19 230.8 | +0.16 % |
| 20 MHz | 65 | 19 230.8 | +0.16 % |
| 8.388608 MHz (the reset clock of a PA32/PA60 at 32.768 kHz) | 27 | 19 418.1 | +1.14 % |
| 16.777216 MHz (a PA32/PA60 at 32.768 kHz, `BDIV` 1) | 55 | 19 065.0 | -0.70 % |
| 16.5888 MHz (a reference trimmed to 32.4 kHz, `BDIV` 1: 864 x 19 200) | 54 | 19 200.0 | 0.00 % |
| 16 MHz from a 4, 8 or 16 MHz crystal (FLL engaged external, the crystal divided by 128, 256 or 512 to 31.25 kHz) | 52 | 19 230.8 | +0.16 % |
| 16.777216 MHz from a 32.768 kHz crystal (FLL engaged external, undivided, `BDIV` 1) | 55 | 19 065.0 | -0.70 % |

**LP-2.1 needs a responder within 1.5 % of nominal.** The divisor gives 0.16 % at 8, 16 and 20 MHz and 0.00 % at 16.5888 MHz; the clock adds its own error.
With the trimmed internal clock that is 1 % from 0 to 70 °C at a fixed supply voltage (1.16 % in all, inside) and 2 % over the full voltage and temperature
range (2.16 %, outside); below 0 °C, or with a supply that varies, the data sheet gives only the 2 %. So a build on the internal clock meets LP-2.1 only in the 0 to 70 °C range at a fixed supply voltage, even at the exact 16.5888 MHz row (2.00 % below
0 °C): a node for the full range, or for an application's -30 to +50 °C, needs a crystal or resonator. **The PA32/PA60 rows do not meet it even from 0 to
70 °C:** with the clock's 1 %, +1.14 % gives up to 2.14 % and -0.70 % up to 1.70 %. On a PA32/PA60 whose reference is trimmed to 32.768 kHz, an
internal-clock build needs the reference trimmed to 31.25 kHz or to 32.4 kHz (a stored trim the application copies, which gives the 16 MHz or the 16.5888
MHz row) or a crystal (INTEGRATION.md section 3). **With a crystal** the FLL takes the external reference divided into its 31.25 to 39.0625 kHz input range
(`ICS_C1[RDIV]`, RM 8.6.1): a 4, 8 or 16 MHz crystal (high range) divided by 128, 256 or 512 gives 31.25 kHz and the 16 MHz row; a 32.768 kHz crystal (low
range) undivided gives the 16.777216 MHz row. A crystal's own error is a small fraction of the internal clock's, so the divisor's +0.16 % or -0.70 % is
nearly all, inside 1.5 % over the full range [INFERRED: the crystal's tolerance is the board's]. The port states its clock and the resulting figure
(`T:baud_divisor_tolerance`), and the record of a run states the clock source and the temperature. The sample window of LP-2.8: the receiver takes each bit
at RT8, RT9 and RT10 of 16 (majority of three, RM 15.4.3.1), 7/16 to 10/16 of a bit after the start edge it detected with one RT period of uncertainty:
inside the window LP-2.8 states.

Interrupts: the **receive vector only** (`RIE`, `LBKDIE`). The error flags (`FE`, `NF`, `OR`) are read from `SCIx_S1` in the receive routine, which reads `SCIx_S1`
first anyway to clear `RDRF`; the error vector's enables (`ORIE`, `NEIE`, `FEIE`, `PEIE`) stay 0. The transmit vector is not used either: sending is paced by the echo
of each byte (section 3.4), so `TIE` and `TCIE` stay 0. `RXEDGIE` stays 0 (section 3.6). The port writes no other SCI bit than those named here, and never `LOOPS`,
`RSRC`, `RWU`, `WAKE`, `ILT`, `TXINV`, `RXINV` (section 7).

### 3.2 Two receive set-ups: break detect, then the frame window

`LBKDE` **prevents `RDRF` and `FE` from setting** while it is set (RM 15.3.6) [RM]: with it on, the SCI detects a break but receives no byte. A LIN responder needs both,
one after the other, so the port switches it:

| engine mode | `LBKDE` | what the SCI gives | ends with |
|---|---|---|---|
| idle (waiting for a header) | 1 | `LBKDIF` after **11 dominant bit times** (`M` = 0, `SBNS` = 0), the threshold of LP-2.3, met exactly; bytes and a `0x00` of 9 or 10 bit times give nothing | `LBKDIF`: clear it, `LBKDE` := 0 in the same write, mode "sync" |
| sync, PID, response (the **frame window**) | 0 | every byte with `RDRF`, `FE`, `NF`, `OR` | the frame's end, an ignored response, an error, an abort: `LBKDE` := 1, mode idle |
| sleep | 0 | a wake-up pulse arrives as one character (section 3.5) | a wake-up: mode idle (`LBKDE` := 1) |
| off | (`RE` = `TE` = 0) | nothing | init |

Read [RM, A2]: after a break character the receiver waits for the line to be high before it looks for a new start bit (RM 15.4.3.1, which fills the edge search with
1s only after a framing error on a character that was *not* a break). Clearing `LBKDE` at `LBKDIF`, while the break is still dominant, therefore yields no `0x00`-with-`FE`
for the rest of the break, and the sync byte that follows the delimiter is the next character. A delimiter as short as 9/16 of a bit is enough (the edge search needs
three 1 samples, 3/16 of a bit): LP-2.9 holds. The model shows both (`header_after_lbkdif`, `short_delimiter`).

The frame window is open only for the frame this node takes part in: from `LBKDIF` to the end of its own response or of the response it receives. **For a frame the core
ignores, the port sets `LBKDE` again at the decision**: the other node's response bytes are then dropped by the SCI (no interrupt for them), and the next break is detected
at 11 bit times. For a subscribed frame whose response never starts, the core ends the wait at its no-start timeout (`spec/lite-core.md` section 5: `k_response(N)`
ticks after the decision, 6.56 ms for N = 8 plus a tick), before the commander's next slot (at least `T_Frame_Maximum`), and the port is back in break detect in time.

### 3.3 A break inside the frame window (a cut frame)

With `LBKDE` = 0 a break arrives as a character `0x00` with `FE` after about 9.6 bit times of dominant level [RM]. The engine then reports the error the core expects
(`LITE_EV_SHORT_RESPONSE` after at least one response byte, `LITE_EV_FRAME_ERROR` otherwise and in the header, as the shared engine reports a framing error there) and
goes idle. What it does about the header that may follow is a build choice:

* **`RELOCK` (default)**: set `LBKDE` at once and take no `0x00`-with-`FE` for a break. A low shorter than 11 bit times is then never a break, everywhere. Whether the
  detector still sees the break that is under way depends on how it counts (**A1**): if it counts only from a start edge it sees itself, that header is lost (the node does
  not answer it; the commander's next slot is answered); if it counts the low already on the line, nothing is lost. The model has both readings
  (`cut_frame_conservative`, `cut_frame_option`); the first hardware rung settles it.
* **`FE00`**: take a `0x00` with `FE` in the frame window for a break and expect the sync byte next, the 10-bit detector of the S12 SCI. LP-2.3 allows a threshold below 11
  bit times only for a node whose clock is better than `FTOL_RES_SLAVE` (a crystal, section 3.1), and the profile records the S12 case as conformance by LIN's reading
  only; it is not the default, and it is not allowed for a build on the internal clock.

Only a cut frame is affected; a header after a complete frame, an ignored frame or a no-start timeout is always detected by `LBKDE`.

### 3.4 Sending and the read-back in software (LP-2.6)

The responder sends its response **one byte at a time**: write the byte to `SCIx_D` (after reading `SCIx_S1`, which the SCI requires, RM 15.4.2), wait for its echo in
the receive interrupt, compare the echo with the byte in the buffer, then write the next. The echo comes from the LIN-CP transceiver, which returns the bus on RxD
(section 7). In the receive interrupt, while sending:

* echo equal, no `FE`: the next byte, or after the checksum `LITE_EV_TX_COMPLETED`;
* echo different, or `FE` (a stop bit read dominant), or `OR`: `LITE_EV_READBACK_ERROR`, **stop sending** (nothing more is written), `LBKDE` := 1, mode idle (LP-2.6: the
  frame's transmission is aborted and counted as an error in the response);
* no echo at all: the core's response timeout ends the frame (`lite_port_abort`), counted as a read-back error by the port when it is aborted with a byte in flight.

**The first byte's echo needs three RT samples of idle first.** The receiver takes a start edge only after three 1 samples (RM 15.4.3.1), and the PID's
character completes at RT10 of its stop bit. The first response byte must therefore start at least three RT periods (about 10 µs at 19 200 bit/s) after that
sample, or the receiver misses the start of its own echo and the frame ends in a read-back error. On the part the routine's way from the PID to the first write
(the engine, the core's decision, the copy and the checksum) is far longer than that; the host's port cases model a 20 µs entry time, and the first hardware
rung measures it.

The double buffer is **not** used for sending: writing the next byte before the echo of the previous one is checked would put a byte on the bus after a bit error.
The cost is the gap between bytes: the echo is complete at the middle of the stop bit (RT10), so the next start bit follows after the rest of the stop bit plus the
interrupt latency; at most a few tens of microseconds, inside the 40 % that `T_Response_Maximum` allows (LP-2.7). A bit error is found at the end of the byte that carries
it, not at the bit: one byte later than a bit-level detector would, still within the frame, which is what LP-2.6 asks.

### 3.5 Break generation (`BRK13`) and the wake-up pulse

A responder sends no break. The port sets `BRK13` at init all the same, so that any break this SCI sends is 13 bit times (table 15-3: 13, 14, 14 or 15 bit times with
`BRK13` = 1 by `M` and `SBNS`; 10, 11, 11, 12 without): the commander's length of LP-2.3, for the day this SCI serves a commander, and a model test (`brk13_lengths`,
`sbk_held`). The RM gives the break as a whole character of 0s (start and stop bit included); the delimiter is whatever recessive time follows, so a commander must leave
one bit time before the sync byte: not this port's concern.

**The wake-up pulse** (`lite_port_wake_pulse`, LP-8.5) is the byte `0x80`: a start bit and seven 0 bits, **8 bit times = 417 µs** dominant (inside 250 µs to 5 ms), the
same shape the shared engine sends on the S12 parts. While it goes out (the engine's mode WK) `LBKDE` stays 1, as in idle: the SCI gives no echo and no `FE`
for it, and the port does not wait for one. WK ends at the first tick that finds `TC` set in `SCIx_S1` (the hardware layer's `LINP_SCI_TX_DONE`, contract H15), at
most one tick (500 µs) after the pulse's stop bit; the node is then idle with the detector still on. The wake-up op runs with interrupts masked, so no
tick can fall between the engine entering WK and the pulse's byte (a tick there would find `TC` still set from idle and end WK too early).

**A break that meets the pulse** (LP-8.9; LIN 2.2A 2.6.2: a slave that sends a wake-up signal while the master sends a break shall receive and recognise that
break). The commander's break (13 bit times or more) that starts while our pulse is dominant (0 to 8.5 bit times into it) makes one continuous low with it. With
`LBKDE` 1 the detector counts it from our own start edge (the reading idle relies on, A1) and sets `LBKDIF` at 11 bit times: the ordinary route, so the header is
taken and answered (`wake_pulse_meets_break_d0`, `_d4`, `_d8_5`). A break that starts in our stop bit (9 bit times) frames the pulse with a 0 stop bit; whether the
receiver then takes the continuing low as a new start while `LBKDE` hides `FE` is reading A7 (section 10): by default it does not and that header is lost, with it the
header is taken (`wake_pulse_then_break_d9`); either way the next header is taken. Another node's long pulse over ours also sets `LBKDIF`; the commander's break that
follows then arrives in the frame window as `0x00` with `FE` where the sync byte is due, and the engine starts the header again from it (as an S12 SCI's break flag
would). In every other mode with `LBKDE` 0 but sleep a break flag is only cleared, never taken (reading A3); in sleep it wakes the node, since a low that long there is a
wake-up or a break, never a data byte.

**Waking from sleep.** In sleep `LBKDE` is 0 and a dominant pulse arrives as one character. As on the S12 parts, a character with `FE`, or with a value of `0xF0` or less
(a start bit and at least four 0 data bits: about 4.5 bit times, 234 µs, of dominant level), is a wake-up and gives `LITE_EV_WAKEUP`; a break while asleep arrives as
`0x00` with `FE` and wakes the node the same way. LP-8.5 detects pulses longer than 150 µs and every valid pulse is 250 µs or longer, so every valid pulse wakes the
node; a pulse of 150 to 234 µs does not, which the profile allows for a UART port (LP-7.4 item (d), LP-11.9: on a UART port a pulse of 250 µs or longer arrives as a
byte or a break). The model shows the threshold (`wake_pulse_rx`). The first header after a
wake-up from another node may be lost (LP-8.5 allows it); the header whose break meets our own pulse is not (LP-8.9, above).

### 3.6 Activity while idle (LP-11.9, LP-8.3)

With `LBKDE` set the SCI reports no byte, yet the core's idle count must restart on bus activity. The port uses `RXEDGIF` (set by any falling edge on RxD while `RE` = 1,
cleared by writing 1, RM 15.3.6) **polled in the tick**: once per 500 µs tick that saw an edge it calls `lite_event(LITE_EV_ACTIVITY)`, which is the seam's rule ("once
per tick that saw one"). No interrupt per edge: a byte has up to five falling edges, and `RXEDGIE` would cost an interrupt for each.

### 3.7 Errors and the events they give

| SCI | engine mode | event |
|---|---|---|
| `LBKDIF` | idle | `LITE_EV_BREAK_OK` |
| byte not `0x55` | sync | `LITE_EV_SYNC_ERROR`, idle |
| parity of the PID wrong | PID | `LITE_EV_PID_ERROR`, idle |
| PID good | PID | `LITE_EV_PID_OK` (the core decides inside the call) |
| `FE` | sync, PID | `LITE_EV_FRAME_ERROR` (or a cut frame, section 3.3), idle |
| `0x00` with `FE` (a break, section 3.3) | receiving | `LITE_EV_SHORT_RESPONSE` (at least one byte received) or `LITE_EV_FRAME_ERROR`, idle |
| any other `FE` | receiving | `LITE_EV_FRAME_ERROR`, idle |
| `OR` | receiving | `LITE_EV_RX_OVERRUN` at once; the frame runs on (the shared engine's rule, below) |
| checksum wrong | receiving | `LITE_EV_CHECKSUM_ERROR`, idle |
| all bytes and the checksum | receiving | `LITE_EV_RX_COMPLETED` with the data |
| echo differs, `FE` or `OR` | sending | `LITE_EV_READBACK_ERROR`, stop sending, idle |
| last echo good | sending | `LITE_EV_TX_COMPLETED` |
| `NF` | any | counted only (a counter build); the byte is the majority of three samples |

**A receive overrun does not end the frame.** The port keeps the shared engine's rule, the same as on the S12 ports: the byte that arrived on top of an unread one
is lost, the engine reports `LITE_EV_RX_OVERRUN` at once (the core counts the error in the frame's status then), and the frame goes on without that byte. The
response is then one byte short, and it ends in one of two ways:

* most often the core's response timeout (`T_Response_Maximum` from the first byte, `spec/lite-core.md` section 5) aborts it first, and the port is back in break
  detect for the next header;
* or, in a schedule whose slot leaves less than about one tick after `T_Response_Maximum`, the next break arrives first. It is a cut frame (section 3.3), reported as
  a short response, and under `RELOCK` that header is kept or lost according to reading A1.

An engine switch that ends the frame at the overrun (`LBKDE` := 1 at once) would need a new version of the port contract. It is not added: the lost header can
only happen in the second case, and only with the conservative reading of A1. **The first hardware rung settles it.** It checks that a byte lost to overrun sets
`OR` with the older byte still in `SCIx_D` (RM 15.3.5), measures A1, and runs one frame with a forced overrun followed by the next header at the shortest slot of
the rig's schedule. The record says whether that header was answered.

## 4. The tick: MTIM0

One 500 µs tick (`core.timeout_unit_us` = 500, LP-11.4) from MTIM0 in modulo mode, bus clock, prescaler `PS` and modulo `MOD` [CALC]:

| BUSCLK | `PS` (divide by) | `MOD` | period | error |
|---|---:|---:|---:|---:|
| 8 MHz | 4 (16) | 249 | 4 000 cycles = 500.0 µs | 0 |
| 16 MHz | 5 (32) | 249 | 8 000 cycles = 500.0 µs | 0 |
| 20 MHz | 6 (64) | 155 | 9 984 cycles = 499.2 µs | −0.16 % |

Set-up, in this order (RM 13.6): `MTIM0_CLK` (`CLKS` = 00, `PS`), `MTIM0_MOD` (which clears the count and `TOF`), then `MTIM0_SC` with `TSTP` = 0 and `TOIE` = 1 (`TOF` is 0
at that moment, as the RM requires before `TOIE` is set). The interrupt routine clears `TOF` the RM's way (read `MTIM0_SC` with `TOF` set, then write it with `TOF` = 0;
an overflow in between keeps `TOF` set, so a late routine runs once more rather than losing a tick), polls `RXEDGIF` (section 3.6) and calls `lite_timeout_tick()`.
MTIM0's clock is on out of reset (`SCG_C1` = 0xA3); the port checks the gate bit at init and refuses (`lite_port_init` returns non-zero) if MTIM0 or the SCI is gated off,
and never writes the gate registers itself (they are the application's).

The tick and the SCI interrupt never preempt each other (one level), so `lite_event()` and `lite_timeout_tick()` are serialised as the seam's rule 3 requires.
If MTIM0 is the application's, the tick can come from an FTM0 channel's output compare or from the RTC; that is a resource claim the port's manifest makes (section 6).

## 5. Contexts, critical sections, latency

* **Contexts.** The SCI receive routine (engine, `lite_event`, the core's decision, `lite_port_send`/`receive`/`ignore`), the MTIM0 routine (`lite_timeout_tick`, the
  activity poll), and the main loop. Neither routine clears I; they cannot nest.
* **Critical section.** `lite_cs_enter()` saves the CCR and sets I (`TPA`, `SEI`), `lite_cs_leave(saved)` restores the saved I bit only; it nests and is safe inside an
  interrupt routine. The core holds it for a signal write, a flag take, a copy of at most 8 bytes.
* **Latency.** The SCI is double-buffered: after `RDRF` the next character may complete one character time (521 µs) later, so the receive routine must run within about
  one byte time of `RDRF`. The application's longest interrupt routine, plus the port's own longest pass (`PID_OK` with the core's decision and an 8-byte copy), must stay
  below that; an overrun is reported (`LITE_EV_RX_OVERRUN`), never silent. While sending, latency only widens the gaps between bytes (section 3.4). The S08 has no
  interrupt priority to raise, unlike the S12X (`ports/s12-sci/DESIGN.md` section 5). The port's longest pass is measured at the first hardware rung, or bounded from the
  compiler's listing, and reported; so is the tick routine's pass (MTIM0's routine with the core's timeout service), which delays a byte the same way and is
  not measured yet.

## 6. On the shared skeleton: what the port needs from `ports/common` and the lite adapter

The skeleton exists (`ports/common/`, port contract version 1), and the port is built on it. The list below is what the port needed from it, as designed;
**as built**, each item is a switch or name of the contract: `LINP_DIRECT_CALL` 1 (item 1, with a two-event latch that delivers at the end of each handler, so the
block is 22 bytes, not 18), `LINP_ROLE_SET` responder (item 2), the hardware layer's `LINP_HAS_BIT_ERROR` 0, `LINP_HAS_BREAK_WINDOW` 1 with the two sequences,
`LINP_SCI_ACK` and `LINP_SCI_SEQ_PUT` (item 3), the lite adapter (item 4), `tools/check_port.py` and the shared bench runner (item 5), a schema 2 manifest
(item 6) and the board hook (item 7). The S08's own byte of mode flags (section 8.1) is not needed: the break window and the awaited echo follow the engine's mode.

1. **The byte engine in direct-call mode** (default: a compile-time switch of the shared engine). Events go from the engine straight to the adapter and on to
   `lite_event()`, inside the interrupt; operations from the core go straight to the engine's functions; no command ring, no event ring, no epochs and no frame sequence
   (nothing can go stale when the decision is made inside the event). The S12X/XGATE build must stay byte for byte the same with the switch off. *Open in the skeleton:*
   the hook's form; the default is the one-slot event and command hook that `ports/s12-sci/RAM-STRATEGY.md` section 3 lever (a) describes.
2. **A responder-only build** of the engine (default: a compile-time role set): the commander's header states and fields (`hid`, `hsleep`, the header-sending modes) are
   compiled out, which is where most of the RAM of section 8 comes from.
3. **A version HAL contract that covers an SCI without bit-error detect and without an alternate register map** (extends `ports/s12-sci/DESIGN.md` section 1.4):
   * `LINP_HAS_BIT_ERROR` = 0 selects the engine's echo compare as the only read-back, and forbids writing a byte before the previous echo was compared;
   * two new sequences the engine calls at its mode changes, **`LINP_SCI_SEQ_BREAK_DETECT(p)`** (`LBKDE` := 1, into idle and sleep's exit) and
     **`LINP_SCI_SEQ_FRAME_WINDOW(p)`** (clear `LBKDIF`, `LBKDE` := 0, at the break); both are empty on the S12 SCI, whose detector works with `RDRF` on;
   * the break and wake flags by logical name (`LINP_ASR1_BKDIF` is `LBKDIF` in `SCIx_S2` here, `LINP_ASR1_RXEDGIF` is `RXEDGIF`), and the cut-frame policy of section 3.3
     (`RELOCK` or `FE00`) as a HAL constant.
4. **The adapter (lite seam binding)**, direct-call form: event numbers pass through (they are the engines' `LINP_EV_*`); `lite_port_rx_count` reads the engine's
   received-byte count; the interface-to-SCI map is a constant (one interface); the decision for `PID_OK` is required before `lite_event` returns (the engine checks that
   `send`, `receive` or `ignore` came, and ignores the frame if not); `lite_cs_enter`/`leave` are the HCS08 pair of section 5. No adapter state in RAM.
5. **The port check and the shared tests**: this port's simulation library is the model of `tests/ports/s08pa-sci/sim/` (a bit-level line, `RT` sampling, the transceiver
   board's echo); the bench scenarios run on it through the shared runner; `NOT_ON_A_PORT` as for the S12 ports; a scenario for the cut-frame policy (A1) and the
   wake-pulse threshold. The 8-bit audit (`tests/review/lite/hcs08_audit.py`) runs over the engine and the port sources (today it lists 5 functions of the shared engine with
   three or more parameters, its only category there).
6. **The manifest**: the files; `core = "lite"`; `cpu = "hcs08"`; `part = "MC9S08PA16"`; the **toolchain-supplied** derivative header and start-up file, named and used in
   place from the HCS08 toolchain's installation, never copied into this tree; `[[resource]]` the SCI instance, MTIM0, the gate bits it relies on; `[[isr]]` the SCI's
   receive vector and `Vmtim0`.
7. **The board hook** `linp_board_lin_phy(slot, on)` for the transceiver's enable line, if it has one (section 7), and the pin routing of the SCI (SCI0 can be
   routed to PTB0/PTB1 or PTA2/PTA3): board facts, kept out of the port's sources.

## 7. The LIN-CP physical layer: a LIN-CP transceiver on the UART

LIN-CP needs a transceiver whose receive threshold sits at about 3.25 V, which a standard LIN transceiver gives only when its supply can be set to about 6.5 V. So **the
node never uses a standard LIN transceiver at its usual supply for LIN-CP**: the SCI's TxD and RxD go at logic level to a transceiver built for LIN-CP, which drives and
reads the LIN-CP line. Two forms are allowed, and the port is the same for both:

* **a separate LIN-CP transceiver board**, wired to the SCI's pins of any board that carries the part;
* **a LIN-CP evaluation board** that carries the part and a LIN-CP transceiver on the same board, with the SCI routed to it. Its transceiver counts as "the transceiver
  board" everywhere in this design; its enable line and the SCI routing are board facts for the board hook.

What the port relies on and what a rig records:

* **The transceiver returns the bus on RxD** (the echo of the node's own bytes): the read-back of section 3.4 depends on it. A transceiver that does not echo turns every response into
  a read-back error (the model's `no_echo`); the first hardware rung checks it before anything else.
* **A pull-up on RxD** where the transceiver's receive output is open-drain (common for LIN transceivers): on the board, or the part's own pull-up on the
  RxD pin, which the board hook turns on (the port's `PTxPE` bit). Without one the SCI sees no character at all (observed on a part with the bench image;
  no published record).
* **No inversion** in the path: `TXINV` and `RXINV` stay 0. With `TXINV` = 1 the idle TxD level is low and a non-inverting board holds the bus dominant (the model's
  `txinv_holds_bus`). A transceiver that inverts is a board fact, set by the board hook, never by the port's defaults.
* **The rig card** of every hardware rung records the SCI instance and pins, the transceiver used (a separate board or the evaluation board's own, and its identity), its supply as measured, who powers what, and the part's
  device id. The first rung measures break, sync and bit time at the UART pins **and** on the LIN-CP line.
* The port's documents (`ports/s08pa-sci/README.md`, `ports/s08pa-sci/INTEGRATION.md`) never assume a standard LIN transceiver on the node's board; `ports/s08pa-sci/README.md` names the two forms above.

## 8. Budget

### 8.1 RAM against the 317-byte target

The target is 317 bytes for one responder interface, all of LIN: the lite core's state, its tables and the port. The core and tables are **184 bytes [MEASURED]** (the
HCS08 compiler, one responder of the example LDF: buffer 168, flags 9, core state 7; an earlier build of the same sources gave 185), which leaves **132 bytes for the port**
(317 − 185, the allowance as first set; 133 against 184).

| build of the port | engine block | shared | adapter | port | LIN total | against 317 |
|---|---:|---:|---:|---:|---:|---|
| the shared engine **as built**: rings 2/4, counters off | 126 (46 state + 24 command ring + 56 event ring) | 21 | 8 | 155 | **339** | **22 over** |
| the same, with the core at its budget figures (168 + 21 flags + 9 state = 198) instead of the measured 184 | | | | 155 | **353** | 36 over |
| **direct-call mode** (no rings; one staging command of 12) | 58 | 21 | 8 | 87 | **271** | 46 under |
| **this design**: direct-call, responder only, counters off [CALC] | 18 | 0 | 0 | 18 | **202** | **115 under** |
| this design with field counters on [CALC] | 18 + 28 | 0 | 0 | 46 | **230** | 87 under |
| **as built** on `ports/common` (the block of `linp_inst_dc.h`: 8 frame state, 5 event latch, 9 buffer; no mode-flag byte) [HOST, size] | 22 | 0 | 0 | 22 | **206** | **111 under** |
| as built, common counter set (`LINP_COUNTERS` 1) [HOST, size] | 22 + 28 | 0 | 0 | 50 | **234** | 83 under |

**Where "353 with the engine as built" comes from.** `spec/lite-core.md` section 2 sums the budget figures of each component: buffer 168, one flag byte per frame for the
21 frames of the example (21), the core state's limit for a responder (9), the S12 engine block with rings 2/4 and counters off (126 = the 92-byte block less the 46
bytes of counters, plus 2 x 12 command and 4 x 14 event entries), the S12 ports' shared statics (21 = `linp_glob` 8 + the CPU side's 13) and the adapter's 8. With the
measured core (184, flags packed at 3 x ceil(21 / 8) = 9) the same port gives 339 (`lite/DESIGN.md` section 9). Both miss 317, by the rings: 80 bytes the S08 does not need.

**How the gap closes.** Direct-call mode removes the rings (80 bytes less the 12 of a staging command) and is enough on its own (271). This design goes further, because
on a one-level CPU with the decision inside the event nothing that the S12 ports keep for their hand-off is needed. Of the engine block's 46 bytes of state and buffers it
keeps [CALC]:

| kept | bytes | why |
|---|---:|---|
| `mode`, `rx_cnt`, `id`, `pid`, `n`, `k`, `ign`, `activity` | 8 | the byte engine's own state for one frame |
| one buffer of 9 (data and checksum) | 9 | a responder either sends or receives a response, never both: `pend[9]` and `txb[9]` become one; the read-back compares each echo with the byte at the same index |
| the S08 mode flags (frame window open, echo awaited) | 1 | section 3.2, 3.4 |
| **total** | **18** | |

Gone: `base`, `sci`, `slot` (constants of a one-interface build, in flash), the ring indices, `epoch` and `ep`, `fseq` (no queue, nothing can be stale), `fresh` (no hand-off),
`hid` and `hsleep` (commander only), `t_pid` and `cmd_seen` (instrumentation of the hand-off), the pads (no XGATE alignment rule on the HCS08); the shared block and the
CPU side's statics (the tick is MTIM0's routine calling `lite_timeout_tick()`, nothing is replayed); the adapter's frame sequence, decided flag and epoch (the engine's `n`
says whether the core decided). **Field counters**, if a build keeps them: breaks, frames received and sent as 32-bit totals (12) and framing, overrun, noise, checksum,
read-back, header, short-response and wake-up as saturating 16-bit counters (16): 28 bytes; the bench needs them, a field build may leave them out.

The 18 bytes depend on items 1 and 2 of section 6 (direct-call mode and a responder-only build in the shared engine). If the skeleton gives direct-call mode but not the
responder-only build, the port is the 58 + 21 + 8 = 87 of the third row, or less without the shared statics a direct-call build no longer uses: **271 at most, 46 under
the target either way.**

**Direct page.** The HCS08 reaches 0x0000 to 0x00FF with one-byte addresses and bit instructions; 0x0040 to 0x00FF (192 bytes) is RAM. The engine block (18 bytes, or 58)
belongs there, and the core's 7 bytes of state and 9 of flags if the application leaves room; the 168-byte frame buffer does not need it. Where each object lands is a
linker placement, checked in the map at the first build.

**Stack** (not in the 317; reported, as `spec/lite-core.md` section 2 says). One interrupt level: the deepest chain is the SCI receive routine, the engine, `lite_event`
with five parameters, the core's decision and `lite_port_send` with its copy of up to 8 bytes. The HCS08 stacks 5 bytes on an interrupt (CCR, A, X, PC; H is pushed by
the compiler's entry code). The first estimate, 40 to 60 bytes above the application's own depth, was low. **From the built image's code** (every branch of every routine
walked, the calls added up; an upper bound, since not every combination of branches can happen) the SCI receive routine needs at most **148 bytes** with its interrupt
frame and MTIM0's at most 125 [IMAGE, static]. One level, so an application reserves its own deepest main-level use plus 148. **On the part**, the bench image's stack in use
read 182 to 196 bytes of the 320 reserved, for the image as a whole with its console (record `tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/`);
how that depth divides between the main loop and the interrupt routines is not published.

### 8.2 Flash

Code and constants have 0xC000 to 0xFF6D (16 238 bytes) and 0xFF80 to 0xFFAF (48), with the vectors at 0xFFB0 to 0xFFFF and the trim, key and protection bytes at
0xFF6E to 0xFF7F (RM table 4-5).

| item | bytes | |
|---|---:|---|
| lite core, one responder (HCS08 compiler, stub and anchor included) | 4 557 | [MEASURED] |
| its constants: tables 300, initial signal values 168 | 468 | [MEASURED]; the 168 are copy-down data, or a const table that `l_ifc_init` copies when the start-up does no copy-down (`lite/DESIGN.md` section 9) |
| the port: engine (receive, send with read-back, header states), the two `LBKDE` sequences, two interrupt routines, the MTIM0 set-up, the seam | about 1 000 to 1 600 | estimate, no build; the S08's byte arithmetic is short, its 16-bit and pointer arithmetic long |
| **LIN in all** | **about 6 000 to 6 600** | about 37 to 41 % of the 16 286 bytes |
| **as built**, the port (HC08 compiler of CodeWarrior for Microcontrollers V6.3, `-Cs08`, the toolchain's MC9S08PA16 header, one responder of the bench LDF; `tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/`): engine 2 398, lite adapter 438, hardware layer 103, routines 18 | **2 957** | [BUILD] 85 % over the upper end of the estimate above |
| as built, LIN in all with the bench LDF (core 2 866, its tables 208, the port 2 957) | 6 031 | [BUILD]; the toolchain's start-up, device source and run-time routines add 239 (code 101, constants 138) |
| as built, LIN in all with the core measured above for the example LDF (4 557 + 468) and the port as built | about 7 982 | [CALC] 20.9 % over 6 600; about 49 % of the flash |

The estimate left the application about 9 700 to 10 300 bytes of the PA16's flash; as built, about 8 304. Whether an application fits a PA16 is the application's to show,
from the link map, at the first build for the PA16 map.

## 9. Verification plan

| step | what | closes with |
|---|---|---|
| now | the register model of the SCI and MTIM0 (`tests/ports/s08pa-sci/`): register facts, framing, break detect, `BRK13`, read-back, wake-up shapes, the tick | the repository's suites green |
| H0 | the engine of `ports/common` in direct-call, responder-only form on this model, through the lite adapter: every bench scenario, the latency sweep, the cut-frame policy, the wake threshold, the idle window with `RXEDGIF` polling | the port check's verdict (`python3 -I tools/check_port.py s08pa-sci`) |
| H1 | the HCS08 compile and link for the **PA16 map**, from clean sources only, with the toolchain's derivative header and start-up file used in place: map lint (RAM objects, total against 317, flash range 0xC000 to 0xFF6D plus 0xFF80 to 0xFFAF, vectors), code size; the stack depth stays open (a link map shows only the `.prm`'s reservation) | a record under `tests/results/` |
| B0 | one part (a PA32-class unit is allowed; its device id is recorded) with a separate LIN-CP transceiver board or on a LIN-CP evaluation board, a passive tap: the echo, break, sync and bit time at the pins and on the line, A1 to A3 below | the facts in the record |
| B2 | the port as a responder against a known-good commander: no-go list, counters 0 after each scenario | a go/no-go table |

## 10. Readings of the RM that only a part can settle

The model takes the conservative reading of each (its `S08M_OPT_*` switches give the other) and the first hardware rung measures it:

* **A1.** `LBKDE` set while RxD is still dominant after a `0x00` with `FE` (a break that cuts a frame): does the detector count the low already on the line? Default
  reading: no, it counts from a start edge it saw itself; the header after a cut frame may be lost (section 3.3). The wake-up pulse (section 3.5) relies on the
  default's other half: with `LBKDE` set before our own start edge, the detector counts a break that meets the pulse from that edge.
* **A2.** After `LBKDIF`, with `LBKDE` cleared while the break is still dominant: the receiver waits for a high level before a new start bit and gives no `0x00` with `FE`
  for the rest of the break. Default reading: yes (RM 15.4.3.1). If not, the port reads and drops that one character before the sync byte.
* **A3.** Is `LBKDIF` set at the 10-bit length while `LBKDE` = 0? Default reading: no (the RM ties the flag to "the LIN break detect circuitry" being enabled), but
  RM 15.3.6's introduction and its `LBKDE` = 0 row read as if it can. The port does not depend on it: in every mode with `LBKDE` 0 but sleep the engine clears the
  flag and does not take it, because there it may be a `0x00` data byte (the model's other reading runs the wake-up cases of section 3.5). The bench's first rung (B0,
  section 9) settles A3.
* **A4.** A character that completes while `FE` is still set is lost without `OR` (RM 15.4.3.1: it "cannot transfer"); the port clears `FE` in the receive routine at once,
  so this matters only for the count.
* **A5.** A write to `SCIx_D` without a read of `SCIx_S1` with `TDRE` set first is not sent (the RM's note in 15.4.2); the port always reads `SCIx_S1` first.
* **A6.** The order of a preamble, a break and a data byte queued together; the port never queues two.
* **A7.** With `LBKDE` 1, a character whose stop bit is read 0 (FE prevented from setting): does the receiver fill its edge search with 1s as after a framing error
  (RM 15.4.3.1), so that a low which goes on is a new start bit? Default reading: no (the flag is not set). It decides only a break that starts in our wake-up pulse's
  stop bit (section 3.5).

## 11. What this design does not cover

The application layer and its RAM; a commander on this SCI; a second interface (the PA16 has two SCIs, but the profile's dual-interface rules are not part of this port);
stop modes (the SCI's clocks stop, and waking on `RXEDGIF` from stop is a separate design); the bus measurements of section 9, which need a part, a LIN-CP transceiver and a
commander.

## 12. Alternatives weighed for the main choices

Each main choice above had another way to do it; this is why the port does not take it. **The engine's hand-off:** the S12 ports' command and event rings would
keep one engine form for every port, but they cost 80 bytes the S08 does not need and put the port over the 317-byte target (339 with the measured core, section 8.1);
direct-call mode alone is 46 under, and the responder-only build is what reaches 18 bytes. **Break detection:** taking a `0x00` with `FE` in the frame window for a
break (`FE00`, the S12 SCI's 10-bit detector) would keep every header after a cut frame, but LP-2.3 allows a threshold below 11 bit times only with a crystal
clock, so it is a build option and not the default; switching `LBKDE` (section 3.2) detects at 11 bit times with no byte interrupts while idle. **The read-back:**
writing the next byte into the double buffer before the echo of the previous one is checked would shorten the gaps between bytes, but it puts a byte on the bus
after a bit error, and the SCI has no bit-error flag to stop it (section 3.4). **Activity while idle:** `RXEDGIE` would report each edge at once, at the cost of up
to five interrupts per byte; the seam needs only one activity event per tick, so the tick polls `RXEDGIF` (section 3.6). **The SCI's other vectors:** the error and
transmit vectors would split the receive routine's work, but `SCIx_S1` is read first in that routine anyway and sending is paced by the echo, so one vector does all
of it (section 3.1). **The tick:** an FTM0 channel's output compare or the RTC can give the 500 µs as well; MTIM0 gives it exactly at 8 and 16 MHz with a set-up of
three writes, and an application that owns MTIM0 moves the tick through the manifest's resource claim (section 4). **An overrun:** ending the frame at once would
avoid the one case in which a header can be lost (section 3.7), but it needs a new version of the port contract; the first hardware rung measures whether that case
happens. **Register addresses:** the port's own part tables would make the target build independent of the toolchain, but the project could then select a part the
tables do not describe; a target build takes the addresses from the toolchain's derivative header, which stops the build for an instance the part lacks; the
port's tables serve the host model, and a target build checks their bit masks against the header. **The physical layer:** a standard LIN transceiver on the node's board is not used, because its receive threshold is not
LIN-CP's at its usual supply (section 7).
