# Third-party material

This repository contains one third-party source tree, and nothing else that was written by someone else.

## NXP `mcux-lin_stack` (vendored, unchanged)

| | |
|---|---|
| Where | `upstream/mcux-lin_stack/` |
| Origin | https://github.com/nxp-mcuxpresso/mcux-lin_stack, branch `mcux_main` |
| Commit | `458e0042f13fe9942c9e361a7bd99ce269e3b1ef` (2025-05-29) |
| Licence | BSD-3-Clause; the licence text is `upstream/mcux-lin_stack/LICENSE`; every source file carries an SPDX identifier |
| Copyright | Freescale Semiconductor, Inc. (2015-2016); NXP (2016-2017, 2020, 2024) |
| NXP's own bill of materials | `upstream/mcux-lin_stack/SBOM.spdx.json` (package `mcux-lin_stack`, version `v25.06.00`, licence `BSD-3-Clause`) |

The snapshot is verbatim (`upstream/SHA256SUMS`). Our changes to it are never made in place: they are patches in `patches/`, each
a unified diff against the snapshot, BSD-3-Clause like the file it changes (`patches/README.md`). `upstream/UPSTREAM.md` records how the
snapshot was taken and how to update it. Keep NXP's `LICENSE` with any copy of `upstream/`.

## This repository's own code

Everything outside `upstream/` is under the BSD-3-Clause licence of the root `LICENSE`; source files carry an SPDX identifier.

## Standards

LIN 2.2A, ISO 17987, SAE J3068 and SAE J2602 are cited by clause. Their text, tables and figures are not copied; the facts the code
needs are restated in our own words in `spec/`.

## Tools

The generator (`src/lingen`) and the test tools use the Python 3.11 standard library only. Host tests use a C compiler (gcc or clang),
POSIX `patch`, `git` and `sh`. Nothing else is installed or bundled.
