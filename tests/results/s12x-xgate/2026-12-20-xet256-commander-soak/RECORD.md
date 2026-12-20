<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12x-xgate (the port's present files): MC9S12XET256 as the J3068 SE, the LIN commander, against a J3068 reference node's EV: a 63-minute soak in Op at version 2, 2026-12-20

Verdict: PASS (every judged line of the run passed; sleep and wake and the header order were not run and are listed as such; a first attempt the same day, with an earlier image of the bench application, hung at start-up before any line was judged, and is described under "Deviations")

This run is of the port's files as they are published with this record, with the byte engine on the XGATE. The port's earlier record of a run on a part, of an early build, is [`../2026-10-20-xet256/`](../2026-10-20-xet256/RECORD.md).

- **Op at version 2:** 2.0 s after its schedule started, the commander was in Op with version 2 selected, its own status and the peer's showing Ver, Init and Op complete. It held Op for the whole soak: no return to Ver, no second entry into Op.
- **Length:** a judged window of 3 720.1 s (379 block reads, every 10 s, none bad), with no reset and no stop.
- **Error counters:** the port's (framing, overrun, noise, checksum, read-back, bit error, header, short response, dropped event, orphan byte, stale decision, lost and merged tick, refused command) and the application's no-response count were 0 in every read. The application's `stray` count read 1 in every read of the soak and did not move; it moved once in the 6.6 s between the schedule's start and the soak's first read (see "Deviations").
- **Traffic:** 330 191 schedule slots and breaks in the window (88.76 a second): 198 115 frames received and 132 076 sent without error, at a steady rate; the five ids of the Op table each moved within one of each other while their 16-bit counts were in range.
- **The peer:** a J3068 reference node's EV, on a second board of the same kind. Nothing it printed or carried is published.
- **Not in this run:** sleep and wake (the image never sends the go-to-sleep command), the header order over the hour (no bus logger), errors on the wire. The port's sleep and wake on a part stand on the 2026-10-20 run of an early build only.

**What is not published.** These are kept out of this repository because they name lab machines, ports and paths, or because they are not this repository's:
- the bench application, its project, its images (their sha256 are below) and its build records;
- the load, lock, hand-back and end logs, the test plan and the bench scripts;
- the raw scope capture and the scope's settings (the capture's decode is here);
- the frame buffers' contents as the console's `f` command prints them, which hold the reference node's frames as well as this node's (only their version byte is given below);
- everything the reference node printed or carried;
- the logs of the first attempt and the reads of the part's memory that found its cause (see "Deviations").

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it. Its port files are byte for byte the 14 files of `ports/s12x-xgate/include/`, `ports/s12x-xgate/src/`, `ports/common/engine/` (less the lite adapter, which this port does not use) and `ports/common/hal/` published with this record (compared by sha256), and so are the core and the patches below.
- **Patches applied to the core, in order:** the eight patches 0001 to 0008 of `patches/`, on `upstream/mcux-lin_stack`.
- **Generated configuration** (not published): this repository's generator (`src/lingen/`) run on a J3068 version-2 LDF that is not published; one LIN interface on SCI2; the node is that LDF's SE, the commander, with its Ver, Init and Op schedules.
- **The image** (not published): the XET256 bench application, a probe, not an application; the same application as the s12-sci runs of the same day ([`../../s12-sci/2026-12-20-mc9s12xet256-commander-soak/`](../../s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md)), built with this port instead.
  - It runs the open core and this port, the CPU side on the CPU and the byte engine and its threads on the XGATE, on SCI2 and a 48 MHz bus, with the J3068 version negotiation, Init and Op of version 2 on top.
  - Its XGATE set-up writes the vector base and both initial stacks each after its `XGISPSEL` value, then enables the XGATE and its interrupts (`XGMCTL` 0xFBC1), before `l_sys_init` (`INTEGRATION.md` section 2 item 7).
  - A console on SCI4 at 115 200 bit/s: `v` prints the banner, `s` a status line, `b` a 132-byte soak block in hex (`soak-blocks.log` gives its layout), `f` the frame buffers, `g` starts the schedule, `p` parks it, `H` asks for a hand-back to the board's serial boot loader (`Y` confirms; any other key or 10 s cancels).
  - It drives no pilot-state output, relay or contactor.
- **Port configuration:** `LINP_TARGET_S12X` 1, `LINP_BUS_HZ` 48000000UL, `LINP_SCI2_ENABLED` 1 and the other SCIs off, the same on both compilers; every other setting at its default.

## Target
- **Board:** a controller board with an MC9S12XET256 and a LIN transceiver on a J3068 pilot circuit (the board is not named here). Bus clock 48 MHz. The boards were powered from a 12 V bench supply; **no mains or AC supply** was connected.
  - The application's 500 us tick ran 2 000.0 a second of the host's clock over the window (`soak-blocks.log`, `uptime`).
  - The bit rate was not measured from a sync byte in this run. The SCI divisor is 156 at 48 MHz (19 230.8 bit/s nominal); in the capture every low pulse is a whole number of bit times, and the break is 675.0 to 675.6 us (below).
- **Interface used:** SCI2, LIN on the J3068 pilot wire at 19.2 kbit/s; the engine on the XGATE; the console on SCI4.
- **Other bus nodes:**
  - a J3068 reference node's EV, on a second board of the same kind;
  - a bench oscilloscope on the pilot wire, one channel with a 10x probe: one forced capture of 0.2 s at 5 MS/s, about 1 minute after the schedule's start.

## Tool versions
- **Compiler and linker:** CodeWarrior for S12(X) 5.2, its HC12 compiler, its XGATE compiler and SmartLinker, on a build service (the build log names the suite, not each tool's version string).
  - HC12 options: `-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA -F2 -WmsgNe500 -WmsgFbm -Dinline= -DLINP_TARGET_S12X=1 -DLINP_BUS_HZ=48000000UL -DLINP_SCI0_ENABLED=0 -DLINP_SCI1_ENABLED=0 -DLINP_SCI2_ENABLED=1`, and the bench application's port, role and build-id definitions.
  - XGATE options: `-CPUXG2 -F2` with the same `-D` options. The XGATE compiler takes `linp_engine.c` and `linp_xgate_threads.c` through one file of the bench project that includes them.
  - The toolchain's `start12.c`, `datapage.c`, `mc9s12xet256.c` and `ansixb.lib` were used in place.
  - The build: 0 errors, 97 warnings and 92 informational messages. 90 warnings are C1106 (non-standard bit-field type) in the core's `lin.h`, and 4 are the bench application's. **Three are from a file of the port:** C4443, "Undefined Macro 'LINP_RAISED' is taken as 0", at lines 69, 78 and 81 of `ports/common/engine/src/linp_engine.c`, from the XGATE compiler.
- **Loader:** the board's serial boot loader, on SCI4 (not this repository's).
- **Host:** the console was driven from a Linux host (Python 3.13.5). The decoding in this record was run on macOS with Python 3.14.5.
- **Any other tool that changed a result:** none.

## Commands
1. **The load** (not published): the image through the board's serial boot loader, then the application's start.
2. **Console checks before the start** (`console.log`), from 16:36:53.7Z:
   - `v`: the banner;
   - `s`, `b`, `s`, `b` about 2.5 s apart: role, state and counters before the start;
   - `H`, then `N`: cancelled; `H` and no key: timed out;
   - `f` (the frame buffers; their lines are not published), then `s`.
3. **The start** (`console.log`): `s`, `g` (`schedule started`) at 16:37:20.7Z, and `s` 2 s and 3 s later.
4. **The soak, 63 minutes** (`console.log`, `status.log`, `soak-blocks.log`): `v` and `b` every 10 s, and `s` every 60 s.
   - The judged window runs from the first read at least 60 s after the soak's first read (`t_s` 60.0) to the last read.
   - The console tool's last line says 378 block reads; it does not count its closing read, and the log holds 379.
5. **The scope capture** at 16:38:24Z, decoded (`pilot-decode.log`).
6. **The end reads** (`console.log`): `s`, `f`, `b`, `p` (`parked`), `s`, `b`, at 17:40:35.0Z.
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
| banner | PASS | `console.log` | exactly `XET256 SE commander build=003F marker=ABCD crc=6A48` at every `v` (the fixed image's banner; see "Deviations") |
| role, uptime and counters before the start | PASS | `status.log`, `soak-blocks.log` | role SE, run IDLE, state VER; the uptime moved 2 000 a second (1 999.6 over two blocks 2.5 s apart); every counter 0 and none moved before `g` |
| hand-back commands | PASS | `console.log`; the hand-back log is not published | `H`, `N`: `HANDBACK: cancelled`. `H` and no key: `HANDBACK: timed out` after 10.0 s. At the end, `H`, `Y`: `HANDBACK: going to the loader`, then the board's loader banner and its menu at once on the same port (that log holds the loader's text) |
| Op at version 2 within 15 s of the start, and held | PASS | `status.log`, `soak-blocks.log` | 2.0 s after `g`: state OP, version 02 selected, own status 15 and the peer's 55 (Ver, Init and Op complete, and the EV's awake bit). The same in every read of the soak and in the end reads: `ver_returns` 0 and `op_entries` 1 throughout. The selected version, byte 0 of every frame, was 02 in every frame buffer at the end (the `f` output, not published) |
| the Op table's ids each move, within one of each other, inside their 16-bit range; the 32-bit counts steady over the window | PASS | `soak-blocks.log` | 02, 03, 04, 0B and 0C moved +64 262, +64 263, +64 262, +64 262 and +64 262 from `t_s` 60.0 to 3 680.1 (3 620.1 s, the span where every one is below 65 535), with a spread of at most 1 in every read. Received +198 115 (53.26 a second) and sent +132 076 (35.50 a second) over the window; every 10-minute part of it within 0.004 % of the window's rate (the line: within 1 %). No other id moved in the soak: 00 and 01 read 3, and 05 to 09 read 1, from the Ver and Init exchanges before it |
| error counters flat over the window | PASS | `soak-blocks.log` | over 3 720.1 s (`t_s` 60.0 to 3 780.1, at least 3 600 s): fe, ovr, nf, csum, rdbk, berr, hdr, shrt, noresp, errresp, evdrop, orphan, stovr and stray did not move. Every one of them read 0 in every read except `stray`, which read 1 (see "Deviations"). `errresp` and `stovr` are not counted by this application. The port's `stale`, `tick_lost`, `tick_merged` and `cmd_drop` also read 0 throughout |
| no stop | PASS | `soak-blocks.log` | run RUN in every read, `stops` 0, `restarts` 0 |
| no reset | PASS | `soak-blocks.log` | build 003F, role SE and CRC 6A48 in all 379 reads of the soak, the 2 before the start and the 2 at the end; the uptime rose in every read, 2 000.0 a second of the host's clock |
| the pilot wire (informational) | no non-LIN traffic | `pilot-decode.log` | 17 breaks in 0.2 s. With a hysteresis of 2.68 and 3.72 V, 389 low pulses, each a whole number of bit times and none shorter than half a bit, and 18 recessive gaps of 3.12 to 4.94 ms, flat (at most 2.0 V peak to peak). **The recessive level was 5.4 V** (see "Deviations") |
| the commander's break on the wire (informational) | recorded | `pilot-decode.log` | 675.0 to 675.6 us at the mid level, 12.96 to 12.97 nominal bit times: the S12 SCI's 13-bit break at a 52.0 us bit, the known shortfall of [`../../../../ports/s12x-xgate/INTEGRATION.md`](../../../../ports/s12x-xgate/INTEGRATION.md) section 10 (`T:commander_break_length`) |
| the engine's longest run on the XGATE (recorded) | recorded | `soak-blocks.log` | `thr_max` 234 counts of 41.67 ns (9.8 us), the longest XGATE thread run since the start |
| sleep and wake | NOT RUN | | this image never sends the go-to-sleep command |
| the header order over the whole hour | NOT RUN | | no bus logger on this bench |

## Images and sizes (hardware runs)
- **The commander's image:** S-record sha256 2d74a0e382132ab076d05ed751bad0255e125b68133d092a6bb0e85ca013a7c9 (49 778 bytes, 646 S2 records), build id 003F, banner CRC 6A48. It holds 20 491 bytes in 0x780800-0x7FE7DF (global addresses), the XGATE's vector table at 0x780800 among them.
- **Sizes from the map** (the whole bench application: the core, the port, the generated configuration and the application): near RAM 4 432 of 6 128 bytes, with the stack's 1 280 bytes outside it, of which `XGATE_CODE` (the engine and the threads, copied from flash at start-up) is 2 920 bytes at 0x2100-0x2C67 and `SHARED_NEAR_DATA` 0x31D0-0x3363; near flash 7 548 of 26 352 bytes; banked flash 12 943 of 65 536 bytes. The soak block is at 0x2000.
- **The first attempt's image** (superseded, never loaded again): S-record sha256 c96623a7ba9d54aec97a548fe266abfc5ab29d41b6a9aebe77373b27ad6ae5a2, banner CRC 32E9.
- **The reference node's image:** not this repository's; not published.

## Deviations and open points
- **A first attempt the same day hung at start-up.** The first image of this application for the XGATE port printed its banner when it started (relayed), then answered nothing on its console: no answer to `v` 46 s after its start, and 0 bytes in 70 s of listening. Reads of the part's memory over its debug port (not published) showed a runaway CPU whose interrupt frames had filled its RAM.
  - The cause was in the bench application's XGATE set-up, not in the port: `XGVBR`, `XGISP74` and `XGISP31` are one register address, selected by `XGISPSEL`, and the set-up wrote the three without it. So the vector base was wrong and neither stack was set, and the XGATE's first request, made in the port's first `LIN_DRV_Init`, started it at a wrong address.
  - The bench application was fixed to write each after its `XGISPSEL` value. The port's files did not change: they are the same in both images.
  - [`../../../../ports/s12x-xgate/INTEGRATION.md`](../../../../ports/s12x-xgate/INTEGRATION.md) section 2 item 7 now warns integrators of it.
  - The fixed image is the one this record judges. The banner line was written for the first image's banner; it was set to the fixed image's before the run.
- **The 16-bit per-frame counts.** They count from the schedule's start and stop at 65 535 after about 61 minutes of Op at this rate: here at the read at `t_s` 3 690.1. The line judges them inside their range, 3 620.1 s of the window. For the last 100 s of the window the 32-bit received and sent counts stand for the traffic: they rose at 53.26 and 35.51 a second after the stop, the same rates as before it. Nothing more is claimed for the per-id spread after `t_s` 3 680.1.
- **`stray` read 1.** It is the application's count of a frame result found after a slot that started nothing. It read 0 in the last read before `g` and 1 in the soak's first read, 6.6 s after `g`, and then did not move for the rest of the run, as in the s12-sci commander run of the same day. Its cause is not established. The judged line is that it does not move over the window, and it did not.
- **`errresp` and `stovr`** are named in the error-counter line, but this application does not count them (a frame's result is taken from its frame flag), so they stay 0 and show nothing.
- **The pilot wire at 5.4 V.** The recessive level in the capture is 5.4 V (1st percentile 4.8 V, 99th 5.8 V), with the dominant level at 1.0 V, as in the s12-sci commander run of the same day.
  - [inferred] This fits the reference node's EV presenting state C once Op is reached. This node's image sets no pilot state.
  - It was not measured further, and whether 5.4 V is inside SAE J3068's limits for state C was not checked.
  - It is not a judged line, and the LIN traffic on the wire was clean (Results).
- **Three warnings from a port file** in this build (Tool versions): the XGATE compiler's C4443 at three `#if` lines of `linp_engine.c` that test `defined(LINP_RAISED) && LINP_RAISED`. This build does not define `LINP_RAISED`; the compiler warns on the second operand although the first is already false, and the lines come out as they intend. A build fact, noted here.
- **At the single mid-level threshold of 3.2 V,** the capture decoder also lists 170 crossings shorter than half a bit, of 0.2 to 0.4 us: noise at the threshold on the slow edges. With the hysteresis there are none.
- The bench application is a probe, not an application: it negotiates, polls and counts, and drives no energy output.
- **The next measurements:** sleep and wake of these files on a part, a longer soak, idle sleep by bus silence, the bit rate from the sync byte, the header order over a whole run with a bus logger, and errors injected on the wire.
