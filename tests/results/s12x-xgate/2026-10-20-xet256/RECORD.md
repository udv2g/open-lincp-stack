<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12x-xgate: xet256, 2026-10-20

Verdict: PASS (every item that was run passed; four checks of the ladder were not run and are listed as such; one earlier attempt of the same day was aborted and is kept below)

This is the run that stands behind the word **tested** for `ports/s12x-xgate/` in `docs/HARDWARE-MATRIX.md`, for the first bench build of the port only; the files as they are today have not been run on a part. Read the first two points under "Deviations and open points" before
you rely on it: the image was a first bench build of the port, not the files as they are today, and the application's console logs are not published.

## What was run

- Repository commit: n/a. The image was an unstamped build of the port's first bench round (the image reports its build as unstamped); the commit was not recorded. The port has been
  revised since (`ports/s12x-xgate/`), and this record has not been repeated on the revised files.
- Patches applied to the core, in order: the six patches 0001 to 0006 of `patches/` (`0001-commander-no-idle-sleep`, `0002-commander-flag-after-data`, `0003-s12-build-adaptations`,
  `0004-driver-event-guards`, `0005-sleep-and-idle`, `0006-commander-bus-activity`, under the names they have today). Patches 0007 and 0008 did not exist yet.
- Generated configuration: the LDF and TOML file of an example application, not published. The node under test is a **responder** on SCI2 (LIN A); `LINP_BUS_HZ` 48 MHz, 19.2 kbit/s
  (SCI divisor 156); the port's diagnostics build (it adds a read-out of `LINP_DiagGet`, `docs/BENCH.md` and `ports/s12x-xgate/INTEGRATION.md` section 6). The schedule of the
  capture has 12 frames of 8 data bytes: the commander sends ids 2, 11, 16, 22, 24 and 25; the node under test answers ids 3, 4, 12, 15, 21 and 23 (ids 4, 11 and 12 on every second
  pass of the schedule); ids 0, 1 and 5 to 9 (version and initialisation exchanges) appear only around the start and after a wake-up, id 60 is the go-to-sleep command.
- Port files: the files of `ports/s12x-xgate/` (CPU side with the HC12 compiler, engine and threads with the XGATE compiler) as of the first bench round.

## Target

- Board or simulator: an MC9S12XET256 on a controller board with a LIN transceiver (the board is not named here); bus clock 48 MHz. The bit time was measured with a scope on the same
  day: 52.00 us (19231 bit/s, +0.16 % against 19200). Those scope files are not part of this record.
- Interface used: SCI2 (LIN A), the engine on the XGATE (`LINP_XG_TRACE` on), the PIT0 500 us tick.
- Other bus nodes: a commander node running another LIN implementation (the reference node, not the port under test) and a passive LIN monitor that logs every byte it sees (a
  LIN-to-USB tool; the log has one line per chunk of bytes, `seconds hexbytes`, the seconds being the monitor's clock modulo 1000).

## Tool versions

- Compiler and linker: HC12 compiler V-5.0.46 Build 15249, SmartLinker V-5.0.52 Build 15249, XGATE compiler V-5.0.12 Build 15249 (`-CPUXG2 -F2`) of CodeWarrior for S12(X) 5.2.
- Host: the run was driven from a Linux lab host (Python 3, pyserial 3.5). The decoding in this record was run on macOS with Python 3.14.5 (`python3 --version`).
- Any other tool that changed a result: none. `decode_capture.py` (this directory) is written from LIN 2.2A alone (protected-identifier parity, classic and enhanced checksum, the
  frame length of 8); an independent decoder written separately for the same capture gave the same totals: 331 748 frames with a good checksum, 0 bad, 10 stray bytes.

## Commands

1. `sh check_soak_counters.sh soak-counters.log > check-soak-counters.log` -> `check-soak-counters.log` (the console log of the soak is `soak-counters.log`, unedited)
2. `python3 -I decode_capture.py soak-capture.log.gz --gaps 1 --stray > decode-soak.log` -> `decode-soak.log`
3. `python3 -I decode_capture.py sleepwake-capture.log --gaps 1 --stray > decode-sleepwake.log` -> `decode-sleepwake.log`
4. `python3 -I decode_capture.py sleep-attempt-capture.log --gaps 1 --stray > decode-sleep-attempt.log` -> `decode-sleep-attempt.log` (exit status 1, as expected for that capture:
   frames without a response)

Run from this directory. The "N bytes" that `decode_capture.py` prints is the size of the decoded stream (the hex digits turned into bytes), not of the file: 3 980 986 for the soak capture, whose text is 9 560 836 bytes. The captures are the monitor's files as written: `soak-capture.log.gz` is `gzip -n -9` of the 9 560 836-byte capture of the soak; `gunzip -c soak-capture.log.gz | shasum -a 256`
gives `e98b4b1a33d508becaed9dfacaf0bfbd5da592fe0a44179bf5cb9c528d608b7b`, the sha256 of the monitor's file. `soak-counters.log` is the soak script's output.

## Results

| item | result | log file | note |
|---|---|---|---|
| Host suite of the port | NOT RUN here | n/a | a hardware record; the host suite is run by `tools/ci/run_all.sh` |
| Soak, one hour of traffic at 91 frames a second | PASS | `soak-counters.log`, `check-soak-counters.log`, `soak-capture.log.gz`, `decode-soak.log` | see below |
| Sleep and wake, cycle A: the node asks to sleep, the commander sends go-to-sleep, the node wakes the bus | PASS (wire side; node states from unpublished console logs) | `sleepwake-capture.log`, `decode-sleepwake.log` | see below |
| Sleep and wake, cycle B: the same, the commander wakes the bus | PASS (wire side; node states from unpublished console logs) | `sleepwake-capture.log`, `decode-sleepwake.log` | see below |
| Idle sleep of the responder by bus silence (check 9) | NOT RUN | n/a | needs the commander to go silent without a go-to-sleep command, which the reference node cannot do |
| `LINP_FIRST_HEADER_LOST` set to 1 | NOT RUN | n/a | |
| A soak of ten hours | NOT RUN | n/a | |
| Response space, break and bit time on a scope | measured, not in this record | n/a | the figures are in `ports/s12x-xgate/INTEGRATION.md` section 6; the scope files are not published |

**Soak.** 120 samples of the port's diagnostics and of both nodes' link state, one every 30 s over 3 600 s (`soak-counters.log`).
* Error counters `fe ovr nf csum rdbk berr hdr shrt stale evdrop orphan cmd_drop evt_stale tick_lost`: 0 in all 120 samples (`check-soak-counters.log`). `tick_replayed` 3 at the first sample
  (t = 7 s) and unchanged for the hour (the CPU was late three times and caught up; nothing was lost), `lag_max` 2 ticks, decision latency `dec_max` 268 then 274 us, XGATE thread time `thr_max` 9 us.
* Version negotiation, initialisation and operation complete, complete and permitted, both nodes awake, in all 120 samples.
* The capture (`decode-soak.log`): **331 748 frames with a good checksum in 3 628 s, 0 bad checksum, 0 bad parity, 0 headers without a response**; every id answered as often as it was
  asked (31 595 or 31 596 of each of nine ids, 15 797 or 15 798 of ids 4, 11 and 12, which come on every second pass of the schedule); 10 stray bytes at the start of the capture; the largest gap between two lines of the
  log 22 ms.

**Sleep and wake** (`decode-sleepwake.log`, 6 170 frames with a good checksum, 0 bad, 0 headers without a response). Both cycles in one capture:
* Two go-to-sleep frames (id 60), each followed by silence: **11.124 s** after t = 605.943 and **11.165 s** after t = 642.922 (the 10 s the script waited plus the wake step).
* Cycle A, wake by the node: one stray byte `0x80` (the node's own wake-up pulse) at t = 617.067, just before the commander's next header. Version and initialisation exchanges complete again
  within 1 s; the port's `wake` counter stays 0, because a node's own pulse is absorbed by design.
* Cycle B, wake by the commander's break: the port counts `wake` 1 and goes to IDLE (mode 1, node state 2), the header that follows the break is processed
  (`LINP_FIRST_HEADER_LOST` 0), version and initialisation complete again within 1 s.
* In both cycles the node was in SLEEP_MODE (core state 1, engine mode `LINP_M_SLEEP` 2) within 1 s of the request to sleep and still there after the 10 s of silence; operation was permitted
  again 0.1 s after the application lifted its block. No error counter moved in either cycle. The console readings behind these figures are in the authors' console log, which is not
  published (point 2 below); the capture shows the wire side.

## Images and sizes (hardware runs)

- Not recorded for this run (an unstamped build). Sizes of the port as it is today: `ports/s12x-xgate/INTEGRATION.md` section 5.

## Deviations and open points

1. **The files are not today's.** The image is the port's first bench build, unstamped; the port was revised afterwards (the diagnostics' frame totals were widened, the instruments changed).
   A run of the present files with the same checks is the record that would replace this one.
2. **The application's console logs are not published.** They name the example application's own operations and states. What they say about the port (counters, node state, mode) is
   quoted above; everything on the wire can be checked from the captures with `decode_capture.py`.
3. **The frame totals of the diagnostics saturated.** `brk`, `rx_ok` and `tx_ok` were 16-bit counters: `brk` reads 65535 from the 12th sample (t = 339 s), `rx_ok` from the 34th (t = 1002 s) and `tx_ok` from the 39th (t = 1153 s) (the log shows it); they are 32-bit now. The
   error counters, which are the point of a soak, did not saturate. The frame totals of this record come from the capture.
4. **An earlier attempt of the sleep scenario the same day was aborted** (`sleep-attempt-capture.log`, `decode-sleep-attempt.log`: 1 739 frames with a good checksum, 0 bad, 18 headers
   without a response, 7 stray bytes). During it the node's console failed three times in a row and about a minute later the board was found back in its serial boot loader with the
   application not running (the bus was silent, hence the headers without a response). Restarting the application from the loader fixed it. The cause was not established: the debugger
   (BDM) was not used and the firmware keeps no record of why it reset. The two sleep and wake cycles and the one-hour soak ran afterwards and no console failure or reset was seen in them, nor in 24
   consecutive console connections (open, read, close) at 10 s spacing made later the same day. It is not known whether the port had anything to do with it.
5. The `state=` field of the soak log's LINK lines is the example application's own state number; this record does not interpret it.
6. The monitor's clock wraps at 1 000 s: times in the captures and logs are modulo 1 000, and a gap that spans the wrap is computed across it by `decode_capture.py`.

Corrected 2026-12-20: the port's present files have since run on an XET256, as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node, an hour each in Op at version 2 with every error counter of the port at 0 ([`../2026-12-20-xet256-commander-soak/`](../2026-12-20-xet256-commander-soak/RECORD.md), [`../2026-12-20-xet256-responder-soak/`](../2026-12-20-xet256-responder-soak/RECORD.md)). The lines above that say the files as they are today have not run on a part speak of the files before those runs. Those runs had no sleep and wake, so they do not replace this record, which still stands for the port's sleep and wake on a part. No verdict, judged result or log of this record changed.
