<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lpc55-flexcomm: LPC5536 as a LIN commander against an S12X responder, 2026-11-10

Verdict: PASS for the items that were run (all of them are the commander role). Everything the run did not reach is listed as NOT RUN below, with the reason.

This record stands behind the words "run on an LPC5536 as a commander against an S12 responder" in `docs/HARDWARE-MATRIX.md`, and only for the image and the arrangement described here. The port's findings from the run are in `ports/lpc55-flexcomm/DESIGN.md` section 13. The responder role has its own record, `../2026-11-10-lpc5536-responder/`; the compile-and-link record is `../2026-11-10-lpc5536-arm-none-eabi-gcc-14.2/`.

**What is not published.** The bench application (a probe that prints the engine's counters once a second; it is not an example application), the configuration files of the run, the flash and bring-up logs, the debugger scripts, the first soak, the passive capture of the soak and the other node's counter reads are not in this repository. The flash logs and the other node's reads name lab machines and paths, so they are left out rather than edited. The images are identified by the hashes below. Nothing is claimed here that the published logs do not show, except in a row that says its capture is not published.

## What was run
- Repository commit: not published (the maintainers' development history is not public). The run was made from a working tree of the port that had not been committed (the port, its tests and the bench application were new). The port files as published are those of `ports/lpc55-flexcomm/`; the bench application changed after this run (a responder variant and three more fields in the printed line were added), so a commander image built from today's sources is a different binary from the one that ran.
- Patches applied to the core, in order (the eight of the host tests' list): `0001-commander-no-idle-sleep`, `0002-commander-flag-after-data`, `0003-s12-build-adaptations`, `0004-driver-event-guards`, `0005-sleep-and-idle`, `0006-commander-bus-activity`, `0007-no-tl-descriptor`, `0008-idle-through-timeouts` (`patches/`).
- Generated configuration (not published): the other node's LDF and a TOML file, sha256 a0b527350d73491ab92d3bac28f0f94be9f76a00d9478180e77890a427e9992d (the file as the maintainers stored it later the same day; the copy the run used was not hashed): LI0 the commander on slot 0, LI1 inert, schedule time base 1.0833 ms, schedules Ver (4 s), Init (4 s) and Op (the rest).
- Port files: the five sources and the headers of `ports/lpc55-flexcomm/` with the shared `linp_cpu.c`, `linp_data.c`, `linp_engine.c`, `linp_seam.c` and headers of `ports/s12x-xgate/` (at that revision; now `ports/common/engine/`), plus the bench application (not published: clock set-up, a console on Flexcomm 7, the board hook, SysTick as the application tick). Definitions of the build: `LINP_SCI0_ENABLED=1 LINP_SCI1_ENABLED=0 LINP_SCI2_ENABLED=0 LINP_SLOT0_FLEXCOMM=3 LINP_NVIC_PRIO=2 LINP_BOARD_HAS_PHY_HOOK=1 LINP_FC_BREAK_CHAR=1 LINP_FC_TRACE_DEPTH=200`.

## Target
- Board: an LPC5536 evaluation board (LPC5536JBD100) with a LIN transceiver, powered from its USB debug link; no mains or AC supply was connected to the bench. Slot 0 on Flexcomm 3 (TXD, RXD on function 1), the transceiver enable driven high, the pilot output driven high early, the console on Flexcomm 7 at 115200 baud through the board's USB bridge. The application sets the main clock to the 12 MHz FRO; the Flexcomm function clock is the 12 MHz FRO with a divisor of 39 (19.2 kbit/s); the tick is CTIMER2 on the main clock.
- Clock frequency and baud rate were **not measured on an oscilloscope** (none was on the wire for this run): the other node's decoder and the passive tap's decoder accepted the frames, which bounds the baud rate to what both decoders tolerate and is not a measurement.
- Interface used: LIN on the pilot wire of SAE J3068 at 19.2 kbit/s.
- Other bus nodes: an S12X EVSE controller running our own firmware (not published), as the responder (its image is identified under "Images and sizes"), and a passive LIN tap with a software decoder (not published) listing every frame with its checksum. No J3072 frames were seen in the passive capture (not published): the pair was not in that stage.

## Tool versions
- Compiler and linker: arm-none-eabi-gcc (15:14.2.rel1-1) 14.2.1 20241119 with `-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard`; the build log is not published (it names build-host paths); the tool versions and options are those of `../2026-11-10-lpc5536-arm-none-eabi-gcc-14.2/tools.log`.
- Flasher and debugger: LinkServer v25.12.83 (`flash`, then a reset through the probe).
- Host: Debian GNU/Linux 13 (Linux 6.12), Python 3.13.5.
- Any other tool that changed a result: none.

## Commands
1. Flash of the other node, once -> not published.
2. Flash of the board, eight times in the day (the first six while the port was being brought up): LinkServer `flash ... load <elf>` each followed by a reset through the probe -> not published. The final commander image is the eighth.
3. Soak 2, the final image: reset the board, capture its console, run the passive tap for 600 s, read the other node's counters at the start and after 5 minutes -> `soak2_console.log`; the passive capture (sha256 16cd004f079ac6933f86153efeec4222a250a898055f0cce92bba157c2baa1c3) and the other node's counter reads are not published
4. The first 69 s of the final image from a reset, with the trace of one break: `con9.log`

## Results
| item | result | log file | note |
|---|---|---|---|
| the image runs: banner, `l_sys_init` and `l_ifc_init` accepted, schedules Ver, Init, Op in turn | PASS | `con9.log`, `soak2_console.log` | `sch=Ver`, `sch=Init`, `sch=Op` appear in the printed lines in that order |
| the commander's headers are answered by the S12X responder (responses received, the published frames sent) | PASS | `soak2_console.log` | in the last line (t=645 s): 33 723 frames received, 23 312 sent, 57 035 headers |
| all twelve error counters of the engine 0 in every printed line | PASS | `soak2_console.log` | no line of the log has a non-zero counter; the log has 651 printed lines, the first six are of the previous run, before the reset |
| HAL counters `late`, `txdrop`, `wd`, `backstop` 0; `bwaitmiss` 0; `clkfail` 0 | PASS | `soak2_console.log` | `bwaitmax` 474 counts (39.5 us at 12 MHz); decision latency `dec` at most 3 932 counts of 41.67 ns |
| the tick merges no interrupt (`mrg` 0) | PASS | `soak2_console.log` | in the first soak (flash at the boot ROM's wait states, not published) 11 ticks were merged; none cost a frame |
| the passive tap decodes every frame of a 600 s capture without a flag | PASS (capture not published) | | from the passive capture (not published): 53 243 frames, none flagged (no checksum or framing error in its decoder) |
| the break and its character: order of the FIFO entry and the break flag, both edges of the flag (open points O-1 and O-4 of `DESIGN.md` section 13) | PASS | `con9.log` | in the trace after `TRACE`: the break begins at 0; at 534 us (10.3 bit times) the head of the FIFO is 0x2000 (data 0, framing-error flag) while STAT shows no break flag (0x3014 at 539 us); the HAL's wait finds the flag and discards the entry at 583 us (STAT 0x3C16 at 592 us); the sync byte's echo is at the head at 1279 us |
| the HAL's own break on the pad: length and delimiter (O-2) | NOT RUN | | no oscilloscope or logic analyser on the wire |
| bit and byte time on the wire (O-7) | NOT RUN | | as above |
| receive-level interrupt (O-3), wake-up pulse thresholds (O-8), the baud generator written with its enable bit clear | NOT RUN | | not reached |
| a break from another node; the responder role; sleep and wake; errors injected on the wire; a test with the line held dominant | NOT RUN | | the commander ran alone against a responder that never sends a break; the line-held-dominant test needs a bench arrangement that was not made for this run |
| the host suites after the changes of this run | see `tests/ports/lpc55-flexcomm/README.md` | | they were run on a workstation, not in this record |

## Images and sizes (hardware runs)
- The final commander image (the bench application with the port): `.bin` 16 000 bytes, sha256 13912928474dc8859295fc9d3a391d2b9dd349c01a2689825121e3174d0d2394; ELF sha256 abde655d3bae0ff045d67876900c6eec8f296153bc5f16c718380121ead7a5b8 (not kept; it rebuilds from the sources). Code 15 824 bytes, data 176, bss 3 456. The map is not published.
- The other node's image: sha256 487fd4ca957c348dd5c756c9217955df5305866b5d5526fee807ed6a61848eee.

## Deviations and open points
- **Carriage returns.** The serial console captures arrived with CR LF; the CR was removed from `con9.log` and `soak2_console.log` before they were stored, because the repository's line-ending rule rewrites them on checkout and the checksums would not hold. A second edit, made for publication: the application's banner line named the board with an internal designation; in `con9.log` and `soak2_console.log` that word was replaced by "LPC5536 eval board" (the rest of the line is as printed). No other edit of any log is recorded.
- **The console logs begin with lines of the previous run**: the capture was started before the reset, so the lines up to the `boot:` banner are not part of this run. The counts above are of the last line after the banner.
- **Flash wait states.** The boot ROM leaves the flash at 8 wait states; with that the first soak (not published) merged 11 ticks. The image of this record sets 1 wait state (`FMCCR` 0x0090801A, then 0x0090101A, printed in the `boot:` line); the engine's decision latency (`dec` in the printed line) was 3 932 counts at most in the published soak, against 6 818 in the unpublished first soak (a figure that rests on that unpublished log), and no tick merged in 645 s. The cause is the CPU's speed, not a LIN event.
- **Bring-up findings** that are not in a published log: writing the clock-unlock register froze the clocks (the first image stopped at its first timer access; found with a debugger; the write was removed), and a break's character arriving before its flag needed the HAL to wait for the flag (`LINP_FC_BREAK_CHAR`). The code and `DESIGN.md` section 13 carry both; this record does not prove them.
- The responder's counter reads at the start and end of each soak are not published; one end read timed out and was repeated by hand.
- The bench application is a probe, not a good application: it prints from the main loop once a second.
- The next measurements need a scope or analyser on the wire (the HAL's break and bit time), a second commander or another break source, and sleep and wake.
