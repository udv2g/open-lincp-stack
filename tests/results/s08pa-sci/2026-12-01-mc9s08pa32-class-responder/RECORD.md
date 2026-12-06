<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s08pa-sci: a PA32-class MC9S08PA part as a LIN-CP responder on an evaluation board, 2026-12-01

Verdict: PASS for the items that were run: in five power-ups the port answered every header of its published frame with a complete response and a good enhanced checksum, at a bit rate 0.064 % from the commander's, with every error counter of the port at 0. Many items of the port's ladder were not run (see "Results"); this is one bench run of a bench image, at room temperature, against the commander's schedule only, and it is not a **tested** run in the sense of `docs/HARDWARE-MATRIX.md`.

This record stands behind the words "run on a part" in the S08PA rows of `ports/README.md` and `docs/HARDWARE-MATRIX.md`, in `ports/s08pa-sci/README.md` and in `ports/s08pa-sci/INTEGRATION.md` section 6.

**What is not published.** The bench application (a probe around the port: a banner, a stored-trim copy, a once-a-second counter line on a second SCI, and self-loop tests that this run did not use), its generated configuration, the image (a linked image holds the toolchain's start-up and run-time library code), the build log (it names the build host's paths), the oscilloscope captures themselves, the scripts that drove the board's power and the programmer, and the scripts that decoded the captures. Their outputs that name no lab machine or path are here; logs that do are left out rather than edited.

## What was run
- Repository commit: not published (the maintainers' development history is not public). The image was built from one commit of it, with its working tree clean. Of the port's, the shared engine's and the lite core's files that went into the image, all but four are byte for byte the files published with this record. Three of them differ only in what the compiler reports: `ports/s08pa-sci/include/linp_s08pa_config.h` now spells out the defaults of `LINP_BOARD_HAS_PHY_HOOK` and `LINP_RAISED`, `ports/s08pa-sci/include/linp_hal.h` now writes its discarding reads of `SCIx_S1` and `SCIx_D` in the form the HC08 compiler does not warn about, and `ports/s08pa-sci/src/linp_adapt_lite_s08pa.c` now turns off the compiler's information C4000 for its own unit. The image therefore carried the compiler's warnings about those files (C4443 and C4002) that the published files no longer produce; the code the warnings were about is the same. The fourth, the shared lite adapter `ports/common/engine/src/linp_adapt_lite.c`, changed after this run: it gained the masking of the wake-up pulse for an S12SCIV5 build with the 14-bit break, under `LINP_SCI_BREAK_14`, which an S08PA build does not define, so the change is compiled out of this build.
- Patches applied to the core: none (the lite core has none).
- Generated configuration (not published): one LIN-CP responder on SCI1 at 19 200 bit/s, publishing frames 0x03, 0x04, 0x0C and 0x0F and subscribing to 0x02, 0x0B and 0x10, 8 bytes each with the enhanced checksum; its LDF has sha256 58ab39ed49de82c6d01c96a0e72606d49ab6b12bbd8f766cd8ad23cd58dff21a. The application fills frame 0x0C with `0C <counter> FD 5A A5 00 FF 3C` (byte 1 counts each send from 00 at power-up; byte 2 is the low byte of the image's build id, 0x9DFD).
- Port files: the manifest's `[[files]]` of `ports/s08pa-sci/` (with the three differences above), built with `LINP_BUS_HZ` 16588800UL (divisor 54), `LINP_S08PA_SCI` 1 and `LINP_COUNTERS` 1 (the common counter set, read by the application's console line).
- Toolchain-supplied files, used in place from the installation: the start-up file `start08.c`, the MC9S08PA16 part header and device source, and `ansiis.lib` (the manifest's `[[toolchain_supplied]]`).

## Target
- Board: a LIN-CP evaluation board that carries the part and a LIN-CP transceiver, with the part's SCI1 routed to the transceiver. The part reads SYS_SDID 0x6040 (revision 6, ID 0x040: the PA32/PA60 class, not the PA16 of the port's build record; the device id is decoded as in the MC9S08PA60 Reference Manual, section 6.6.3, and the MC9S08PA16 Reference Manual, Rev. 3, section 6.6.3, where the PA16 reads 0x042). The board's internal reference keeps its stored trim (at 0xFF6E and 0xFF6F, `NV_FTRIM` and `NV_ICSTRM`: MC9S08PA16 Reference Manual, Rev. 3, table 4-5 and section 8.2.1.3), which the application copies at start-up and which sets it to about 32.4 kHz; with `BDIV` 1 the bus is then 512 x 32.4 kHz = 16.5888 MHz and divisor 54 gives 19 200 bit/s. Measured, not assumed: the port's bit rate on the line was 19 217.7 bit/s (`analysis.log`), a bus about 0.09 % above 16.5888 MHz. Room temperature only.
- Interface used: SCI1 (PTC7 TxD, PTC6 RxD) through the board's LIN-CP transceiver, on the control-pilot line of SAE J3068; the application's console on SCI0 at 115 200 bit/s.
- Other bus nodes: the board's own LIN commander (another node of the same evaluation board, with its own firmware, not ours), which ran its normal schedule; a four-channel bench oscilloscope, Rohde & Schwarz RTB2004 (firmware 02.400), with channel 1 on the part's 3.3 V supply (the trigger) and channel 2 on the line, 4 s per capture at 2.5 MS/s, 10 % pretrigger.

## Tool versions
- Compiler and linker: CodeWarrior for Microcontrollers V6.3 (6.3.3 PA device files), its HC08 compiler (`-Cs08 -WmsgNe500 -Dinline= -DLINP_BUS_HZ=16588800UL -DLINP_COUNTERS=1`, plus the application's build id) and SmartLinker V-5.0.37 (`-M -B -WmsgNe500`): 0 errors.
- Programmer: a BDM pod with the USBDM firmware and its command-line programmer, which does not list the S08PA; the image was written with its PA32 flash settings and verified by read-back, and the stored trim at 0xFF6E to 0xFF6F was read back unchanged.
- Host: Linux, Python 3 (the scope's capture tool and the decoders).
- Any other tool that changed a result: none.

## Commands
1. Program the image under a supply hold, verify it, read back the stored trim and the reset vector -> not published (the log names the bench's devices)
2. Five times: switch the board's supply off and on under the hold script, with one triggered capture of channels 1 and 2 per power-up and the console captured for 60 s -> the hold script's log, not published (it names the bench's paths and devices); from it, `sed -nE 's/^\[ *([0-9.]+)\] +[A-Z0-9]+> (.+)$/\1 \2/p'` keeps the console's lines with their time in seconds from the start of the hold -> `console-1.log` to `console-5.log`
3. The line decoder on channel 2 of each capture, in its LIN-CP mode, breaks of 11 bit times and more, one line per frame -> `frames-1.log` to `frames-5.log`
4. The analysis of the five captures (levels, break, sync and response rate per frame, a fit of the responder's bit rate) -> the script's output, whose first line names the folder the captures were in on the bench host; `sed 1d` of it -> `analysis.log`
5. The timing of the responses (response space, the space between response bytes, the responder's rate from byte 0's own edges, the whole frame) -> `timing.log`
6. The trigger channel of each capture (the 3.3 V rise, the first header and the first answered 0x0C after it) -> `trigger.log`

## Results
| item | result | log file | note |
|---|---|---|---|
| the image starts on the part | PASS | `console-1.log` to `console-5.log` | one banner `build 9DFD` per power-up, no reset after it; the stored-trim line as expected in all five |
| the port answers every header of its published frame 0x0C with the whole response and a good enhanced checksum | PASS | `frames-1.log` to `frames-5.log` | 115 of 115 (23 per power-up), the counter 00 to 16 in each; the port answered no other ID |
| the port's bit rate is within LP-2.1's 1.5 % of the commander's | PASS | `analysis.log`, `timing.log` | 19 217.7 bit/s (fit over 84 frames; 19 084.0 to 19 305.0), -0.064 % against the commander's 19 229.9 (from 345 sync fields), +0.09 % against 19 200; byte 0's own edges: 19 217.6 (77 frames) |
| the response and the frame within LIN's limits | PASS | `timing.log` | response space median 7.27 bit times (largest 8.90); between response bytes median 2.00 (1.97 to 3.03); the whole 0x0C frame median 147.75 bit times (146.98 to 149.00) against 173.6 |
| the port's error counters | PASS | `console-1.log` to `console-5.log` | read-back (`bit`), checksum, framing, overrun, sync and short-response counts 0 in every line of every power-up; received = sent = 23 at the end of each |
| the stack in use | PASS (a reading, no limit set) | `console-1.log` to `console-5.log` | 182 to 196 bytes of the 320 reserved, for the bench image as a whole with its console |
| the line's levels | PASS (a reading) | `analysis.log` | dominant median 1.14 V, recessive median 9.35 V; no sample on the ADC's bottom code |
| the commander's headers on the line | a reading | `analysis.log`, `frames-1.log` to `frames-5.log`, `console-1.log` to `console-5.log` | break 674.9 us (12.98 bit times); 93 headers per power-up, about 1.1 s of traffic, after which the commander sent no more headers (the console's `hdr` stays at 93 to the end of each minute); the last frame of each power-up, the commander's own 0x00, fails the line decoder's checksum check (`CHCKsum`), inside the 4 s capture; its cause was not determined |
| the port's longest pass against one character time | NOT RUN | | needs a timing pin or a cycle count |
| edge times; the transceiver's dominant timeout | NOT RUN | | not measured |
| the tick and the core's timeouts on the part | NOT RUN | | needs a header with no response and a response cut short: both nodes ours |
| sleep and wake; the wake-up pulse | NOT RUN | | both nodes ours |
| an hour of traffic with every error counter at 0 | NOT RUN | | five power-ups, each with about 1.1 s of traffic (93 headers) and a minute of console |
| the SCI's open points of `ports/s08pa-sci/DESIGN.md` section 10 | NOT RUN | | need the self-loop on an isolated rig |
| a build on SCI0 | NOT RUN | | this image is an SCI1 build |
| the bit rate over the board's temperature range | NOT RUN | | room temperature only |

## Images and sizes (hardware runs)
- The bench image (not published): S-records sha256 587e6bdf3f97ebcd90758dc3ac788f0b9eb3a7b84bb128eac7a0102441df8b32, 13 837 bytes from 0xC000 and the vectors at 0xFFC8, 0xFFD8 and 0xFFFE (reset vector 0xDCEA; vector addresses from the MC9S08PA16 Reference Manual, Rev. 3, table 4-1); nothing in 0xFF6E to 0xFF7F (the reserved nonvolatile bytes, table 4-5), so programming left the stored trim as it was. Build id 0x9DFD.
- The port's sizes in a field build are those of `../2026-12-02-mc9s08pa16-cw63/RECORD.md`; the bench image adds the counter set, the console and the probe.

## Deviations and open points
- **The logs were not edited.** `console-<n>.log` keeps only the console's lines of the hold script's log, by the command above; one empty console line per power-up is not kept by that command, so each file has 62 lines. `analysis.log` is the analysis's output without its first line. The other logs are the decoders' output files under new names: `frames-<n>.log` is the line decoder's output for power-up n, `timing.log` the timing script's, `trigger.log` the trigger script's.
- **Names in the logs.** `lintools-s08pa-b2` is the name of the bench image and `B2` its console prefix, both printed by the image as built; they are not the port contract's item B2 and say nothing about it. `M2`, `M3`, `M4`, `M6` and `M9` in `analysis.log` and `timing.log` are the analysis scripts' labels for their measurements: the break and delimiter, the commander's rate, the response timing and rate, the idle share and the levels. None of them is a status of the port.
- **The fits skip frames.** The analysis's fit uses 84 of the 115 responses and the byte-0 timing 77: with the two rates within 0.1 % of each other, their edge tests leave out some frames. The line decoder decodes all 115 as good. The smallest response space the timing script lists, -0.007 bit times, cannot be a real response start (it would begin before the PID's stop bit ends) and is taken as a misdetection of that script; it was not checked further.
- The port's divisor in this image is right for this board's stored trim only; a board with another trim, or the internal clock below 0 °C, needs its own `LINP_BUS_HZ` or a crystal (`ports/s08pa-sci/DESIGN.md` section 3.1).
- The image of the published tree, a field build without counters or console, and a build on SCI0 have not run on a part.
