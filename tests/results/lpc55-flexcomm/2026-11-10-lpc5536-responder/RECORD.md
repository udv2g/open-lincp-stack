<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# lpc55-flexcomm: LPC5536 as a LIN responder under an S12X master, 2026-11-10

Verdict: PASS for the final arrangement: the board's responses are accepted by the S12X master (version negotiation complete; version 2 chosen), for 627 s with every error counter of the board at 0. The earlier arrangements failed for a reason in the master's board and not in the port (see "Two drivers on the bus" and the results table). Not done: the Init schedule does not complete, because the bench application supplies no vehicle data, so the master never reaches Op.

This record stands behind the words "as a responder under an S12 master" in `docs/HARDWARE-MATRIX.md`. The commander role has its own record, `../2026-11-10-lpc5536-commander/`; the port's findings are in `ports/lpc55-flexcomm/DESIGN.md` section 13.

**What is not published.** The bench application (a probe: it does the vehicle half of the version negotiation and nothing else), the master (an S12X EVSE controller running our own firmware, not published) and its console logs, the passive captures of the soaks, the oscilloscope captures themselves, the earlier runs' console and tap logs, the flash logs and the debugger scripts. Logs that name lab machines or paths are left out rather than edited. Nothing is claimed here that a published log does not show, except where a row says so.

## What was run
- Repository commit: not published (the maintainers' development history is not public). The run was made from the working tree after the commander run, with the bench application changed for the responder role. The port files as published are those of `ports/lpc55-flexcomm/`.
- Patches applied to the core, in order: the same eight as the commander record (`0001-commander-no-idle-sleep` to `0008-idle-through-timeouts` in `patches/`).
- Generated configuration (not published): a TOML file for a responder node on slot 0, sha256 c1de767f18f918d33cc86308b63827076f4e1b434885ab8b0dbd82ce448986bd (the file as the maintainers stored it later the same day; the copy the run used was not hashed), built with the eight patches; the bench application does the vehicle half of the J3068 version negotiation (it offers the list 2, 252, 3 on page 0 and accepts version 2) so that the master can leave its Ver schedule.
- The board's image (not published): the responder variant of the bench application, `.bin` sha256 a571d42a41ce1950eaaa7aa803f2025718fe00059ab482894b8f73da44c8f6c3, ELF sha256 846d557633820e3f2677a21e1858a8ccf777ac8a065c935a2a121ef0f84618a3, 12 MHz main clock, 1 flash wait state (as in the commander record).
- The master: an S12X EVSE controller running our own firmware (not published).

## Target
- Board: an LPC5536 evaluation board (LPC5536JBD100) with a LIN transceiver, powered from its USB debug link, as in the commander record; no mains or AC supply was connected to the bench. Its pilot driver, about 1 kohm to +12 V, is the only pull-up of the bus in the final arrangement.
- Interface used: LIN on the pilot wire of SAE J3068 at 19.2 kbit/s; clock frequency and baud rate were not measured, but the scope decode shows the master's bytes 572 us apart (the 19.2 kbit/s bit time is 52.08 us) and the board's response bytes 564 us apart.
- Other bus nodes: the S12X master (above); a passive LIN tap with a software decoder (not published); a bench oscilloscope on the pilot wire (one channel, forced captures of 0.2 s at 5 MS/s, decoded by a script that is not published; its decode logs are).

## Tool versions
- Compiler and linker, flasher: as in the commander record (arm-none-eabi-gcc 14.2.1 20241119; LinkServer v25.12.83).
- Host: Debian GNU/Linux 13 (Linux 6.12), Python 3.13.5.
- Any other tool that changed a result: none.

## Commands
1. Flash of the board with the responder image (flashes 9 and 11 of the day; flash 10 was a 48 MHz-core experiment) -> not published
2. Flash of the S12X master -> not published
3. Soak 3 (the arrangement before the rework): reset the board, capture its console, passive tap for 600 s, read the master's link status at the start, after 5 minutes and at the end -> `soak3_console.log`; the passive capture (sha256 152220af5f0b5c365e4382156636792bd221b68a4de4d79f3f9b89126eb8b65b) and the master's console log are not published
4. Soak 4 (the final arrangement): the same -> `soak4_console.log`; the passive capture (sha256 546be7f47ca8f22220eb78263ade6249cd1192e85d51ad442f0830ec188a2655) and the master's console log are not published
5. Oscilloscope captures of the pilot wire during the soaks, decoded by script -> `scope-decode-wire.log`, `scope-decode-resp2.log`, `scope-frames-long.log` (the captures are not published)

## Results
| item | result | log file | note |
|---|---|---|---|
| the board receives the master's frames | PASS | `soak3_console.log`, `soak4_console.log` | soak 3: 26 145 frames received without error in 625 s; soak 4: 24 560 received in 627 s |
| the board answers every header for a frame it publishes with the whole frame | PASS (the master's own pilot driver released) | `soak3_console.log`, `soak4_console.log`, `scope-decode-wire.log`, `scope-decode-resp2.log` | soak 3: `rx` = `tx` = 26 145; soak 4: 30 696 sent. Scope: the first response byte starts 222 to 262 us after the PID, the bytes are 564 us apart (10.83 bit times: the engine writes the next byte after the previous byte's echo); the lowest level of each byte after the PID is 0.2 to 0.8 V in `scope-decode-wire.log` and 0.4 to 1.0 V in `scope-decode-resp2.log` |
| the board's counters over the soak | PASS | `soak3_console.log`, `soak4_console.log` | all twelve error counters 0 in every printed line (625 lines after the banner in soak 3, 627 in soak 4); `late`, `txdrop`, `wd`, `backstop` 0; `bwaitmiss` 0; `clkfail` 0; no tick merged; `dec` at most 4 008 counts (167 us) in soak 3, 3 954 in soak 4 |
| the board receives a break another node sends | PASS | `soak3_console.log`, `soak4_console.log` | `brk` equals the HAL's break-character count at the end of each soak (52 291 in soak 3, 55 257 in soak 4); the trace of the first headers follows the `TRACE` line of each console log |
| the passive tap decodes the board's responses | PASS with one observation (captures not published) | | from the passive captures (not published): soak 3: 50 352 frames, 48 flagged, all of them the vehicle's version-list frame (0.38 % of that frame type), each with one data byte whose bit 7 reads 1 instead of 0 (0x82 for 0x02, 0x83 for 0x03); soak 4: 53 028 frames, 308 flagged, all of them the vehicle's status frame (5.2 % of that type), the data bytes are the expected ones (`02 82 FF FF FF FF FF FF`), so the checksum byte as the tap saw it differs. The board's own read-back counted none; the cause is not determined (the tap's sampling of a late recessive edge is a candidate, not shown) |
| the tap's flags are not on the wire | PASS (no fault found on the wire) | `scope-frames-long.log` | five 2 s captures at 5 MS/s with about 880 frames, 97 of them the vehicle's status frame: every checksum correct (the one frame reported bad is cut off by the end of a capture); the level checks (recessive 11.0 V or more, dominant 1.8 V or less inside every bit, no glitch, every edge of the board's response bytes within 3.6 us of the ideal bit grid) are in an unpublished log, `scope-frames-long.log` holds the frame decode only |
| the S12X master accepts the board's responses (its Ver schedule completes) | FAIL before the rework, PASS after it | (the master's console logs are not published) | before: the version negotiation was not complete at the start, after 5 minutes or at the end. After: version negotiation complete; version 2 chosen |
| version negotiation with the S12X master | PASS (final arrangement) | (the master's console log is not published) | version negotiation complete; version 2 chosen |
| the Init schedule completes (Op reached) | NOT RUN | | the application supplies no vehicle ratings: the board answers the Init frames with the configuration's initial values (0xFF) |
| scope timings of the board's own break and bit time (O-2, O-7) | NOT RUN | | the captures are of the master's frames and the board's responses; the board's own break was not on the wire in this arrangement |
| sleep and wake; errors injected on the wire | NOT RUN | | not made |

## Two drivers on the bus
With the master node's pilot driver also driving the line at +12 V, the board's LIN driver reached only 2.6 V dominant (the master's own driver reaches 1.0 V), the board's receiver did not take its own byte as dominant, the echo watchdog fired on every response (`wd`, `rdbk` and `berr` equal), and the engine aborted the response after its first byte. The port's behaviour in that state is the designed one: the lost echo counts as a bit error within 3 ms, the response is aborted, the next header is answered again and the chip stays responsive. With the master's pilot pin released the lowest level of each byte after the PID is 0.4 to 1.0 V (`scope-decode-resp2.log`) and everything it sends is a valid frame. The evidence for the failed arrangement is in an unpublished log; the decode of the working arrangement is `scope-decode-resp2.log`.

## The master's board
In the arrangement of soak 3 the master did not accept responses that the tap and the scope decode as whole valid frames. The cause is in the master board's wiring, not in the port: after that board's LIN node was tied to the pilot wire with a clip lead, the master accepted the same responses, with the same timing (first byte 222 to 262 us after the PID), in soak 4. A guess that the late first response byte kept the master from accepting is therefore not supported.

## Images and sizes (hardware runs)
- The board's responder image: sha256 a571d42a41ce1950eaaa7aa803f2025718fe00059ab482894b8f73da44c8f6c3 (ELF 846d557633820e3f2677a21e1858a8ccf777ac8a065c935a2a121ef0f84618a3); sizes as the commander image (the application differs by the responder variant).
- The master: an S12X EVSE controller running our own firmware (not published); its image hash was not recorded.

## Deviations and open points
- **Carriage returns.** The console captures arrived with CR LF; the CR was removed from them before they were stored. A second edit, made for publication: the application's banner line named the board with an internal designation; in `soak3_console.log` and `soak4_console.log` that word was replaced by "LPC5536 eval board" (the rest of the line is as printed). The banner still says "commander bench image": the responder variant of the application did not change that text, so the role of the run is the `role=ev` field of the printed lines. No other edit of any log is recorded.
- **The console logs begin with lines of the previous run** (the capture was started before the reset): soak 3 has 5 such lines and soak 4 has 4 before the `boot:` banner; the counts above are after the banner.
- The tap's flagged frames are an observation, not a port finding: no counter of the board, no scope capture and no checksum check on the wire shows a fault.
- Whether to repeat the run with the master's own pilot driver restored and the line otherwise as in soak 4 was not decided in this record.
- The bench application is a probe, not an application: it answers the version negotiation only.
- The next measurements: the board's own break and bit time on the wire, the Init schedule to completion, sleep and wake, and a second commander.
