<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s08pa-sci: a PA32-class MC9S08PA part as a J3068 EV under an EVSE controller, started by a power cycle: a 10-minute scenario set, a one-hour soak, sleep and wake, and the idle sleep, 2026-12-12

Verdict: FAIL, because the interrupt-time line fails as written: the SCI1 receive routine's longest run from the first Op was 294.5 µs, over the 250 µs half-byte line.

- **The 10-minute scenario set: PASS.**
- **The one-hour soak with sleep and wake, and the idle sleep: not passed.**
  - The interrupt-time line: **FAIL as written** (above).
  - The wake-up pulse on the wire: **NOT RUN** (see its row).
  - The length and torn-read line: **PASS** on a repeat hour, with **0 torn reads**. Its first hour is recorded as a FAIL with its cause (our reader
    started late).
  - Every other line passes, the sleep and wake rows and the idle sleep included, with the part **started by a power cycle**.

This run repeats the 2026-12-11 run (`../2026-12-11-mc9s08pa32-class-ev-soak/`) with four changes:
- a bench image that clears the interrupt maximum at the first Op, so that line can be judged against Op;
- a counter reader that rereads whenever the sequence byte changed during its read;
- a start by a power cycle instead of a debugger `go`;
- the idle-sleep line, run.

**What happened.** A bench image of the port ran an EV application on the board under test (a LIN-CP board). It answered the **station**, an EVSE
controller board with its own firmware, as a J3068 EV:
- the station's reset cycled the board's power, and the image booted 1 s later with no debugger involved;
- it negotiated version 2, completed Init and reached Op within 1 s of the J3068 session's start;
- it held Op and answered every header, with every error counter of the port at 0 in every judged window;
- it ran its three sleep cycles; the station sent the go-to-sleep each time, and its break answered each first wake-up pulse within 26 to 46 ms;
- when the B load was switched to A, the board went to sleep 5 016 ms after the last bus activity.

The EV application never asks for energy: EvStatusOp is Deny_V and the currents are 0 A in every read and every decoded frame.

**What is not published.**
- the bench image and its build record;
- the test plan;
- the scripts that drove the programmer, the scope and the counter reads, and the scripts that analysed the results;
- the raw scope captures, the board's flash reads and the scope setups;
- the station's and the vehicle simulator's firmware;
- the board's console log (the image's banner, a counter line each second, and its event lines). It is left out rather than edited, and the analyses'
  outputs carry the times taken from it;
- every log that names the bench's devices, paths or machines.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it with its working
  tree clean. Its port, shared-engine and lite-core files were those of the main line on 2026-12-11. This record does not compare them with the files
  published with it.
- **Patches applied to the core:** none (the lite core has none).
- **The bench application** (not published): the 2026-12-11 run's, with one change. The SCI1 receive routine's longest run in the counter block is
  cleared once, at the end of the first second the application sees as Op. The block's layout is unchanged.
  - **Its EV half:** version list 2, 252, 3; version 2 selected; Init ratings from the station's nominal voltages ±10 % and its maximum currents; in Op,
    EvAwake 1, 0 A, EvStatusOp Deny_V.
  - **A 128-byte counter block in RAM** (at 0x07C0), copied every 250 ms behind a sequence byte and read over BDM while the part runs.
  - **Three sleep cycles** (T = 1, 5 and 12 s), started by a console command or by the application itself 3 720 s after its first Op, once a boot.
  - **A console** on SCI0 at 115 200 bit/s. **Its two interrupt routines** call the port's routine bodies and time them on a counter-only FTM2.
- **Port configuration:** `LINP_BUS_HZ` 16588800UL (SCI1 divisor 54), `LINP_COUNTERS` 1, one interface on SCI1, the J3068 LDF's responder node.

## Target
- **Board (the board under test):** a LIN-CP board carrying the part, with SCI1 on its LIN-CP transceiver. The part reads SYS_SDID 0x6040 (PA32/PA60 class); the
  image uses the PA32 map. The stored trim reads 01 8E; the port's tick ran 0.18 % fast against the host's clock (M8), so the bus was about 16.62 MHz.
  **Power:** the station's proximity supply, about 11.9 V. Room temperature only.
- **Other bus nodes:**
  - **The station:** an EVSE controller with a bench build of its firmware (not ours, not published), the LIN commander on the control pilot, holding
    the board's proximity supply on. Its reset cuts that supply and restores it about 1 s after its restart: that is the power cycle that started the part.
  - **The B load:** the switches of a vehicle-simulator box, presenting state B with the box's own LIN node bypassed (silent). They were switched to A
    and back to B once, for the idle-sleep line.
  - **AC:** live, the station's cable to the vehicle simulator. The board requested no energy; the station's contactor state was not logged.
  - **The scope:** Rohde & Schwarz RTB2004 (firmware 02.400) on the control pilot: forced 0.5 s captures at 2 MS/s and 20 ms captures at 50 MS/s
    triggered on the pilot's falling edge.

## Tool versions
- **Compiler and linker:** CodeWarrior for Microcontrollers V6.3, its HC08 compiler (`-Cs08 -WmsgNe500 -Dinline= -DLINP_BUS_HZ=16588800UL
  -DLINP_COUNTERS=1`, plus the image's build id) and SmartLinker V-5.0.37 (`-M -B -WmsgNe500`); 0 errors, the PA32 derivative's toolchain files used in
  place.
- **Programmer:** a BDM pod with USBDM firmware 4.12 and its command-line programmer (PA32 flash settings). It kept the stored trim, programmed the
  security byte unsecured, and verified the image by read-back.
- **Counter reads:** a read-only BDM reader (no reset, no halt). Each attempt reads the sequence byte, the block, then the sequence byte again, and
  accepts the block only when the byte was even and unchanged; otherwise it reads again, at most four attempts.
- **Host:** Linux, Python 3.

## Commands
1. Read the part's identity and nonvolatile bytes; read its flash twice and compare it with the previous bench image's bytes (all equal). Not published.
2. Program the image and verify it; read back the stored trim, the security byte and the reset vector. The part was left halted: no reset or `go`
   from the programmer.
3. Reset the station once: its proximity supply dropped and came back, and the image booted on its own. The station's boot with the pilot at B
   started its LIN test, and the board answered.
4. Read the counter block every 10 s (every second around the start and the idle sleep), take the scope captures, read the stack region five times.
   The reads are `block-series.csv` (every decoded field, from 21:21:00 UTC).
5. Decode the captures with the line decoder in its LIN-CP mode, breaks of 11 bit times and more: the `frames-*.log` files.
6. Switch the B load to A, wait about a minute, and back to B (the idle-sleep line).
7. Analyse the 10-minute window (`analysis-10min.log`), the one-hour window and the sleep cycles (`analysis-soak.log`), and the repeat hour
   (`analysis-soak-repeat.log`).

## Results
**The 10-minute scenario set** (from the counter reader's first read, 21:32:20 UTC, for 600 s; see "Deviations"):

| item | result | log file | note |
|---|---|---|---|
| the board answers every EV header with a whole response and the right content | PASS | `analysis-10min.log` (M1), `frames-op-*.log` | 52 895 headers in 596 s, all answered; the five Op frames 10 578 to 10 579 each. EvStatus version 2, Deny_V, 0 A. The Init ratings were not captured in this run |
| the station's frames are received | PASS | M2 | version list, nominal voltages and maximum currents in Ver and Init; status and info frames +10 579; checksum errors 0 |
| the board's bit rate against the station's | PASS | M3 | 19 229.3 to 19 242.3 bit/s against the station's sync 19 228.2 to 19 234.4: at most 0.060 % apart (7 frames timed) |
| the response and the frame within LIN's limits | PASS | M4 | response space 5.00 to 7.45 bit times, 1.00 to 2.01 between bytes; frames 138.0 to 148.4 bit times against 173.6 |
| the stack | PASS | M5 | 290 bytes of 512 (75 % is 384); BDM reads of the region agree with the block |
| read-back (bit) errors | PASS | M6 | 0 |
| breaks against the headers on the line; sync errors | PASS | M7 | 88.75 breaks a second against 88.6 headers a second on the pilot; sync errors 0 |
| the port's tick against the host's clock | PASS | M8 | 1 997.12 a second, +0.164 % from 1 993.85 |
| the line's levels | PASS | M9 | recessive 9.35 V, dominant 1.14 V; no state-C level and no PWM |
| version, Init and Op | PASS | VIO | Op 0.8 s after the J3068 session started (21:21:35.2 to 21:21:36.0 UTC); version 2; no J3068 session ended in the window |
| timeouts | recorded | T | headers unanswered 0; no-LIN ends 0 |

**The one-hour soak with sleep and wake** (the first hour: from the first Op, 21:21:34 UTC, + 30 s, for 3 600 s; then the three cycles; then the idle
sleep):

| item | result | log file | note |
|---|---|---|---|
| length; one J3068 session in Op; every read decoded; torn reads at most 1 %; no gap over 30 s | **FAIL as written** (first hour); **PASS** (repeat hour) | `analysis-soak.log` (S1), `analysis-soak-repeat.log` (S1) | First hour: our counter reader started 646 s after the first Op, so the window holds 2 976 s of reads (358 reads, 0 torn, longest gap 10.1 s). Repeat hour (23:21:09 to 00:21:09 UTC, the J3068 session after the idle-sleep line): 3 590 s, 360 reads, **0 torn**, longest gap 10.1 s, one J3068 session in Op. Over the whole run the reader made 1 351 reads, reread 183 (from the reader's log, not published) and gave up on none |
| no reset; the clock | PASS | S2 | build id 0xD5EE in every read; uptime rising; +0.180 % (first hour), +0.179 % (repeat) |
| the port's error counters | PASS | S3 | checksum, framing, overrun, read-back, sync and short-response +0 in both hours; no header left unanswered (breaks minus responses differ by one header in flight at a read, never more); the late-tick count is not kept by the port |
| every Op frame as often as the others | PASS | S4 | spread at most 1 in every 10 s window; their sum 264 156 against 264 157 breaks (first hour), 318 640 against 318 639 (repeat) |
| the EV held | PASS | S5 | EvStatusOp 0 in all 1 351 reads; version 2; the station's status constant `02 ab 3f 3f 3f 3f ff ff` |
| sleep and wake, three cycles (T = 1, 5, 12 s) | PASS [power-on] | S6, `block-series.csv` | each cycle: the go-to-sleep in the same console second as EvAwake 0, sleep by command, the first wake-up pulse answered by the station's break after 26.11, 45.87 and 35.49 ms (limit 150 ms); Op at most 5.77, then 0.80 and 0.60 s after the pulse. The application started the cycles itself, 3 720 s after its first Op |
| the wake-up pulse | **NOT RUN** | S7 | the cycles run once a boot and ran before the wake capture was armed; capturing one would need another power cycle |
| the stack through the soak | PASS | S8 | at most 290 of 512; five BDM reads of the region, each equal to the block |
| the interrupt routines' longest runs against half a byte time | **FAIL as written** | S9, `block-series.csv` | SCI1 receive **294.5 µs** (2 443 FTM2 counts at bus/2) from the first Op on, tick 82.0 µs. The clear at the first Op took effect: the console's counter line at the first Op second shows 2 418 counts, the next one 2 443, and it never rose after. The long run came in the second second of Op, 1 to 2 s after the J3068 session started; the same 2 443 counts were seen at the LIN start on 2026-12-11 |
| the wire at about 41 and 69 minutes | PASS | S10, `frames-op-41min.log`, `frames-op-69min.log`, `frames-repeat-*.log` | bit rates 0.136 / 0.123 % apart; frames at most 149.5 bit times; 9.35 / 1.14 V; no state C, no PWM (the repeat's captures likewise) |
| the EV never asks for energy | PASS | S11 | EvStatusOp 0 and 0 A everywhere; the pilot never at the state-C level; the station's contactor not logged |
| idle sleep after the B load goes | PASS [power-on] | S12, `block-series.csv` | the station stopped LIN when the pilot went to A; the board slept **5 016 ms** after the last bus transition (4 to 10 s) and counted one idle sleep. After the switch back to B the bus woke it and the J3068 session ran to Op again in 1 s |

## Images and sizes (hardware runs)
- **The bench image** (not published): S-records sha256 11c253191419f641ffbca38b2f49692d917635b293094cc049c1048e59f5b895. 17 466 bytes: 0x8000 to
  0xC433 plus the vectors at 0xFFC8, 0xFFD8 and 0xFFFE (reset vector 0xAFEE); nothing in 0xFF6E to 0xFF7F. Build id 0xD5EE. 82 bytes larger than the
  2026-12-11 image: the clear, its call, and a longer banner.
- The port's sizes in a field build are those of `../2026-12-02-mc9s08pa16-cw63/RECORD.md`.

## Deviations and open points
- **The logs were not edited.** `analysis-*.log` are the analyses' outputs; `frames-*.log` are the line decoder's outputs under new names (minutes from
  the first Op, or from the repeat hour's Op); `block-series.csv` is every decoded field of the counter block's reads.
- **Labels in the logs.** `M1` to `M9`, `VIO`, `T` and `S1` to `S12` are the analyses' names for the rows above; `W5` and `W6` their names for the
  10-minute window and the hour. None is a status of the port. The analyses tag rows with the start mode, here `power-on`.
- **The 10-minute window's start.** The counter reader started 646 s after the first Op, so the 10-minute window counts from its first read, inside the
  same J3068 session in Op.
- **The repeat hour.** The first hour holds only 2 976 s of reads, and the application's own sleep cycles fell after it. The torn-read line was
  therefore judged again on the first full hour of Op after the idle-sleep line; the stack, the counters and the frame balance were judged there too.
  Both hours are published.
- **Fixes to the analyses before judging:** S3 counts a header unanswered only when breaks minus responses grows beyond one header in flight; S4 takes
  the 16-bit per-frame counts modulo 65 536; S6 finds the cycles the application starts by itself; S9 reads the maximum before the first cycle.
- **One framing error** at the bus's wake after the switch back to B, 18 s before the repeat hour; none in any judged window.
- **The interrupt maximum.** The 294.5 µs run happens once, in the first seconds of Op, in both runs. Finding the path that takes it, and whether it
  is the port's, is open.
- **Not run:** the wake-up pulse on the wire in this boot; the bit rate over temperature; a field build without the counter block or console.

Corrected 2026-12-13 after the review of the public tree (XE-03, XE-09): the lab's names for the bench and the board are replaced by "the board under test (a LIN-CP board)"; the reader's 183 rereads are marked as taken from its log, which is not published. No verdict, judged result or log changed.
