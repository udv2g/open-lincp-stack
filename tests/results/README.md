<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/results/: the record a port validation leaves

A port is *validated* when a run of the checks in `docs/BENCH.md` and `docs/PORT-AND-TEST-LADDER.md` on a named target has a record here. This directory holds this
format and the records that follow it. A statement in a port's `README.md` that the port works on a part, a board or in a simulator needs such a record, and a
record of a failing run is kept like any other. What a record does not publish (a bench application, flash logs, captures that name the lab's set-up) it
lists under "What is not published" or in its rows.

The records, by port:

| folder | what it records |
|---|---|
| `s12x-xgate/2026-10-20-xet256/` | the hour-long soak and the sleep and wake cycles of the XGATE port on an XET256; it also holds `decode_capture.py`, a small decoder of a passive LIN capture written from LIN 2.2A, which a record of another port may reuse |
| `s12x-xgate/2026-12-20-xet256-commander-soak/` | the port's present files on an XET256 as the J3068 SE, the LIN commander, against a J3068 reference node's EV: Op at version 2 within 2 s and a 63-minute soak with every error counter of the port at 0; no sleep and wake |
| `s12x-xgate/2026-12-20-xet256-responder-soak/` | the port's present files on an XET256 as the J3068 EV, a LIN responder, under a J3068 reference node's SE: Op at version 2 and a 63-minute soak with every error counter of the port at 0; no sleep and wake |
| `lpc55-flexcomm/2026-11-10-lpc5536-arm-none-eabi-gcc-14.2/` | the build of the LPC5536 port for the target |
| `lpc55-flexcomm/2026-11-10-lpc5536-commander/` | the first run of the LPC5536 port on a part, as a commander against an S12X responder |
| `lpc55-flexcomm/2026-11-10-lpc5536-responder/` | the LPC5536 port on a part as a responder under an S12X master |
| `lpc55-flexcomm/2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/` | the target build again, with the files it used listed in `sources.sha256` |
| `lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/` | a 10-minute commander soak with the board's break, delimiter and bit time measured on the wire |
| `lpc55-flexcomm/2026-11-30-lpc5536-arm-none-eabi-gcc-14.2/` | the target build on the part header, on the repository's stand-in and on the SDK's header |
| `lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/` | a 10-minute responder soak under a second EVSE controller as master: version 2, Init complete and Op, with the board's response levels and timing on the wire |
| `s08pa-sci/2026-12-01-mc9s08pa32-class-responder/` | the S08PA port on a PA32-class part as a LIN-CP responder |
| `s08pa-sci/2026-12-02-host-model/` | the S08PA port's suite on the host model of the MC9S08PA16 |
| `s08pa-sci/2026-12-02-mc9s08pa16-cw63/` | the S08PA port's target build for the MC9S08PA16 |
| `s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/` | a bench image of the S08PA port on a PA32-class part as a J3068 EV under an EVSE controller: a 10-minute scenario set and a one-hour soak with three sleep-and-wake cycles, on a part started from the debugger; verdict FAIL on one line as written (torn counter reads by the bench's own reader) |
| `s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/` | that run repeated with four changes, among them a start by a power cycle and the idle-sleep line; verdict FAIL on one line as written (the SCI1 receive routine's 294.5 µs against 250 µs, cause open) |
| `s12-sci/2026-12-02-mc9s12g96-cw52-lite/` | the S12 SCI port's lite build for the MC9S12G96 |
| `s12-sci/2026-12-04-host-model/` | the S12 SCI port's suites (the open-core build and the lite build) on the host models |
| `s12-sci/2026-12-04-mc9s12g96-cw52-lite/` | the lite build for the MC9S12G96 again, after the break-length option |
| `s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/` | the second lite build of that day, after a change of the shared lite adapter |
| `s12-sci/2026-12-11-mc9s12g96-commander-soak/` | a bench image of the lite build on an MC9S12G96 as the LIN commander on a J3068 pilot wire: a 62-minute soak with four (three captured) sleep-and-wake cycles; verdict FAIL on one line as written (the break delimiter at the mid level of a slow wire) |
| `s12-sci/2026-12-20-mc9s12xet256-commander-soak/` | a bench image of the open-core build on an MC9S12XET256 with the engine in CPU interrupts, as the J3068 SE, the LIN commander, against a J3068 reference node's EV: Op at version 2 within 2 s and a 63-minute soak with every error counter of the port at 0; no sleep and wake; verdict FAIL on one line as written (the per-id line names the ids of an earlier round of the bench application) |
| `s12-sci/2026-12-20-mc9s12xet256-responder-soak/` | the same build as the J3068 EV, a LIN responder, under a J3068 reference node's SE: Op at version 2 and a 63-minute soak with every error counter of the port at 0; no sleep and wake |

## Where and how it is named

One directory per run: `tests/results/<port>/<YYYY-MM-DD>-<target>/`, where `<port>` is the directory of the port under `ports/`, the date is the day the run finished, and
`<target>` names the board or simulator in lower case (`xyz-uart0-board-b`, `qemu-8.2`). A second run on the same day gets a suffix (`-2`). Inside:

| file | content |
|---|---|
| `RECORD.md` | the summary below; every field is required, a field that does not apply says `n/a` and why |
| `*.log` | the raw output of every command listed in `RECORD.md`, unedited, one file per command (the test runner's output, the bench's output, the build log, the serial capture of a hardware run) |
| `SHA256SUMS` | the sha256 of every other file in the directory, in `sha256sum` format, so that a record can be checked later |

A raw log is never edited, trimmed or re-run in place; a run that is repeated is a new directory.

## `RECORD.md`

```markdown
# <port>: <target>, <date>

Verdict: PASS | FAIL   (PASS only if every item under "Results" passed; one line saying why if FAIL)

## What was run
- Repository commit: <full 40-character hash>, working tree clean | dirty (`git status --short` output below)
- Patches applied to the core, in order: <the names from patches/, or "none (stock core)">
- Generated configuration: <the LDF and TOML files, with their sha256, and the roles and hardware numbers used>
- Port files: <the files of ports/<port>/ and of your own that went into the build, or the manifest>

## Target
- Board or simulator: <name, revision, part number or version; for hardware also the clock frequency and the baud rate measured, not assumed>
- Interface used: <UART or SCI number, pins or the bus the other node was on>
- Other bus nodes: <what was on the bus: a second board, a bus model, a LIN analyser (name, version)>

## Tool versions
- Compiler and linker: <name and the version string it prints> with the options used
- Host: <operating system, Python version> (`python3 --version`)
- Any other tool that changed a result: <analyser, debugger, flasher, simulator>

## Commands
1. `<the exact command line>` -> `<log file>`
2. ...

## Results
| item | result | log file | note |
|---|---|---|---|
| <host suite of the port: tests, skips with reasons> | PASS / FAIL | ... | |
| <each scenario or rung of the ladder that was run> | PASS / FAIL / NOT RUN | ... | <why not run> |

## Images and sizes (hardware runs)
- <image file>: sha256 <hash>; code, data and RAM sizes from the map

## Deviations and open points
- <anything that was not as `docs/BENCH.md` describes, a failing item with its first symptom, a workaround>
```

A result is `PASS` only for an item that ran to its end on the stated target and met its acceptance rule; an item that was skipped, or a scenario the target cannot show, is `NOT RUN`
with the reason, never `PASS`.
