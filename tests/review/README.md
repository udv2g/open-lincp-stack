<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/: reproducers for the defect register

One reproducer per row of [`docs/reviews/DEFECTS.md`](../../docs/reviews/DEFECTS.md), and the harnesses that found the defects: property tests, fuzzers, mutation testing of the bench and of the
port's host tests, static checks, an independent reference model (`oracle.py`). The agents' tables, with locations and minimised inputs, are in `docs/reviews/parts/`.

**None of this is part of the regular suite.** `python3 -I -m unittest discover -s tests` does not collect it (there is no `test_*.py` at the top level of this directory and no package) and
`tools/ci/run_all.sh` does not run it.

## Running the reproducers

```sh
python3 -I tests/review/run_repros.py                      # every reproducer, one row each, then a count
python3 -I tests/review/run_repros.py RV-C1-08 RV-D1-01    # some of them
python3 -I tests/review/run_repros.py --strict             # exit 1 while a defect is still present (for a fix branch)
python3 -I tests/review/run_repros.py --jobs 6             # more in parallel (default 3)
python3 -I tests/review/run_repros.py --selftest           # check the classification below with throw-away reproducers
sh tests/review/run.sh [...]                               # the same
```

`repro_<ID>.py` is standard-library Python, run with `python3 -I` from the repository root. It prints what it saw, never modifies the repository (temporary files only, cleaned up), and exits

| exit | meaning | row |
|---|---|---|
| 1 | the defect is present | PRESENT |
| 0 | the defect is fixed | FIXED |
| 2 or 3 | it cannot run here: a tool or an input it needs is missing, and the output says which | SKIP |
| anything else, a time-out, or an uncaught Python exception (a traceback ends the process with status 1 too) | the reproducer itself failed | ERROR |

An ERROR is never counted as PRESENT, and a SKIP is neither fixed nor present. The runner exits 0 unless `--strict` is given and a defect is present (then 1) or a reproducer ended in ERROR (then 2).
The port's mutation reproducers take one to two minutes each; the others take seconds.

## What a reproducer may need

Everything needed is in the repository except these, all optional:

| Needs | Used by | Without it |
|---|---|---|
| `clang`; a GNU `gcc` (Apple's `gcc` is clang) | RV-C2-09; RV-C2-10 | SKIP |
| `LINTOOLS_APP_DIR`: a directory with real-world LDFs (`*.ldf`) and generator configurations (`lingen/*.toml`) | the harnesses `c1/real_ldfs.py` and `c2/*` use it as an extra corpus | `c1/real_ldfs.py` prints SKIP (exit 3); the `c2/` harnesses use the fixtures only |
| `LINTOOLS_S08PA_MAP`: a linker map of an S08PA build; `LINTOOLS_S08PA_RM`, `LINTOOLS_S08PA16_RM`: the MC9S08PA60 and MC9S08PA16 reference manuals as PDF (with `pdftotext`) | RV-L-06; RV-L-17 | the verdict is taken from the specification text alone; the missing evidence is named in the output |
| the PDFs of LIN 2.2A and SAE J3068 (as arguments), `pdftotext` | `b/lin_pid_table_check.py`, `b/appendix_d_compare.py` | these two are harnesses, not reproducers; run them by hand |

## Layout

| Prefix | Area | Harnesses |
|---|---|---|
| `RV-A-` | build and patch evidence | none |
| `RV-B-` | the specification against the standards, internal consistency, the V-19 table | `b/` |
| `RV-C1-` | generator semantics: property test against an independent model, validator matrix, real LDFs | `c1/` |
| `RV-C2-` | generator robustness: fuzzing, output audit, 16-bit `int`, hygiene, coverage | `c2/` |
| `RV-D1-` | audit of the open core, patches, gcov coverage | `d1/` |
| `RV-D2-` | mutation testing of the bench, stress and soak | `d2/` |
| `RV-F-` | the S12X/XGATE port: host claims against the reference manual, mutation testing of the port's host tests, static checks | `port/`, `port/f2/` |
| `RV-L-` | the lite core specification (`spec/lite-core.md`): most reproducers check for the sentence that would close the row | `lite/` |
| `RV-R10-` | the generator's const lists under stricter compiler flags | `r10/` |
| `RV-LPCM-` | the LPC55 FLEXCOMM port: its 46 mutations with controls, seeded operator mutants and the raw kill rate against the floor | `lpc55-mutations/` |
| `RV-MCR-` | the S08PA and S12 SCI lite mutation catalogues re-measured: the seeded draws, the survivors and the discarded mutants judged by running, the lite build's clock | `grade-steps/` |
| `RV-GCR-` | the S12 SCI lite build against the port contract and its definition of done: the status check's gap reason | `g96-checklist/` |
| `RV-LC-` | the lite core's review: the lite core run against the open core, mutation of the lite core and its bench (`repro_RV-LC-NN.py`) | `lite/` |
| `RV-PC-` | the shared engine and HAL of `ports/common/` against the port contract | `ports-common/` |
| `RV-PC2-` | the second review of `ports/common/`: the part-header rule and the one-SCI token sweep | `ports-common-2/` |
| `RV-S08-` | the S08PA SCI port: host claims and the contract sweep | `s08pa-sci/` |
| `RV-G96-` | the S12 SCI lite build on the MC9S12G96 | `s12-sci-lite/` |
| `RV-HRR-` | the 14-bit break and the masked wake-up pulse of the S12 SCI lite build, and the S08PA checklist | `s12-sci-break14/` |
| `RV_XE_` | the second such review: what a run's record and logs show against the pages that cite them (the record index, a cycle count, the runs on a part, lab names, a source comment) | `export-delta/` |
| `RV_XD_` | the public tree against its previous published version: reference numbers of unpublished documents, checkable claims, line anchors, cited records, private wording | `export-delta/` |
| `RV-T1R-` | the review of the Tier 1 fixes: the LPC55 tick catch-up, the idle-window scenarios on a ring build, the G96 bus clock, the bench driver model, the lite core's mask, LR152. Rows `RV-T1R-01` to `-04` are open: the four tests of its `test_findings.py` fail on this tree | `tier1-fixes/` |
| `RV-PK1-` | port contract version 1 and its checks. Rows `RV-PK1-01` to `-04` are fixed: the five tests of its `test_findings.py` pass on this tree | `port-contract-v1/` |

The families from `RV-LPCM-` down have no rows in `docs/reviews/DEFECTS.md`: each one's rows are the tests of its directory's `test_findings.py`, whose docstrings state the
expected and the actual behaviour, with two exceptions: `RV-LPCM-01` (the kill rate against the floor) is checked by `lpc55-mutations/run_mutants.py floor`, and the `RV-LC-` rows are the
`repro_RV-LC-NN.py` files at the top of this directory. The reviews' own records are not published. `lpc55-sdk/` checks the LPC55 port's target build against a stand-in header written in the SDK's form, without the SDK.

Every harness directory has a `README.md` saying how to re-run it and how long it takes. `oracle.py` is an independent reference for PID, both checksums, exact slot arithmetic (`fractions`),
signal packing and the J3068 schedule rules, written from `spec/model.md` and the LIN rules; `python3 -I tests/review/oracle.py` checks it against every test vector printed in the specification, and
the property tests of `c1/` use it. `patch0008_mutants.py` runs mutants of the patched core (`lin.c`) on a tree that carries patch 0008; `d2/idle_cut.c` and `d2/rx_events.c` are the scenarios behind RV-B-14 and RV-B-15.

## Keeping the table honest

A reproducer must read PRESENT only for a real defect. After a change to the generator, the core, the patches, the bench or the ports, run the whole set. If a row reads PRESENT or ERROR, first ask whether
its *input* is still valid (a stricter parser, a renamed symbol, a moved line that a mutant targets) before asking whether the defect is back. `python3 -I tests/review/d2/mutate.py check` lists the mutants whose
text no longer applies; `python3 -I tests/review/d1/run_d1.py` must report 0 unexpected. `python3 -I tests/review/d2/check_last_event.py` must report 0 helpers without the idle-byte term, `python3 -I tests/review/check_commented_param.py` must report 0 parameters named only in a comment (the flags that `+ list(extra)` swallowed in a comment, RV-F-30), and a short `d2/soak.py` run must report 0 violations on the unmutated tree. When a defect is fixed, the reproducer stays and reads FIXED; the status column of the register is the output of
the runner.

To add a reproducer: name it `repro_<ID>.py`, give it a docstring that states the expected behaviour and the actual one, make it exit 1 while the defect is present and 0 when it is fixed (use 3 and a
message when an input is missing), and add the row to the register.

## Conventions

* Standard library only; Python 3.11 or later; gcc and clang where a harness compiles C. No third-party code.
* Nothing writes into the repository tree: harnesses take `--work DIR` or use a temporary directory (`TMPDIR` is honoured).
