# open-LINCP-stack

An open LIN stack for small MCUs: NXP's BSD-3-Clause LIN core, a generator that turns an LDF into the configuration code the core expects, UART-based ports (S12/S12X with and
without the XGATE), a minimal core for parts with very little RAM, a host test bench with a virtual LIN bus, and a guide to porting all of it to another MCU. It targets the LIN
profile of SAE J3068 (LIN-CP, the LIN communication of EV charging).

## Why

* NXP has released the core of a LIN stack as open source under BSD-3-Clause (`mcux-lin_stack`). It is missing parts a product needs: a generator that turns an LDF (LIN description
  file) into the configuration code the core expects, and low-level UART drivers for more MCUs. NXP's driver covers one UART (the LPUART); a LIN transceiver is driven through a UART,
  so each MCU family needs its own driver.
* This repository adds those parts: a generator, ports to S12/S12X (including the XGATE coprocessor), a template and a porting guide for the next MCU, and the tests that tell you a
  port is right.
* The vendored core stays unchanged in `upstream/`; the changes it needs are kept as patches in `patches/`, each tied to a requirement and a test (`docs/core-gaps-and-patches.md`).

## What is in it

| Part | What | Where |
|---|---|---|
| The open core | NXP's `mcux-lin_stack`, verbatim, plus eight patches that make it meet the profile | `upstream/`, `patches/` |
| The generator | LDF plus a TOML configuration in, `lin_cfg.c`, `lin_cfg.h`, `lin_app_names.h` and `frames.json` out; validates the LDF against the profile | `src/lingen/`, `docs/GENERATOR.md` |
| The lite core | a minimal LIN-CP core written from the specification, for parts with about 2 KB of RAM or less to spare; a smaller seam to port | `lite/` |
| Ports | the seam of the open core on S12X with the byte engine on the XGATE, and on S12 and S12X from CPU interrupts; the same engine from CPU interrupts on the LPC553x FLEXCOMM USART; one lite-core responder on the S08PA SCI; the shared engine and adapters these build from (status below) | `ports/s12x-xgate/`, `ports/s12-sci/`, `ports/lpc55-flexcomm/`, `ports/s08pa-sci/`, `ports/common/` |
| A port template | the skeleton of a port for an imaginary UART, compiling and linking as it stands | `ports/template/` |
| The specification | the behaviour a node must have, as facts and requirements with stable ids | `spec/` |
| The host bench | a virtual LIN bus with driver models: every port scenario runs on the host, no hardware needed | `tests/` |
| Documents | porting guide, architecture, footprint, platform facts, compiler notes | `docs/` |

## Quick start

You need Python 3.11 or newer (standard library only), a C compiler (gcc or clang), POSIX `patch` and `sh`.

```sh
# generate the configuration of the open core from an LDF (a fixture LDF and configuration as the example)
PYTHONPATH=src python3 -m lingen --ldf tests/fixtures/bus.ldf --config tests/fixtures/single.toml --out build/lin/

# the host tests and benches (several minutes; the bench sweeps many timer phases)
python3 -I -m unittest discover -s tests

# one test module
python3 -I -m unittest discover -s tests -p 'test_pid.py'
```

`docs/GENERATOR.md` describes the inputs, the outputs and the validators; `spec/config.md` is the reference for the TOML configuration.

## Hardware support

Support is labelled honestly. **Tested on hardware as of** a revision of this repository, with the part and the date, means that the port's files at that revision are what
ran on that part (or build the same bytes as what ran); the text after it says what the runs covered and what they did not. Every run used a bench application, not a
product. **builds** means compiled and linked for that target only, and **host-simulated** means run against register-level models only, with no run on a part
(`docs/HARDWARE-MATRIX.md`).

| Target | Port | Status |
|---|---|---|
| MC9S12XET256 (S12XE, SCI v5, XGATE) | `ports/s12x-xgate/` | **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20: an hour each as commander and as responder, every error counter of the port at 0; sleep and wake last ran on an early build, 2026-10-20 ([commander](tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md), [responder](tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md), [early build](tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md)) |
| MC9S12XET256 with the engine on the CPU (S12XE, SCI v5) | `ports/s12-sci/` | **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20: an hour each as commander and as responder, every error counter of the port at 0; no sleep and wake in these runs ([commander](tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md), [responder](tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md)) |
| MC9S12G96 (S12G, SCI v5), lite build | `ports/s12-sci/lite/` | **Tested** on hardware as of `1b8a28a`, MC9S12G96, 2026-12-11: a 62-minute soak as commander with sleep and wake (three cycles captured), every error counter at 0; not run as a responder, and the open-core build has not run on a G96 ([record](tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md)) |
| any part, small RAM | `lite/` | **Tested** on hardware as of `1b8a28a`, MC9S12G96 (2026-12-11) and PA32-class MC9S08PA (2026-12-12): inside the S12 SCI lite build (commander) and the S08PA port (responder), whose rows say what ran ([G96](tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md), [S08PA](tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md)); sized for an 8 KB part with two commanders and for an 8-bit part (`docs/footprint.md`); the XGATE engine of `ports/s12x-xgate/` has no adapter for it yet (`lite/DESIGN.md` section 10) |
| LPC5536 (LPC553x) FLEXCOMM USART, engine on the CPU | `ports/lpc55-flexcomm/` | **Tested** on hardware as of `168a95c`, LPC5536, 2026-12-11: an hour as responder with sleep and wake (three cycles captured), every error counter at 0; as commander, 10 minutes on an earlier build, no sleep and wake, its break and bit time at the edge of LIN's limits. The recovery of a late timer tick has changed since and has not run on a part ([responder hour](tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md), [responder soak](tests/results/lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/RECORD.md), [commander soak](tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/RECORD.md); `ports/lpc55-flexcomm/DESIGN.md` section 13) |
| MC9S08PA (S08PA SCI), one lite-core responder | `ports/s08pa-sci/` | **Tested** on hardware as of `1b8a28a`, PA32-class MC9S08PA, 2026-12-12: an hour as a J3068 responder with sleep and wake, from a power cycle, every error counter at 0; open: the SCI receive interrupt ran 294.5 µs against a 250 µs limit, cause unknown. Built for the MC9S08PA16, not run on one ([record](tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md), [first run on a part](tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md), [PA16 build](tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/RECORD.md)) |
| STM32 USART, LPUART, KEA UART and others | none | planned; start from `ports/template/` |

## Porting to another MCU

[`docs/PORTING.md`](docs/PORTING.md) is the guide: what your hardware must provide (a UART with break detection, a periodic timer, a critical section), the 19 symbols of the seam rule by
rule, the execution models, the three steps that prove a port, and the pitfalls each of which was a defect once. [`ports/template/`](ports/template/) is the skeleton to start from;
[`docs/platforms/s12-s12x.md`](docs/platforms/s12-s12x.md) shows what the platform facts of one family look like when written down.

## Layout

| Path | What |
|---|---|
| `upstream/mcux-lin_stack/` | verbatim BSD-3 snapshot of NXP's stack (`upstream/UPSTREAM.md`) |
| `patches/` | our changes to the vendored core as patches (`patches/README.md`); `upstream/` itself is never edited |
| `src/` | the generator (`lingen`) |
| `lite/` | the lite core |
| `ports/` | the ports, the shared engine (`ports/common/`), the template and the HC12 `stdint.h`/`stdbool.h` shims |
| `spec/` | the specification: profile, LDF subset, model, configuration, interface names |
| `docs/` | guides and platform notes; `docs/reviews/` holds the review's defect register and part reports |
| `tests/` | the host bench, the virtual LIN bus, per-port tests, the review reproducers; `tests/results/` the validation records and their format |
| `tools/` | `tools/ci/run_all.sh` (the whole suite, as CI runs it), `tools/patches/build_patches.py` (regenerates the patch files), `tools/check_port.py` (checks a port against `docs/PORT-CONTRACT.md`) and `tools/check_part_header.py` (checks a port's part tables against the toolchain's part header) |

## Contributing

Ports to new MCUs are the main need; generator fixes, tests, defect reports and documentation are welcome too. [`CONTRIBUTING.md`](CONTRIBUTING.md) says where code may come from, how to
build and test, and how to report a defect. Write from public sources (the standards, the MCU reference manual, this repository's `spec/` and the BSD core) and do not paste code you cannot license under BSD-3-Clause.

## How it was written

The generator and the ports were developed under a clean-room protocol. [`docs/HOW-THIS-CODE-WAS-WRITTEN.md`](docs/HOW-THIS-CODE-WAS-WRITTEN.md) says
what was checked, and publishes what the checks could not settle, with each residual's verdict and bound.

## Licence

BSD-3-Clause. Upstream files keep NXP's notices (`upstream/mcux-lin_stack/LICENSE`); everything else is copyright the Systems and Standards Group, Institute of Energy Conversion,
University of Delaware (`LICENSE`). Every new source file carries `SPDX-License-Identifier: BSD-3-Clause` and that copyright line. [`THIRD-PARTY.md`](THIRD-PARTY.md) lists what is
not ours.
