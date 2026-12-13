<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s08pa-sci: a PA32-class MC9S08PA part as a J3068 EV under an EVSE controller: a 10-minute scenario set, then a one-hour soak with sleep and wake, 2026-12-11

Verdict: FAIL, because one line of the soak fails as written: 8 of its 360 counter reads (2.2 %) are torn against a limit of 1 %, and the cause is our reader, not the part.

- **The 10-minute scenario set: PASS.**
- **The one-hour soak with sleep and wake: ran to the end; every other judged line passes.**
  - The torn-read limit of the counter reads: **FAIL as written**. The cause is our reader, not the part.
  - The interrupt-time line: **not judged**.
  - The idle-sleep line: **NOT RUN**.
  - The sleep and wake rows are tagged **debugger-started**.
  - Every other line of the soak passes. Each exception is named in "Results".

**What happened.** A bench image of the port ran an EV application on the board under test (a LIN-CP board). It answered the **station**, an EVSE
controller board with its own firmware, as a J3068 EV:
- it negotiated version 2 and completed Init;
- it held the Op schedule for an hour and answered every header, with every error counter of the port at 0;
- it asked to sleep three times; the station sent the go-to-sleep each time, and the station's break answered each of the board's wake-up pulses
  within 26 to 46 ms.

The EV application never asks for energy: EvStatusOp is Deny_V and the currents are 0 A in every read and every decoded frame.

**What is not published.**
- the bench image and its build record (the image holds the toolchain's start-up and run-time library code);
- the test plan;
- the scripts that drove the programmer, the scope and the counter reads, and the scripts that analysed the results;
- the raw scope captures, the board's flash dump and the scope setups;
- the station's and the vehicle simulator's firmware;
- the board's console log (the image's banner, a counter line each second, and its event lines). It is left out rather than edited, and the analyses'
  outputs carry the times taken from it;
- every log that names the bench's devices, paths or machines.

Logs that would need editing to remove such names are left out rather than edited.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it with its working
  tree clean. Its port, shared-engine and lite-core files were those of the main line on 2026-12-11. This record does not compare them with the files
  published with it.
- **Patches applied to the core:** none (the lite core has none).
- **The bench application** (not published): a probe around the port, not an application.
  - **Its EV half:** version list 2, 252, 3, and version 2 selected. Init ratings from the station's nominal voltages ±10 %, maximum currents from the
    station's, minimum 0 A, frequency copied. In Op, EvAwake 1, requested and present currents 0 A, and EvStatusOp Deny_V in every state.
  - **A 128-byte counter block in RAM** (at 0x07C0, big-endian, copied every 250 ms behind a sequence byte), read over BDM while the part runs, without
    halting it.
  - **Three sleep cycles on a console command:** the EV clears EvAwake, and after the bus sleeps, wakes it with a wake-up pulse after T = 1, 5 and 12 s.
  - **A console** on SCI0 at 115 200 bit/s.
  - **Its two interrupt routines** call the port's routine bodies and time them on a counter-only FTM2.
- **Port configuration:** `LINP_BUS_HZ` 16588800UL (SCI1 divisor 54), `LINP_COUNTERS` 1, one interface on SCI1, the J3068 LDF's responder node.

## Target
- **Board (the board under test):** a LIN-CP board carrying the part, with the part's SCI1 on its LIN-CP transceiver.
  - **The part:** reads SYS_SDID 0x6040, the PA32/PA60 class. The image was built for the PA32 memory map: code from 0x8000.
  - **Clock:** the board's stored trim reads 01 8E, about 32.4 kHz. With `BDIV` 1 the bus is nominally 16.5888 MHz. Measured, not assumed: the port's
    tick ran 0.17 % fast against the host's clock (`analysis-10min.log`, M8), so the bus was about 16.616 MHz and the port's bit rate about 19 232 bit/s.
  - **Power:** the station's proximity supply, 11.95 V. Room temperature only.
- **Other bus nodes:**
  - **The station:** an EVSE controller with a bench build of its firmware (not ours, not published). It is the LIN commander on the control pilot, and
    for this run it held the board's proximity supply on.
  - **The B load:** the switches of a vehicle-simulator box, which presented state B with the box's own LIN node bypassed (silent). They were flipped to
    A and back to B once, to start the station's LIN test.
  - **AC:** the station's AC supply was live, and its cable went to the vehicle simulator. The board requested no energy, and the station's contactor
    state was not logged.
  - **The scope:** a four-channel bench oscilloscope, Rohde & Schwarz RTB2004 (firmware 02.400), on the control pilot. It took forced 0.5 s captures
    at 2 MS/s, 20 ms captures at 50 MS/s triggered on the pilot's falling edge, and one 0.4 s capture at cycle 3's wake.

## Tool versions
- **Compiler and linker:** CodeWarrior for Microcontrollers V6.3, its HC08 compiler
  (`-Cs08 -WmsgNe500 -Dinline= -DLINP_BUS_HZ=16588800UL -DLINP_COUNTERS=1`, plus the image's build id) and SmartLinker V-5.0.37 (`-M -B -WmsgNe500`).
  The result was 0 errors, with the PA32 derivative's toolchain files used in place.
- **Programmer:** a BDM pod with USBDM firmware 4.12 and its command-line programmer, using its PA32 flash settings. It kept the stored trim, programmed
  the security byte unsecured, and verified the image by read-back.
- **Counter reads:** a read-only BDM reader, which reads without a reset or a halt.
- **Host:** Linux, Python 3.

## Commands
1. Read the part's identity and nonvolatile bytes. Dump the board's flash and EEPROM twice, and compare the two passes. Not published: the log names the
   bench's devices.
2. Program the image and verify it. Read back the stored trim, the security byte and the reset vector. Not published.
3. The image did not start after the programmer's normal reset: the part stayed halted, with its watchdog at its reset defaults. One `go` from the
   programmer started it at its reset vector. See "Deviations".
4. Flip the switches to A and back to B. The station starts its LIN test, and the board answers.
5. Read the counter block every second until Op, then every 10 s through the soak, and every 2 s through the sleep cycles. Take the scope captures on a
   schedule from the first Op. Read the stack region twice. After the soak, send the console command for the three sleep cycles. The reads are
   `block-series.csv` (every decoded field, from 30 s before the first header).
6. Decode the scope captures with the line decoder in its LIN-CP mode, breaks of 11 bit times and more: the `frames-*.log` files.
7. Analyse the 10-minute window from the first Op (`analysis-10min.log`) and the one-hour soak and sleep cycles (`analysis-soak.log`).
8. Log the image's console throughout. It is not published; the analyses take the J3068 session's start, the schedule changes and each sleep cycle's
   events from it.

## Results
**The 10-minute scenario set** (from the first Op, 18:29:22.66 UTC, for 600 s):

| item | result | log file | note |
|---|---|---|---|
| the board answers every EV header with a whole response and the right content | PASS | `analysis-10min.log` (M1), `frames-op-*.log`, `frames-wake-cycle3.log` | 52 455 headers in 591 s, all answered; the five Op frames +10 491 each. EvStatus `02 8A 00 00 00 00` (version 2, Ver and Init complete, Deny_V, EvAwake 1, 0 A requested); EvPresentCurrents 0 A. Init ratings (cycle 3's J3068 session): maximum voltages 132.0 / 228.8 V and minimum 108.0 / 187.2 V against the station's nominal 120.0 / 208.0 V; maximum currents 63 A, the station's; minimum 0 A |
| the station's frames are received | PASS | M2 | version list, nominal voltages and maximum currents in Ver and Init; status and info frames +10 491 each; checksum errors 0 |
| the board's bit rate against the station's | PASS | M3 | 19 229.9 to 19 237.6 bit/s against the station's sync 19 229.6 to 19 232.8: at most 0.025 % apart (6 frames timed, bit time and recessive-edge delay fitted together) |
| the response and the frame within LIN's limits | PASS | M4 | the board's response space 6.1 to 6.4 bit times, 2.00 between its bytes; frames 129.0 to 147.4 bit times against 173.6 |
| the stack | PASS | M5 | 237 to 290 bytes of 512 (75 % is 384); a BDM read of the region agrees with the block |
| read-back (bit) errors | PASS | M6 | 0 |
| breaks against the headers on the line; sync errors | PASS | M7 | 88.75 breaks a second in the block against 88.6 headers a second on the pilot; sync errors 0 |
| the port's tick against the host's clock | PASS | M8 | 1 997.20 a second, +0.168 % from the nominal 1 993.85 |
| the line's levels | PASS | M9 | recessive 9.35 V, dominant 1.14 V; no state-C level and no PWM in the window |
| version, Init and Op | PASS | `analysis-10min.log` (VIO), `block-series.csv` | Op 0.8 s after the J3068 session started; version 2; no J3068 session ended in the window |
| timeouts | recorded | T | headers unanswered 0; no-LIN ends 0 |

**The one-hour soak with sleep and wake** (from the first Op + 30 s, for 3 600 s, then the three cycles): ran to the end; every other judged line passes.

| item | result | log file | note |
|---|---|---|---|
| length; one J3068 session in Op; every read decoded; torn reads at most 1 %; no gap over 30 s | **FAIL as written** | `analysis-soak.log` (S1), `block-series.csv` | the 3 600 s window, one J3068 session in Op throughout, every read decoded, the longest gap 10.0 s. But 8 of 360 reads (2.2 %) are torn. Each straddled the image's 250 ms copy, which its own counts show: the per-frame counts exceed the breaks by about one copy's worth (`torn_by_content` = 1). **The cause is our reader:** it rereads a block whose sequence byte is odd, not one whose sequence byte changed during the read. Every count in this record is taken between untorn reads |
| no reset; the clock | PASS | S2 | the same build id in every read; uptime rising; 1 997.15 ticks a second (+0.166 %) |
| the port's error counters | PASS | S3 | checksum, framing, overrun, read-back, sync and short-response +0 over the hour; headers unanswered 0; the late-tick count is not kept by the port |
| every Op frame as often as the others | PASS | S4 | spread at most 1 between any two of the five Op frames in every 10 s window (torn reads excluded); their sum over the hour 318 631, equal to the breaks |
| the EV held | PASS | S5 | EvStatusOp 0 in all 3 099 reads; version 2; the station's status constant `02 ab 3f 3f 3f 3f ff ff` |
| sleep and wake, three cycles (T = 1, 5, 12 s) | PASS [debugger-started] | S6, `block-series.csv` | each cycle: the go-to-sleep after EvAwake 0 (in the same console second), sleep by command, the first wake-up pulse answered by the station's break after 26.50, 45.84 and 33.89 ms (limit 150 ms), and Op 1.39, 0.40 and 0.40 s after the pulse; error counters still 0 |
| the wake-up pulse | PASS [debugger-started] | S7, `frames-wake-cycle3.log` | cycle 3's pulse dominant 412.4 µs (250 µs to 5 ms); the station's break 33.07 ms after its start |
| the stack through the soak | PASS | S8 | at most 290 of 512; BDM reads of the region at 9 and 60 minutes equal to the block's figure |
| the interrupt routines' longest runs against half a byte time | **not judged** | S9 | SCI1 receive 294.5 µs (2 443 FTM2 counts at bus/2), tick 107.2 µs. The SCI1 maximum was set at the LIN start (the A-to-B flip), before Op, and never rose during the hour in Op. The block keeps the maximum since boot, so this line cannot be judged against Op as written |
| the wire at 30 and 58 minutes | PASS | S10, `frames-op-30min.log`, `frames-op-58min.log` | bit rates 0.113 / 0.118 % apart; frames at most 148.8 bit times; 9.35 / 1.14 V; no state C, no PWM |
| the EV never asks for energy | PASS | S11 | EvStatusOp 0 and 0 A everywhere; the pilot never at the state-C level; the station's contactor not logged |
| idle sleep after the B load goes | **NOT RUN** | S12 | the flip to A for it was optional and not asked for |

**The start mode (the tag "debugger-started").** The part was started by the programmer's `go` after a debugger reset, not by a power-on reset. A part
started by the debugger may keep background debug enabled, which can change how it enters and leaves its low-power states. The enable bit was not read,
because the tools read it only through a connect that may write it. The sleep and wake rows carry the tag for that reason.

## Images and sizes (hardware runs)
- **The bench image** (not published): S-records sha256 777c1cadb6fd675b50376570b95956de3c8d799c737dadc79e558181b25fcb04.
  - 17 384 bytes: 0x8000 to 0xC3E1, plus the vectors at 0xFFC8, 0xFFD8 and 0xFFFE (reset vector 0xAFA8).
  - Nothing in 0xFF6E to 0xFF7F, so programming kept the stored trim and the programmer set the security byte to unsecured.
  - Build id 0xAF67. The PA16's 16 KB did not hold this image (the PA32 map has 15 244 bytes left).
- The port's sizes in a field build are those of `../2026-12-02-mc9s08pa16-cw63/RECORD.md`. The bench image adds the counter block, the EV
  application, the console and the sleep cycles.

## Deviations and open points
- **The logs were not edited.** `analysis-10min.log` and `analysis-soak.log` are the two analyses' outputs. `frames-*.log` are the line decoder's
  outputs under new names. `block-series.csv` is every decoded field of the counter block's reads. In it, the sleep counters (`gts`, `slp_cmd`,
  `pulses`, `wk_ok`, `wk_fail`, `refused`) and the J3068 session counters (`ses`, `end_tno`) step once per cycle, and `wake_10us` holds the last wake's
  time from pulse to break in units of 10 µs.
- **Labels in the logs.**
  - `M1` to `M9`, `VIO` and `T` in `analysis-10min.log`, and `S1` to `S12` in `analysis-soak.log`, are the analyses' names for the rows above.
  - `W5` and `W6` are their names for the 10-minute window and the soak window.
  - None of these is a status of the port.
- **Where a log's wording differs from this record:**
  - `analysis-10min.log` prints "Init ratings: NOT RUN (Init not captured)" for M1. The first J3068 session's Init was not captured, but cycle 3's
    was, in `frames-wake-cycle3.log`. The ratings above are read there.
  - `analysis-soak.log` prints FAIL for S9: the bare comparison with 250 µs. This record does not judge that line, for the reason given in its row.
- **The start.** The programmer's normal reset left this part halted. Starting a bench image by a power cycle instead of a `go` would remove the
  debugger-started tag.
- **The reader.** A reader that rereads whenever the sequence byte changed during its read would remove the torn reads.
- **The interrupt maximum.** A maximum cleared at the first Op, or kept per phase, would let the interrupt-time line be judged against Op.
- **The station** (in `frames-wake-cycle3.log`, after cycle 3's wake): sent two breaks with no PID, and one of its info frames stopped after its first
  byte, all within the first 20 frames. The board counted no error for them.
- **Not run:** the idle sleep; a power-on start; the bit rate over temperature; a field build without the counter block or console.

Corrected 2026-12-13 after the review of the public tree (XE-03, XE-07): the lab's names for the bench and the board are replaced by "the board under test (a LIN-CP board)"; "passed with recorded exceptions" under the FAIL verdict is replaced by "ran to the end; every other judged line passes". No verdict, judged result or log changed.
