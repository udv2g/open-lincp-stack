<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# LPC55 FLEXCOMM port (byte engine from CPU interrupts): design

How the shared byte engine of `ports/common/engine/` runs on the FLEXCOMM USART of the LPC553x / LPC55S3x family (first part: LPC5536JBD100, Cortex-M33, 128 KB SRAM): what the USART gives and what it does not, how the shared engine is reused without editing it, who runs what,
critical sections and atomicity, the baud rate, the break, the read-back, the tick, and what stays board-specific. The build and the bring-up checks are in `INTEGRATION.md`.

**Status of this document: the design (stage 1), the sources written from it (stage 2), the host proof (stage 3) and the build for the target (stage 4).** The sources are **host-simulated** (section 9) and **build** with arm-none-eabi-gcc (`tests/ports/lpc55-flexcomm/README.md`, `tests/results/lpc55-flexcomm/`); section 13 records the first runs on a part (stage 5: the commander role against an S12 responder and the responder role under an S12 master; records under `tests/results/lpc55-flexcomm/`), which settled O-1 and O-4 (O-5, the clock-unlock register, was observed on a part; no published record) and showed two facts the manual does not give (the clock and the flash wait states the boot ROM leaves); nothing else described here has been run on a part. Every statement about silicon carries a tag, and what the manual leaves open is listed in section 11 as a point to settle on a part.

Sources: the LPC553x Reference Manual Rev. 4, 2024-11-21 (**RM**; chapter 41 Flexcomm, 5 interrupts and NVIC, 8 SYSCON, 7 IOCON, 9 ANACTRL, 33 CTIMER), the LPC553x Data Sheet Rev. 5.0, 2024-03-07 (**DS**, table 3 pin description), the profile [`../../spec/lincp-profile.md`](../../spec/lincp-profile.md) (LP-n.m),
[`../../docs/PORTING.md`](../../docs/PORTING.md), [`../../docs/BENCH.md`](../../docs/BENCH.md), the XGATE port's design [`../s12x-xgate/DESIGN.md`](../s12x-xgate/DESIGN.md) and the S12 SCI port's [`../s12-sci/DESIGN.md`](../s12-sci/DESIGN.md) (**SCI-DESIGN**). NXP's MCUXpresso SDK 25.09.00 for the LPC55S36
(`fsl_clock.c`, `fsl_usart.c`, the device header) was **read to cross-check the manual** (the clock tree, the order of the USART set-up, the number of NVIC priority bits). Register definitions are written from the manual.
Tags: **[RM]**, **[DS]** a register or behaviour the document states; **[SDK]** what NXP's driver code does (a cross-check, not a source of facts about silicon); **[HOST]** to be shown by the host models (they model the registers, they are not the part); **[BUILD]** from a compile or link;
**[INFERRED]** a reading, not shown by anything; **[OPEN]** to be settled on a part (section 11); **[MEASURED]** shown on a part (section 13). Hexadecimal numbers are written `0x..`; the manual writes `..h` and `_`.

## 1. The part and its USART

### 1.1 The part

The LPC553x family has nine Flexcomm modules; modules 0 to 7 can be a USART, an SPI, an I2C or an I2S, module 8 is a high-speed SPI only [RM 41.1.1]. The USART function of module *n* sits at the module's base address once `PSELID.PERSEL` = 001b has selected it; module 3 is at 0x4008_9000
[RM table 340, 41.2.5.1.2]. Register writes are word accesses only [RM 41.3.5]. The Flexcomm function clock must not exceed 48 MHz [RM 41.3.4]. NXP's SDK and device header name the family after its secure member, LPC55S36, which has the same peripherals. **The port claims only the parts it has been run on** (the LPC5536, section 13);
`include/linp_part_lpc5536.h` is the part table of the first part, and another part of the family is a new row, not a new port, and a new row of the validation ladder (`docs/PORT-AND-TEST-LADDER.md`: silicon results do not carry over).

### 1.2 The FLEXCOMM USART against the S12 SCI the engine was written for

| item | S12SCIV5 (the engine's model) | FLEXCOMM USART |
|---|---|---|
| register access | byte registers, 8 offsets | 32-bit registers, word writes only; FIFO registers at 0xE00 to 0xE50, the module's ID registers at 0xFF8 and 0xFFC [RM 41.3.5.1.1] |
| receive buffering | one data register; a flag `OR` when a byte arrives on an unread one | a 16-entry receive FIFO of 8-bit entries (the transmit FIFO is the same size) [RM 41.3.5.1.11, .20]; `FIFOSTAT.RXERR` reports an overflow [RM 41.3.5.1.12] |
| flags of a received byte | `NF`, `FE`, `PF` in a status register read **before** the data register | `RXNOISE`, `PARITYERR`, `FRAMERR` are **in each FIFO entry**, read together with its data from `FIFORD`; `FIFORDNOPOP` shows the head entry without removing it [RM 41.3.5.1.18, .19] |
| break out | `SCISR2.BRK13`, toggle `SCICR2.SBK`: one 13-bit break and at least one recessive bit | `CFG.LINMODE`, `CTL.TXBRKEN` [RM 41.3.2.5]; what happens exactly is **[OPEN] O-2** |
| break in | `SCIACR2.BKDFE`: the detector fires after 10 dominant bits | `STAT.DELTARXBRK` (a change of the break detector, both edges) and `STAT.RXBRK` (its state); in LIN mode "flagged when the RX input remains low for 11 bit times" [RM 41.3.2.5]; the `STAT` text says 16 bit times [RM 41.3.5.1.4] (**[MEASURED] O-1**: the flag comes at about 11 bit times, a 13-bit break is flagged) |
| bit-error (collision) detect | hardware, `BERRIF`, the transmitter stops | **none**: only the echo of a whole byte can be compared (section 5.4) |
| interrupts | one vector per SCI | one NVIC interrupt per module (module 3: IRQ 17, vector 33 [RM table 13]) for the FIFO level, the FIFO errors and the `STAT` flags enabled in `INTENSET` |
| baud rate | `SBR[12:0]`, rate = bus clock / (16 x SBR) | `BRGVAL[15:0]`: the function clock divided by `BRGVAL + 1`, then the oversampling `OSRVAL` (5 to 16, reset 16) [RM 41.3.5.1.7, .9]; an optional fractional rate generator in front |
| break in the byte stream | the break detector fires; no data byte is delivered | LIN mode: **a character is delivered too**, 0x00 with a framing error, before the break's flag (**[MEASURED] O-1**) |

### 1.3 What both have

An 8N1 frame at 19.2 kbit/s with an oversampled receiver (three samples per bit around its middle [RM 41.3.5.1.9]); a transmitter that can be gated (`CTL.TXDIS`, `STAT.TXDISSTAT`); `STAT.TXIDLE`; a wake-up from sleep by any enabled USART interrupt (not used: section 5.5). Both are enough for the byte engine, which is echo-driven: it never waits for the transmitter, it sends the next byte
when the echo of the last one has come back (SCI-DESIGN 3.9).

## 2. Reuse of the shared engine: a virtual SCI view over the FIFO

**Decision.** The byte engine (`ports/common/engine/src/linp_engine.c`), the CPU side (`linp_cpu.c`), the seam (`linp_seam.c`) and the shared blocks (`linp_data.c`) are compiled **unchanged**, through one-line wrappers in `ports/lpc55-flexcomm/src/` as `ports/s12-sci/` does. The reason is the one SCI-DESIGN section 2 gives: a bench result
on the engine counts for every port that runs it, and the XGATE port's host suite, its size budget and its hour on a part are not put at risk by an edit made for a different peripheral. This port adds a hardware layer that gives the engine the **view of an S12 SCI**, built from FLEXCOMM operations.

**What the engine uses** (SCI-DESIGN 1.4, read from `linp_engine.c`): `LINP_RD(p, off)` and `LINP_WR(p, off, v)` of three registers, the three sequences `LINP_SCI_SEQ_INIT / _BREAK / _DEINIT`, the flag names, `LINP_TIME16()`, the tick hooks, the interrupt hooks and the critical section. The engine does nothing else to an SCI. The FLEXCOMM HAL defines the same names:

| the engine's view | what the HAL does on the FLEXCOMM |
|---|---|
| `LINP_RD(p, LINP_SCI_SR1)` | `RDRF` = `FIFOSTAT.RXNOTEMPTY`; `NF`, `FE` from the **head entry** (`FIFORDNOPOP`, only when the FIFO is not empty); `OR` = `FIFOSTAT.RXERR`. `TDRE`, `TC`, `IDLE`, `PF` are never set (the engine reads none of them) |
| `LINP_RD(p, LINP_SCI_DRL)` | pop one entry (`FIFORD`, low 8 bits) if the FIFO is not empty; clear `RXERR` if it was set (the "status, then data" rule of the S12 SCI: a flag clears with the data read) |
| `LINP_RD(p, LINP_SCI_ASR1)` | `BKDIF` from the break detector by the rule of section 5.3 (reported only when the FIFO is empty); `BERRIF` from the **echo watchdog** of section 5.4 (nothing came back within the bound; the USART has no collision detector); `RXEDGIF` is never set |
| `LINP_WR(p, LINP_SCI_ASR1, BKDIF / RXEDGIF / BERRIF)` | the flags were consumed in the read above (that read cleared `DELTARXBRK`); the write is accepted and does nothing, so that it cannot clear a break that came since |
| `LINP_WR(p, LINP_SCI_DRL, b)` | `FIFOWR = b` if `FIFOSTAT.TXNOTFULL` (else the byte is dropped and counted in the HAL's own diagnostics; the engine sends at most two bytes ahead of an echo, so the 16-entry FIFO is never full) |
| `LINP_SCI_SEQ_INIT(p, hi, lo)` | section 5.8: FIFO, USART, divisor `BRGVAL = (hi:lo) - 1`, flush, enables |
| `LINP_SCI_SEQ_BREAK(p)` | section 5.2 |
| `LINP_SCI_SEQ_DEINIT(p, was_on)` | USART disabled, interrupt enables cleared |

The view is a **mapping with a small amount of HAL state** (`in_break`, section 5.3, per instance). It is documented here, tested on the host against the models, and kept honest by three rules: the HAL contains no knowledge of the engine's modes (it knows flags, not frames); a virtual read has a side effect only where the S12 one has (the data read clears `OR`; the `ASR1` read consumes a break);
and `tests/ports/lpc55-flexcomm/check_layering_fc.py` (the lint of `ports/s12-sci/`, adapted) keeps the shared sources free of any FLEXCOMM register name and the interrupt routines free of register code.

**What in the shared sources needs care, and how it is met without a change:**

* `linp_inst_t.base` is a `linp_u16` (the S12 register block is a 16-bit address); a FLEXCOMM base (0x4008_9000) does not fit. The part table defines `LINP_SCI_BASE_OF(s)` as the **FLEXCOMM instance number** of slot *s*, a token, and the HAL's `LINP_RD` / `LINP_WR` decode it with a table of the nine bases. The shared code only stores and passes it.
* The shared blocks are named SCI0 to SCI2 and `LIN_DRV_Init` refuses an instance of 3 or more. The generator's `hardware` key is therefore a **slot** (0 to 2), and the build configuration says which FLEXCOMM each enabled slot uses (`LINP_SLOT0_FLEXCOMM`, ...). The LIN interface the application calls "hardware 0" is, say, FLEXCOMM3. (Question Q1, section 12.)
* `linp_cpu.c` checks at compile time that the time stamp runs at 24 MHz (`LINP_TCNT_PER_TICK == LINP_TICK_US * 24`). The HAL makes `LINP_TIME16()` a 24 MHz-equivalent stamp from whatever the timer counts (section 5.6), so the check holds unchanged.
* `LIN_DRV_Init` computes the divisor `sbr = (LINP_BUS_HZ + 8 baud) / (16 baud)` and refuses a value above 0x1FFF. `LINP_BUS_HZ` is, in this port, the **Flexcomm function clock**; the value for 19.2 kbit/s is 39 at 12 MHz, far inside the range; the HAL programs `BRGVAL = sbr - 1` so that the rate the CPU side checks (`LINP_BUS_HZ / (16 sbr)`) is the rate the USART runs.
* `LINP_IRQ_SAVE(sv)` stores into a `uint8_t`: PRIMASK is one bit.

**Alternatives considered.** (a) A FLEXCOMM-specific engine, a second copy kept equal to the first: the objection of SCI-DESIGN 8. (b) A change to the shared engine that replaces the three virtual registers with "receive an item" and "break seen" operations: cleaner for a FIFO, but it edits code the XGATE port compiles for a coprocessor whose code budget is 3840 bytes, and it turns
a hardware port into a change of a tested port. If the mapping above proves too stateful to test (section 9), this is the next step, and it is decided before it is taken because it edits shared sources. (c) The lite core: not needed with 128 KB of RAM (section 8).

## 3. Who runs what

| Context | Runs | NVIC priority | Notes |
|---|---|---|---|
| **FLEXCOMM interrupt** of each LIN slot (`LINP_isr_fc0/1/2`) | the engine (`linp_engine_sci`, repeated until the FIFO is empty and no break is pending, bounded), then, in the same interrupt, the **hand-off** `linp_cpu_handoff()`: the core's callback, and the decision it makes runs at once inside it, so the response starts without leaving the interrupt | `LINP_NVIC_PRIO` (the application's one level for the core) | one interrupt per module (IRQ 17 for module 3) |
| **tick interrupt** (`LINP_isr_tick`) | `linp_engine_tick` (acknowledge the timer, count the tick, count merged ticks), the **echo watchdog** (section 5.4: the HAL counts ticks since each slot's last write, and for a slot whose bound has run out it runs `linp_engine_sci` for that slot, which then sees the virtual `BERRIF`), then `linp_cpu_tick()` (the core's timeout service, the idle supervision) | `LINP_NVIC_PRIO` | a CTIMER match interrupt (section 5.6) |
| **the application's own tick** (where it calls `l_sch_tick`) | the application's state machine calls into the core; `LIN_DRV_MasterSendHeader` makes a command | the same level | not part of the port |
| **main loop** | `l_sch_set`, `l_ifc_init`, `l_ifc_goto_sleep`, signal writes | thread mode | can be preempted by the interrupts above: gap G-4b of the profile, unchanged from the S12 ports |

**One level for the core.** The core is not reentrant (gap G-4); on the S12 ports the three interrupt contexts at the RTI's level cannot preempt each other. The Cortex-M33 NVIC gives the same guarantee: an interrupt does not preempt one of **equal or higher priority** (a lower priority number is a higher priority); the part has three priority bits, eight levels
[RM 5.1.1; SDK `__NVIC_PRIO_BITS` 3]. Every context that calls the core (the two interrupts above and whatever the application runs the core from) runs at one NVIC priority, `LINP_NVIC_PRIO`: a build macro with no default (the application chooses it; the build stops without it). Interrupts of the application above that level may preempt
the LIN interrupts and **must not call the core**.

**No raised level, no doorbell.** The S12 port can raise the LIN interrupts above the RTI's and defer the core's callbacks to a doorbell (SCI-DESIGN 5) because a byte is lost when an interrupt is held off for more than 521 us. Here the receive FIFO takes 16 entries: with a byte every 521 us the FIFO overflows only after 8.3 ms of hold-off [RM 41.3.5.1.11; 16 x 520.8 us]. What a hold-off
costs instead is the **order of a break and the bytes before it** (section 5.3), which needs the interrupt served within about 0.68 ms of the break being detected. The build refuses a LIN interrupt above the application's level (`LINP_RAISED` is not offered; `#error` with the reason, tested).

**The interrupt routine** loops: `linp_engine_sci` serves at most six passes (a bound of the shared engine) and "whatever is left raises the interrupt again" on the S12; whether the FIFO-level interrupt does that here is **[OPEN] O-3** (the manual says the interrupt occurs when the level "increases to" the trigger). The routine therefore calls the engine again while the FIFO holds an entry or a
break is pending, at most `LINP_FC_DRAIN_MAX` times (default 4: 24 passes, more than the FIFO holds), and never waits on anything else. The host model has both readings of O-3 (level and edge); the routine passes with both.

## 4. Critical sections and atomicity (LP-10 re-derived)

**The rule that carries over** (section 3.1 of the XGATE port's design): every shared field has one writer (`W:CPU`, `W:XG`, `W:INIT` tags of `linp_shared.h`). With no coprocessor the "sides" are contexts of one CPU, and the engine is entered from three places: a FLEXCOMM interrupt, the tick interrupt and the command producer's critical section (`LINP_CMD_KICK` inside `LINP_IRQ_SAVE` /
`LINP_IRQ_RESTORE`). On the S12 the guarantee that the engine never runs in two contexts is "I is set on entry". On the Cortex-M an exception does **not** set PRIMASK, so the guarantee is this one: the two interrupts that enter the engine are at the **same NVIC priority** and cannot preempt each other, and the producer's section is
**PRIMASK set**, which keeps every interrupt out. The host models check it as the S12 ports do (`critical`: the engine is never entered while it runs, and never from a context that another engine entrant could preempt; `ownership`: the field owners compared at every entry and exit) with an NVIC model instead of an I bit (section 9).

`LINP_IRQ_SAVE(sv)` reads PRIMASK into `sv` and sets it (`cpsid i`); `LINP_IRQ_RESTORE(sv)` writes it back. Both are two instructions in one small file (`src/linp_hal_flexcomm.c`, the only place with inline assembly; the host build replaces them with the model's). The producer's section is a few register writes; the engine's INIT sequence inside it is about twenty.

The table of who may touch what is SCI-DESIGN 4's with "SCI registers" read as "the USART registers of the slot's module" and "the tick timer's registers" as "the CTIMER's registers": the USART registers are touched by the engine (and by the one-time set-up of section 5.8, inside a critical section), the CTIMER by the engine's tick and `linp_hal_tick_start` at the first init, nothing else by anything. The `STAT` flags the HAL clears
(section 5.3) are touched from the engine's context only.

## 5. How each need of the port is met

| need (PORTING.md section 2) | how | section |
|---|---|---|
| UART, 19200 8N1, bytes in interrupts | `CFG`: 8 data bits (`DATALEN` = 01b), no parity, 1 stop bit, `LINMODE`; FIFO on, one interrupt per received byte | 5.1, 5.8 |
| break of at least 13 bit times, then a delimiter | `CTL.TXBRKEN` in LIN mode, or a software-timed break; **[OPEN] O-2** | 5.2 |
| detect a break | `STAT.DELTARXBRK` / `RXBRK` in LIN mode | 5.3 |
| read back the node's own transmission | the transceiver echoes the pad; the engine compares each byte (byte-granular); an echo watchdog turns "nothing came back" into the engine's bit-error path | 5.4 |
| wake-up pulse out, pulse and break in | the byte 0x80 (8 dominant bit times) out; a byte with a zero low nibble, or a break, in | 5.5 |
| tick of `TIME_OUT_UNIT_US` | CTIMER match interrupt, re-armed from its own last value | 5.6 |
| free-running counter | the same CTIMER's `TC`, scaled to 24 MHz | 5.6 |
| critical sections | PRIMASK | 4 |

### 5.1 Baud rate and clock

The function clock of module *n* is, by the SDK's reading of the clock tree, `FCCLKSELn` selecting a source, then (for source 1) the fractional rate generator, then the integer divider `FLEXCOMMnCLKDIV` [SDK `CLOCK_GetFlexCommClkFreq`]. The port selects **`FCCLKSELn` = 010b, the 12 MHz FRO** [RM 8.5.1.42] and `FLEXCOMMnCLKDIV.DIV` = 0, so the USART runs from a clock the application's main-clock choice cannot move; the application may override the source and the divider in the board configuration (`LINP_FC_HZ` then names the result). Three traps, all read from the register descriptions and to be confirmed on a part:

* `FLEXCOMMnCLKDIV` and `CTIMERnCLKDIV` **reset with `HALT` = 1** (reset value 0x4000_0000 [RM 8.5.1.63, .123]): the divider is stopped and the function clock is absent until the port clears `HALT` (and waits, bounded, for `REQFLAG`/`UNSTAB` to clear). A Flexcomm whose register block is read with its clock absent hangs or faults; the order is clock, reset released, then registers.
* `CLKUNLOCK` (offset 0x3FC) "controls access to clock select and divider configuration registers": reset 0 = "all hardware clock configuration are freeze", 1 = update [RM 8.5.1.64]. NXP's SDK never writes it and its USART examples run. **[OPEN] O-5: writing 1 froze the clock configuration on a part (observed on a part; no published record).** The dividers stay halted, the tick CTIMER never receives a clock, and the first access to a CTIMER register that needs it stops the bus and the debug port; with `CLKUNLOCK` never written, every clock select and divider took its write. The port therefore **never writes it** (`LINP_FC_CLKUNLOCK` = 0, the default; 1 raises it around the clock writes and puts it back, for a part that needs that), and it **reads every divider back** after writing it: one that does not read as written (DIV as asked, `HALT` clear) is counted (`clk_fail` of the HAL's diagnostics, on the slot whose Flexcomm divider failed and on every slot for the tick timer's), and the tick timer is then **not started**, because touching it would stop the bus. The manual's two readings are both in the host models (`LINP_SIM_CLKUNLOCK`).
* **[MEASURED] The boot ROM leaves the core on the 96 MHz FRO with the flash set for it.** The application read `MAINCLKSELA` = 3, `MAINCLKSELB` = 0 and `AHBCLKDIV` = 0 as the ROM left them (the 96 MHz FRO, divider 1), and `FMCCR` = 0x0090801A, whose `FLASHTIM` field (bits 15:12) is 8 wait states. The tick timer takes its clock from the main clock (5.6), so **the application sets the main clock to the 12 MHz FRO, and the flash wait states with it** (NXP's driver table: 0 up to 11 MHz, 1 up to 22 MHz, 2 up to 33 MHz, and so on in steps of 11 MHz; the flash controller's read mode is set with the same number). Left at 8, every instruction fetch at 12 MHz costs what it costs at 96 and the CPU is several times slower than it needs to be: in a first run with that setting (observed on a part; no published record) the engine's decision latency (`dec_max`) was higher and the tick interrupt ran more than a period late (`tick_merged`), by an amount that changed between builds of nearly the same code (where the code falls in the flash accelerator's cache decides); with 1 wait state the published soak measured a decision latency of at most 3 932 counts of 41.67 ns (164 us) and merged no tick in 645 s (`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/`, section 13). This is the application's code, not the port's: `INTEGRATION.md` section 4 says what it has to do.
* The RM table for `FCCLKSELn` calls 001b "system PLL divided clock"; the SDK's code treats 001b as the FRG output [RM 8.5.1.42 against SDK `CLOCK_GetFlexCommClkFreq`]. The port avoids 001b (**[OPEN] O-6**, a documentation conflict, not a risk to the port).

The divisor is the engine's: `sbr` from `LINP_BUS_HZ`, refused above 0.5 % error as commander and 1.5 % as responder (LP-2.1, `T:baud_divisor_tolerance`), `BRGVAL = sbr - 1`, `OSRVAL` = 0xF (16 function clocks per bit, the reset value, written explicitly):

| function clock | `sbr` | `BRGVAL` | rate | error | commander (0.5 %) | responder (1.5 %) |
|---|---|---|---|---|---|---|
| 12 MHz (the 12 MHz FRO) | 39 | 38 | 19230.8 | +0.16 % | yes | yes |
| 16 MHz | 52 | 51 | 19230.8 | +0.16 % | yes | yes |
| 18.432 MHz | 60 | 59 | 19200.0 | 0 % | yes | yes |
| 24 MHz | 78 | 77 | 19230.8 | +0.16 % | yes | yes |
| 30 MHz | 98 | 97 | 19132.7 | -0.35 % | yes | yes |
| 48 MHz (the limit [RM 41.3.4]) | 156 | 155 | 19230.8 | +0.16 % | yes | yes |
| 10 MHz | 33 | 32 | 18939.4 | -1.36 % | **no** | yes |
| 9.984 MHz | 33 | 32 | 18909.1 | -1.52 % | **no** | **no** |

The fractional rate generator could improve the last rows; the port does not use it (a clock that needs it is refused, `LIN_DRV_Init` returns an error and touches nothing, LP-11.10). A function clock above 48 MHz is a compile-time `#error`.

### 5.2 Break out

PORTING.md section 2 allows a 13-bit break from the peripheral or the baud-rate switch. The FLEXCOMM has a LIN mode for it: "when a break is requested (by setting `CTL[TXBRKEN]` = 1 and then sending a dummy character) a 13-bit time break is sent" [RM 41.3.2.5]. The register description of `TXBRKEN` says the opposite kind of thing: "continuous break is sent immediately when this bit is set, and remains until this bit is cleared"
[RM 41.3.5.1.3], and the generic procedure is "disable the transmitter, wait for it to be idle, set `TXBRKEN`, wait for the desired length, clear `TXBRKEN`" [RM 41.3.2.4]. The two texts differ on whether the bit clears itself, whether the dummy character is needed, and what comes after the 13 bits (the delimiter of LP-2.3). **This is [OPEN] O-2 and the first thing to measure on a part.**

The design isolates it in **one HAL function** (`linp_fc_break`, behind `LINP_SCI_SEQ_BREAK`) with two implementations selected by `LINP_FC_BREAK_MODE`:

* **0, LIN mode as written in 41.3.2.5**: `TXBRKEN` = 1, one dummy character to `FIFOWR`; `TXBRKEN` is cleared by the HAL when the receiver reports the end of the break (`DELTARXBRK` with `RXBRK` = 0) or, if that never comes, by a CTIMER compare (the slot's one-shot, `MR1` to `MR3` for slot 0 to 2, with its own bound) after `LINP_FC_BREAK_BITS` (14) bit times, so the line cannot be held dominant by a bit that does not clear: **every wait has a bound**.
* **1, software-timed (the generic procedure of 41.3.2.4)**: transmitter gated (`TXDIS`, then a bounded poll of `TXDISSTAT`; the transmitter is idle when a header starts, because transmission is echo-driven), `TXBRKEN` = 1 for 13.5 bit times from a CTIMER match (the slot's compare, `MR1` to `MR3` for slot 0 to 2), then cleared, and the transmitter released after the delimiter (a second compare of 1.5 bit times), so the sync byte the engine has queued (it writes it when the break comes back, 11 bit times in) goes out after it.

**The engine's bytes are held behind `TXBRKEN` (found by the host proof, stage 3).** In mode 0 the engine writes its sync byte the moment it is told of the break, 11 bit times in, while `TXBRKEN` may still be set (the HAL clears it at the end of the break). In the reading where `TXBRKEN` does not clear itself, a character that reaches the transmitter while it is set is sent as another break, and the interrupt that clears it has a margin of one bit time, the delimiter: with that interrupt late by 100 us (two bit times) the frames of the bench came out as pairs of breaks. The HAL therefore keeps the bytes the engine writes while a break is in progress (at most two) and gives them to the transmit FIFO when it releases `TXBRKEN` (`txbrk_release`: at the receiver's report of the end of the break, or at the backstop), after emptying the FIFO of the dummy character that a part which holds the line until `TXBRKEN` is cleared may have kept behind the break. The cost is that the sync byte is written when the break ends and not two bit times before: it still starts after the delimiter, so the bus sees no change unless the interrupt is late, and then it is quiet a little longer instead of carrying a second break. Mode 1 has no such hazard: the gate holds the byte. Mode 0 on a part whose `TXBRKEN` holds the line works through the backstop (14 bit times, every break counted in `brk_clr`) and not by the receiver's report: a mismatch is slower and counted, not broken.

Either way the engine is unchanged: it sends the sync byte when `BKDIF` arrives (about 11 bit times into its own 13-bit break, as the S12 SCI's detector does at 10) and the transmit FIFO holds it until the break character has left. The mode that measures right on the first run (break at least 13 bit times, one recessive delimiter bit, no extra byte) is the one the port ships; the other stays in the source, tested on the host, for
a later silicon revision or another part of the family. The host models implement **both readings of `TXBRKEN`** (one-shot after the dummy character, with `TXBRKEN` clearing itself or not; continuous until cleared) and the port passes with each of its two modes in the reading that mode assumes; mode 0 passes in the continuous reading too, by the backstop; mode 1 passes in the continuous reading only (in the one-shot reading it sends no break and every header is counted as a bit error by the watchdog). What no model can say is which reading the part has.

### 5.3 Break in, and its order against the bytes before it

LIN mode is selected (`CFG.LINMODE` = 1): "a received break is flagged when the RX input remains low for 11 bit times" [RM 41.3.2.5], which LP-2.3 accepts (10 bit times and up, `T:break_detect_threshold`); the `STAT.RXBRK` text says 16 [RM 41.3.5.1.4], which a 13-bit break would not reach: **[OPEN] O-1**, measured with breaks of 10, 11, 12, 13 and 16 bit times.
`DELTARXBRK` is set at the start **and** at the end of a break [RM 41.3.2.4]; it is cleared by writing 1; `RXBRK` is the state and is in the same register, so one read of `STAT` gives both consistently.

The HAL turns that into the engine's `BKDIF` (once per break) with a state `in_break` per instance. At each virtual `ASR1` read it reads `STAT` **once**, giving `d` = `DELTARXBRK` and `r` = `RXBRK`, and:

```
if the FIFO is not empty:  BKDIF = 0, and nothing is consumed (in_break and DELTARXBRK stay as they were),
                           so the bytes received before the break are served first and the break is seen on a later read
else:  BKDIF = (r && (!in_break || d))      a break began (or began again after one whose end was lost)
            || (d && !r && !in_break)       a whole break came and went between two reads
       if (!START) BKDIF = 0                no start since INIT: the line has been held dominant since the enable (5.8)
       in_break = r;  if (d) write 1 to DELTARXBRK only (never to another W1C bit of STAT)
```

The clear can swallow a transition that happened between the read and the write (a break that ends 1 us after it was seen): the rule uses the **level** `r` too, so the end of a break is not lost, only noted at the next read. The host model injects a transition at every point between the read and the clear (section 9).

**Order.** A FIFO holds bytes, not their time. If a break is reported only when the FIFO is empty, the bytes that preceded it are served first. That is right as long as the interrupt is served before the **first byte after the break** is complete: the break is flagged at 11 bit times, the break lasts 13, the delimiter 1, the sync byte's 10 bits follow: **about 13 bit times (677 us) from the flag**.
(The host model delivers the flag of a break that another node sent at its end, 3 bit times later than the part would, so in the model the budget is counted from the start of the break: the first byte after it is complete 24 bit times, 1250 us, in. `the_break_order_budget` shows the line between "seen" and "lost" at exactly that: a hold-off of 1200 us after the start of the break is served in order, one of 1250 us is counted.)
A longer hold-off puts the break after bytes that followed it; such a frame is a header the engine ignores (a wrong order cannot make a good one) and the HAL counts it (`brk_late`: the FIFO not empty although `RXBRK` is 0 when the break is first seen). The budget is the same order as the S12's (521 us a byte) and is stated for the application in INTEGRATION.md.
**[MEASURED] O-1: LIN mode also pushes a character for the break, and pushes it BEFORE the flag.** On the part the entry (`FIFORD` = 0x00 with `FRAMERR`) is in the receive FIFO by 10.25 bit times into the break (the first read of it was at 534 us with the core at 12 MHz and 1 flash wait state and at 546 us with 8: the interrupt that finds it adds its own latency, so the character is earlier than that); `DELTARXBRK` and `RXBRK` follow at about 11 bit times (the HAL's bounded wait, which starts when it first looks at the entry, lasted 29 us at most in one run and 40 us in another); `RXBRK` falls at about 14.6 bit times and `DELTARXBRK` is set again (both edges, O-4). The engine would take the entry for a frame error where the S12 reports a short response, so with `LINP_FC_BREAK_CHAR` = 1 (the default; 0 for a part that pushes none) the HAL's view of the status register does this: when the entry at the head is 0x00 with `FRAMERR` and no break flag is set yet, it **waits, bounded, for the flag** (`LINP_FC_BREAK_WAIT_BITS` bit times of the tick timer's counter, and at most `LINP_FC_POLL_MAX` x 32 reads of `STAT`), and when the flag is there it discards the entry (`brk_char`). A zero character that no flag follows is a framing error and goes to the engine as one (`brk_wait_miss`). The wait runs inside the interrupt that found the entry: 30 to 40 us a break at the commander, small against the 0.68 ms budget below.

**A fall-back that keeps the order by construction:** with `LINMODE` = 0 a break arrives as a FIFO entry, 0x00 with `FRAMERR`, 9.5 bit times in (the stop bit's middle), in order with the bytes around it; PORTING.md section 2 names "a framing error on a zero byte" as a detector. Its threshold, 9.5 bit times, is the one LP-2.3 allows a responder whose bit-rate tolerance is better than `FTOL_RES_SLAVE` ("typically a crystal or ceramic resonator"): whether the 12 MHz FRO qualifies has to be read from the data sheet before this is used (the port states which clock it has and the divisor error); and a pure framing error is also what noise on a dominant bit looks like, so it is not chosen unless O-1 forces it. **It is described here and not built** (and O-1 did not force it: the part flagged every break it was given, section 13): the host tests show what the port as built does if the part flags a break only at 16 bit times (every header fails, and the framing errors say so: `FcMismatchedReadings`).

### 5.4 Read-back

The USART has no collision detector. The transceiver echoes the bus on RXD, so every transmitted byte comes back as a received byte and the engine already compares it (`on_byte` in the modes `HS`, `HP`, `TX`: a different byte, or a framing error, is `LIN_READBACK_ERROR`, the transmission of the frame stops, `readback_error`). The S12's `BERRIF` additionally stops the transmitter within the bit; here the rest of the **byte in flight** is sent before the
mismatch is seen, at most 520.8 us later, and the engine sends no further byte. **LP-2.6 says the transmission of the frame must be aborted on a bit error: the port aborts the frame at the next byte boundary, not within the bit.** This is the same gap as the S08PA's software read-back (`docs/HARDWARE-MATRIX.md`), and it is stated, not hidden: the port's README labels it, the bench's bit-error scenario runs with the model's byte-granular check, and section 12 (Q2) asks whether the profile accepts it.
The break and the wake-up pulse are not compared bit by bit either.

**The echo watchdog.** On the S12 a transmitted bit that the bus does not return raises `BERRIF` within the bit, so a commander whose transceiver is off, whose RXD pad is not muxed or whose bus is held does not wait for anything: the engine takes the bit error to `LIN_READBACK_ERROR` and goes idle. The shared engine has **no timeout of its own for a header** (the core's timeout counter supervises responses only), so
here an echo that never comes would leave a commander in mode `HB`, `HS` or `HP` until the next command, and a dead transceiver would stall the schedule with no event. The HAL therefore supplies the **virtual `BERRIF`** in exactly that case: every virtual write of a byte, and the start of a break, arms a per-slot count of ticks (`LINP_FC_ECHO_TICKS`, default 6, so at least 2.5 ms and at most 3 ms,
against 0.68 ms for the longest legitimate wait, the sync byte written 11 bit times into the break); a received byte or a reported break disarms it; if the tick interrupt finds it expired **and the module holds no entry and no break change that the engine has not served yet** (if it does, the echo has come back and a Flexcomm interrupt pending at the same priority has not yet run: the HAL looks again at the next tick), the HAL clears `TXBRKEN`, empties the transmit FIFO (a queued sync byte must not leave later), and runs the engine for that slot, whose `ASR1` read now returns `BERRIF`: `on_berr` makes it `LIN_READBACK_ERROR` in the commander's header and transmit modes and
returns the wake-up pulse mode to idle, as for a real bit error. The engine and the CPU side are unchanged; the counters `berr` and `rdbk` count it. Every wait of the port is then bounded: the engine's passes, the interrupt routine's drain loop, the clock-divider wait of 5.1 and this watchdog (a line held dominant keeps the chip responsive, the ticks running, and recovers when released; host scenario of section 9).

### 5.5 Wake-up and sleep

Out: the byte 0x80 (a start bit and seven zeros, 8 bit times, 417 us dominant, inside 250 us to 5 ms, LP-8.5), as on the S12 ports; its echo is absorbed (mode `WK`). In: a pulse of 4.5 bit times or more arrives as a byte whose low nibble is 0 (from 234 us), a longer one as a break (11 bit times and up), as on the S12 [SCI-DESIGN 6]; the thresholds of the oversampled receiver
are **[OPEN] O-8** (measured with pulses from 100 us to 6 ms, `T:wake_pulse_thresholds`). Sleep is the engine's mode `SLEEP` (bytes ignored until a pulse or a break); the USART keeps running, and the port does not use the USART's own wake-up from a low-power mode (a node that must sleep deeper than the core's idle is the application's business and a later port).

### 5.6 The tick and the time stamp

One CTIMER (default CTIMER2, IRQ 36 [RM table 13]; `LINP_TICK_CTIMER` in the part table, 0 to 4, IRQs 10, 11, 36, 13, 37) free-runs: `TCR.CEN` = 1, `MCR.MR0I` = 1 (an interrupt on match, **no reset on match**), the prescaler `PR` and the clock divider chosen so that `TC` counts at `LINP_TC_HZ` [RM 33.6.1]. The tick is the match `MR0`: at every tick interrupt the HAL clears `IR.MR0INT` (write 1)
and advances `MR0` by one period **from its own last value**, so no tick is lost to a late interrupt, and, if that leaves the compare in the past (the interrupt ran more than a period late), by whole periods, at most five, so the next match is not a 32-bit counter wrap away (358 s at 12 MHz): the same rule as the S12G's output compare (SCI-DESIGN 6), the engine counts the ticks that merged, and the CPU side replays them.

`LINP_TIME16()` is `TC x (24 MHz / LINP_TC_HZ)`, low 16 bits: a 24 MHz-equivalent stamp whatever the count rate, so `LINP_TCNT_PER_TICK` = 12000 holds. The scale must be a whole number (`LINP_TC_HZ` of 24, 12, 8, 6, 4, 3, 2 or 1 MHz, or a multiple of 24 MHz with `PR` set to divide it down): a compile-time `#error` otherwise. **The CTIMER has no 12 MHz FRO source**: its clock is the main clock, PLL0, PLL1, the 96 MHz FRO,
the 1 MHz FRO, MCLK or the 32 kHz oscillator [RM 8.5.1.28], and the 96 MHz FRO's output is **disabled at reset** (`ANACTRL.FRO192M_CTRL.ENA_96MHZCLK` = 0 [RM 9.3.1.4]). So the board configuration names the CTIMER's source and divider and the resulting `LINP_TC_HZ`. After reset the main clock source is the 12 MHz FRO (`MAINCLKSELA` resets to 000b [RM 8.5.1.31]; `MAINCLKSELB` was not read: **[INFERRED]**), which gives a default of 12 MHz with `CTIMERnCLKDIV` released, scale 2. The other three compares of the same CTIMER, `MR1` to `MR3`, are the HAL's one-shots, one per slot (the break length of 5.2). The tick period is checked on the host against the
model's clock and **measured on a part** (a pin or a counter, `PORT-AND-TEST-LADDER.md` step 3).

### 5.7 Interrupts and the NVIC

The port enables one NVIC interrupt per LIN slot (the module's, IRQ 14 + *n* for module *n*: module 3 is 17 [RM table 13]) and one for the tick's CTIMER, sets their priority (`IPR`, the three upper bits of the byte, `LINP_NVIC_PRIO << 5`) and leaves all other interrupts alone (`the_nvic_leaves_other_priorities_alone`, host test). The vector table is the application's (the interrupt routines are named in INTEGRATION.md), as on the S12.
The USART raises its interrupt for: the FIFO level (`FIFOTRIG`: `RXLVLENA` = 1, `RXLVL` = 0 gives one interrupt per received entry; `FIFOINTENSET.RXLVL`), a FIFO error (`FIFOINTENSET.RXERR`) and `STAT.DELTARXBRK` (`INTENSET.DELTARXBRKEN`). The transmit side raises none: transmission is echo-driven. No DMA.

### 5.8 Initialisation and switching off

Per slot, once, at `LIN_DRV_Init` before the INIT command, in a critical section (the `LINP_IRQ_ROUTE_SCI` hook of the shared code, SCI-DESIGN 1.4): the board's pin set-up (section 6); the module's `FCCLKSEL` and divider (5.1; the waits are bounded), then its `AHBCLKCTRL1` gate on (module 3: bit 14) and a `PRESETCTRL1` reset pulse (module 3: bit 14) [RM 8.5.1.8, .19]; `PSELID.PERSEL` = USART (`LOCK` left clear); the NVIC priority and enable of the slot's interrupt.
Per INIT command (the sequence the engine runs, a handful of word writes, no waits):

1. every interrupt enable cleared, `CFG` = 0 and `CTL` = 0 (`ENABLE` = 0 resets the state machines), `FIFOCFG` = `ENABLETX | ENABLERX | EMPTYTX | EMPTYRX`; `FIFOTRIG` = `RXLVLENA` (level 0);
2. `CFG` = `LINMODE | DATALEN(8 bits) | ENABLE` (NXP's driver writes `CFG` with `ENABLE` set and the baud rate after it [SDK `USART_Init`], which this follows; the manual's note that only `CFG` is writable while `ENABLE` = 0 and its baud-rate-change sequence disagree: **[OPEN] O-5**, read back on a part);
3. `OSR` = 0xF, `BRG` = `sbr - 1`;
4. `FIFOCFG` empty both FIFOs again (the receiver ran for a moment at the reset divisor), write 1 to every `STAT` flag the port does not use as an event (`DELTARXBRK`, `FRAMERRINT`, `RXNOISEINT`, `PARITYERRINT`, `START`, `ABERR`, `DELTACTS`) and to `FIFOSTAT.RXERR`, `TXERR`; `in_break` = the current `RXBRK` (the part did not take in an entry at the reset divisor in any trial, section 13, so the second flush is a guard only);
5. `INTENSET` = `DELTARXBRKEN`; `FIFOINTENSET` = `RXLVL | RXERR`; the board's transceiver hook, if there is one (section 6).

Switching off (`LINP_SCI_SEQ_DEINIT`): `INTENCLR` and `FIFOINTENCLR` all, `CTL` = 0 (no break held, the transmitter free), `CFG` = 0 (`ENABLE` = 0 resets the USART's state machines and disables its interrupts [RM 41.3.5.1.2]). A line held dominant at INIT is not a break event. `in_break` starts at the line's state, which covers a detector that shows the line at once; the part does not: after INIT on a held line `RXBRK` reads 0, and the detector flags the line the break threshold after the enable (**[MEASURED]**, section 13). The flag comes with `STAT.START` clear, because the receiver has seen no start since INIT cleared it, while a break the line enters after the enable sets `START` before its flag. So the virtual status register reports no break event for a flag read while `START` is still clear (5.3); `in_break` follows `RXBRK` as usual, and the release is no event either. A break that begins within the few microseconds between the enable and the `STAT` clear is treated the same way, as a line held at INIT.

## 6. What stays board-specific

Everything below is behind the **board hook**, `include/linp_board.h`, implemented by the application or by a board file outside this directory; the port holds no pin, no schematic fact and no product name.

| the hook | what it decides |
|---|---|
| `linp_board_lin_pins(slot)` | the IOCON setting of the slot's TXD and RXD pads: function (`FUNC`), pull (`MODE`), `DIGIMODE`, slew, open drain [RM 7.6.1.4]; **a pad's reset function may be a debug function with a pull-down** (on the LQFP100 part the pads of FC3's TXD and RXD are the JTAG pads, reset `IOCON` 0x110 [RM 7.6.1.4; DS table 3]), so it is set explicitly |
| `linp_board_lin_phy(slot, on)` | the transceiver's enable or wake pin, if any; optional (`LINP_BOARD_HAS_PHY_HOOK`, default 0): called with 1 at the end of the INIT sequence and with 0 when the slot is switched off |
| `LINP_SLOT0_FLEXCOMM` .. `LINP_SLOT2_FLEXCOMM` | which Flexcomm module (0 to 7) each enabled slot uses |
| `LINP_FC_HZ`, `LINP_FC_CLKSEL`, `LINP_FC_CLKDIV` | the function clock (default 12 MHz FRO, 5.1) |
| `LINP_TICK_CTIMER`, `LINP_TC_HZ` and the CTIMER's source and divider | the tick timer and its count rate (5.6) |
| `LINP_NVIC_PRIO` | the one NVIC priority of the core's contexts (section 3) |
| `LINP_BUS_HZ` | defined as `LINP_FC_HZ` by the port; a board does not set it |

The hook has no waits of its own except bounded ones; a hook that can wait forever is the application's fault and INTEGRATION.md says so.

## 7. Timing

A byte is 520.8 us (ten bits of 52.08 us), a 13-bit break 677 us. The engine's per-byte work in the interrupt is the S12 engine's (a few dozen statements) plus the mapping of section 2 (three register reads and one write per virtual read of a byte); at the 12 MHz reset clock a byte is 6250 cycles, so the margin is large [INFERRED, not measured: the host models have no instruction time; the bring-up measures the longest interrupt (`thr_max`)].
The response space and the time from a PID event to the decision (`dec_max`) are the S12 CPU-engine port's structure (the callback runs in the interrupt that received the PID) and a part measures them. The FIFO's 8.3 ms of byte buffering and the 0.68 ms break-order budget (5.3) are the two figures an application with other interrupts needs.

## 8. Memory

Own RAM: the shared blocks of the S12 ports, `linp_inst_t` 300 bytes per slot (all trace rings), `linp_glob` 104, the CPU side about 195, the HAL's per-instance state under 16 bytes: well under 1 KB for one slot of a part with 128 KB of RAM. No RAM strategy is needed and the lite core is not (`RAM-STRATEGY.md` of the S12 SCI port was written for 8 KB). Measured in the build for the target (arm-none-eabi-gcc 14.2.1, every function linked; `tests/results/lpc55-flexcomm/2026-11-30-lpc5536-arm-none-eabi-gcc-14.2/`): 19 628 bytes of flash and 1 648 of RAM for three slots at `-O2` with the shared sources' default trace depth, 13 876 and 1 064 for the smallest build (INTEGRATION.md section 5): under 8 % of the part's 246 KB of flash and 2 % of its 112 KB of RAM.

## 9. The host tests (stage 3) and what they cannot show

Under `tests/ports/lpc55-flexcomm/`, built as `tests/ports/s12-sci/` is: the **real** engine, CPU side and seam through the wrappers, the port's own HAL and interrupt routines, linked with the bench of `tests/bench/` (its scenario programs unmodified, its virtual bus without its own driver) and register-level models written from the manual:

* the **FLEXCOMM USART**: `CFG`, `CTL`, `STAT` (flags that clear by writing 1, `DELTARXBRK` at both edges, `RXBRK`), `INTENSET` / `INTENCLR`, `BRG`, `OSR`, the FIFO registers (16 entries, per-entry flags, `FIFORDNOPOP`, overflow `RXERR`), word-only writes (a byte write stops the run), the break detector at 11 bit times with the 16-bit reading as a switch, both readings of `TXBRKEN`, a break character pushed or not (`LINP_SIM_BREAK_CHAR`), the FIFO-level interrupt as level or as edge, the oversampled receiver's reading of a wake-up pulse;
* the **CTIMER** (`TC`, `PR`, `MR0`, `MR1`, `IR` write-1-to-clear, `MCR`, `TCR`, equality match with 32-bit wrap), the **NVIC** (eight levels, priorities, PRIMASK, pending and active, an interrupt does not preempt an equal one) and the **SYSCON** clock registers touched (`HALT` at reset, `CLKUNLOCK`, the divider `REQFLAG`), **IOCON** through the board hook of a test board;
* adversarial cases: a transition injected at every point between the `STAT` read and its clear; a break while the FIFO holds bytes; a hold-off longer than the 0.68 ms budget (`brk_late` counted, the frame lost, the link recovering); a line held dominant (every wait bounded, ticks still running, recovery on release); a FIFO overflow; **an echo that never comes** (a transceiver off, an RXD pad that is not muxed): the commander's `LIN_READBACK_ERROR` within the watchdog's bound, no byte left in the transmit FIFO, the next header goes out, for the break, the sync byte, the PID, a response byte and the wake-up pulse;
* the checks that run all the time, as on the S12: `ownership`, `critical`, `register` (the CPU side never touches a USART register outside the engine's context), `part` (a register the part does not have is not touched), `word` (no byte or halfword write).

Plus: the contract link test with this port swapped in for the stub, the part table and the registers typed from the manual (a second reading, the way `sci_port_checks.py` compares the S12 tables), divisors from each clock of 5.1, a wrong clock refused, a list of 22 configurations the build must refuse (a clock above 48 MHz, a LIN interrupt above the application's level, a time base that is not a whole scale of 24 MHz, a slot without a module, two slots on one module, and the rest), the mutations (forty-six one-place changes of the port or of the models in `tests/ports/lpc55-flexcomm/fc_port_mutations.py`, each of which a named run must catch, with a control that passes), and the repository's whole suite to show nothing else changed.
The label this earns is **host-simulated**. What the tests found and what they changed in the port is in `tests/ports/lpc55-flexcomm/README.md`.

**What the models cannot show:** instruction time; real interrupt latency; the real oversampled receiver and its thresholds; which of the readings of O-1 to O-5 the part has (the models have each, the part has one); the transceiver; preemption inside code (shown closed by the critical-section scenarios, not by hardware). The documents of the port say "not shown on the host" for each.

## 10. What this port does not do

DMA, the FIFO's depth beyond one entry per interrupt, auto-baud (LP-2.1 has none), the USART's wake-up from a low-power mode, RS-485 and hardware flow control, the other Flexcomm functions, the 32 kHz mode, the fractional rate generator, a raised LIN interrupt level, and another part of the family.

## 11. Open points (to settle on a part)

Each is a fact the manual states in two ways or not at all. The port is built so that **either answer is a configuration, not a rewrite** (section 5), and the first run on a part measures them before anything else, in this order.

| # | question | what the manual says | how it is settled | what depends on it |
|---|---|---|---|---|
| O-1 | the receive break threshold in LIN mode, and whether a character enters the FIFO at a break | 11 bit times and a character only in standard mode (RM 41.3.2.5); 16 bit times (RM 41.3.5.1.4) | a scope and a pulse generator on the RX pad (breaks of 10, 11, 12, 13, 16 bit times) with the HAL's break and FIFO counters read out | `T:break_detect_threshold`; the break-character policy `LINP_FC_BREAK_CHAR`; whether the fall-back of 5.3 is needed. **Settled for the break the commander sends, section 13** |
| O-2 | the break out: does `TXBRKEN` clear itself, is a dummy character needed, how long is the break, is there a delimiter | one-shot after a dummy character (RM 41.3.2.5); continuous until cleared (RM 41.3.5.1.3, 41.3.2.4) | a scope on the TX pad: length of the break, the gap before the sync byte, no extra byte | `LINP_FC_BREAK_MODE`; LP-2.3's 13 bits and delimiter. **Partly settled, section 13** (mode 0 works against an S12 responder; the break and the delimiter were measured on the wire, `tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/`, and are open points there) |
| O-3 | is the FIFO receive-level interrupt a level or an edge | "increases to the level" (RM 41.3.5.1.14) | one byte left in the FIFO after a pass: does the interrupt come again | the bound `LINP_FC_DRAIN_MAX` is a safety net either way |
| O-4 | `DELTARXBRK` at both edges, and the effect of the read-then-clear | both edges (RM 41.3.2.4); one `STAT` register holds the flag and the state | a break of known length, the HAL's break counters, `brk_late` | the rule of 5.3. **Settled, section 13** |
| O-5 | does `CLKUNLOCK` gate the clock select and divider registers; can `BRG` be written with `ENABLE` = 0 | "frozen" at reset (RM 8.5.1.64) and the SDK never writes it; "only `CFG` is writable" and the baud-rate-change sequence disagree (RM 41.3.5.1.2, 41.3.2.6.2) | read back each clock register and `BRG` after the write | the order of 5.1 and 5.8. `CLKUNLOCK` = 1 froze the clock configuration in a run on a part (section 13; observed on a part, no published record) (the other half, `BRG` with `ENABLE` = 0, was not tried) |
| O-6 | `FCCLKSELn` = 001b: the PLL divided clock or the FRG output | the table and the SDK differ | not needed (the port uses 010b); recorded | none |
| O-7 | bit time and byte timing on the wire | `OSRVAL` 16, `BRGVAL`+1 divider | the scope: 52.08 us a bit, 520.8 us a byte | LP-2.1 |
| O-8 | wake-up pulse thresholds as the oversampled receiver sees them | the S12 figure (234 us) | pulses of 100 us to 6 ms (`T:wake_pulse_thresholds`) | LP-8.5 |

## 12. Decisions this design asks for

Each had a recommended answer, which the design follows. **Decided: all four as recommended**; a different answer would change the section named.

* **Q1, slots.** The generator's `hardware` key is a slot 0 to 2 that the build configuration maps to a Flexcomm module (section 2), so that the shared sources stay unchanged. The alternative is `hardware` = the module number, which needs a change to `linp_shared.h` and `linp_cpu.c` (the XGATE port's files) and a longer `cpu[]` table. Recommended: slots.
* **Q2, read-back granularity.** The FLEXCOMM USART has no bit-error detector; the port aborts the frame at the next byte boundary where LP-2.6 asks for an abort on the bit (section 5.4). Is that acceptable for this port, labelled as such?
* **Q3, break detection.** If O-1 shows that LIN mode does not detect a 13-bit break, the fall-back is a framing error on a zero byte at 9.5 bit times (5.3). LP-2.3 allows 9.5 to a responder whose clock tolerance is better than `FTOL_RES_SLAVE`; the FRO's tolerance is still to be read from the data sheet. Decided: acceptable if O-1 forces it, on that condition.
* **Q4, the time base.** The time stamp is derived from the CTIMER's own clock by a whole scale to 24 MHz so that no shared source changes (5.6). The alternative is a one-line change in `linp_cpu.c`'s compile-time check to allow another stamp rate. Recommended: the scale.

## 13. First run on a part (stage 5)

**What ran.** An LPC5536 on an NXP evaluation board, as the **commander** of a J3068-2 style cluster: the open core with a generated commander configuration (the cluster's schedules, 19.2 kbit/s), this port, slot 0 on Flexcomm 3, the tick on CTIMER2, one NVIC priority for every context that calls the core, and a bench application that prints the counters once a second (the application, the board's pins and its transceiver hook are the board's and are not in this tree). The responder was an S12X board running the open core's responder; a passive tap (a separate LIN analyser on the same wire) logged every frame. **The commander role was run first, the responder role second** (below). The host models' claims about the part were checked against what the part did; what each run could and could not show is listed below.

**Runs.**

* The image with the flash wait states left as the boot ROM sets them (observed on a part; no published record): the engine's error counters stayed at 0, and the tick interrupt was sometimes more than a period late (tick merges), each of which cost one tick and nothing on the bus.
* The final image (12 MHz main clock and 1 flash wait state, divider read-back, break character waited for; `tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/`): 645 s, 645 snapshots, 57 035 headers, 33 723 responses received and 23 312 sent, **all twelve error counters 0 in every snapshot, no tick merged, no divider failure, no wait for a break's flag that ended without it** (`brk_wait_miss` 0). The tap logged 53 243 frames in 600 s and no spacing above 71 ms.
* The responder's own counters (the S12 EV responder of the first two runs; the reads are not published) showed no error during either run; one noise flag and one header error appeared between the two runs, while the commander was being re-flashed and reset (not shown to be the cause).
* **The responder role** (`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-responder/`), the board as the EV node under an S12 master (a scratch master image for the bench, with the S12's own pilot driver floated, see the table): 625 s, 625 snapshots, 52 291 headers; the board received 26 145 frames without error and sent 26 145 responses, **all twelve error counters 0 in every snapshot**, no tick merged, no divider failure. The break another node sends arrives as its character before its flag, as the board's own does, and the HAL's wait takes the flag (`brk_wait_miss` 0). The scope shows the board's first response byte 222 to 262 us after the PID and, as the lowest level of each byte after the PID, 0.2 to 1.0 V in the record's two decodes; the tap logged 50 352 frames in 600 s and flagged 48 of the 12 588 frames the board answered with its version list (0.38 %) for one data bit read high, none of the board's other frames and none of the master's; the board's own read-back saw none (cause not determined). **The S12 master did not accept the responses on the S12 board as populated for the EV role** (its receive flag for the frame never set): that board's LIN node reaches the pilot wire only through a diode, so it cannot see another node's low bits, which is the board and not the port or the response timing. After a bench rework that ties the node to the wire the master accepted them: the version negotiation completed (version 2, LIN established) and the Init schedule ran for 627 s with **all twelve error counters of the board at 0** (55 257 headers, 24 560 frames received, 30 696 sent). The Init did not complete, because the bench application supplies no EV ratings (the master's Init status is Error); Op was not reached. In that run the tap flagged 308 of 5 892 EvStatus frames (5.2 %) with the expected data bytes and no other frame type, and it flags frames only when the board is the responder (none of 133 091 frames with the board as commander); the board's read-back saw none, and five 2 s scope captures (about 880 frames, 97 EvStatus) show every checksum correct, recessive levels at 11 V or more, dominant levels at 1.8 V or less and every edge within 3.6 us of the bit grid, so the flags are not on the wire at the scope's probe point (cause in the tap not determined).

**What the part settled.**

| # | result | how | what changed in the port |
|---|---|---|---|
| O-1 | In LIN mode the break the HAL sends (about 13 bit times, looped back to its own receiver) is flagged at about 11 bit times, so the 16 of `STAT`'s text does not apply to it, and **its character (0x00 with a framing error) is in the receive FIFO by 10.25 bit times in, before the flag**; the flag follows within 29 to 40 us of the HAL's first look at the entry | the HAL's trace ring (`LINP_FC_TRACE_DEPTH`: STAT and FIFO reads with the counter), then the wait's own maximum (`bwaitmax`) | `LINP_FC_BREAK_CHAR` defaults to 1 and the HAL waits, bounded, for the flag before it decides that a zero character is a break's (5.3); the models push the character first |
| O-2 | the commander's break (`LINP_FC_BREAK_MODE` 0: `TXBRKEN` and a dummy character) is accepted by the S12 responder as a break in every header of the runs; the HAL's backstop never fired (`brk_clr` 0), so the receiver's report of the end released `TXBRKEN` each time | counters and the tap | none. **Measured later on the wire** (`tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/`): the break 675.6 us median at a 6 V threshold (13 of the board's own bit times, a little short of 13 nominal ones) and the delimiter 50.2 us at 6 V, 54.6 us at 40 % of the recessive level; both are open points of that record |
| O-4 | `DELTARXBRK` is set at both edges of the break; the read-then-clear lost no break in the runs | the trace; zero `brk_late`, zero engine errors | none |
| O-5 | writing `CLKUNLOCK` = 1 froze the clock configuration (5.1) (observed on a part; no published record) | the first image stopped at its first CTIMER access with the dividers still halted; without the write it ran | the port never writes it; read-back of every divider |
| (new) | the S12 board populated for the EV role cannot receive a slave's low bits as a master: its LIN node reaches the pilot wire only through a diode (the master pull-up resistor of the add-on is not fitted for the EV role), so the master never accepted the board's responses until that node was tied to the wire | the add-on's netlist, the scope, the S12 master's own link status before and after the rework | none: the port and its response timing were fine | `INTEGRATION.md` section 9 |
| (new) | with another node's pilot driver holding the wire at 12 V as well, the board's LIN driver pulled the wire to 2.6 V only and its receiver lost its own echo: every response was aborted by the echo watchdog within 3 ms and counted (`wd_fire`, a read-back error), never silent, never a hang; with that driver floated the lowest level of each byte after the PID is 0.2 to 1.0 V (the responder record's two decodes) and every response is a whole frame | the bench scope on the pilot wire, the HAL's counters | none: the port behaved as designed; `INTEGRATION.md` section 9 |
| (new) | a line held dominant at INIT: `RXBRK` reads 0 right after INIT, and `DELTARXBRK` with `RXBRK` = 1 follows after the INIT call while the line is still held, with `STAT.START` clear; a break the line enters while the receiver is on shows `START` (and `FRAMERRINT`) before its flag. Observed on a part; no published record: the port as it was counted one break more after the INIT, and the next frame was still heard | a held-line image on the bench, the HAL's trace ring and a scope on the wire | no break event from a flag while `START` is clear since INIT (5.8); the models' default reading |
| (new) | a CTIMER match does not set `IR.MRn` while `MCR.MRnI` = 0, and does with it set; the receiver takes in no entry at the reset divisor between `ENABLE` and the `BRG` write, with the line falling shortly before `BRG`. Observed on a part; no published record | the same image | none: the clear of a one-shot's flag when it is armed (5.2) and the second flush of INIT (5.8) stay as guards |
| (new) | the boot ROM's clock and flash wait states (5.1); the plain-image rule for the vector table (entries 8, 9, 10 and 13 must be 0, RM table 120) | read in the application at start; the manual's table, which the bench image's vector table follows | `INTEGRATION.md` sections 3 and 4 |

**Not settled, not run:** O-3 (level or edge interrupt of the receive FIFO), O-6 (not needed), O-7 (bit and byte time: measured on the wire from the sync field, 51.83 us median, 0.50 % faster than 19.2 kbit/s, at LIN's limit for a commander's clock, `tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/`, an open point of that record; the byte time was not measured), O-8 (wake-up pulse thresholds); `BRG` written with `ENABLE` = 0; breaks of other lengths; the completion of the Init schedule and Op with an S12 master (the bench application supplies no EV ratings); the cause of the tap's flags on responder-role frames (not on the wire); sleep and wake; errors injected on the wire; the hazard test (the bus held dominant, which the host proves by the echo watchdog); behaviour over temperature or supply. The label this earns is **bench-run as a commander against an S12 responder, and as a responder under an S12 master (version negotiation completed, Init schedule running and not completed)**, and no more; the status words stay those of `docs/HARDWARE-MATRIX.md`.
