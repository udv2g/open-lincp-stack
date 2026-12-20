<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12x-xgate (the port's present files): MC9S12XET256 as the J3068 EV, a LIN responder, under a J3068 reference node's SE: a 63-minute soak in Op at version 2, 2026-12-20

Verdict: PASS (every judged line passed; sleep and wake and the header order were not run and are listed as such)

This run is of the port's files as they are published with this record, with the byte engine on the XGATE; its commander twin of the same day is [`../2026-12-20-xet256-commander-soak/`](../2026-12-20-xet256-commander-soak/RECORD.md). The port's earlier record of a run on a part, of an early build, is [`../2026-10-20-xet256/`](../2026-10-20-xet256/RECORD.md).

- **Op at version 2:** at the first status read, 6 s after the image started, the reference node's SE had reached Op with this EV, version 2 selected, both nodes' statuses showing Ver, Init and Op complete. They held Op for the whole soak and in the end reads: no return to Ver, no second entry into Op.
- **Length:** a judged window of 3 720.1 s (379 block reads, every 10 s, none bad), with no reset.
- **Error counters:** the port's (framing, overrun, noise, checksum, read-back, bit error, header, short response, dropped event, orphan byte, stale decision, lost and merged tick, refused command) were 0 in every read.
- **Traffic:** 330 191 breaks in the window (88.76 a second): 132 076 frames received and 198 114 sent without error, at a steady rate; the five ids of the SE's Op table each moved within one of each other while their 16-bit counts were in range.
- **The wire:** this EV presented state B (a recessive level of 9.2 V), and the capture shows only LIN traffic.
- **The peer:** a J3068 reference node's SE, the commander, on a second board of the same kind. Nothing it printed or carried is published.
- **Not in this run:** sleep and wake (the SE sent no go-to-sleep command in it), the header order over the hour (no bus logger), errors on the wire. The port's sleep and wake on a part stand on the 2026-10-20 run of an early build only.

**What is not published.** These are kept out of this repository because they name lab machines, ports and paths, or because they are not this repository's:
- the bench application, its project, its images (their sha256 are below) and its build records;
- the load, lock, hand-back and end logs, the test plan and the bench scripts;
- the raw scope capture and the scope's settings (the capture's decode is here);
- the frame buffers' contents as the console's `f` command prints them, which hold the reference node's frames as well as this node's (only their version byte is given below);
- everything the reference node printed or carried.

Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- **Repository commit:** not published (the maintainers' development history is not public). The image was built from one commit of it. Its port files are byte for byte the 14 files of `ports/s12x-xgate/include/`, `ports/s12x-xgate/src/`, `ports/common/engine/` (less the lite adapter, which this port does not use) and `ports/common/hal/` published with this record (compared by sha256), and so are the core and the patches below.
- **Patches applied to the core, in order:** the eight patches 0001 to 0008 of `patches/`, on `upstream/mcux-lin_stack`.
- **Generated configuration** (not published): this repository's generator (`src/lingen/`) run on a J3068 version-2 LDF that is not published; one LIN interface on SCI2; the node is that LDF's EV, a responder.
- **The image** (not published): the XET256 bench application's EV, a probe, not an application; the same application as the s12-sci responder run of the same day ([`../../s12-sci/2026-12-20-mc9s12xet256-responder-soak/`](../../s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md)), built with this port instead.
  - It runs the open core and this port, the CPU side on the CPU and the byte engine and its threads on the XGATE, on SCI2 and a 48 MHz bus, with the J3068 version negotiation, Init and Op of version 2 on top. It asks for no energy.
  - Its XGATE set-up writes the vector base and both initial stacks each after its `XGISPSEL` value, then enables the XGATE and its interrupts (`XGMCTL` 0xFBC1), before `l_sys_init` (`INTEGRATION.md` section 2 item 7).
  - It presents pilot state B from its start and never state C.
  - A console on SCI4 at 115 200 bit/s: `v` prints the banner, `s` a status line, `b` a 132-byte soak block in hex (`soak-blocks.log` gives its layout), `f` the frame buffers, `H` asks for a hand-back to the board's serial boot loader (`Y` confirms; any other key or 10 s cancels).
- **Port configuration:** `LINP_TARGET_S12X` 1, `LINP_BUS_HZ` 48000000UL, `LINP_SCI2_ENABLED` 1 and the other SCIs off, the same on both compilers; every other setting at its default.

## Target
- **Board:** a controller board with an MC9S12XET256 and a LIN transceiver on a J3068 pilot circuit (the board is not named here). Bus clock 48 MHz. The boards were powered from a 12 V bench supply; **no mains or AC supply** was connected.
  - The application's 500 us tick ran 2 000.0 a second of the host's clock over the window (`soak-blocks.log`, `uptime`).
  - The bit rate was not measured from a sync byte in this run; the SCI divisor is 156 at 48 MHz (19 230.8 bit/s nominal). The headers in the capture are the SE's.
- **Interface used:** SCI2, LIN on the J3068 pilot wire at 19.2 kbit/s; the engine on the XGATE; the console on SCI4.
- **Other bus nodes:**
  - a J3068 reference node's SE, the commander, on a second board of the same kind;
  - a bench oscilloscope on the pilot wire, one channel with a 10x probe: one forced capture of 0.2 s at 5 MS/s, 22 s into the soak.

## Tool versions
- **Compiler and linker:** CodeWarrior for S12(X) 5.2, its HC12 compiler, its XGATE compiler and SmartLinker, on a build service (the build log names the suite, not each tool's version string).
  - HC12 options: `-CpuHCS12XE -Mb -MapFLASH -D__MAP_FLASH__ -DS12X -D__FAR_DATA -F2 -WmsgNe500 -WmsgFbm -Dinline= -DLINP_TARGET_S12X=1 -DLINP_BUS_HZ=48000000UL -DLINP_SCI0_ENABLED=0 -DLINP_SCI1_ENABLED=0 -DLINP_SCI2_ENABLED=1`, and the bench application's port, role and build-id definitions.
  - XGATE options: `-CPUXG2 -F2` with the same `-D` options. The XGATE compiler takes `linp_engine.c` and `linp_xgate_threads.c` through one file of the bench project that includes them.
  - The toolchain's `start12.c`, `datapage.c`, `mc9s12xet256.c` and `ansixb.lib` were used in place.
  - The build: 0 errors, 97 warnings and 111 informational messages. 90 warnings are C1106 (non-standard bit-field type) in the core's `lin.h`, and 4 are the bench application's. **Three are from a file of the port:** C4443, "Undefined Macro 'LINP_RAISED' is taken as 0", at lines 69, 78 and 81 of `ports/common/engine/src/linp_engine.c`, from the XGATE compiler.
- **Loader:** the board's serial boot loader, on SCI4 (not this repository's).
- **Host:** the console was driven from a Linux host (Python 3.13.5). The decoding in this record was run on macOS with Python 3.14.5.
- **Any other tool that changed a result:** none.

## Commands
1. **The load** (not published): the image through the board's serial boot loader, then the application's start at about 17:41:56Z (relayed).
2. **Console checks** (`console.log`), from 17:42:02.8Z:
   - `v`: the banner;
   - `s`, `b`, `s`, `b` about 2.5 s apart: role, state and counters;
   - `H`, then `N`: cancelled; `H` and no key: timed out;
   - `f` (the frame buffers; their lines are not published), then `s`.
3. **The soak, 63 minutes** (`console.log`, `status.log`, `soak-blocks.log`): `v` and `b` every 10 s, and `s` every 60 s.
   - The judged window runs from the first read at least 60 s after the soak's first read (`t_s` 60.0) to the last read.
   - The console tool's last line says 378 block reads; it does not count its closing read, and the log holds 379.
4. **The scope capture** at 17:42:51Z, decoded (`pilot-decode.log`).
5. **The end reads** (`console.log`): `s`, `f`, `b`, `s`, at 18:45:36.8Z.
6. **The hand-back** (not published): `H`, `Y`.

How the published logs were made, with no other edit:
- `console.log` is the console tool's logs of steps 2, 3 and 5 in that order. The line that names the console's port when each log opens, the lines of the bench lock's renewals, the frame-buffer lines (`< F nn ...`), and the status (`< S ...`) and block (`< BLK ...`) replies are removed; the last two are in the next two files.
- `status.log` holds every status line of those logs, with its time and the part of the run (check, soak, end). One field is renamed: the count of returns to Ver, which the line names after J3068 sessions, is `ver_returns`.
- `soak-blocks.log` decodes every block line of those logs, one line each, and gives the block's 132 bytes in hex (the line's sum, checked when it was decoded, is left out). Its header gives the columns and the block's layout.
- `pilot-decode.log` is the capture decoder's output, unchanged.

Times in the logs are seconds of the host's clock (Unix time); `t_s` in `soak-blocks.log` counts from the soak's first read.

## Results
| item | result | log file | note |
|---|---|---|---|
| banner | PASS | `console.log` | exactly `XET256 EV responder build=003F marker=ABCD crc=2F18` at every `v` |
| role and uptime | PASS | `status.log`, `soak-blocks.log` | role EV; the uptime moved 2 000.4 a second over two blocks 2.5 s apart; every error counter 0 |
| hand-back commands | PASS | `console.log`; the hand-back log is not published | `H`, `N`: `HANDBACK: cancelled`. `H` and no key: `HANDBACK: timed out` after 10.0 s. At the end, `H`, `Y`: `HANDBACK: going to the loader`, then the board's loader banner and its menu at once on the same port (that log holds the loader's text) |
| the SE reaches Op at version 2 with this EV, and holds it | PASS | `status.log`, `soak-blocks.log` | at the first status read (`up_s` 6): state OP, version 02 selected, own status 15 and the SE's 15 (Ver, Init and Op complete). The same in every read of the soak and in the end reads at `up_s` 3 824: `ver_returns` 0 and `op_entries` 1 throughout. The selected version, byte 0 of every frame, was 02 in every frame buffer at the start and at the end (the `f` output, not published) |
| the SE's Op table ids each move, within one of each other, inside their 16-bit range; the 32-bit counts steady; the error counters flat over the window | PASS | `soak-blocks.log` | 02, 03, 04, 0B and 0C moved +63 730, +63 730, +63 729, +63 729 and +63 730 from `t_s` 60.0 to 3 650.1 (3 590.1 s, the span where every one is below 65 535), with a spread of at most 1 in every read. Received +132 076 (35.50 a second) and sent +198 114 (53.26 a second) over the window; every 10-minute part of it within 0.004 % of the window's rate. No other id moved. Over 3 720.1 s (`t_s` 60.0 to 3 780.1, at least 3 600 s): fe, ovr, nf, csum, rdbk, berr, hdr, shrt, evdrop, orphan, stovr and stray read 0 in every read (`stovr` and `stray` are not counted on this node). The port's `stale`, `tick_lost`, `tick_merged`, `cmd_drop` and `wake` also read 0 throughout |
| no reset | PASS | `soak-blocks.log` | build 003F, role EV and CRC 2F18 in all 379 reads of the soak, the 2 before it and the one at the end; the uptime rose in every read, 2 000.0 a second of the host's clock; `stops` 0 |
| the SE's info codes (recorded) | none | `soak-blocks.log` | this node's and the SE's info entries read FF (none) in every read |
| the pilot wire (informational) | state B, no non-LIN traffic | `pilot-decode.log` | recessive 9.2 V (1st percentile 7.2 V, 99th 9.6 V), dominant 1.2 V: the state B level this EV presents. 17 breaks of 677.0 to 677.4 us (13.00 to 13.01 nominal bit times; the SE's). With a hysteresis of 4.32 and 6.08 V, 394 low pulses, each a whole number of bit times and none shorter than half a bit, and 18 recessive gaps of 2.02 to 4.99 ms, flat (at most 2.0 V peak to peak) |
| the engine's longest run on the XGATE (recorded) | recorded | `soak-blocks.log` | `thr_max` 234 counts of 41.67 ns (9.8 us), the longest XGATE thread run since the start |
| sleep and wake | NOT RUN | | the SE sent no go-to-sleep command in this run |
| the header order over the whole hour | NOT RUN | | no bus logger on this bench |

## Images and sizes (hardware runs)
- **The responder's image:** S-record sha256 142c80b4dca744c3ae896a3b2a0a3e38c43f9e77539492d5c584c1f54f9d7c76 (43 849 bytes, 569 S2 records), build id 003F, banner CRC 2F18. It holds 18 028 bytes in 0x780800-0x7FE7DF (global addresses), the XGATE's vector table at 0x780800 among them.
- **Sizes from the map** (the whole bench application: the core, the port, the generated configuration and the application): near RAM 4 387 of 6 128 bytes, with the stack's 1 280 bytes outside it, of which `XGATE_CODE` (the engine and the threads, copied from flash at start-up) is 2 920 bytes at 0x2100-0x2C67 and `SHARED_NEAR_DATA` 0x31A4-0x3337; near flash 6 677 of 26 352 bytes; banked flash 11 351 of 65 536 bytes. The soak block is at 0x2000.
- **The reference node's image:** not this repository's; not published.

## Deviations and open points
- **The 16-bit per-frame counts.** They count from the image's start and stop at 65 535 after about 61 minutes at this rate: here at the read at `t_s` 3 660.1. The line judges them inside their range, 3 590.1 s of the window. For the last 130 s of the window the 32-bit received and sent counts stand for the traffic: they rose at 35.51 and 53.25 a second after the stop, the same rates as before it. Nothing more is claimed for the per-id spread after `t_s` 3 650.1.
- **Three warnings from a port file** in this build (Tool versions): the XGATE compiler's C4443 at three `#if` lines of `linp_engine.c` that test `defined(LINP_RAISED) && LINP_RAISED`. This build does not define `LINP_RAISED`; the compiler warns on the second operand although the first is already false, and the lines come out as they intend. A build fact, noted here.
- **At the single mid-level threshold of 5.2 V,** the capture decoder also lists 154 crossings shorter than half a bit, of 0.2 to 0.4 us: noise at the threshold on the slow edges. With the hysteresis there are none.
- The bench application is a probe, not an application: it negotiates, answers and counts, and drives no energy output.
- **The next measurements:** sleep and wake of these files on a part, a longer soak, idle sleep by bus silence, the response space and bit rate from a decode of the wire, the header order over a whole run with a bus logger, and errors injected on the wire.
