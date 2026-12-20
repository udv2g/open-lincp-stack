<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12-sci (open core, engine in CPU interrupts): MC9S12XET256 as the J3068 SE, the LIN commander, against a J3068 reference node's EV: a 63-minute soak in Op at version 2, 2026-12-20

Verdict: FAIL, because one line of the soak fails as written: the per-id line names the ten ids that an earlier round of the bench application polled (03 04 07 08 09 0C 0F 15 17 01), and this round polls the five ids of its Op table, so three of the ten (0F, 15, 17) are not in it. On this round's Op table the five ids each moved within one of each other: +64 262 to +64 263 over the 3 620.1 s before their 16-bit counts stopped at 65 535.

- **The soak ran its 63 minutes to the end; every other judged line passes,** as listed below.
- **Op at version 2:** 2.0 s after its schedule started, the commander was in Op with version 2 selected, its own status and the peer's showing Ver, Init and Op complete. It held Op for the whole soak: no return to Ver, no second entry into Op (recorded, not a judged line of this soak).
- **Length:** a judged window of 3 720.1 s (379 block reads, every 10 s, none bad), with no reset and no stop.
- **Error counters:** the port's (framing, overrun, noise, checksum, read-back, bit error, header, short response, dropped event, orphan byte, stale decision, lost and merged tick, refused command) and the application's no-response count were 0 in every read. The application's `stray` count read 1 in every read of the soak and did not move; it moved once in the 3.6 s between the schedule's start and the soak's first read (see "Deviations").
- **Traffic:** 330 191 schedule slots and breaks in the window (88.76 a second): 198 114 frames received and 132 076 sent without error, at a steady rate.
- **The peer:** a J3068 reference node's EV, on a second board of the same kind. Nothing it printed or carried is published.
- **Not in this run:** sleep and wake (the image never sends the go-to-sleep command), the header order over the hour (no bus logger), errors on the wire.

**What is not published.** These are kept out of this repository because they name lab machines, ports and paths, or because they are not this repository's:
- the bench application, its project, its images (their sha256 are below) and its build records;
- the load, lock, hand-back and end logs, the test plan and the bench scripts;
- the raw scope capture and the scope's settings (the capture's decode is here);
- the frame buffers' contents as the console's `f` command prints them, which hold the reference node's frames as well as this node's (only their version byte is given below);
- everything the reference node printed or carried;
- the earlier rounds of the bench application the same night (see "Deviations").

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it. Its port files are byte for byte the 21 files of `ports/s12-sci/include/`, `ports/s12-sci/src/`, `ports/common/engine/` (less the lite adapter, which this build does not use) and `ports/common/hal/` published with this record (compared by sha256), and so are the core and the patches below.
- **Patches applied to the core, in order:** the eight patches 0001 to 0008 of `patches/`, on `upstream/mcux-lin_stack`.
- **Generated configuration** (not published): this repository's generator (`src/lingen/`) run on a J3068 version-2 LDF that is not published; one LIN interface on SCI2; the node is that LDF's SE, the commander, with its Ver, Init and Op schedules.
- **The image** (not published): the XET256 bench application, a probe, not an application.
  - It runs the open core and this port with the engine in CPU interrupts on SCI2, on a 48 MHz bus, with the J3068 version negotiation, Init and Op of version 2 on top.
  - A console on SCI4 at 115 200 bit/s: `v` prints the banner, `s` a status line, `b` a 132-byte soak block in hex (`soak-blocks.log` gives its layout), `f` the frame buffers, `g` starts the schedule, `p` parks it, `H` asks for a hand-back to the board's serial boot loader (`Y` confirms; any other key or 10 s cancels).
  - It drives no pilot-state output, relay or contactor.
- **Port configuration:** `LINP_PART_XET256` 1, `LINP_BUS_HZ` 48000000UL, `LINP_SCI2_ENABLED` 1 and the other SCIs off; every other setting at its default.

## Target
- **Board:** a controller board with an MC9S12XET256 and a LIN transceiver on a J3068 pilot circuit (the board is not named here). Bus clock 48 MHz. The boards were powered from a 12 V bench supply; **no mains or AC supply** was connected.
  - The application's 500 us tick ran 2 000.0 a second of the host's clock over the window (`soak-blocks.log`, `uptime`).
  - The bit rate was not measured from a sync byte in this run. The SCI divisor is 156 at 48 MHz (19 230.8 bit/s nominal); in the capture every low pulse is a whole number of bit times, and the break is 675.0 to 675.8 us (below).
- **Interface used:** SCI2, LIN on the J3068 pilot wire at 19.2 kbit/s; the console on SCI4.
- **Other bus nodes:**
  - a J3068 reference node's EV, on a second board of the same kind;
  - a bench oscilloscope on the pilot wire, one channel with a 10x probe: one forced capture of 0.2 s at 5 MS/s, about 3 minutes after the schedule's start.

## Tool versions
- **Compiler and linker:** CodeWarrior for S12(X) 5.2, its HC12 compiler and SmartLinker, on a build service (the build log names the suite, not each tool's version string).
  - Options: `-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA -F2 -WmsgNe500 -WmsgFbm -Dinline= -DLINP_PART_XET256=1 -DLINP_BUS_HZ=48000000UL -DLINP_SCI0_ENABLED=0 -DLINP_SCI1_ENABLED=0 -DLINP_SCI2_ENABLED=1`, and the bench application's role and build-id definitions.
  - The toolchain's `start12.c`, `datapage.c`, `mc9s12xet256.c` and `ansixb.lib` were used in place.
  - The build: 0 errors, 94 warnings and 92 informational messages, none from a file of the port: 90 warnings are C1106 (non-standard bit-field type) in the core's `lin.h`, and 4 are the bench application's.
- **Loader:** the board's serial boot loader, on SCI4 (not this repository's).
- **Host:** the console was driven from a Linux host (Python 3.13.5). The decoding in this record was run on macOS with Python 3.14.5.
- **Any other tool that changed a result:** none.

## Commands
1. **The load** (not published): the image through the board's serial boot loader, then the application's start.
2. **Console checks before the start** (`console.log`):
   - `v`: the banner;
   - `s`, `b`, `s`, `b` about 2.5 s apart: role, state and counters before the start;
   - `H`, then `N`: cancelled; `H` and no key: timed out;
   - `f` (the frame buffers; their lines are not published), then `s`.
3. **The start** (`console.log`): `s`, `g` (`schedule started`), and `s` 2 s later.
4. **The soak, 63 minutes from the start** (`console.log`, `status.log`, `soak-blocks.log`): `v` and `b` every 10 s, and `s` every 60 s.
   - The judged window runs from the first read at least 60 s after the soak's first read (`t_s` 60.0) to the last read.
   - The console tool's last line says 378 block reads; it does not count its closing read, and the log holds 379.
5. **The scope capture** at 04:13:04Z, decoded (`pilot-decode.log`).
6. **The end reads** (`console.log`): `s`, `f`, `b`, `p` (`parked`), `s`, `b`.
7. **The hand-back** (not published): `H`, `Y`.

How the published logs were made, with no other edit:
- `console.log` is the console tool's logs of steps 2, 3, 4 and 6 in that order. The line that names the console's port when each log opens, the lines of the bench lock's renewals, the frame-buffer lines (`< F nn ...`), and the status (`< S ...`) and block (`< BLK ...`) replies are removed; the last two are in the next two files.
- `status.log` holds every status line of those logs, with its time and the part of the run (check, soak, end). One field is renamed: the count of returns to Ver, which the line names after J3068 sessions, is `ver_returns`.
- `soak-blocks.log` decodes every block line of those logs, one line each, and gives the block's 132 bytes in hex (the line's sum, checked when it was decoded, is left out). Its header gives the columns and the block's layout.
- `pilot-decode.log` is the capture decoder's output, unchanged.

Times in the logs are seconds of the host's clock (Unix time); `t_s` in `soak-blocks.log` counts from the soak's first read.

## Results
| item | result | log file | note |
|---|---|---|---|
| banner | PASS | `console.log` | exactly `XET256 SE commander build=9C08 marker=ABCD crc=649E` at every `v` |
| role, uptime and counters before the start | PASS | `status.log`, `soak-blocks.log` | role SE, run IDLE, state VER; the uptime moved 2 000.0 a second over two blocks 2.5 s apart; every counter 0 and none moved before `g` |
| hand-back commands | PASS | `console.log`; the hand-back log is not published | `H`, `N`: `HANDBACK: cancelled`. `H` and no key: `HANDBACK: timed out` after 10.0 s. At the end, `H`, `Y`: `HANDBACK: going to the loader`, then the board's loader banner and its menu at once on the same port (that log holds the loader's text) |
| Op at version 2 (recorded) | as planned | `status.log`, `soak-blocks.log` | 2.0 s after `g`: state OP, version 02 selected, own status 15 and the peer's 55 (Ver, Init and Op complete, and the EV's awake bit). The same in every block of the soak and in the end reads: `ver_returns` 0, `op_entries` 1. The selected version, byte 0 of every frame, was 02 in every frame buffer at the end (the `f` output, not published) |
| **the ten polled ids, each moving within one of each other** | **FAIL as written** | `soak-blocks.log` | the line names the first round's ids (03 04 07 08 09 0C 0F 15 17 01). This round polls the Op table, and three of the ten are not in its frames. See the next row and "Deviations" |
| the Op table's five ids (recorded) | within one | `soak-blocks.log` | 02, 03, 04, 0B and 0C moved +64 262, +64 262, +64 262, +64 262 and +64 263 from `t_s` 60.0 to 3 680.1 (3 620.1 s), with a spread of at most 1 in every read. At 3 690.1 their 16-bit counts read 65 535; after that the 32-bit counts stand for the traffic (next row). No other id moved in the soak: 00 and 01 read 2, and 05 to 09 read 1, from the Ver and Init exchanges before it |
| frames over the whole window (recorded) | steady | `soak-blocks.log` | slots and breaks +330 191 (88.76 a second), received +198 114 (53.26 a second), sent +132 076 (35.50 a second). Every 10-minute part of the window is within 0.004 % of the window's rate, before and after the 16-bit counts stopped |
| error counters flat over the window | PASS | `soak-blocks.log` | over 3 720.1 s (`t_s` 60.0 to 3 780.1, at least 60 minutes): fe, ovr, nf, csum, rdbk, berr, hdr, shrt, noresp, errresp, evdrop, orphan, stovr and stray did not move. Every one of them read 0 in every read except `stray`, which read 1 (see "Deviations"). `errresp` and `stovr` are not counted by this application. The port's `stale`, `tick_lost`, `tick_merged` and `cmd_drop` also read 0 throughout |
| no stop | PASS | `soak-blocks.log` | run RUN in every read, `stops` 0, `restarts` 0 |
| no reset | PASS | `soak-blocks.log` | build 9C08, role SE and CRC 649E in all 379 reads of the soak, the 2 before the start and the 2 at the end; the uptime rose in every read, 2 000.0 a second of the host's clock |
| the pilot wire (informational) | no non-LIN traffic | `pilot-decode.log` | 17 breaks in 0.2 s. With a hysteresis of 2.68 and 3.72 V, 380 low pulses, each a whole number of bit times and none shorter than half a bit, and 18 recessive gaps of 3.02 to 4.90 ms, flat (at most 2.0 V peak to peak). **The recessive level was 5.4 V** (see "Deviations") |
| the commander's break on the wire (informational) | recorded | `pilot-decode.log` | 675.0 to 675.8 us at the mid level, 12.96 to 12.98 nominal bit times: the S12 SCI's 13-bit break at a 52.0 us bit, the known shortfall of [`ports/s12x-xgate/INTEGRATION.md`](../../../../ports/s12x-xgate/INTEGRATION.md) section 10 (`T:commander_break_length`) |
| the engine's longest run (recorded) | recorded | `soak-blocks.log` | `thr_max` 659 counts of 41.67 ns (27.5 us), the longest run of the engine in an interrupt since the start |
| sleep and wake | NOT RUN | | this image never sends the go-to-sleep command |
| the header order over the whole hour | NOT RUN | | no bus logger on this bench |

## Images and sizes (hardware runs)
- **The commander's image:** S-record sha256 d05f7a2b237a4a64144ce087353812fd8caf9a50186745b55aeb01c8cca3b355 (47 622 bytes, 618 S2 records), build id 9C08, banner CRC 649E. It holds 19 776 bytes in 0x7F7F60-0x7FE7DF (global addresses).
- **Sizes from the map** (the whole bench application: the core, the port, the generated configuration and the application): near RAM 1 247 of 6 128 bytes, with the stack's 1 280 bytes outside it; near flash 4 604 of 26 352 bytes; banked flash 15 010 of 65 536 bytes. The soak block is at 0x2000.
- **The reference node's image:** not this repository's; not published.

## Deviations and open points
- **The per-id line as written (the FAIL).** The soak's lines were written before the run, for the first round of the bench application, which polled ten ids. This round, built later, negotiates the version and polls the Op table in Op (02, 03, 04, 0B, 0C). The line is kept as written and fails; the Op table's ids each moved within one of each other while their counts were in range (Results).
- **The 16-bit per-frame counts.** They count from the schedule's start and stop at 65 535 after about 61 minutes of Op at this rate: here at the read at `t_s` 3 690.1. They are judged inside their range, 3 620.1 s of the window. For the last 100 s of the window the 32-bit received and sent counts stand for the traffic: they rose at 53.25 and 35.51 a second after the stop, the same rates as before it. Nothing more is claimed for the per-id spread after `t_s` 3 680.1.
- **`stray` read 1.** It is the application's count of a frame result found after a slot that started nothing. It read 0 in the last read before `g` and 1 in the soak's first read, 3.6 s after `g`, and then did not move for the rest of the run. Its cause is not established. The judged line is that it does not move over the window, and it did not.
- **`errresp` and `stovr`** are named in the error-counter line, but this round of the application no longer counts them (a frame's result is taken from its frame flag), so they stay 0 and show nothing.
- **The pilot wire at 5.4 V.** The recessive level in the capture is 5.4 V (1st percentile 4.8 V, 99th 5.8 V), with the dominant level at 1.0 V. A capture earlier the same night, with an earlier round of this image that does not negotiate the version, read 9.2 V (not published).
  - [inferred] This fits the reference node's EV presenting state C once Op is reached. This node's image sets no pilot state.
  - It was not measured further, and whether 5.4 V is inside SAE J3068's limits for state C was not checked.
  - It is not a judged line, and the LIN traffic on the wire was clean (Results).
- **Earlier rounds the same night** (not published) found two faults in the bench application, not in the port, and fixed them before this round: a flash check that switched the program page from banked code, so the image stopped before its console started, and a no-response count that read a status word the core does not update for a commander.
- **At the single mid-level threshold of 3.2 V,** the capture decoder also lists 162 crossings shorter than half a bit, of 0.2 to 0.4 us: noise at the threshold on the slow edges. With the hysteresis there are none.
- The bench application is a probe, not an application: it negotiates, polls and counts, and drives no energy output.
- **The next measurements:** sleep and wake on this part with these files, the bit rate from the sync byte, the header order over a whole run with a bus logger, and errors injected on the wire.
