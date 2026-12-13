<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# s12-sci (lite build): MC9S12G96 target build with CodeWarrior for S12(X) 5.2, 2026-12-04 (second build)

Verdict: PASS

This record is a **build** (step 2 of `docs/PORT-AND-TEST-LADDER.md`) of the S12 SCI port's lite build (`ports/s12-sci/lite/`, `ports/s12-sci/LITE.md`): the lite
core, a generated configuration for two commanders and the lite build's vendored tree compiled and linked for an MC9S12G96 with the HC12 compiler, with the bus
clock named by the build (`LINP_BUS_HZ` 24000000UL; the build gives no default). Nothing was run on a part, nothing was flashed, no board was touched; with the
host-simulated suite, the label it earns is **builds** and **host-simulated** (`docs/HARDWARE-MATRIX.md`).

## What was run
- Repository commit: not published (the maintainers' development history is not public). The sources were taken from one commit of it; the staged
  tree was that commit's, with no working-tree changes. The build is
  identified by the files it used: `sources.sha256` lists the sha256 of the 23 files of the public tree that went into the build (the lite build's vendored
  tree, its manifest's `[[files]]`, and the lite core), checked against the build's own list of what it sent. The list identifies the files as they were
  at that build; files changed since then fail `sha256sum -c sources.sha256`, run from the repository root, in a later tree. In the tree of 2026-12-06,
  22 match; `ports/common/engine/src/linp_adapt_lite.c` differs (since the build, its results are cast to `l_u8` for GNU gcc's -Wconversion, no change in behaviour). In the tree of 2026-12-11, 19 match: `lite/src/lite_core.c` differs too (one byte mask written as `0xFFU ^` a constant instead of the complement of the constant, which the HC12 compiler reported as C2705; the same value), and so do `ports/common/engine/include/linp_config.h` and `ports/common/engine/src/linp_engine.c` (comments only). The other 7 files of the 30 sent are the generated configuration (3) and the probe's project and application
  files (4: the project file, a probe `main`, a linker parameter file and a `derivative.h`), which are not in the public tree.
- Patches applied to the core, in order: n/a (the lite core, `lite/`, which takes no patches).
- Generated configuration: `tests/fixtures/bus.ldf` with a configuration of two lite-core commanders on hardware 0 and 1 (SCI0 and SCI1); its output `lite_cfg.c`,
  `lite_cfg.h` and `lin_app_names.h` were built and sent (not published).
- Port files: the `[[files]]` of `ports/s12-sci/lite/MANIFEST.toml` (in `sources.sha256`). Not the port: a probe `main` that initialises both interfaces, a linker
  parameter file for the G96's memory (the vectors of SCI0, SCI1 and TIM channel 0, and the reset vector) and a `derivative.h` that includes the toolchain's
  `mc9s12g96.h`.
- Toolchain files used in place, not sent and not copied: `mc9s12g96.h`, `mc9s12g96.c`, `Start12.c`, `ansis.lib` of the installation.

## Target
- Board or simulator: none. The target is the MC9S12G96 as a **compile and link target only**, small memory model. No clock frequency or baud rate was measured:
  n/a, nothing ran. The build names a 24 MHz bus (`LINP_BUS_HZ` 24000000UL: divisor 78, 19 230.8 bit/s, +0.16 %).
- Interface used: n/a (no part). The configuration enables SCI0 and SCI1 (the build's default) and TIM channel 0 for the tick.
- Other bus nodes: n/a.

## Tool versions
- Compiler and linker: CodeWarrior for S12(X) 5.2, the HC12 compiler and SmartLinker, options `-CpuHCS12 -Ms -WmsgNe500 -Dinline= -DLINP_PART_G96=1
  -DLINP_BUS_HZ=24000000UL`; the project is made from an XML project file by CodeWarrior.
- Host: macOS, Python 3.14 (the record's own scripts); the build ran on a build machine with the toolchain installed.
- Any other tool that changed a result: none.

## Commands
1. the build of the staged tree by the maintainers' build tool (not published) -> not published (see "Deviations")
2. the maintainers' reader of a CodeWarrior link map (not published), on the build's map -> `map-report.log`
3. `python3 -I tests/ports/s12-sci/g96_image_vectors.py image.abs image.map` (the build's image and map, copied under these names) -> `vectors.log`

## Results
| item | result | log file | note |
|---|---|---|---|
| compile and link | PASS | (command 1, not published) | 0 errors; 1 warning, of the lite core (`lite_core.c` 931 C2705 "Possible loss of data"); 8 informational, all C5907 "Addition replaced with shift" of the lite core. **No message from a file of the port or of the shared sources**: the lite adapter's wrapper (`linp_adapt_lite_s12l.c`) turns the compiler's C4001 "Condition always FALSE" off for its own unit, where the shared adapter's role test, hardware refusal and edge poll are constants of this configuration |
| sizes against `ports/s12-sci/LITE.md` sections 6 and 9 | PASS | `map-report.log` | the port: RAM 134 bytes (`linp_sci0`, `linp_sci1` 66 each, `linp_lite_bound` 2), code 2760; the lite core code 2363, constants 8; the tables RAM 78, constants 350 |
| register addresses against the part table | PASS | `map-report.log` | 16 of the port table's 16 registers in the map at the table's addresses, none missing; 18 other SCI registers at base plus the S12SCIV5 offset, 0 disagree; object dependencies: 0 problems |
| vectors read back from the image against the manifest's `[[isr]]` | PASS | `vectors.log` | `Vsci0` 0xFFD6 = `LINP_isr_sci0` 0xC1A1, `Vsci1` 0xFFD4 = `LINP_isr_sci1` 0xC1A8, `Vtimch0` 0xFFEE = `LINP_isr_tick` 0xC1AF; `Vsci2` 0xFFC2: `LINP_isr_sci2` not linked and no word in the image (SCI2 is not enabled in this configuration); no routine of the map outside `[[isr]]` |
| the bus clock named by the build | PASS | (command 1) | the build defines `LINP_BUS_HZ`; without it the build stops (host: `LiteBusClockNamed` of `tests/ports/s12-sci/sci_lite_tests.py`) |
| a run on a part | NOT RUN | | a build record; the runs on a part have their own records |

## Images and sizes (hardware runs)
- the image (the linker's ELF output, `image.abs` in `vectors.log`; not published): sha256 `d21fc951a00f0b7b20de01c507684637e4b7b3d6f45fed4482f3021f3ffa5164`. It is the probe's image
  (the probe `main` and the bench LDF), **not a bench image: a run on a board needs its own image, built from that board's application, with its own record**;
  its debug information holds the build machine's paths, so the hash is of this build only.
- Sizes from the map: segments RAM 468 bytes, `ROM_C000` 5700 bytes, the three vector segments 4 + 2 + 2 bytes (`map-report.log`); the port's figures under "Results".

## Deviations and open points
- The build log and the link map are not published: they name the build machine's paths. The figures this record quotes from them
  are in `map-report.log` and `vectors.log` (the map's own figures) and under "Results" (the compiler's messages).
- The image enables SCI0 and SCI1, so the `Vsci2` vector is not in it; a configuration with SCI2 needs a linker parameter file that vectors `LINP_isr_sci2`, which
  this probe's does not.
- The configuration is the bench LDF's, not an application's; the stack depth, a banked-model build and the image on a part are not shown
  (`ports/s12-sci/lite/INTEGRATION.md` section 4).
- The map reader and the build tool are not published; `map-report.log` is the reader's output, unedited.
- Against the first build of the same day (`../2026-12-04-mc9s12g96-cw52-lite/`), 2 of the 23 files differ (`sources.sha256` of each): the shared lite
  adapter (`ports/common/engine/src/linp_adapt_lite.c`: the wake-up pulse masked in a build with the 14-bit break, so this 13-bit build preprocesses to the
  same tokens) and the comments of `ports/common/hal/linp_sci_v5.h`. The link map is byte for byte the first build's, so are `map-report.log` and
  `vectors.log`; the image differs (its debug information).
- Against the build of 2026-12-02 (`../2026-12-02-mc9s12g96-cw52-lite/`), 6 of the 23 files differ: the five the first build of this day names (`linp_sci_v5.h` among them) and the shared lite adapter.
