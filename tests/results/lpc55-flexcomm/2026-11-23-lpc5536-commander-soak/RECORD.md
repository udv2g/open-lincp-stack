<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lpc55-flexcomm: LPC5536 as a LIN commander against an S12X responder, 10-minute soak with the break measured on the wire, 2026-11-23

Verdict: PASS for the soak: 600 s with every error counter of both nodes at 0 (the other node's by reads that are not published) and every frame decoded by a passive tap without a flag (the capture is not published). The board's own break, delimiter and bit time were **measured** on the pilot wire for the first time. The break and the bit time sit at the edge of LIN's numbers and the delimiter depends on the threshold used, so these are listed as open points, not as passes (below).

This record repeats the commander role of `../2026-11-10-lpc5536-commander/` with three differences:
- the commander image is built from a committed revision rather than a working tree;
- the schedule runs on the LDF's own 1 ms time base, where 2026-11-10 used 1.0833 ms;
- a scope was on the wire.

The build of the port alone is `../2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/`.

**What is not published.** The following are kept out of this repository, as on 2026-11-10, because they name lab machines and paths:
- the bench application (a probe that prints the engine's counters once a second; not an example application) and its build record;
- the flash, identity-check and lock logs;
- the other node's counter reads;
- the passive capture of the soak;
- the raw scope captures.

The images are identified by their hashes below. Nothing is claimed here that the published logs do not show, except in a row that says its log or capture is not published.

## What was run
- Repository commit: not published (the maintainers' development history is not public). The commander image was built from one revision of it, which holds the port as published here and the bench application. The image was built twice, byte-identical, on the bench host with the toolchain of the 2026-11-22 record.
- Patches applied to the core, in order (the eight of the host tests' list): `0001-commander-no-idle-sleep`, `0002-commander-flag-after-data`, `0003-s12-build-adaptations`, `0004-driver-event-guards`, `0005-sleep-and-idle`, `0006-commander-bus-activity`, `0007-no-tl-descriptor`, `0008-idle-through-timeouts` (`patches/`).
- Generated configuration (not published): the other node's LDF (the same file as on 2026-11-10), with LI0 the commander on slot 0 (Flexcomm 3). The schedule time base is **1 ms**, the LDF's own. The schedules are Ver (4 s), Init (4 s) and Op (60 s), repeating.
- Port files: the five sources and the headers of `ports/lpc55-flexcomm/`, with the shared `linp_cpu.c`, `linp_data.c`, `linp_engine.c`, `linp_seam.c` and headers of `ports/s12x-xgate/` (at that revision; now `ports/common/engine/`).
- The bench application (not published): clock set-up (12 MHz FRO, 1 flash wait state), a console on Flexcomm 7, SysTick as the application tick, and the board hook. The board hook mixes PIO0_2 and PIO0_3 to Flexcomm 3 and drives the on-board transceiver's enable high.

## Target
- **Board:** an LPC5536 evaluation board (LPC5536JBD100), powered from a 12 V lab supply. **No AC** was connected to the bench.
- **Physical layer:** LIN goes through the board's **on-board LIN transceiver**, supplied at about 6.5 V as LIN-CP requires (the rail was confirmed on the bench; no meter reading is recorded). Its LIN pin is on the pilot wire. The recessive level is the pilot's DC level behind its source resistor. The scope read the levels as **9.20 V recessive** (about the level of a state-B load on the wire) and **1.20 V dominant**.
- **Slot 0:** Flexcomm 3, TXD PIO0_2 and RXD PIO0_3 (function 1). The console is on Flexcomm 7 at 115200 baud. The Flexcomm function clock is the 12 MHz FRO with a divisor of 39 (19.2 kbit/s nominal). The tick is CTIMER2.
- **Interface used:** LIN on the pilot wire of SAE J3068 at 19.2 kbit/s.
- **Other bus nodes:**
  - an S12X EVSE controller running our own firmware (not published), as the responder, with the image of 2026-11-10 (its hash is under "Images and sizes"), flashed once.
  - a passive LIN tap with a software decoder that lists every frame with its checksum check.
  - the bench oscilloscope on the pilot wire (CH1).

## Tool versions
- Compiler and linker: arm-none-eabi-gcc (15:14.2.rel1-1) 14.2.1 20241119, `-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard`, as in `../2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/tools.log`.
- Flasher and debugger: LinkServer v25.12.83 (`flash ... load`, then `flash ... verify`, then a read-back whose sha256 equals the image's; then a reset through the probe).
- Host: Debian GNU/Linux 13, Python 3.13.5.
- Decoders of this record: `break_timing.py` (scope) and `frame_check.py` (console), both in this folder, standard library only.

## Commands
1. Flash of the other node, once. Not published.
2. Flash of the board, once: LinkServer `flash ... load <elf>`, `flash ... verify <elf>`, and a read-back of the first 16 152 bytes whose sha256 equals the image's bin. Not published.
3. Reset through the probe, with the console captured. Not published; it shows the banner and `sch=Ver`, `sch=Init`, `sch=Op` within 9 s and every counter at 0 through t=33 s.
4. Five untriggered 0.2 s captures of the pilot wire at 5 MS/s (CH1), decoded: `python3 -I break_timing.py capture-1 ... capture-5` -> `break-timing.log`.
5. **The soak, 600 s:** the console captured for 615 s (`soak_console.log`); the tap for 600 s (not published; sha256 8c0f37ae59bac4b6900290b26bc551dade5ebd5b9e0477ec849fc272f6c75012); the other node's counters read at the start, at +5 min and at the end (not published). Checked with `python3 -I frame_check.py soak_console.log` -> `frame-check.log`.

## Results
| item | result | log file | note |
|---|---|---|---|
| the image runs: banner, `l_sys_init` and `l_ifc_init` accepted, schedules Ver, Init, Op in turn and again | PASS | `soak_console.log`, `frame-check.log` | the printed schedule cycles Ver, Init, Op throughout |
| all twelve error counters of the engine 0 in every printed line, 617 lines (t = 92 to 708 s of the board's uptime) | PASS | `soak_console.log`, `frame-check.log` | `frame-check.log`: 0 failures |
| HAL counters `late`, `txdrop`, `wd`, `backstop` 0; `bwaitmiss` 0; `clkfail` 0; no tick merged or lost (`mrg`, `lost` 0); 1900 to 2100 ticks a second | PASS | `frame-check.log` | `bwaitmax` 473 counts; decision latency `dec` at most 3 952 counts |
| headers answered by the S12X responder | PASS | `soak_console.log` | last line: 67 828 headers, 40 096 frames received, 27 732 sent |
| the passive tap decodes every frame of a 600 s capture without a flag | PASS (capture not published) | | from the passive capture (not published): 57 682 frames, none marked as a bad checksum. The longest gap between the tap's read-outs is 72 ms. All twelve frame types of the schedules appear |
| the responder's own error counters during the soak | PASS (log not published) | | 0 at the start, at +5 min and at the end, as on 2026-11-10 |
| **the board's own break on the wire** (open point O-2 of `ports/lpc55-flexcomm/DESIGN.md` section 11) | **MEASURED** | `break-timing.log` | 94 headers in 5 captures: **675.6 us median (675.0 to 676.2) at a 6 V threshold, 12.96 to 12.98 nominal bit times**; 671.0 us (12.88 to 12.90) at 40 % of the recessive level. That is 13.03 of the board's own bit times (below). See open point 1 |
| **the break delimiter on the wire** | **MEASURED** | `break-timing.log` | **50.2 us median (0.95 to 0.98 nominal bits) at 6 V; 54.6 us (1.04 to 1.06) at 40 %**. See open point 2 |
| **the bit time on the wire** (O-7) | **MEASURED** | `break-timing.log` | from the sync field (5 falling edges = 8 bits): **51.83 us median (51.775 to 51.900), 0.50 % faster than 19.2 kbit/s** (0.35 to 0.59 %). See open point 3 |
| the levels on the pilot wire | MEASURED | `break-timing.log` | recessive 9.20 V, dominant 1.20 V in every capture, no clipped sample |
| a break from another node; the responder role; sleep and wake; errors injected on the wire; a line held dominant | NOT RUN | | not part of this run |
| the Init schedule completed with an S12 **master** (the responder role) | NOT RUN | | this run is the commander role. That open item of `docs/HARDWARE-MATRIX.md` needs a responder run with an application that supplies the EV's ratings |

## Images and sizes (hardware runs)
- **The commander image** (the bench application with the port): ELF sha256 **9e1e3f921193f56e36708cdc696855be1b8192081eb2380bec85f5973bea69b2**; `.bin` 16 152 bytes, sha256 **706ba5f4428600f19e84ea0ff41f67ce9f2214bed86c0f78013afff60ad08010**. Text 15 976, data 176, bss 3 480 bytes. It is not the 2026-11-10 image: the tick is 1 ms, and the banner has one more line naming the board hook.
- **The other node's image:** sha256 487fd4ca957c348dd5c756c9217955df5305866b5d5526fee807ed6a61848eee.

## Deviations and open points
1. **The break is 13 of the board's own bit times, which is a little short of 13 nominal ones.** The FRO runs 0.50 % fast at this divisor (point 3), so the hardware's 13-bit break is 675.6 us at 6 V against 677.1 us for 13 nominal bits. That is the same kind of shortfall as the S12 port's 676.0 us (`ports/s12x-xgate/INTEGRATION.md` section 10); the profile makes 13 bits a SHOULD for a UART that sends whole local bits (row LM-A3 of `docs/conformance/LIN-LAYER-MATRIX.md`). At 40 % of the recessive level the low phase is 4.6 us shorter again, because of the slow edges on the pilot wire.
2. **The delimiter is under one nominal bit at the 6 V threshold and over one at 40 %.** It depends on the threshold because the rising edge on the pilot wire is slow (a pull-up through the pilot's source resistor) and the falling edge is driven. At the UART pin it is one of the board's own bits. LIN asks for at least one nominal bit and ISO recommends two (row LM-A4). Which threshold the conformance test uses on a LIN-CP wire, and whether the port should lengthen its delimiter, is open. A capture at the TXD pin was not made (no probe was clipped there).
3. **The bit time is 0.50 % fast**, from the 12 MHz FRO with a divisor of 39 (+0.16 % by the arithmetic, so the FRO itself is about 0.34 % fast on this board). That is at LIN's ±0.5 % limit for a commander's clock. The per-header spread (0.35 to 0.59 %) includes the edge timing of a 200 ns sample grid. A clock with a tighter tolerance (crystal or trimmed) is an application choice. The port takes the frequency it is given.
4. **The tap's timestamps wrap at 1000 s** (from the passive capture, not published). The capture runs from 565.989 to 1165.958 s of its clock (599.97 s). It prints frames in groups as it reads them out.
5. **The console log begins at t = 92 s of the board's uptime.** The capture was started at the soak's start, after the board had been reset and checked. It has no banner, and every line of it is a counter line. Carriage returns were removed before hashing, as on 2026-11-10.
7. **Names changed for publication.** The two scripts and their logs were renamed after the run (`break_timing.py`, `break-timing.log`, `frame_check.py`, `frame-check.log`), with the usage lines of the scripts and the capture names in `break-timing.log` (`capture-1` to `capture-5`) changed to match, and the scripts' description of the capture files' source made generic; nothing else in them was changed.
6. **The 6.5 V rail of the transceiver** was confirmed on the bench, without a meter reading in this record.
