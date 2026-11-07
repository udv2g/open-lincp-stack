# upstream/mcux-lin_stack

Verbatim snapshot of NXP's open-sourced LIN stack, taken with `git archive` (no local edits).

| | |
|---|---|
| origin | https://github.com/nxp-mcuxpresso/mcux-lin_stack |
| branch | `mcux_main` |
| commit | `458e0042f13fe9942c9e361a7bd99ce269e3b1ef` ("MCUX-80358[SBOM] Add SBOM file", 2025-05-29) |
| licence | BSD-3-Clause (`upstream/mcux-lin_stack/LICENSE`; SPDX identifiers in every source file; `SBOM.spdx.json` declares `BSD-3-Clause`, package version `v25.06.00`) |
| version strings | `ChangeLogKSDK.txt`: 2.1.0; `SCR.txt`: 2.0.0; SBOM: v25.06.00 (NXP's own metadata disagrees; treat the commit hash as the identity) |
| other branches seen locally | `release/24.12.00`, `release/24.12.00-pvw2`, `release/25.03.00-pvw2` |

## What it is, and is not

* Protocol core (LIN 2.1, J2602), transport layer, diagnostic services, and a `lin_lld_*` low-level interface
  that `lowlevel/lin.c` implements on top of NXP's SDK `fsl_lin_lpuart` driver (a separate BSD repository,
  **not** in this snapshot).
* It does **not** include: the configuration generator (the stack expects a generated `lin_cfg.h`/`lin_cfg.c`),
  any S12/S08/XGATE/STM32 low-level driver, examples (moved to NXP's example repo), or tests.

## Rules

* Do not edit files here. Changes go in `../patches/` as unified diffs relative to the snapshot root (see `../patches/README.md`), or in `ports/` / `src/`. `SHA256SUMS` (this directory) lists every file of the snapshot and `tests/test_patches.py` fails if one changes.
* To update: re-run `git archive` from a fresh clone at the new commit, replace the directory wholesale,
  and update the table above in the same commit.
