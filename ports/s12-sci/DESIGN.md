<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12 SCI port (byte engine from CPU interrupts): design

How the XGATE port's byte engine runs from CPU interrupts, for S12(X) parts that have no XGATE or in which the XGATE is out of the loop: which SCI block version each part family has and what differs between parts,
how the hardware layer is selected, who runs what, critical sections and atomicity, the CPU interrupt priority option, the tick, memory. The build and the bring-up checks are in [`INTEGRATION.md`](INTEGRATION.md).

Sources: the public MC9S12XE-Family Reference Manual Rev. 1.25 (**RM-XE**; chapters 1 device overview, 6 INT, 14 ECT, 18 PIT, 20 SCI, appendix D) and the MC9S12G Family Reference Manual Rev. 1.28 (**RM-G**; chapters 1, 6 INT, 20 SCI, 23 TIM),
the profile [`../../spec/lincp-profile.md`](../../spec/lincp-profile.md) (LP-n.m), [`../../docs/BENCH.md`](../../docs/BENCH.md) and the XGATE port's design [`../s12x-xgate/DESIGN.md`](../s12x-xgate/DESIGN.md).
Tags: **[RM]** a register or behaviour a manual states, **[HOST]** shown by the host models (they model the registers; they are not the part), **[BUILD]** from a compile or link, **[INFERRED]** a reading, not shown by anything.
Hexadecimal vector and register addresses are written `0x..` here; the manuals write `$..`.

## 1. The SCI block versions

Several SCI block versions are supported, so no version is hard-wired: this section is the basis of the layering of 1.3 and 1.4.

### 1.1 Which block version each part family has

| family of `docs/HARDWARE-MATRIX.md` | SCI block version | source | status |
|---|---|---|---|
| S12G: GN8 to GN48, G48, G64, **G96**, G128, G192, G240 and the A versions | **S12SCIV5**, revision 05.05 | RM-G chapter 20 (three SCIs on the G96, RM-G table 1-1) | **read** |
| S12XE: XEP100, XEQ512, XEQ384/XEG384, XEG256/128, XES384, **XET256**, XEA | **S12SCIV5**, revision 05.05 | RM-XE chapter 20 (eight SCIs in the family, four on the XET256, RM-XE table D-2) | **read** |
| S12P128, S12HY64, S12XHY, S12XS, S12XD, S12XF | the matrix says v5 (a secondary source) | no manual read | **not read** |
| S12Z: ZVL, ZVH, VR, ZVM*, ZVHY, ZVMA/B | the matrix says v6 | no manual read | **not read** |
| S08 (for the record): AW16A/AW60, SG32, SG8, DZ60, DZ128, EL32, MP16, LG32, SC4, RN60 | the matrix says v2/v4 | the S08 manuals that were available name `S08SCIV4` for the GW64, QL8 and SH32 (none is on the matrix); the S9S08RN60 manual's SCI chapter (three SCIs, `SCIx_BDH/C1/S1` naming) carries **no** block-version tag; for the others no manual was read | **not read** |

No register of a version that could not be read is guessed: a port to such a version starts from its manual. S12Z (`S12SCIV6`) and S08 SCI ports are separate, planned ports (`docs/HARDWARE-MATRIX.md`); this port does not build them and has the
layering ready for them (1.3, 1.4).

### 1.2 The two S12SCIV5 chapters, compared

Method [RM, mechanical]: both chapters were extracted with `pdftotext -layout`, page headers, footers and chapter running titles removed, and compared **word by word** (`difflib` on the token streams). Result: the two chapter-20 texts are **identical**: revision history (05.03, 05.04, 05.05 of 2010-06-03), features, block diagram, register summary and all fifteen register descriptions, the functional description (baud generator, transmitter, receiver, break, wake-up, IrDA, loop, single wire), the reset and interrupt sections. The only differences are page numbers, the running header, two table captions that moved across a page break and a glyph (`÷16` against `16`). Everything a port needs from the SCI is therefore the same in the two chapters; the table gives it once, with the places where the **parts** differ in what surrounds the SCI.

| item | S12SCIV5 as both manuals give it | where the two parts differ |
|---|---|---|
| register map (offsets from the block base) | `SCIBDH/ASR1` 0, `SCIBDL/ACR1` 1, `SCICR1/ACR2` 2, `SCICR2` 3, `SCISR1` 4, `SCISR2` 5, `SCIDRH` 6, `SCIDRL` 7; `SCISR2.AMAP` selects the alternate set at 0 to 2 [RM 20.3.2] | none |
| status flags | `TDRE TC RDRF IDLE OR NF FE PF` in `SCISR1`; `RAF` in `SCISR2` [RM 20.3.2.7, .8] | none |
| which flag clears on which access | a flag of `SCISR1` that is set at the read of `SCISR1` clears on the next access of `SCIDRL` (read for RDRF, OR, NF, FE, PF; write for TDRE, TC); the alternate flags `BKDIF`, `BERRIF`, `RXEDGIF` clear by writing **1** [RM 20.3.2.7, 20.3.2.3] | none |
| the alternate register map | `SCIASR1` (`RXEDGIF`, `BERRV`, `BERRIF`, `BKDIF`), `SCIACR1` (`RXEDGIE`, `BERRIE`, `BKDIE`), `SCIACR2` (`BERRM1:0`, `BKDFE`) [RM 20.3.2.3 to 20.3.2.5] | none |
| 13-bit break out | `SCISR2.BRK13` = 1, then `SCICR2.SBK` set and cleared: one 13-bit break and at least one recessive bit [RM 20.3.2.8, 20.4.5.3] | none |
| break detect in | `SCIACR2.BKDFE`: the detector fires after 10 consecutive dominant bits for an 8-bit frame [RM 20.4.5.3] (LP-2.3: conformant for a crystal-clocked node, `T:break_detect_threshold`) | none |
| bit-error (collision) detect | `SCIACR2.BERRM1:0` (sample at the 9th or 13th time tick), `BERRIE`, `BERRIF`; the transmitter stops until the flag is cleared [RM 20.4.5.5] | none |
| baud divisor, fractional baud | `SBR[12:0]` in `SCIBDH:BDL`, rate = bus clock / (16 x SBR); an integer divisor, **no fractional baud** (the IrDA `TNP` field is the pulse width, not a rate) [RM 20.3.2.1, 20.4.4] | the **bus clock** differs by application: 48 MHz is typical on an XET256 (divisor 156), 24 MHz on a G96 (78): +0.16 % on both |
| interrupt sources of the block | one request for `TDRE`, `TC`, `RDRF`, `IDLE`, `OR` (each with its own enable in `SCICR2`), and, through the alternate registers, `BKDIF`, `BERRIF`, `RXEDGIF`; one vector per SCI [RM 20.5.3] | the **vector addresses**: SCI0 0xD6 and SCI1 0xD4 on both, **SCI2 0x8A on the XE and 0xC2 on the G** [RM-XE table 1-14, RM-G table 1-35]; the XE's SCI3 0x88, SCI4 0x86, SCI5 0x84, SCI6 0xC2, SCI7 0x56 |
| wake-up and low power | receiver wake-up by idle line or address mark (`RWU`); the SCI interrupt wakes the CPU from stop and wait on both parts [RM 20.4.6.6; vector tables] | none; **not used by the port** (the engine detects the wake-up pulse as a byte or a break, LP-8.5) |
| instance count | the block is instantiated per part | XE family eight, **XET256 four** (RM-XE table D-2; the port's part table gives SCI0 to SCI2); **G96 three** (RM-G table 1-1) |
| base addresses | 8 bytes per instance [memory maps] | XE SCI0 0x00C8, SCI1 0x00D0, **SCI2 0x00B8**, SCI3 0x00C0, SCI4 0x0130, SCI5 0x0138, SCI6 0x0330, SCI7 0x0338 [RM-XE table 1-1]; G SCI0 0x00C8, SCI1 0x00D0, **SCI2 0x00E8** [RM-G table 1-3] |

What the table says: **one SCI register model, two part tables.** The SCI's registers, flags, sequences and quirks are one thing; what differs between the parts is *around* the SCI: base address and vector of SCI2 (and the instance count), the bus clock, the interrupt module, and the timer that counts the 500 us tick:

| around the SCI | MC9S12XET256 | MC9S12G96 |
|---|---|---|
| interrupt module | **S12XINTV2** (RM-XE chapter 6): each vector has `INT_CFDATA` (RQST: CPU or XGATE; PRIOLVL 1 to 7), a request is taken if its level is above the CPU's processing level and I is clear (RM 6.4.2); `INT_CFADDR` 0x0127, `INT_CFDATA0..7` 0x0128 to 0x012F | **S12SINTV1** (RM-G chapter 6): "each I bit maskable interrupt request is assigned to a fixed priority level", ordered by vector address, **no configuration registers** (only `IVBR`); nesting only by an ISR that clears I (RM 6.5.2) |
| 500 us tick | PIT channel 0, 16-bit load + micro timer: period = (PITMTLD0+1) x (PITLD0+1) / f_bus, auto-reload, flag `PTF0` (RM-XE chapter 18; the XET256 has the four-channel PIT, table D-2); vector 0x7A | **no PIT in the S12G family** (chapter list of RM-G: only TIM16B6C and TIM16B8C): an **output compare of the TIM** (the G96 has the 8-channel TIM16B8C): the compare register `TCn` is advanced by one period at every interrupt; vector 0xEE - 2 x channel; the port uses channel 0 (`LINP_TICK_TIM_CH`) |
| free-running time stamp | ECT `TCNT` at 0x0044, 24 MHz (a 48 MHz bus with the prescaler at /2) | TIM `TCNT` at 0x0044, 24 MHz (a 24 MHz bus with the prescaler at /1) |
| bus clock limit | 50 MHz CPU bus (RM-XE 1.2 features) | 25 MHz (RM-G table 1-1) |

A port must not assume a PIT on the S12G family: the G96 has none.

### 1.3 Part and version selection (the layering that follows)

* **Registers of the SCI**: the S12SCIV5 offsets and bit masks are the HAL's (`linp_hal_s12sciv5.h` here, `linp_hal.h` of the XGATE port: the same numbers in two copies, which `tests/ports/s12-sci/sci_port_checks.py` compares), and the three register **sequences** the engine performs on the SCI (initialise, send a break, switch off) are macros of `ports/common/hal/linp_sci_v5.h`, shared, written in the HAL's names. Nothing else of the engine or the CPU side knows how an S12SCIV5 is programmed. (The sequences were inline in `linp_engine.c`; moving them changed no object code: the XGATE image is the same size, INTEGRATION.md section 5.)
* **HAL by version**: `ports/s12-sci/include/linp_hal.h` selects `linp_hal_s12sci<LINP_SCI_VERSION>.h` (default 5; a version without a file is `#error`, tested). `linp_hal_s12sciv5.h` maps the macros the shared sources use (`LINP_RD`, `LINP_WR`, the critical section, the tick, the interrupt routing, the doorbell) onto the register model and the part.
* **Part table**: `LINP_PART_XET256` or `LINP_PART_G96` (exactly one, `#error` otherwise): `linp_part_xet256.h` and `linp_part_g96.h` give base addresses, vectors and channels of the SCIs, the tick vector, the counter's address, whether the interrupt module has levels, the clock limit. One HAL serves both parts **because their SCI registers agree**; where they differ the difference is a table row or, for the interrupt module and the timer, one function set per part in `src/linp_hal_s12sci.c` (`linp_hal_tick_start`, `linp_hal_tick_ack`, `linp_hal_irq_route_*`, `linp_hal_irq_level`, `linp_hal_doorbell_*`).
* **A new SCI version** (S12Z `S12SCIV6`, an S08 SCI) is a new `linp_sci_v6.h` (its sequences), a new `linp_hal_s12sciv6.h` (its registers), its part tables, and a new register model for the host tests (`tests/ports/s12-sci/sim/`): **the engine, the CPU side and the seam do not change**. `tests/ports/s12-sci/check_layering.py` keeps it true: the shared sources name no part, no register address and no assembler.

### 1.4 The contract of a version's HAL (what a new SCI version must provide)

The byte engine (`ports/common/engine/src/linp_engine.c`) uses, from the HAL and the register model, exactly:

* register access `LINP_RD(p, off)` and `LINP_WR(p, off, v)` on an SCI instance `p` (its `base` is the part's), and the offsets `LINP_SCI_SR1`, `LINP_SCI_ASR1`, `LINP_SCI_DRL` of the status, the alternate status and the data register;
* the flags `LINP_SR1_RDRF`, `LINP_SR1_OR`, `LINP_SR1_NF`, `LINP_SR1_FE`, `LINP_ASR1_BKDIF`, `LINP_ASR1_BERRIF`, `LINP_ASR1_RXEDGIF` (logical names: a version whose bits sit elsewhere defines them elsewhere; one whose break-detect and bit-error flags are not in an alternate register defines `LINP_SCI_ASR1` as the register that has them);
* the three sequences `LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo)`, `LINP_SCI_SEQ_BREAK(p)`, `LINP_SCI_SEQ_DEINIT(p, was_on)` (a 13-bit break, break detect and bit-error detect enabled with their interrupts, receiver, transmitter and receive interrupt on); with `LINP_BREAK_BITS` 14 (this port's build setting, LITE.md section 4) the S12SCIV5 file gives a 14-bit break (BRK13 with SCICR1.M for the break character only) and its own `LINP_SCI_SEQ_PUT(p, b)`, which clears M before each byte; the engine is unchanged;
* `LINP_TIME16()` (a free-running 16-bit counter, 24 MHz), `LINP_XG_PIT_ACK()` (acknowledge the tick), `LINP_XG_NOTIFY_CPU(ch)` (the hand-off request), and in the host build `LINP_FHL()`.

The CPU side (`linp_cpu.c`) adds the hooks listed at the top of that file (`LINP_CMD_KICK`, `LINP_SCI_BASE_OF`, `LINP_IRQ_ROUTE_SETUP`, `LINP_IRQ_ROUTE_SCI`, `LINP_PIT0_SETUP`, `LINP_IRQ_LEVEL_OF`, `LINP_INIT_REFUSED_*`, `LINP_NEED_EVEN_BLOCKS`, the critical section pair): the XGATE port's meaning is the default in the file, this port's is in its HAL.

## 2. How the two ports share the engine

`ports/s12-sci/` **includes the XGATE port's sources**; it copies none. The engine (`linp_engine.c`), the CPU side (`linp_cpu.c`: the 17 `LIN_DRV_*`, the hand-off, the tick replay, the diagnostics), the seam (`linp_seam.c`), the shared blocks (`linp_data.c`) and every header of `ports/s12x-xgate/include` are compiled by both. Each such source is reached through a one-line wrapper in `ports/s12-sci/src/` that includes `linp_s12sci_config.h` first, so that `LINP_ENGINE_ON_XGATE` is 0, the part and the interrupt levels are known before the shared `linp_config.h` gives its `#ifndef` defaults. `ports/s12-sci/include` comes **before** `ports/s12x-xgate/include` on the include path: its `linp_hal.h` has the XGATE port's name on purpose, so the shared sources get this port's hardware layer; the wrappers refuse a build with the other order (`LINP_HAL_IS_S12SCI`).

What was changed in the XGATE port's files to allow this, **every change a move or a hook, none in behaviour** (the host tests of the XGATE port pass unchanged; the XGATE image of an example project is **3050 bytes of `XGATE_CODE` and 338 free in `RAM_FC` before and after** [BUILD]):

* `ports/common/hal/linp_sci_v5.h`: the three register sequences that were inlined in `sci_init`, `sci_break` and the DEINIT branch of the engine, now macros of this file used at the same places (statement lists, no `do { } while (0)`: the XGATE compiler reports a constant loop condition);
* `ports/common/engine/src/linp_cpu.c`: hooks for what differs (`#if LINP_ENGINE_ON_XGATE` gives the XGATE port's own values, so its code is the same text): the command kick inside the critical section, the base address of an SCI, the interrupt routing, the alignment rule, what `LIN_DRV_Init` refuses for, the level the diagnostics report;
* `ports/common/engine/include/linp_shared.h`, `ports/common/engine/src/linp_data.c`: the `SHARED_NEAR_DATA` section pragma only when the engine is on the XGATE (a CPU build needs no named section).

The diagnostics are the same structure (`linp_diag.h`), so one console command that prints them serves both ports; the fields that mean something else here are `xgprio` (the CPU interrupt level of the SCI's vector, 0 on the G96 which has none), `xgie` (always 1) and `thr_max` (the longest run of the engine in an interrupt, TCNT ticks).

## 3. Who runs what

| Context | Runs | Level | Notes |
|---|---|---|---|
| **SCI interrupt** of each LIN SCI (`LINP_isr_sci0/1/2`) | the byte engine `linp_engine_sci` (break, sync, PID, response bytes with read-back, framing, overrun, noise, bit errors, wake pulses), then, at the RTI's level, the **hand-off**: `linp_cpu_handoff()` turns the events the engine posted into the core's callback, in the same interrupt | 1 (the RTI's reset level) by default | the callback's decision (send, receive, ignore) is a command that runs at once, inside the callback, so the response starts without leaving the interrupt |
| **tick interrupt** (`LINP_isr_tick`) | `linp_engine_tick` (acknowledge the timer, count the tick, count merged time-outs), then `linp_cpu_tick()` (the core's timeout service once per tick the engine counted, the idle supervision) | 1 | PIT channel 0 on the XET256, TIM channel 0 on the G96 |
| **RTI interrupt** (the application's) | `l_sch_tick` and the application's own state machine call into the core; `LIN_DRV_MasterSendHeader` makes a command | 1 | not part of the port; its period is the application's business |
| **main loop** | `l_sch_set`, `l_ifc_init`, `l_ifc_goto_sleep`, signal writes | 0 | can be preempted by the three above: gap G-4b of the profile, unchanged from the XGATE port |
| **doorbell interrupt** (`LINP_isr_doorbell`, only when the LIN interrupts are raised above the RTI's level, section 5) | `linp_cpu_handoff()` and `linp_cpu_tick()` | the RTI's | rung by the engine's interrupts |

The XGATE port's rings stay: a command written by the CPU side is taken by the engine, an event posted by the engine is served by the hand-off. Without a coprocessor they cost RAM and no wait: the command producer runs the engine's command entry itself before it leaves its critical section (`LINP_CMD_KICK`), so the ring is empty again when `cmd_post` returns, and the event ring holds only what the engine posted between two hand-offs.

## 4. Critical sections and atomicity (LP-10 re-derived)

**The rule that carries over** (section 3.1 of the XGATE port's design): every shared field has one writer (`W:CPU`, `W:XG`, `W:INIT` in `linp_shared.h`). With no coprocessor the two "sides" are contexts of one CPU, and the engine is entered from exactly three places, all with the **I bit set**: an SCI interrupt, the tick interrupt (the hardware sets I on interrupt entry; nothing in this port clears it), and the command producer's critical section (`LINP_IRQ_SAVE` / `LINP_CMD_KICK` / `LINP_IRQ_RESTORE`: `tpa; staa; sei` ... `ldaa; tap`). So **the engine never runs in two contexts at once and never preempts itself**: the host models stop the run if it is entered with I clear or entered while it runs (`critical`), and compare the ownership of every field at every entry and exit (`ownership`).

Which context may touch which object:

| object | SCI interrupt | tick interrupt | RTI interrupt | main loop | doorbell |
|---|---|---|---|---|---|
| engine fields of `linp_inst_t`, `linp_glob` (W:XG) | writes (engine) | writes (engine, `tick`) | reads (status calls); a command entry writes them only inside the engine | reads (diagnostics); same | reads |
| command ring and its head (W:CPU) | writes (callback's decision) | writes (response timeout abort) | writes (`LIN_DRV_MasterSendHeader`) | writes (`l_ifc_init`, sleep, wake) | writes |
| event ring tail (W:CPU), `cpu[]` state, the core | reads the ring, runs the core (callback) | runs the core (timeout service) | runs the core (`l_sch_tick`) | runs the core (API) | runs the core |
| SCI registers | engine only | none | none | none | none |
| the tick timer's registers | none | engine (`linp_hal_tick_ack`) | none | none | none |

* **Command ring**: producers in every context, all inside the critical section; the single consumer (the engine) runs inside the same critical section, so the ring is empty when the section ends. `LINP_CMD_SPIN` is never needed.
* **Event ring**: single producer (the engine, always with I set), single consumer (the hand-off, in an interrupt). At the RTI's level the hand-off runs in the interrupt that posted, so no event outlives its interrupt except one posted inside the callback (a received response completes inside a decision), which the same drain loop picks up before it returns.
* **The core** runs from the RTI interrupt, the SCI interrupt, the tick interrupt and the main loop. **Interrupts at one level never preempt each other** (RM-XE 6.4.2: a request needs a level *above* the processing level; RM-G 6.5.2: no nesting without `CLI`); so the three interrupt contexts are one context against each other, which is the single-context assumption of the core (section 3.1 of the XGATE port's design). The main loop, at level 0, can be preempted by any of them: gap G-4b, **not worse than the XGATE port's** (there too the hand-off interrupt preempts the main loop) and still the application's to avoid.
* **Raised LIN level** (section 5): the engine's interrupts run at the higher level and **only** run the engine; the core's callbacks and the timeout service wait for the doorbell, whose level is the RTI's, so the core still runs in one level only.
* **Reads of engine fields from other contexts** (`LIN_DRV_GetReceiveStatus`, `GetTransmitStatus`, the diagnostics) are byte reads of single-writer fields; a torn pair (`n`, `k`) is tolerated as in the XGATE port.
* `LIN_DRV_EnableIRQ` / `DisableIRQ` mask the hand-off and the tick of one instance; they do not stop the engine (section 3.10 of the XGATE port's design). `LIN_DRV_EnableIRQ` queues no nudge here: what was held back is served by the next SCI or tick interrupt, within 500 us.
* The lint `tests/ports/s12x-xgate/check_single_writer.py` **passes as it is** on the sources both ports compile (72 tagged fields, 81 writes, 0 problems): the order it checks (entry complete, then the index moves, then the engine is asked) is the order of `cmd_post` with `LINP_CMD_KICK` where the XGATE port has the trigger. `tests/ports/s12-sci/check_layering.py` is the lint of what this port adds.

## 5. The CPU interrupt priority (build-time option)

`LINP_SCI_IRQ_LEVEL` and `LINP_TICK_IRQ_LEVEL`, default **1**: the RTI's reset level. Raising them is a one-variable change; which one to use is the application's choice (INTEGRATION.md section 4).

* **Level 1 (the pure comparison).** The SCI interrupt waits for an RTI pass in progress: an RTI routine that clears I to allow nesting still runs at IPL 1, and a request must be *above* the IPL (RM-XE 6.4.2). A byte is 521 us; one application's RTI pass was measured to hold off interrupts for 193 us; a hold-off that ends more than a byte time after the first byte it delays overruns the next. The host test `an_rti_pass_longer_than_a_byte_costs_a_byte_unless_the_level_is_raised` shows both edges [HOST]: 600 us costs nothing, 1100 us loses a byte (`ovr` counted, the frame fails, the link recovers).
* **How to raise it, MC9S12XET256 (S12XINTV2).** Write the vector's `INT_CFDATA` with RQST = 0 and PRIOLVL = the level: `INT_CFADDR` (0x0127) = vector & 0xF0, `INT_CFDATA[(vector & 0x0F) >> 1]` (0x0128 + n) [RM-XE 6.3.2.3, 6.3.2.4]; the port does it for each LIN SCI at `LIN_DRV_Init` and for the tick and the doorbell at its first init (`linp_hal_irq_route_*`), **also at level 1**, which makes it take a vector back that an XGATE set-up routed to the XGATE (RQST = 1): `a_stale_xgate_route_is_taken_back`. Choose a level above the RTI's and **below the level of any console or tunnel SCI of the application** (2 or 3 when those are at 4): an equal level does not preempt, so a LIN interrupt at 4 would hold off the console and the console the LIN byte.
* **How, MC9S12G96 (S12SINTV1): it cannot.** There are no priority registers; the order is the vector address and nothing nests unless an ISR clears I (RM-G 6.4.2, 6.5.2). The build refuses a level above the RTI's (`#error`, tested). The vector order puts the RTI (0xF0) above the TIM channels (0xEE..0xE0) above SCI0 (0xD6): when both are pending the RTI goes first, and none interrupts the other **unless the RTI routine clears I**.
* **What a raised level costs the RTI and the core.** With the LIN SCI above the RTI's level and the RTI routine clearing I, the SCI interrupt preempts the RTI pass. The engine is harmless there (it never calls the core). The **core's callback is not**: it would run on top of `l_sch_tick`, in the middle of core code, which the core's non-atomic state forbids (gap G-4). So the port **defers** the callbacks and the timeout service to a **doorbell at the RTI's level**: the engine's interrupts and the tick interrupt run only the engine (`LINP_RAISED`), post, and ring; the doorbell interrupt, at the RTI's level (so it cannot start inside the RTI pass), serves them. Consequences: a raised build **does not shorten the latency of the response**; it keeps the engine and the SCI from losing bytes while the RTI runs, and the response to a PID that arrives during an RTI pass starts when the pass ends (the engine holds the response bytes meanwhile: section 3.4 of the XGATE port's design). Costs: one more nested stack frame on top of the RTI's deepest path (the first place to look on a stack overflow), the engine's run time (about a byte's interrupt) added to the RTI pass for each byte that arrives in it [INFERRED, not measured], and a PIT channel for the doorbell (channel 1, vector 0x78, which must be free in the application; it free-runs with a period of 1 us and its interrupt enable is the bell, RM-XE 18.3.0.5). **Tested on the host** (`SciBench*Raised`, `SciOwnScenariosRaised`): every bench scenario passes; `callbacks_run_in_the_expected_interrupts` shows that no event reaches the core outside the doorbell; the hold-off scenario shows no byte lost while the callbacks wait.
* **Time stamps and the tick's level.** The tick at a raised level is not held off by the RTI, so the engine counts every tick and the CPU side replays what it ran late (`tick_replayed`); at level 1 a tick held off for more than a period is merged by the PIT (the TIM's compare is a counter wrap away) and the engine counts it as merged (`tick_merged`, part of `tick_lost`: the core's timeouts ran slow by that many; section 6).

## 6. Timing and the SCI's behaviour

* **Latency** [HOST for the structure, no hardware figure]: an SCI interrupt at the RTI's level starts after the RTI pass in progress, then runs the engine and the hand-off in one go; the decision of the callback becomes a command that runs inside the callback, so the response starts without leaving the interrupt: the decision latency `dec_max` is the callback's own run time (0 on the host, which has no instruction time) where the XGATE port's was the hand-off interrupt's (101 to 274 us measured on a part, XGATE port INTEGRATION.md section 6). The response space on the wire shrinks by about that much [INFERRED]; a part decides.
* **The timeout tick.** XET256: PIT channel 0, micro timer 0 with load 0, 16-bit load = bus cycles per 500 us - 1 (23999 at 48 MHz), auto-reload, flag `PTF0` write-1-to-clear [RM-XE 18.3, 18.4]; the interrupt is a CPU interrupt (the vector's `INT_CFDATA` has RQST clear). G96: TIM channel 0 as an output compare with its pin disconnected (`OCPD`): at each interrupt `TC0` advances by one period from its **own last value** (`LINP_TCNT_PER_TICK`, 12000 counts of 24 MHz), the flag `C0F` is cleared with a plain store of its own bit (`TFLG1` clears by writing 1: a read-modify-write would clear every other pending flag), and a compare that this leaves in the past (the interrupt ran more than a period late) is moved on by whole periods, at most five, so the next match is not a counter wrap (2.73 ms) away. The timer module's `TSCR1.TEN` and `TSCR2.PR` are the application's: the port needs TCNT at 24 MHz and touches only its own channel's bits (`the_tick_timer_leaves_the_applications_bits_alone`).
* **A held-off tick.** The engine's lateness detector compares TCNT time stamps (section 3.6 of the XGATE port's design) and counts every whole period a tick ran behind as `tick_merged`; it works in 16 bits and **cannot count a lateness of 1.36 ms or more** (the difference aliases and reads as "earlier than the reference"): a longer hold-off is visible only against wall time.
* **Break and wake-up.** The SCI's break detector fires after 10 dominant bit times (RM 20.4.5.3), the standard asks a slave 11 and a commander 13: the port accepts 10 and up, LP-2.3 (`break_length`, `T:break_detect_threshold`). A wake-up pulse arrives as a byte whose low nibble is 0 (a pulse above 234 us, sampled at RT8 to RT10) or as a break (10 bit times or more), 9.5 to 11 bit times after its falling edge: `wake_pulse_uart` runs 100 us to 6 ms with the UART's own timing (`T:wake_pulse_thresholds`).
* **Divisors.** 19.2 kbit/s from 48 MHz is 156 (19230.8 bit/s) and from 24 MHz is 78 (19230.8): +0.16 % on both; the port computes it from `LINP_BUS_HZ` and refuses an instance that misses by more than 0.5 % (commander) or 1.5 % (responder) (`T:baud_divisor_tolerance`, tested for both parts' clocks and for 20.1216 MHz and 9.984 MHz).
* **Idle window** (`T:idle_window_from_transition`): the bench's `responder_idle_sleep_window` runs the seven kinds of last event and the 4000 and 9999 ms configurations on both parts, with the model's last transition as origin: 4 s < t < 10 s.

## 7. Memory

The port's own RAM is the XGATE port's: `linp_inst_t` 300 bytes per enabled SCI, `linp_glob` 104, the CPU side's state about 195 (all with the 16-entry traces); it does not shrink without the coprocessor because the rings are the seam between the CPU side and the engine. What the CPU build saves is the XGATE image and the stack and vectors of the coprocessor: `RAM_FC` (3502 of 3840 bytes in the XGATE build) and the XGATE-visible section. The figures, measured, are in INTEGRATION.md section 5.

**The G96 does not link with the default configuration** in an example application that had 962 bytes of RAM for LIN [BUILD, INTEGRATION.md section 5.2]: 8 KB of RAM, one SCI, core and tables 444, port 543 (`linp_inst_t` 300, `linp_glob` 104, CPU side 139: the CPU side is sized to the part's SCIs, `cpu[]` entries only up to the highest SCI of the build), 987 in all, so 25 bytes more than there are (`L1102`, out of allocation space in `RAM`). The options, none of which changes behaviour: `LINP_CMD_DEPTH=2U` and `LINP_EVT_DEPTH=4U` (a CPU build empties the command ring before `cmd_post` returns, so depth 2 holds the one command; the event ring holds what one interrupt posts between two hand-offs, depth 4 holds three): **links with 103 bytes free**; and `LINP_TRACE_DEPTH=0U` as well (both trace rings off, the counters stay): **297 free**. The same for two commanders, and what it takes to fit them: [`RAM-STRATEGY.md`](RAM-STRATEGY.md). The host runs every bench scenario and every own scenario on both.

## 8. Alternatives considered

* **A second engine for the CPU** (a plain interrupt-driven state machine without rings): smaller by about 200 bytes of RAM per SCI, but a second copy of the engine to keep equal to the XGATE one; the shared engine is what makes a bench result on one port count for the other. The ring depths are the knob.
* **Calling the callback from the RTI** after the engine posted (no hand-off in the SCI interrupt): adds up to an RTI period to every response (about a millisecond in an example application); the standard's response space would be eaten.
* **The doorbell as the RTI's own call** (the application calls `linp_cpu_handoff()` from the RTI): a deferral of up to one RTI period for the raised build; PIT channel 1 is immediate. A part with no free timer interrupt would use this.
* **Raising the G96's LIN interrupt** by clearing I in the RTI routine: possible in the application, not in the port; it would nest the core's callback over `l_sch_tick`.

## 9. What this port does not do

Ports to the S12Z and S08 SCIs (the layering is ready for them, 1.3), other UARTs (LPUART, FLEXCOMM, STM32 USART), auto-baud, low-power use of the SCI's wake-up from stop, sleep and wake of the open-core build on a part, and the G96's second and third SCI as LIN interfaces in a measured build of the open core (supported by the part table and tested on the host). Two commanders on the G96 with the lite core are the lite build, [`LITE.md`](LITE.md). The open-core build has run on an MC9S12XET256 as a J3068 commander and as a J3068 responder against a J3068 reference node, an hour each with no sleep and wake ([commander](../../tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md), [responder](../../tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md)).
