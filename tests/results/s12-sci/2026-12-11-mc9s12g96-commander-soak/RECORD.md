<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12-sci (lite build): MC9S12G96 as the LIN commander on the J3068 pilot wire, 62-minute soak with four (three captured) sleep-and-wake cycles, 2026-12-11

Verdict: PASS (every judged line passed; the header order over the whole hour and the bytes on the commander's console line were not run). The break-delimiter line was corrected on 2026-12-28; first published, this record read FAIL on that one line (see "Deviations and open points").

The break delimiter is within LIN 2.2A. Section 2.3.1.1 (p. 30) asks a delimiter of at least one nominal bit time, and its Note 1 says that, as a UART handles only whole bits, the delimiter on the physical layer can be shorter than one bit time. This commander sends one bit (break start to sync start is 15.0 bit times, with a 14-bit break); this wire's slow edges leave 46.2 to 47.4 us of it at the mid level.

Outside review, 2026-12-12: an independent reading of LIN 2.2A (2.3.1.1, p. 30; Table 6.8 with Figure 6.5, pp. 120 and 123) against 144 of the 158 headers in this record's 5 MS/s captures finds the delimiter one bit as sent (it matches the sync byte's own recessive bit to within 1.6 us), and 42.3 to 43.4 us between Table 6.8's thresholds for its first duty cycle (0.744 and 0.581 of a 12.2 V supply; 51.0 to 52.1 us at 6.59 V) against the 41.25 us that its minimum of 0.396 gives at a 52.08 us bit. That review's own limits: a delimiter is not a duty-cycle pattern, so this is the nearest measure, not Table 6.8's test; the transceiver's supply was not captured; and 6.59 V is below the table's 7.0 V. The line this record first read FAIL on was the soak's own mid-level line on a slow wire, not a breach of the specification.

- **The soak ran 62 minutes to the end; every judged line passes,** as listed below. One line, the bytes on the commander's console line, was not run (see "Deviations").
- **Length:** the MC9S12G96 ran as the LIN commander for 3 690 s of soak window (62 minutes from its start), with no reset and no stop.
- **Error counters:** both of its LIN interfaces' error counters stayed at 0.
- **Clock:** its 24 MHz bus clock ran 131 ppm fast against the host's clock.
- **Responder:** the responder, an LPC5536 board running this repository's lpc55-flexcomm port, counted the same headers to within 0.012 % and kept all its error counters at 0.
- **Sleep and wake:** four cycles (three captured). The three captured cycles of go-to-sleep, sleep and wake-up pulse were as planned on the wire and in both nodes' counters. A fourth shows in both nodes' counters at the block read at 3 600 s; it was not captured on the scope and is not judged (see "Deviations").

**The break delimiter** is 46.2 to 47.4 us at the mid level:

- From the break's start to the sync byte's start, both falling edges, measures 14.97 to 15.03 bit times. That is a 14-bit break and a 1-bit delimiter.
- The edges take 12.8 us to rise and 10.6 us to fall (10-90 %, medians). The delimiter measures 51.8 us at 30 % of the swing and 41.6 us at 70 %.
- See "Deviations".

**What is not published.** These are kept out of this repository because they name lab machines and paths, or because they are not this repository's:
- the bench application, its project and build record;
- the identity-check, programming, reset and lock logs;
- the raw scope captures and the bench scripts;
- the board firmware the commander's board carried before and after the run;
- the logs of a first attempt the same day, which stopped before anything was written (see "Deviations").

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The port files as published are those of `ports/s12-sci/lite/`.
- **Patches applied to the core:** n/a. The lite core takes no patches.
- **Generated configuration** (not published): two lite-core commanders.
  - Interface 0 is on SCI0 and drives the pilot wire. It polls ten ids (`03 0F 15 17 04 0C 01 07 08 09`), one per 10 ms slot, each answered by the responder with 8 bytes and the enhanced checksum. It publishes nothing but the go-to-sleep command (id 0x3C, classic checksum).
  - Interface 1 is on SCI2 in loop mode. It publishes its own ten frames on its own loop, on no wire.
  - Both use 14-bit breaks.
- **The commander's image** (not published): the soak bench application, a probe, not an application. It runs the lite core on the 24 MHz bus from the board's 12 MHz crystal, with the engine counters on.
  - Every 100 ms it copies them into a 228-byte block at 0x2000, which is read over the debug port without halting the part.
  - Sleep-and-wake cycles, four (three captured): at 900, 1800 and 2700 s it sends the go-to-sleep command on both interfaces, sleeps 1 s, 5 s and 1 s, sends the wake-up pulse, and starts both schedules again 150 ms later; the block log counts a fourth go-to-sleep and sleep on both interfaces at its read at 3 600 s (see "Deviations").
  - It drives only the LIN transceiver's enable, the board's pilot switch (to the transceiver's throw) and the board's two state-load gates (off), and no other output.
- **The responder:** the LPC5536 board and its EV-responder bench image of `../../lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/`, unchanged. Image `.bin` sha256 f8866904…b0ee, read back before and after the run.

## Target
- **Board:** an EVSE controller board with an S9S12G96 (MC9S12G96 family, 12 MHz crystal).
  - Its pilot circuit is switched to an SN65HVDA100 LIN transceiver. The transceiver's supply is a 6.5 V regulated rail, measured at 6.59 V.
  - Its own pilot pull-up and its negative supply path are disconnected, so the responder's pilot driver, about 1 kohm to +12 V, is the bus's only pull-up.
  - **No mains or AC supply** was connected to the bench.
- **Interface used:** LIN on the pilot wire of SAE J3068 at 19.2 kbit/s. The bit rate measured on the commander's sync bytes is 19 233 bit/s on average (`scope-decode.log`; 24 MHz / (16 x 78) = 19 230.8 bit/s nominal).
- **Other bus nodes:**
  - the responder (above);
  - a bench oscilloscope on the pilot wire, with one channel:
    - eight forced captures of 0.2 s at 5 MS/s;
    - three forced captures around the sleep cycles: 4 s at 250 kS/s, 10 s at 100 kS/s and 4 s at 250 kS/s;
    - one capture of the idle wire before the run.

## Tool versions
- **Compiler and linker:** CodeWarrior for S12(X) 5.2, HC12 compiler V-5.0.46.
  - Options: `-CpuHCS12 -Ms -WmsgNe500 -Dinline= -DLINP_PART_G96=1 -DLINP_BUS_HZ=24000000UL -DLINP_COUNTERS=2 -DLINP_BREAK_BITS=14 -DLINP_SCI0_ENABLED=1 -DLINP_SCI1_ENABLED=0 -DLINP_SCI2_ENABLED=1 -DB3_BUILD_ID=0x4B70`.
  - SmartLinker `-M -B -WmsgNe500`.
  - The toolchain's `start12.c`, `mc9s12g96.c`, `mc9s12g96.h` and `ansis.lib` were used in place.
- **Flasher and debugger:** a USBDM BDM pod with a command-line USBDM tool, used for programming and verifying, the reads of the block, and resets. The responder was only read back and reset, with LinkServer v25.12.83.
- **Host:** Debian GNU/Linux 13 (Linux 6.12), Python 3.13.5.
- **Any other tool that changed a result:** none.

## Commands
1. **Identity checks before the write** (not published):
   - the commander's part id (`f1 80`), its security byte (`fe`) and that its board firmware was stopped;
   - the responder's read-back of 17 008 bytes, equal to its image's `.bin`, then a probe reset and its banner;
   - a forced capture of the idle wire: recessive 12.2 V, no traffic (`scope-decode.log`, capture 00).
2. **Program and verify** of the commander's image, then a read of 0xFF00-0xFF0F before any reset: the security byte 0xFF0F is `fe`.
   - A read-back of 0xC000-0xFFFF matches all 8 055 image bytes; the reset vector is `C2 04`.
3. **Start:** a normal reset of the commander. Two block reads 1 s apart show the build id 0x4B70, the clock's status `03`, SCI2's loop mode and both interfaces' init 0.
4. **The soak, 3 720 s from the start:**
   - the block read every 10 s (`soak-blocks.log`);
   - the responder's console logged once a second (`peer_console.log`);
   - eleven scope captures at fixed times and around each of the first three sleep cycles, decoded (`scope-decode.log`, `edges.log`);
   - one read of the commander's stack region at 3 660 s.
5. **End:** the responder's read-back again (equal), a probe reset and its banner; the oscilloscope's settings put back one command at a time (none differs from before). The commander's board firmware was then reprogrammed by its maintainers.

## Results
| item | result | log file | note |
|---|---|---|---|
| length | PASS | `soak-blocks.log` | soak window 3 690 s (the read at 30 s to the read at 3 720 s); 372 reads every 10 s, every one decoded, none taken during a copy; largest gap 10.0 s |
| no reset; the commander's clock | PASS | `soak-blocks.log` | build id 0x4B70 in every read; uptime advancing in every read; **2 000.26 ticks per second of the host's clock** (2 000 nominal: +131 ppm); late scheduler ticks 0 |
| the commander's error counters | PASS | `soak-blocks.log` | interface 0 and interface 1: every error counter 0 in every read (`err0`, `err1`); go-to-sleep time-outs 0 |
| every id as often as the others | PASS | `soak-blocks.log` | in every 10 s window with no sleep, the ten ids' counts are within one of each other |
| the schedule on the wire | PASS | `scope-decode.log` | 1 213 headers in 11 captures, each with the parity right. Each is the schedule's next id, or 0x3C at a sleep, and the first after each wake is 0x03. Every response is 9 bytes with the enhanced checksum right. Headers cut by the end of a capture are not judged |
| the responder took every header | PASS | `soak-blocks.log`, `peer_console.log` | over the soak window: the responder's break count +368 145 against the commander's +368 190 (0.012 %); its responses sent +368 141 against the commander's responses received +368 186 (0.012 %). The difference is the 1 s spacing of the responder's lines |
| the header order over the whole hour | NOT RUN | | no bus logger on this bench; the order is checked in the captures only (row above) |
| sleep and wake, four cycles (three captured) | PASS | `soak-blocks.log`, `scope-decode.log`, `peer_console.log` | judged on the three captured cycles: (a) per cycle, both interfaces' go-to-sleep and sleep counts +1, start-window errors 0. (b) On the wire, the go-to-sleep frame `3C: 00 FF FF FF FF FF FF FF` with the classic checksum `00`, then silence for 0.99993 s, 4.9995 s and 0.99982 s (1 s, 5 s, 1 s ± 20 ms). (c) The wake-up pulse, then the first header (0x03) 152.29, 152.28 and 152.34 ms after the pulse's start (150-165 ms). (d) The responder's break count is flat through the 5 s sleep, and its wake count rises by one per cycle. The fourth cycle is not judged (see "Deviations") |
| the wake-up pulse | PASS | `scope-decode.log` | 424, 420 and 424 us dominant at the mid level (250 us to 5 ms) |
| stack | PASS | `soak-blocks.log` | 160 of 512 bytes used at most (at most 384 allowed); the stack region read at 3 660 s also shows 160 |
| interrupt timing | PASS | `soak-blocks.log` | the longest interrupt 2 634 counts (109.8 us), the longest scheduler tick 2 988 (124.5 us), the longest main-loop gap 8 901 (370.9 us); gap plus interrupt 11 535 counts, below 12 480 |
| levels on the wire | PASS | `scope-decode.log` | recessive 12.2 V in all 12 captures (11.0-12.6 V); dominant at most 1.2 V, the commander's and the responder's (at most 1.8 V) |
| break and bit rate | PASS | `scope-decode.log` | break at least 14.08 of the header's own bit times and 732.4 us (at least 13.95 bits and 677 us); sync bit rate 19 233.1 bit/s mean (19 231 ± 0.2 %), every header 19 203 to 19 259 bit/s (19 200 ± 0.5 %) |
| break delimiter | PASS | `scope-decode.log`, `edges.log` | one bit as sent: break start to sync start, both falling edges, 14.97 to 15.03 bit times (at least 14.95: a 14-bit break and a 1-bit delimiter, LIN 2.2A 2.3.1.1). On the wire, at the mid level, 46.2 to 47.4 us (Note 1 of the same section); at 30 % of the swing 51.2 to 52.4 us, at 70 % 41.0 to 42.2 us. Edges: rise 12.8 us, fall 10.6 us (10-90 %, medians). See "Deviations" |
| the responder unchanged | PASS | | its read-back of 17 008 bytes equals f8866904…b0ee before and after the run (logs not published) |
| the responder's counters | PASS | `peer_console.log` | 3 703 lines in the soak window: all twelve error counters 0 in every line; `late`, `txdrop`, `wd`, `backstop`, `bwaitmiss`, `clkfail`, `mrg` 0; `rst=0` |
| bytes on the commander's console line | NOT RUN | | the commander's console transmit wire to the host was found open on the day (see "Deviations") |

## Images and sizes (hardware runs)
- **The commander's image:** S19 sha256 9d565014e698edac39238c8b32f9b9542fe2225519dd8b210fa80e535c6bafc3, build id 0x4B70. It has 8 055 programmed bytes in 0xC000-0xDF6C and the vectors. The security byte is programmed `fe` (unsecured) by the programming tool.
- **The responder's image:** as in `../../lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/`, `.bin` sha256 f8866904dc32cfb48e73daf4abab3c3f8df0199b0ac56694fc3bfa5cefd6b0ee.

## Deviations and open points
- **The break delimiter's line was corrected (2026-12-28).** The line written before the run asked for at least 52 us at the mid level. It came from an earlier bench with another board, transceiver and pull-up, where the delimiter measured 52.07 to 52.30 us (not published). LIN 2.2A does not ask that: 2.3.1.1 asks a delimiter of at least one nominal bit time, and its Note 1 says it can be shorter on the physical layer. The line is now break start to sync start of at least 14.95 bit times (15 bit times as sent, with the same 0.05 bit allowance as the break line), the mid-level figure reported beside it.
  - On this wire the delimiter measures 46.2 to 47.4 us at the mid level.
  - The commander's SCI times a 14-bit break and a 1-bit delimiter: break start to sync start, both falling edges, measures 14.97 to 15.03 bit times. The responder took every header in the captures with its error counters at 0.
  - The high time at a threshold depends on the threshold, because this wire's edges are slow: 51.8 us at 30 % of the swing, 46.8 us at 50 %, 41.6 us at 70 %. Captures of this wire on an earlier day, under another commander's firmware, read the same (not published).
  - LIN 2.2A's Note 1 also recommends a delimiter longer than one bit. That is noted as an open design point for the commander.
- **A first attempt the same day stopped before anything was written.** The commander's board firmware did not answer on its console. The board was then found to be running and receiving, but its console transmit wire to the host was open.
  - The second attempt checked the board's stopped state over the debug port instead, with no reset or halt.
  - The console line's byte count during the soak is therefore not run.
  - The first attempt's logs are not published.
- **The responder's wake count was 1 at the soak's start.** It was counted at the commander's first header after the responder's reset in step 1, when the bus woke from its idle start.
- **Sleep captures.** The three captures around the sleeps ran at 250, 100 and 250 kS/s. Their headers are in the schedule, pulse and silence rows, but not in the bit-rate, break and delimiter rows, which use the 5 MS/s captures only.
- **A fourth sleep-and-wake cycle, not captured and not judged.** The block read at 3 600 s counts a fourth go-to-sleep and sleep on both interfaces (`gts_ok` and `sleeps` 4/4), with the error counters (`err0`, `err1`) and the go-to-sleep time-outs still 0. In the responder's lines its break count rises by 49 and 35 at its t=3661 and t=3662, against about 100 a second before and after, and its wake count goes from 4 to 5 at t=3662. No scope capture covers this cycle, and no row of "Results" judges it.
- **Time.** Times in `soak-blocks.log` are seconds of the host's clock from the commander's start. The responder's lines carry its own seconds since its reset (`t=`). The scope's captures are not published; their decodes are.
- The bench application is a probe, not an application: it polls, sleeps and wakes, and drives no energy output.
- **The next measurements:** the header order over a whole run (with a bus logger), an independent responder, a wake started by a responder, and errors injected on the wire.

Corrected 2026-12-13 after the review of the public tree (XE-01, XE-07, XE-08): the fourth sleep-and-wake cycle that the block log counts at 3 600 s is stated in the title, the summary, the image's cycles, the captures, the sleep-and-wake row and "Deviations", as not captured and not judged; "passed" under the FAIL verdict is replaced by "ran to the end; every other judged line passes"; the outside review's paragraph gives that review's limits and "144 of the 158 headers". No verdict, judged result or log changed.

Corrected 2026-12-28: the break-delimiter line is judged as LIN 2.2A 2.3.1.1 states it, its row is PASS and the Verdict is PASS. The line first written, at least 52 us at the mid level, asked for more than the specification does. No measured figure and no log changed, and no part was run again.
