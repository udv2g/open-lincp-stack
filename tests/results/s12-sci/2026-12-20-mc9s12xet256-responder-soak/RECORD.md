<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12-sci (open core, engine in CPU interrupts): MC9S12XET256 as the J3068 EV, a LIN responder, under a J3068 reference node's SE: a 63-minute soak in Op at version 2, 2026-12-20

Verdict: PASS (every judged line passed; sleep and wake and the header order were not run and are listed as such; the soak's 16-bit per-frame counts stopped at 65 535 after about 61 minutes, and the end reads came 11 minutes late: both under "Deviations")

- **Op at version 2:** at the first status read, 58 s after the image started, the reference node's SE had reached Op with this EV, version 2 selected, both nodes' statuses showing Ver, Init and Op complete. They held Op for the whole soak and to the end reads 11 minutes after it: no return to Ver, no second entry into Op.
- **Length:** a judged window of 3 720.1 s (379 block reads, every 10 s, none bad), with no reset.
- **Error counters:** the port's (framing, overrun, noise, checksum, read-back, bit error, header, short response, dropped event, orphan byte, stale decision, lost and merged tick, refused command) were 0 in every read.
- **Traffic:** 330 191 breaks in the window (88.76 a second): 132 076 frames received and 198 115 sent without error, at a steady rate; the five ids of the SE's Op table each moved within one of each other while their 16-bit counts were in range.
- **The peer:** a J3068 reference node's SE, the commander, on a second board of the same kind. Nothing it printed or carried is published.
- **Not in this run:** sleep and wake (the SE sent no go-to-sleep command in it), the header order over the hour (no bus logger), a capture of the wire, errors on the wire.

**What is not published.** These are kept out of this repository because they name lab machines, ports and paths, or because they are not this repository's:
- the bench application, its project, its images (their sha256 are below) and its build records;
- the load, lock, hand-back and end logs, the test plan and the bench scripts;
- the frame buffers' contents as the console's `f` command prints them, which hold the reference node's frames as well as this node's (only their version byte is given below);
- everything the reference node printed or carried;
- a first banner check, which stopped before it sent anything (see "Deviations");
- the earlier rounds of the bench application the same night (see "Deviations").

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it. Its port files are byte for byte the 21 files of `ports/s12-sci/include/`, `ports/s12-sci/src/`, `ports/common/engine/` (less the lite adapter, which this build does not use) and `ports/common/hal/` published with this record (compared by sha256), and so are the core and the patches below.
- **Patches applied to the core, in order:** the eight patches 0001 to 0008 of `patches/`, on `upstream/mcux-lin_stack`.
- **Generated configuration** (not published): this repository's generator (`src/lingen/`) run on a J3068 version-2 LDF that is not published; one LIN interface on SCI2; the node is that LDF's EV, a responder.
- **The image** (not published): the XET256 bench application's EV, a probe, not an application.
  - It runs the open core and this port with the engine in CPU interrupts on SCI2, on a 48 MHz bus, with the J3068 version negotiation, Init and Op of version 2 on top. It asks for no energy.
  - It presents pilot state B from its start and never state C.
  - A console on SCI4 at 115 200 bit/s: `v` prints the banner, `s` a status line, `b` a 132-byte soak block in hex (`soak-blocks.log` gives its layout), `f` the frame buffers, `H` asks for a hand-back to the board's serial boot loader (`Y` confirms; any other key or 10 s cancels).
- **Port configuration:** `LINP_PART_XET256` 1, `LINP_BUS_HZ` 48000000UL, `LINP_SCI2_ENABLED` 1 and the other SCIs off; every other setting at its default.

## Target
- **Board:** a controller board with an MC9S12XET256 and a LIN transceiver on a J3068 pilot circuit (the board is not named here). Bus clock 48 MHz. The boards were powered from a 12 V bench supply; **no mains or AC supply** was connected.
  - The application's 500 us tick ran 2 000.0 a second of the host's clock over the window (`soak-blocks.log`, `uptime`).
  - The bit rate was not measured: no capture of the wire was taken in this run. The SCI divisor is 156 at 48 MHz (19 230.8 bit/s nominal).
- **Interface used:** SCI2, LIN on the J3068 pilot wire at 19.2 kbit/s; the console on SCI4.
- **Other bus nodes:** a J3068 reference node's SE, the commander, on a second board of the same kind.

## Tool versions
- **Compiler and linker:** CodeWarrior for S12(X) 5.2, its HC12 compiler and SmartLinker, on a build service (the build log names the suite, not each tool's version string).
  - Options: `-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA -F2 -WmsgNe500 -WmsgFbm -Dinline= -DLINP_PART_XET256=1 -DLINP_BUS_HZ=48000000UL -DLINP_SCI0_ENABLED=0 -DLINP_SCI1_ENABLED=0 -DLINP_SCI2_ENABLED=1`, and the bench application's role and build-id definitions.
  - The toolchain's `start12.c`, `datapage.c`, `mc9s12xet256.c` and `ansixb.lib` were used in place.
  - The build: 0 errors, 94 warnings and 111 informational messages, none from a file of the port: 90 warnings are C1106 (non-standard bit-field type) in the core's `lin.h`, and 4 are the bench application's.
- **Loader:** the board's serial boot loader, on SCI4 (not this repository's).
- **Host:** the console was driven from a Linux host (Python 3.13.5). The decoding in this record was run on macOS with Python 3.14.5.
- **Any other tool that changed a result:** none.

## Commands
1. **The load** (not published): the image through the board's serial boot loader, then the application's start at about 02:52:01Z.
2. **Console checks** (`console.log`), from 02:52:59.8Z:
   - `v`: the banner;
   - `s`, `b`, `s`, `b` about 2.5 s apart: role, state and counters;
   - `H`, then `N`: cancelled; `H` and no key: timed out;
   - `f` (the frame buffers; their lines are not published), then `s`.
3. **The soak, 63 minutes** (`console.log`, `status.log`, `soak-blocks.log`): `v` and `b` every 10 s, and `s` every 60 s.
   - The judged window runs from the first read at least 60 s after the soak's first read (`t_s` 60.0) to the last read.
   - The console tool's last line says 378 block reads; it does not count its closing read, and the log holds 379.
4. **The end reads** (`console.log`): `s`, `f`, `b`, `s`, at 04:07:38.7Z.
5. **The hand-back** (not published): `H`, `Y`.

How the published logs were made, with no other edit:
- `console.log` is the console tool's logs of steps 2, 3 and 4 in that order. The line that names the console's port when each log opens, the lines of the bench lock's renewals, the frame-buffer lines (`< F nn ...`), and the status (`< S ...`) and block (`< BLK ...`) replies are removed; the last two are in the next two files.
- `status.log` holds every status line of those logs, with its time and the part of the run (check, soak, end). One field is renamed: the count of returns to Ver, which the line names after J3068 sessions, is `ver_returns`.
- `soak-blocks.log` decodes every block line of those logs, one line each, and gives the block's 132 bytes in hex (the line's sum, checked when it was decoded, is left out). Its header gives the columns and the block's layout.

Times in the logs are seconds of the host's clock (Unix time); `t_s` in `soak-blocks.log` counts from the soak's first read.

## Results
| item | result | log file | note |
|---|---|---|---|
| banner | PASS | `console.log` | exactly `XET256 EV responder build=9C08 marker=ABCD crc=70B5` at every `v` |
| role, uptime and counters at the start | PASS | `status.log`, `soak-blocks.log` | role EV; the uptime moved 2 000.4 a second over two blocks 2.5 s apart; every error counter 0. The frame counts were already moving at the first read: the SE polls as soon as the EV presents state B |
| hand-back commands | PASS | `console.log`; the hand-back log is not published | `H`, `N`: `HANDBACK: cancelled`. `H` and no key: `HANDBACK: timed out` after 10.0 s. At the end, `H`, `Y`: `HANDBACK: going to the loader`, then the board's loader banner at once on the same port; the loader's menu answered a carriage return sent to it about 3 s later (relayed; that log is not published) |
| the ids the SE polls move, and the error counters stay flat over the window | PASS | `soak-blocks.log` | the SE's Op table: 02, 03, 04, 0B and 0C moved +62 844 each from `t_s` 60.0 to 3 600.2 (3 540.2 s), with a spread of at most 1 in every read; at 3 610.1 their 16-bit counts read 65 535 (see "Deviations"). No other id moved. Over 3 720.1 s (`t_s` 60.0 to 3 780.1, at least 60 minutes): fe, ovr, nf, csum, rdbk, berr, hdr, shrt, evdrop, orphan, stovr and stray read 0 in every read (`stovr` and `stray` are not counted on this node). The port's `stale`, `tick_lost`, `tick_merged`, `cmd_drop` and `wake` also read 0 throughout |
| frames over the whole window (recorded) | steady | `soak-blocks.log` | breaks +330 191 (88.76 a second), received +132 076 (35.50 a second), sent +198 115 (53.26 a second). Every 10-minute part of the window is within 0.004 % of the window's rate, before and after the 16-bit counts stopped |
| no reset | PASS | `soak-blocks.log` | build 9C08, role EV and CRC 70B5 in all 379 reads of the soak, the 2 before it and the one at the end; the uptime rose in every read, 2 000.0 a second of the host's clock |
| Op at version 2 (recorded) | reached and held | `status.log`, `soak-blocks.log` | at the first status read (`up_s` 58): state OP, version 02 selected, own status 15 and the SE's 15 (Ver, Init and Op complete). The same in every read of the soak and in the end reads at `up_s` 4 536: `ver_returns` 0, `op_entries` 1. The selected version, byte 0 of every frame, was 02 in every frame buffer at the start and at the end (the `f` output, not published) |
| the SE's info code (recorded) | 0x11 | `soak-blocks.log` | the SE's first info entry, as this node last received it, was 0x11 from the first read to the last, with both nodes in Op at version 2; this node sent none (FF). Recorded as seen, not judged (see "Deviations") |
| the SE polls at all (a check of the bench's set-up) | PASS | `soak-blocks.log` | it polled throughout |
| the engine's longest run (recorded) | recorded | `soak-blocks.log` | `thr_max` 659 counts of 41.67 ns (27.5 us), the longest run of the engine in an interrupt since the start |
| sleep and wake | NOT RUN | | the SE sent no go-to-sleep command in this run |
| the header order over the whole hour | NOT RUN | | no bus logger on this bench |
| the wire (levels, break, bit rate) | NOT RUN | | no scope capture was taken in this run |

## Images and sizes (hardware runs)
- **The responder's image:** S-record sha256 e6fa04a389c82be9685cc14e34c2073e595735af1ca01d59cd9593987f420c35 (41 693 bytes, 541 S2 records), build id 9C08, banner CRC 70B5. It holds 17 312 bytes in 0x7F7F60-0x7FE7DF (global addresses).
- **Sizes from the map** (the whole bench application: the core, the port, the generated configuration and the application): near RAM 1 204 of 6 128 bytes, with the stack's 1 280 bytes outside it; near flash 3 733 of 26 352 bytes; banked flash 13 418 of 65 536 bytes. The soak block is at 0x2000.
- **The reference node's image:** not this repository's; not published.

## Deviations and open points
- **The 16-bit per-frame counts.** They count from the image's start and stop at 65 535 after about 61 minutes at this rate: here at the read at `t_s` 3 610.1. They are judged inside their range, 3 540.2 s of the window. For the last 180 s of the window the 32-bit received and sent counts stand for the traffic: they rose at 35.50 and 53.25 a second after the stop, the same rates as before it. Nothing more is claimed for the per-id spread after `t_s` 3 600.2.
- **The end reads came 11 minutes late.** The computer that timed the end slept, so the end reads ran at 04:07:38.7Z instead of about 03:56:30Z. The pair ran on unattended for those minutes; the end reads show Op at version 2 still held, every error counter still 0, and no reset (`up_s` 4 536). The soak's window is not changed by it.
- **The SE's info code 0x11.** The SE listed it in every read while both nodes were in Op at version 2. The SE had been running since before an earlier run the same night with an image of this application that did not negotiate the version. Whether the code is left over from that run, and what it means for that node, is not established here. It is recorded as seen and not judged.
- **A first banner check** stopped before it sent anything: when the console's port was opened 2.5 s after the image started, it handed over bytes it had kept while it was closed (the end of the loader's text and the start of the image's), and the console tool stops on any loader text. The tool now drops such bytes at open and logs how many (`stale bytes dropped at open` in `console.log`); the check was then run again. That first log is not published (it holds the loader's text).
- **Earlier rounds the same night** (not published) found two faults in the bench application, not in the port, and fixed them before this round: a flash check that switched the program page from banked code, so the image stopped before its console started, and a no-response count that read a status word the core does not update for a commander.
- The bench application is a probe, not an application: it negotiates, answers and counts, and drives no energy output.
- **The next measurements:** sleep and wake on this part with these files, a capture of the wire (levels, response space, bit rate), the header order over a whole run with a bus logger, and errors injected on the wire.
