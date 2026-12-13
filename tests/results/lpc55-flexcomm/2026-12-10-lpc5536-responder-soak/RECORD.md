<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lpc55-flexcomm: LPC5536 as a LIN responder under a second EVSE controller, 10-minute soak, 2026-12-10

Verdict: PASS for the soak. The master was a second EVSE controller, a different board and firmware from the S12X master of `../2026-11-10-lpc5536-responder/`. Under it the board negotiated version 2 and completed the Init schedule within 2 s of the master's start. It then answered the Op schedule for 660 s, with all twelve error counters at 0 in every printed line until the master was stopped. Five scope captures show every complete response of the board whole, with its dominant level at 1.0 to 1.2 V. The one count after the stop (`hdr=1`) is read as the master's last header, cut off by the stop (see "Results").

This record adds three things to `../2026-11-10-lpc5536-responder/`:
- a second master;
- the Init schedule completes and the Op schedule runs (on 2026-11-10 Init did not complete, because the application supplied no vehicle data);
- the board's dominant level, measured in its own response bytes over a 10-minute soak.

**What is not published.** These are kept out of this repository, as on 2026-11-10, because they name lab machines and paths:
- the bench application and its build record;
- the master's firmware and its console log (status reads every 5 s);
- the identity-check, reset and lock logs;
- the raw scope captures and the decoding script;
- the logs of a first attempt the same night, which a fault in the decoding script stopped after 91 s (see "Deviations").

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- Repository commit: not published (the maintainers' development history is not public). The port files as published are those of `ports/lpc55-flexcomm/`.
  Since this run (note of 2026-12-11), one file of the image's code has changed: `ports/lpc55-flexcomm/src/linp_hal_flexcomm.c`, where a tick routine held off six periods or more now comes back one period later instead of a 32-bit counter wrap later (`DESIGN.md` section 5.6). This run's HAL counters show no tick merged or lost (`mrg`, `lost` 0). The other files changed since (`ports/lpc55-flexcomm/include/linp_hal_flexcomm.h`, `ports/common/engine/src/linp_cpu.c`, `ports/common/engine/include/linp_config.h`, `ports/common/engine/src/linp_engine.c`, `ports/lpc55-flexcomm/DESIGN.md`) change host-only test hooks or comments.
- Patches applied to the core: the eight of the commander record (`0001-commander-no-idle-sleep` to `0008-idle-through-timeouts` in `patches/`).
- Generated configuration (not published): a responder node on slot 0 (Flexcomm 3), with the eight patches.
- The board's image (not published): the EV-responder variant of the bench application, a probe, not an application. Its base is the responder of 2026-11-10: 12 MHz FRO, 1 flash wait state, console on Flexcomm 7, engine tick on CTIMER2, and its half of the version negotiation (list 2, 252, 3; version 2). It adds:
  - the Init answer: vehicle ratings taken from the master's nominal voltages (±10 %) and maximum currents (minimum current 0 A);
  - the Op answer: present and awake, with requested and present currents 0 A and EvStatusOp Deny_V in every state. It never asks for energy.
- The master: an EVSE controller board running a bench build of its firmware (not published), on the pilot wire with its own pull-up and PWM off. It was started and stopped over its console. Its status was read every 5 s and showed no energy state at any read: no PWM, no contactor, relay or high-side output.

## Target
- **Board:** an LPC5536 evaluation board (LPC5536JBD100), with LIN through its on-board transceiver, as in `../2026-11-10-lpc5536-responder/`. **No mains or AC supply** was connected to the bench. The board's pilot driver, about 1 kohm to +12 V, is the bus's pull-up.
- **Interface used:** LIN on the pilot wire of SAE J3068 at 19.2 kbit/s. The bit time measured on the master's sync bytes is 51.9 to 52.1 us (`scope-decode.log`, `bit_us`; the nominal bit time is 52.08 us).
- **Other bus nodes:**
  - the master (above);
  - a bench oscilloscope on the pilot wire: one channel, five forced captures of 0.2 s at 5 MS/s, decoded by a script that is not published. Its decode log is published.

## Tool versions
- Compiler and linker: arm-none-eabi-gcc (15:14.2.rel1-1) 14.2.1 20241119, `-mcpu=cortex-m33 -mthumb -mfpu=fpv5-sp-d16 -mfloat-abi=hard -Os`, as in `../2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/`.
- Flasher and debugger: LinkServer v25.12.83. Here it was used only for a read-back and a reset: the image was loaded on an earlier day and not reloaded.
- Host: Debian GNU/Linux 13 (Linux 6.12), Python 3.13.5.
- Any other tool that changed a result: none.

## Commands
1. Identity check of the board: a read-back of the first 17 008 bytes, whose sha256 equals the image's `.bin`. Not published.
2. Reset through the probe, with the console captured, then a forced capture of the idle wire with the master stopped: recessive 12.2 V, no dominant level. Not published.
3. **The soak:** the board's console was captured, and 2 s later the master was started. Its status was read every 5 s for 660 s, and then it was stopped. The board's console is `soak_console.log`. The master's status log is not published.
4. Five forced 0.2 s captures of the pilot wire during the soak, decoded -> `scope-decode.log` (the captures are not published).

## Results
| item | result | log file | note |
|---|---|---|---|
| version negotiation with the master (version 2) | PASS | `soak_console.log` | `ver=1 sel=2` from t=22, the first second with traffic (the master was started between t=21 and t=22) |
| the Init schedule completes | PASS | `soak_console.log` | `init=1` and `sch=Op` from t=23 |
| the Op schedule runs | PASS | `soak_console.log` | `sch=Op` from t=23 to t=685; `op=0` throughout, the image's Deny_V by design |
| the board's error counters over the soak | PASS | `soak_console.log` | all twelve error counters 0 in each of the 666 lines from t=19 to t=684. From t=685, the second in which the master was stopped and traffic ends, `hdr=1` (below) |
| HAL counters | PASS | `soak_console.log` | `late`, `txdrop`, `wd`, `backstop` 0; `bwaitmiss` 0; `clkfail` 0; no tick merged or lost (`mrg`, `lost` 0); `bwaitmax` at most 479 counts; `dec` at most 3 992 counts |
| traffic | PASS | `soak_console.log` | at the end: `rx` 23 438, `tx` 35 151; `brk` 58 590, equal to the HAL's break-character count |
| the board's responses on the wire are whole | PASS | `scope-decode.log` | 86 frames in five captures. All 51 complete responses of the board are whole: 9 bytes, checksum right, every stop bit recessive. One more response is cut off by the end of capture 5. Every header was answered, and the 34 frames the master publishes are whole |
| levels on the wire | PASS | `scope-decode.log` | recessive 12.2 V (lowest 12.0 V); the board's dominant level 1.0 V median and 1.2 V at most in its response bytes; the master's 1.0 to 1.2 V in its headers; longest dominant 680.8 us (the break) |
| the board's response timing | PASS | `scope-decode.log` | first response byte 222.6 to 250.2 us after the PID's stop bit (2026-11-10: 222 to 262 us); response bytes 563.6 to 563.7 us apart per capture (563.4 to 563.9 frame by frame; 2026-11-10: 564 us) |
| the count at the master's stop | observation | `soak_console.log` | `hdr` went from 0 to 1 at t=685, the line in which `brk` rose by 6 (about 88 a second before that) and then stopped rising. The master was stopped in the middle of its schedule. Read as its last header cut off by the stop: inferred, not captured on the wire |
| sleep and wake; errors injected on the wire | NOT RUN | | not made |

## Images and sizes (hardware runs)
- The board's EV-responder image: `.bin` sha256 f8866904dc32cfb48e73daf4abab3c3f8df0199b0ac56694fc3bfa5cefd6b0ee (17 008 bytes); ELF sha256 82fdc7233e4fa0fc4c67e483980a52b0cc51bb3b96f72f53e22fe2f56803cb87. It was built twice, byte-identical.
- The master: a bench build of its firmware (not published).

## Deviations and open points
- **Carriage returns.** The console capture arrived with CR LF. The CR was removed before the file was stored. No other edit of the console log was made.
- **Decode key names.** The decoding script's output named the two nodes by internal designations. For publication those key names were changed: `p0_*` became `board_*`, `ctm_*` became `master_*`, `se_frames_whole` became `master_frames_whole` and `nogo` became `level_flags`. The values are as decoded.
- **The console begins 3 s before the master's start** (t=19 to t=21: idle lines, `brk=0`). It ends with four lines after the traffic (t=686 to t=689). The board goes back to its starting state at t=687 (`ver=0`, `rst=1`), 2 s after the last frame, as its no-LIN supervision intends.
- **A first attempt the same night was stopped after 91 s by a fault in the decoding script, not on the wire.**
  - The script compared each sample against a single 6.0 V threshold. On noisy edges, samples just under 6 V (one or two samples, 0.2 to 0.4 us) were counted as dominant bits. The resulting false level, 6.0 V, set off the soak's stop condition (the board's dominant level above 2.2 V).
  - The script now merges any run shorter than a quarter bit into its neighbours. The same capture then decodes cleanly: the board's dominant level 1.0 V median and 1.2 V at most, every complete response whole.
  - The first attempt's 91 s also show every error counter of the board at 0. Its logs are not published.
- The bench application is a probe, not an application: it answers version negotiation, Init and Op, and never asks for energy.
- The next measurements: the board's own break and bit time on the wire as a commander under this master, sleep and wake, and errors injected on the wire.

Corrected 2026-12-13 after the review of the public tree (XE-10): the spacing of the response bytes is given per capture and frame by frame (563.4 to 563.9 us), both from `scope-decode.log`. No verdict, judged result or log changed.
