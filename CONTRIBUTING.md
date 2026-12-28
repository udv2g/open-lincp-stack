<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Contributing

Contributions are welcome: ports to new MCUs (the main need), generator fixes, tests, defect reports and documentation.
Start with [`docs/PORTING.md`](docs/PORTING.md) if you are adding a port.

## Licence and where code may come from

* The repository is BSD-3-Clause (`LICENSE`). By submitting a contribution you state that you wrote it, or have the right to
  submit it, and that it may be distributed under that licence. Put an SPDX identifier at the top of each new source file.
* **Write from public sources**: the LIN, ISO and SAE standards, the MCU reference manual, this repository's `spec/` and the
  vendored BSD core in `upstream/`.
* **Do not paste or adapt code you cannot license under BSD-3-Clause**: vendor packages under restrictive licences, the output
  of their generators, partner or customer material, or anything marked confidential. If you need a behaviour such a source shows,
  describe the behaviour and write the code yourself.
* `upstream/` is a verbatim snapshot and is never edited. A change to the core is a patch in `patches/`, written with
  `tools/patches/build_patches.py` and tied to a requirement and a test (`patches/README.md`).

## How the work is divided

The repository was written with three working roles, and the defect register and tests still use them:

* the **spec author** states behaviour as facts in `spec/` (from the standards and from the core's contract), never code;
* the **implementer** writes the generator, the lite core and the ports from the specs and the core's public headers;
* the **reviewer** checks independently, files defects (`docs/reviews/DEFECTS.md`, ids `RV-...`) and writes a host reproducer for each
  (`tests/review/`).

You need not play the roles, but a change that alters behaviour should start with the spec (`spec/lincp-profile.md`, `spec/model.md`,
`spec/config.md`) so the tests and the reviewers have something to check it against.

## Building and testing

Requirements: Python 3.11 or newer, a C compiler (gcc or clang), POSIX `patch`, `git` and `sh`.

```sh
python3 -I -m unittest discover -s tests     # the host tests and benches
tools/ci/run_all.sh                          # the same, as CI runs it
python3 -I tests/review/run_repros.py        # the host reproducers of the defect register
```

* Python code is standard library only. C code that a port or the core builds on a small embedded compiler is C90 (see
  [`docs/compilers.md`](docs/compilers.md)); host-only test code may be C99.
* A new port ships with its host tests under `tests/ports/<name>/` and says honestly what was proved: **tested** on hardware
  (as of a revision, on a named part and date), **builds**, or **host-simulated** (`docs/HARDWARE-MATRIX.md`).

## Reporting a defect

Open an issue with the smallest input that shows it (an LDF and configuration, a bus trace, or a bench scenario) and what you
expected. A defect is closed when its reproducer in `tests/review/` passes and the test suite still does.
