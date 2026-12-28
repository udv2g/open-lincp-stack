<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# LPC55 FLEXCOMM port (byte engine from CPU interrupts): integration guide

How to build this port into an application for an LPC5536 that runs the byte engine from CPU interrupts. The design is in [`DESIGN.md`](DESIGN.md); the general route for any MCU is [`../../docs/PORTING.md`](../../docs/PORTING.md); the validation ladder is [`../../docs/PORT-AND-TEST-LADDER.md`](../../docs/PORT-AND-TEST-LADDER.md). The engine,
the CPU side and the seam are the shared sources of [`../common/`](../common/), which the XGATE port compiles too ([`../s12x-xgate/INTEGRATION.md`](../s12x-xgate/INTEGRATION.md)); read that guide's sections 2 and 6 for the core, the patches and the generated configuration, which are the same here.

**Status.** **Tested** on hardware as of `168a95c`, LPC5536, 2026-12-11 (the responder of the S12 SCI lite build's hour-long soak, with sleep and wake: [record](../../tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md); commander runs are on earlier builds: `README.md`). The first runs on a part, as a commander against an S12 responder and as a responder under an S12 master (stage 5, records [`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/`](../../tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/RECORD.md), [`.../2026-11-23-lpc5536-commander-soak/`](../../tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/RECORD.md) and [`.../2026-11-10-lpc5536-responder/`](../../tests/results/lpc55-flexcomm/2026-11-10-lpc5536-responder/RECORD.md): `DESIGN.md` section 13 says what was run, what it settled and what it did not reach: in the responder role the S12 master accepted the board's responses once its LIN node was tied to the wire, the version negotiation completed and the Init schedule ran with the board's counters at 0; the Init did not complete (the bench application supplies no EV ratings); the board's own break, delimiter and bit time were measured on the wire in the soak and are open points of its record). This guide says what the build needs and what to measure; the sizes are those of the build for the target (section 5); the latencies measured on the part are in `DESIGN.md` 13, the others are marked **[TO MEASURE]**. Status words as in [`../../docs/HARDWARE-MATRIX.md`](../../docs/HARDWARE-MATRIX.md).

## 1. What you get

```
ports/lpc55-flexcomm/include/   linp_flexcomm_config.h  linp_hal.h  linp_hal_flexcomm.h  linp_regs_lpc553x.h  linp_part_lpc5536.h  linp_board.h
ports/lpc55-flexcomm/src/       linp_hal_flexcomm.c  linp_isr_flexcomm.c  linp_engine_flexcomm.c  linp_cpu_flexcomm.c  linp_seam_flexcomm.c
ports/common/engine/include/    linp_config.h  linp_shared.h  linp_proto.h  linp_engine.h  linp_diag.h     (shared)
ports/common/engine/src/        linp_engine.c  linp_cpu.c  linp_seam.c  linp_data.c                          (shared)
```

* The three `*_flexcomm.c` wrappers include `linp_flexcomm_config.h` and then the shared source (the engine; the 17 `LIN_DRV_*` calls, the hand-off, the tick and the diagnostics; the three seam functions and the shared blocks).
* **Include path, in this order: `ports/lpc55-flexcomm/include`, `ports/common/engine/include`, and `ports/common/engine/src` for the wrappers.** No other port's directory is on it
  (`ports/s12x-xgate/include` has a `linp_hal.h` of its own; the wrappers refuse a build that finds it first, `#error`), and `ports/common/hal` is not needed.
* The core's `lin_driver.h` takes a few types from the SDK's `fsl_common.h`: use NXP's own if your project has the SDK, or `tests/stubs/fsl_common.h` (listed in `MANIFEST.toml`) if it has not.
* `linp_board.h` is the **board hook**: you implement `linp_board_lin_pins(slot)` (and, optionally, `linp_board_lin_phy(slot, on)`); the port holds no pin and no board fact.

## 2. Building with it

1. Compile the core with every patch of `patches/`, generate the configuration (`python3 -m lingen ...`, [`../../docs/GENERATOR.md`](../../docs/GENERATOR.md)), and add the port's nine sources (the five of `src/` here and, through the wrappers, the four shared ones, which must also be on the include path
   of `ports/common/engine/src`). The port's files are C90 and also build as C99; the build line of an Arm GNU toolchain is `-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard` plus your project's.
2. **The part's header.** A target build includes the SDK's device header by name (`#include "fsl_device_registers.h"`), used where your MCUXpresso SDK installs it:
   put the SDK's device directory of the part (with `fsl_device_registers.h` and `LPC55S36.h`), from SDK 25 also that directory's `periph1/` (the device header includes one header per peripheral from there), and its CMSIS include directory on the include path, and define the
   SDK's CPU macro of your part as the SDK's own projects do. The port takes the bases of the Flexcomm modules, of the tick's CTIMER, of SYSCON and IOCON, and the
   modules' interrupt numbers from that header (`FLEXCOMMn_BASE`, `FLEXCOMMn_IRQn`, `CTIMERn_BASE`, `CTIMERn_IRQn`, `SYSCON_BASE`, `IOCON_BASE`). A slot's Flexcomm module
   or the tick's CTIMER that the part does not have stops the build (`a LIN slot's Flexcomm module n is not on the part that the SDK's device header selects`). The port's
   part table (`linp_part_lpc5536.h`, the host models') is checked against the header at compile time (`linp_chk_fc0` ... in `src/linp_hal_flexcomm.c`): a build whose
   header gives the secure aliases (`0x5xxx_xxxx`, a TrustZone secure build) stops there, because the port is written for the non-secure addresses.
   `LINP_TICK_CTIMER` must be a plain number (`2`, not `2U`): the port pastes it into the SDK's names.
3. **Definitions** (with `-D` or in a header that comes before the wrappers; `linp_flexcomm_config.h` gives `#ifndef` defaults to the optional ones, so define yours before it, never after):

   | macro | meaning |
   |---|---|
   | `LINP_NVIC_PRIO` | **required, no default**: the NVIC priority (0 to 7, a lower number is a higher priority) of every context that calls the core: the LIN interrupts, the tick, and the code that runs `l_sch_tick` |
   | `LINP_SCI0_ENABLED` .. `LINP_SCI2_ENABLED` | which LIN slots exist (default: slot 0). The generator's `hardware` key is the slot number |
   | `LINP_SLOT0_FLEXCOMM` .. `LINP_SLOT2_FLEXCOMM` | **required for an enabled slot**: its Flexcomm module, 0 to 7 (two slots may not share one) |
   | `LINP_FC_CLKSEL`, `LINP_FC_CLKDIV`, `LINP_FC_HZ` | the Flexcomm function clock: default source 2 (the 12 MHz FRO), divider 1, 12 MHz. `LINP_FC_HZ` is what your choice gives, not above 48 MHz; the baud divisor is computed from it and the port refuses a clock that misses 19.2 kbit/s by more than 0.5 % (commander) or 1.5 % (responder): `DESIGN.md` 5.1 |
   | `LINP_TICK_CTIMER`, `LINP_CTIMER_CLKSEL`, `LINP_CTIMER_CLKDIV`, `LINP_CTIMER_HZ` | the tick's CTIMER (default CTIMER2 from the main clock, `LINP_CTIMER_HZ` 12 MHz, the reset state). `LINP_CTIMER_HZ` must be a multiple of 24 MHz or 24, 12, 8, 6, 4, 3, 2 or 1 MHz (`#error` otherwise) |
   | `LINP_BOARD_HAS_PHY_HOOK` | 1 = you implement `linp_board_lin_phy` (a transceiver enable); default 0 |
   | `LINP_FC_BREAK_MODE`, `LINP_FC_BREAK_BITS`, `LINP_FC_BREAK_CHAR` (default 1), `LINP_FC_BREAK_WAIT_BITS` (4) | the break options that bring-up settles: `DESIGN.md` 5.2, 5.3, 11 and 13 (O-1, O-2). The part pushes a break's character before its flag, so the default discards it and waits, bounded, for the flag; 0 for a part that pushes none |
   | `LINP_FC_CLKUNLOCK` (0) | 1 raises `SYSCON.CLKUNLOCK` around the port's clock writes. **Leave it 0 on the LPC5536: writing 1 froze the clock configuration** (observed on a part; no published record; `DESIGN.md` 5.1, O-5) |
   | `LINP_FC_TRACE_DEPTH` (0) | a bring-up aid: above 0, `linp_fc_trace_arm()` starts a ring of that many USART events (STAT and FIFO reads, FIFO writes, breaks) with the tick timer's counter at each, read with `linp_fc_trace(i)`; it measured the order of a break's character and flag |
   | `LINP_FC_ECHO_TICKS` (6), `LINP_FC_DRAIN_MAX` (4), `LINP_FC_POLL_MAX`, `LINP_FC_CLK_WAIT` | the port's bounds; the defaults are the design's |
   | the macros of `linp_config.h` | `LINP_FIRST_HEADER_LOST`, `LINP_TRACE_DEPTH`, ring depths ... as in the other ports |

   `LINP_BUS_HZ` of the shared sources is defined by the port from `LINP_FC_HZ`; defining it yourself to another value is an error. `LINP_RAISED` is not offered.
4. **A configuration the port cannot serve stops the build** (`#error` with the reason): no priority, an enabled slot without a Flexcomm module, a module above 7 or used twice, a function clock above 48 MHz, a timer clock that is not a whole scale of 24 MHz, `FCCLKSEL` 1 (documented two ways), a raised level. `tests/ports/lpc55-flexcomm/fc_port_checks.py` lists them (22) and checks each message.

## 3. Vectors, interrupts, priorities

The application's vector table (or startup file) names the port's routines; the port does not own it:

| routine | vector | notes |
|---|---|---|
| `LINP_isr_fc0`, `LINP_isr_fc1`, `LINP_isr_fc2` (enabled slots) | `FLEXCOMM<n>_IRQ` of the slot's module, IRQ 14 + n (module 3: IRQ 17, vector 33) | the engine, then the core's callback, repeated while the module holds more |
| `LINP_isr_tick` | `CTIMER<m>_IRQ` of `LINP_TICK_CTIMER` (CTIMER2: IRQ 36; 0: 10, 1: 11, 3: 13, 4: 37) | break one-shots, the tick, the echo watchdog, the core's timeout service |

**The vector table's reserved entries.** The boot ROM accepts a plain image only if the entries 8, 9, 10 and 13 of the table (the reserved ones, at 0x20, 0x24, 0x28 and 0x34) are 0 (RM table 120): fill them with 0, not with a default handler.

The port sets the **NVIC priority** of these interrupts to `LINP_NVIC_PRIO` and enables them (at `LIN_DRV_Init` for a slot, at the first init for the tick); it leaves every other interrupt alone. **Every context that calls the core must run at that priority**; an interrupt of the application at a higher priority may preempt the LIN interrupts and must not call the core. The core's callbacks
and the application's `l_sch_tick` then cannot preempt each other (`DESIGN.md` 3, 4).

## 4. Clocks and pins

* The port programs, per slot and at `LIN_DRV_Init`: the Flexcomm's function clock source and divider (releasing the divider, which resets halted), its bus clock gate and reset, and the USART function select. It programs the tick CTIMER's clock gate, source and divider at the first init. It does **not** program the main clock, the PLLs or the 96 MHz FRO (its output is off at reset): if you choose a CTIMER source that needs them, you start them first. It reads every divider back after writing it and never writes `CLKUNLOCK` (`linp_fc_diag(slot)->clk_fail` counts a divider that did not take; the tick timer is then not started).
* **The application sets the main clock and the flash wait states, in that order.** **[MEASURED]** The boot ROM hands over a core on the 96 MHz FRO (`MAINCLKSELA` = 3, `MAINCLKSELB` = 0, `AHBCLKDIV` = 0) with the flash at 8 wait states (`SYSCON.FMCCR` = 0x0090801A, `FLASHTIM` in bits 15:12). The default build counts the tick on the main clock at 12 MHz, so the application selects the 12 MHz FRO (`MAINCLKSELA` = 0, `MAINCLKSELB` = 0, `AHBCLKDIV` = 0) **and then sets the wait states for that frequency**: 1 up to 22 MHz (NXP's table, `CLOCK_SetFLASHAccessCyclesForFreq` in the SDK: `FMCCR.FLASHTIM` = n with the prefetch off, the flash controller's data word 0 = n and its command 2, wait for done, prefetch back on). Left at 8, the image had a decision latency of 284 us instead of 163 us and merged ticks (11 in 948 s in one build, about six a second in the next; `DESIGN.md` 5.1 and 13). A build that runs the core faster (a 48 MHz main clock, `LINP_CTIMER_HZ` 48 MHz, the function clock still from the 12 MHz FRO) needs the wait states for that speed.
* **Pins are yours**: `linp_board_lin_pins(slot)` muxes the USART's TXD and RXD pads (function number from the data sheet's pin description table; pull resistors, digital input mode, slew as your net needs). A pad's reset function may be a debug function with a pull-down: set it explicitly. The hook enables the clock of the IOCON and GPIO blocks it uses.
* A transceiver enable pin is yours: either your application drives it, or you implement `linp_board_lin_phy`.

## 5. Sizes

From the build for the target (arm-none-eabi-gcc 14.2.1, Cortex-M33, record `tests/results/lpc55-flexcomm/2026-11-30-lpc5536-arm-none-eabi-gcc-14.2/`), the open core, a generated configuration for two interfaces and the port, **every function linked and nothing garbage-collected**, with the shared sources' defaults (trace depth 16):

| | flash (code and constants) | RAM |
|---|---|---|
| three slots, -O2 | 19 628 bytes | 1 648 bytes |
| three slots, -Os | 14 340 bytes | 1 640 bytes |
| the smallest build (command ring 2, event ring 4, no trace), -Os | 13 876 bytes | 1 064 bytes |
| three slots, -O2, trace depth 128 (the host tests') | 19 632 bytes | 2 992 bytes |

Of the RAM, the shared blocks are 300 bytes a slot and the shared globals 104 bytes at trace depth 16 (6 bytes more for each further entry of the trace ring: 776 at depth 128), the HAL's own state 78 bytes for three slots. **Stack:** every frame is static; the deepest chain over the resolved calls is 352 bytes from the tick interrupt and 160 from a Flexcomm interrupt, plus the core's callback chain (272 bytes up to the application's callback), plus the hardware's exception frame (32 bytes; 104 if the FPU is on and lazy stacking applies), plus whatever the application's callbacks use. The figures are static sums, not a measurement on a part.

## 6. Bring-up checks, in order

Each with a scope or a LIN analyzer on the bus and the counters read from the console (`LINP_DiagGet`, the engine's counters; `linp_fc_diag(slot)`, the HAL's). The first four settle the open points of `DESIGN.md` section 11; do them before anything else, with nothing else on the bus.

1. **The clocks and the baud rate**: a bit is 52.08 us, a byte 520.8 us (O-7); the tick period is `TIME_OUT_UNIT_US` (read from a pin or a counter) and `tick_merged` stays 0.
2. **The break out** (O-2): its length (at least 13 bit times, 677 us), one recessive delimiter bit before the sync byte, no extra byte. Choose `LINP_FC_BREAK_MODE` by what you measure. If neither mode gives a clean break, stop and report: the manual's two descriptions of `TXBRKEN` have then both failed.
3. **The break in** (O-1): breaks of 10, 11, 12, 13 and 16 bit times from a pulse generator; the engine's `brk` count against what was sent; whether `brk_char` moves (a 0x00 + framing-error entry at each break) and `LINP_FC_BREAK_CHAR` accordingly.
4. **The FIFO interrupt, the status flags, the clock registers** (O-3, O-4, O-5): one entry left in the FIFO after a pass; the break counters against a break of known length; read-back of the clock select and divider registers after the write.
5. `l_sys_init` and `l_ifc_init` return 0; the node state is idle; the interrupt priorities are those the port sets (`LINP_DiagGet.xgprio` reads the slot's NVIC priority).
6. **Read-back**: the node's own break, sync and PID come back with no `LIN_READBACK_ERROR`; on the wire: sync 0x55, PID parity, the response and its checksum (classic for 0x3C and 0x7D, enhanced for the rest).
7. **The echo watchdog**: with the transceiver disabled, or the bus held dominant, a header ends in `LIN_READBACK_ERROR` within 3 ms, `wd_fire` counts it, no byte is left in the transmit FIFO, the chip stays responsive (ticks running, console alive), and the next header goes out; released, the bus recovers.
8. **Break order**: with other interrupts of the application running, `brk_late` stays 0 (a hold-off above 0.68 ms from the break would move it).
9. **Against a reference node**: the ladder's steps 4 and 5 ([`../../docs/PORT-AND-TEST-LADDER.md`](../../docs/PORT-AND-TEST-LADDER.md)): responder and commander, answers and absent and partial responses, timeouts at several phases, sleep and wake with pulses of 100 us to 6 ms (O-8), errors, a soak with the counters flat.

## 7. What the host models cannot show

Instruction time and the real interrupt latency; the real oversampled receiver and its thresholds; which of the readings of O-1 to O-5 the part has (the models have each, the part has one); the transceiver and the bus; preemption inside code. The port's documents say "not shown on the host" for each (`DESIGN.md` section 9).

## 8. The compiler

C90, `/* */` comments, no declarations after statements, no `inline`; also builds as C99 with gcc and clang. `<stdint.h>` is used (an Arm compiler ships it). The one inline assembly is the critical section in `linp_hal_flexcomm.c` (PRIMASK, `mrs`, `cpsid i` and `cpsie i`, GNU syntax); a syntax check on a machine that is not an Arm defines `LINP_FC_NO_ASM` and gets stubs that do nothing. **The port needs no library routine, but the shared CPU side does:** `linp_cpu.c` clears a block with a call to `memset` when it is built at `-O2` (and the compiler may turn a copy or clear loop of the application's start-up into `memcpy` or `memset`), so an application that links no C library provides them. Nothing in the port uses the FPU. Built and checked with arm-none-eabi-gcc 14.2.1 at `-O0` to `-O3` and `-Os`; other compilers (Arm Compiler 6, IAR) are not tried, and the one assembly statement is the place to look first.

## 9. Notes for a project

* One **NVIC priority for the core** (section 3). Give the console or any other application interrupt a priority that suits it; if it is above the core's, it must not call the core.
* **Keep every interrupt hold-off below about 0.68 ms** where a LIN break can arrive: the FIFO takes 8.3 ms of bytes, but a break and the bytes before it can change order beyond that (`DESIGN.md` 5.3).
* **The other node's LIN receive path is yours to check.** An S12 board populated for the EV role reaches the pilot wire through a diode and cannot receive a slave's low bits as a master; the master accepted the board's responses only after its LIN node was tied to the wire.
* **The wire's electrical state is yours.** Where another node's pilot driver holds the line at 12 V as well, check the dominant level at the board with a scope: on the bench, with two drivers on the wire the board's LIN driver reached 2.6 V and its receiver lost its own echo (every response aborted by the echo watchdog and counted: `wd_fire`, read-back errors, `tx_ok` flat); with one driver the lowest level of each byte after the PID was 0.2 to 1.0 V (`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-responder/`).
* The generator's `hardware` key is the slot; `LINP_SLOTn_FLEXCOMM` is the only place a Flexcomm module is named.
* `LIN_DRV_Deinit` switches the USART off and leaves the Flexcomm's clock and the NVIC enable as they are.

## 10. Limits

DMA, auto-baud, the USART's wake-up from a low-power mode, RS-485 and flow control, the fractional rate generator, a raised LIN interrupt level and other parts of the family are not supported (`DESIGN.md` section 10). The port claims only the parts it has been run on: the LPC5536, as a commander, and as a responder with an S12 master (Init not completed: `DESIGN.md` section 13).
