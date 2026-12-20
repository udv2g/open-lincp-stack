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

Support is labelled honestly: **tested** means run on a part, **builds** means compiled and linked for that target, **host-simulated** means run against register-level models only
(`docs/HARDWARE-MATRIX.md`).

| Target | Port | Status |
|---|---|---|
| MC9S12XET256 (S12XE, SCI v5, XGATE) | `ports/s12x-xgate/` | **tested** by the authors on a part: an hour of traffic with every error counter at 0, sleep and wake in both directions; the record, with the bus captures and a decoder to check it, is [`tests/results/s12x-xgate/2026-10-20-xet256/`](tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md) (an early build of the port); the port's present files ran on an XET256 as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node, an hour each in Op at version 2 with every error counter of the port at 0, with no sleep and wake ([commander](tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md), [responder](tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md)) |
| MC9S12XET256 with the engine on the CPU; MC9S12G96 (S12G, SCI v5) | `ports/s12-sci/` | **host-simulated** on both parts; the MC9S12G96 lite build (two lite-core commanders) **builds** ([record](tests/results/s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/RECORD.md)); a bench image of the lite build ran once on a part, as the LIN commander of an MC9S12G96 on a J3068 pilot wire: a 62-minute soak with four (three captured) sleep-and-wake cycles, every error counter of both nodes at 0; its record's verdict is FAIL on one line as written, the break delimiter at the mid level of a slow wire, which an outside reading of LIN 2.2A (2.3.1.1, Table 6.8) finds within the specification ([record](tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md)); bench images of the open-core build ran on an MC9S12XET256 as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node, an hour each in Op at version 2 with every error counter of the port at 0, with no sleep and wake; the commander record's verdict is FAIL on one line as written, its per-id line naming the ids of an earlier round of the bench application ([commander](tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md), [responder](tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md)); not yet **tested** in the sense of the S12X row; the open-core build also compiled for both parts in whole-project builds, with no record here |
| any part, small RAM | `lite/` | **host-simulated**; sized for an 8 KB part with two commanders and for an 8-bit part (`docs/footprint.md`); its seam over the shared CPU engine is `ports/common/engine/src/linp_adapt_lite.c`, used by the S12 SCI and S08PA lite builds below; the XGATE engine of `ports/s12x-xgate/` has no adapter yet (`lite/DESIGN.md` section 10) |
| LPC5536 (LPC553x) FLEXCOMM USART, engine on the CPU | `ports/lpc55-flexcomm/` | **builds**, **host-simulated**; run on a part as a commander and as a responder, short runs ([commander](tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/RECORD.md), [its soak](tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/RECORD.md), [responder](tests/results/lpc55-flexcomm/2026-11-10-lpc5536-responder/RECORD.md), [responder soak](tests/results/lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/RECORD.md); `ports/lpc55-flexcomm/DESIGN.md` section 13) |
| MC9S08PA16 (S08PA SCI), one lite-core responder | `ports/s08pa-sci/` | **builds** with the HC08 compiler and the toolchain's MC9S08PA16 header ([record](tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/RECORD.md)); **host-simulated** against a register-level model of the part's SCI and MTIM0 with every lite bench scenario ([record](tests/results/s08pa-sci/2026-12-02-host-model/RECORD.md)); run three times on a PA32-class S08PA part: first a bench image with the port, as the responder of a LIN-CP evaluation board answering the board's own commander, five power-ups at room temperature, every response good and every error counter at 0 ([record](tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md)); then a bench image ran on a PA32-class part as a J3068 EV under an EVSE controller: version 2, Init, and an hour in Op answering every header with every error counter at 0, then three sleep-and-wake cycles, on a part started from the debugger; its record's verdict is FAIL on one line as written, torn counter reads by the bench's own reader, not the part ([record](tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/RECORD.md)); and a repeat of that run with four changes, among them a start by a power cycle and the idle-sleep line: its record's verdict is FAIL on one line as written, the SCI1 receive routine's longest run of 294.5 µs against a 250 µs line, its cause still open ([record](tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md)); not yet **tested** in the sense of the S12X row (both hour records are FAIL as written, the 2026-12-11 run's part was started from the debugger, and no field build has run; `ports/s08pa-sci/INTEGRATION.md` section 6) |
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
