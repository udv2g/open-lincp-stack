<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/results/: the record a port validation leaves

A port is *validated* when a run of the checks in `docs/BENCH.md` and `docs/PORT-AND-TEST-LADDER.md` on a named target has a record here. This directory holds this
format and the records that follow it: `s12x-xgate/2026-10-20-xet256/` (the hour-long soak and the sleep and wake cycles of the XGATE port on an XET256; it also
holds `decode_capture.py`, a small decoder of a passive LIN capture written from LIN 2.2A, which a record of another port may reuse). A statement in a port's `README.md` that the port works on a part, a board or in a simulator needs such a record, and a
record of a failing run is kept like any other.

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
