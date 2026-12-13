<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s08pa-sci: MC9S08PA16 target build with CodeWarrior for Microcontrollers V6.3, 2026-12-02

Verdict: PASS

## What was run
- Repository commit: not published (the maintainers' development history is not public). The sources were taken from one commit of it, with its
  working tree clean. `files.txt` lists the port's and the lite core's files that were sent, with their sha256.
  The send set is 27 files of this repository's own, staged from the commit: the port's vendored tree (exactly the `[[files]]` of
  `ports/s08pa-sci/MANIFEST.toml`), the lite core (`lite/src/lite_core.c`, `lite/include/*.h`), the generated configuration, a 30-byte probe `main`,
  the probe's linker parameter file and a derivative header that includes the toolchain's part header. `files.txt` lists the port's and the lite
  core's files of the send set with their size and sha256 (the probe's own files and the generated configuration are not published).
  In the tree of 2026-12-11, 17 of its 21 files match: `ports/common/engine/src/linp_adapt_lite.c` changed after this build, and on 2026-12-11
  `lite/src/lite_core.c` (one byte mask written as `0xFFU ^` a constant instead of the complement of the constant, which the HC12 compiler reported as
  C2705; the same value), `ports/common/engine/include/linp_config.h` and `ports/common/engine/src/linp_engine.c` (comments only).
- Patches applied to the core: none (the lite core has none).
- Generated configuration: `tests/fixtures/bus.ldf` with one responder, interface LI0 on hardware 1 (SCI1); the generated `lite_cfg.c`, `lite_cfg.h` and
  `lin_app_names.h` were sent with it.
- Port files: the manifest's `[[files]]`; built with `LINP_BUS_HZ` 8000000UL, `LINP_S08PA_SCI` 1, `LINP_COUNTERS` 0 (the field build).
- Toolchain-supplied files, used in place from the installation and never sent: the start-up file `start08.c`, the part header `mc9s08pa16.h` (through
  the derivative header), the device source `mc9s08pa16.c` and the run-time library `ansiis.lib` (the manifest's `[[toolchain_supplied]]`).

## Target
- Board or simulator: none. A target build only, for the MC9S08PA16 memory map (RAM 0x0040 to 0x083F; flash 0xC000 to 0xFF6D and 0xFF80 to
  0xFFAF; vectors from 0xFFB0: MC9S08PA16 Reference Manual, Rev. 3, section 4.1 and tables 4-1 and 4-5). The image has not run on a part or in a simulator.
- Interface used: SCI1; its receive vector 0xFFC8 and MTIM0's 0xFFD8 (the same manual, table 4-1).
- Other bus nodes: n/a (no run).

## Tool versions
- Compiler and linker: CodeWarrior for Microcontrollers V6.3, its HC08 compiler (`-Cs08 -WmsgNe500 -Dinline= -DLINP_BUS_HZ=8000000UL`) and SmartLinker
  V-5.0.37 (`-M -WmsgNe500`, the probe's own linker parameter file), with the MC9S08PA device files of the installation.
- Host: macOS, Python 3.14.5.
- Any other tool that changed a result: none. The build ran on a build machine with the toolchain installed, one project at a time; the
  build driver and its link-map report are the maintainers' tools and are not published (their outputs are below).

## Commands
1. the build driver's `check`, then `build` of the probe project -> the build log, not published because it names the build machine's paths, and
   `messages.log`: the build log's summary of every compiler and linker message, copied unedited with `grep -E '^\s+(ERROR|WARNING|INFORMATION) '`
   (the log's last line gives the totals: 0 errors, 0 warnings, 8 informational)
2. the build image converted from the linker's absolute file to S-records -> `s08pa_probe.s19` (not published: a linked image holds the toolchain's
   start-up and run-time library code; sha256 3f0d41eb3c7fdb9bcaa018b0b101ccd0f2c83954504814c5de7d86db84c26dcb)
3. the link map's report of RAM, code and constants per module and of the 19 register objects against the port's table -> `map-report.log`
4. the link map's entry point and VECTOR-ALLOCATION section -> `vectors.txt`
5. `python3 -I check_vectors.py s08pa_probe.s19 vectors.txt ../../../../ports/s08pa-sci/MANIFEST.toml --sci 1` -> `check-vectors.log`

## Results
| item | result | log file | note |
|---|---|---|---|
| the port, the core and the configuration compile with the toolchain's MC9S08PA16 header, and link with its start-up, device source and run-time library | PASS | messages.log | 0 errors, 0 warnings |
| no message from a port file | PASS | messages.log | the 8 messages are all INFORMATION C5907 (the optimiser replaced an addition with a shift) in `lite_core.c`, the lite core; none in `ports/` |
| the 19 register objects of SCI0, SCI1, MTIM0, `SCG_C1` and `SCG_C3` at the addresses of the port's table | PASS | map-report.log | 0 disagree |
| each function of the port uses only the registers of its design; the interrupt routines use none | PASS | map-report.log | exit status 0 |
| the vectors read back from the image equal the map's and name the routines of the manifest's `[[isr]]` for an SCI1 build | PASS | check-vectors.log | 0xFFC8 `LINP_isr_sci1`, 0xFFD8 `LINP_isr_mtim0`, 0xFFFE the entry point; `Vsci0rxd` is not this build's SCI |
| a build on SCI0 | NOT RUN | | one build at a time; the host cases run on SCI0 |
| the image on a part | NOT RUN | | a target build only |

## Images and sizes (hardware runs)
- `s08pa_probe.s19` (not published, as the S08PA bench record of 2026-12-01 does not publish its image: a linked image holds the toolchain's start-up
  and run-time library code): sha256 3f0d41eb3c7fdb9bcaa018b0b101ccd0f2c83954504814c5de7d86db84c26dcb, 15 168 bytes. The linker's absolute file it came
  from: sha256 117b1f717e1f4b8fe2c78d0daa93ba72f4af23f885a4f8d0ec91b9b87364caf6 (not kept here: a build image that has not run).
- From the map: the port's code 2957 bytes (the engine 2398, the lite adapter 438, the hardware layer 103, the interrupt routines 18), RAM 22 (the
  engine block); the lite core's code 2858 and constants 8; the tables' code 48, constants 160 and RAM 35. LIN in all: RAM 57, code and constants 6031.

## Deviations and open points
- The build image has not run. The C5907 messages are in the lite core, which this record does not change.
- The S-record image `s08pa_probe.s19` is not published (see "Images and sizes"); `check-vectors.log` is the output of command 5 on it, unedited.
