<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/d1: audit of the open core (core against the profile, the patches, coverage)

Report: `docs/reviews/parts/d1-report.md`. Defect reproducers: `tests/review/repro_RV-D1-01.py` .. `repro_RV-D1-12.py` (each exits 1 while its defect is
present, 0 when fixed, 2 if the harness could not run).

## What is here

| File | What |
|---|---|
| `d1lib.py` | build helper: generated configuration + a throw-away copy of the vendored core (with or without `patches/`) + `tests/bench/vbus.c` + a scenario C file; `LINTOOLS_PAIR_SNAPSHOT=DIR` builds against a copy of the repository instead of the working tree; `LINTOOLS_PAIR_SCRATCH=DIR` chooses where builds go |
| `d1_pair.c` | 33 scenarios (about 60 runs with parameters) on the bench pair (commander LI0, responder LI1): the core audit (flag and data order, slot countdown, go-to-sleep variants, schedule switching, idle supervision exactness, injected driver events, wake-up and sleep corner cases, status word) and the patch checks |
| `d1_rev.c` | the pair with the roles reversed (responder LI0, commander LI1): the `session` scenario, sleep and wake, the ten-minute park (patch decides by interface role), responder idle sleep |
| `d1_fw.c`, `fixtures/bus_1083.ldf` | a real application's calling pattern (a state machine that tests a frame flag and reads the signals, then `l_sch_tick`, in one 1.083 ms timer interrupt) against the commander; counts frames consumed with the previous frame's data |
| `run_d1.py` | builds and runs everything, prints a table; the exit status is 0 when every scenario behaved as flagged |
| `coverage.py` | gcov line and branch coverage of the core and the generated configuration under the repository's benches and these scenarios (needs a real gcc and gcov: `--cc gcc-15 --gcov gcov-15`, Apple's `gcc` is clang) |

A scenario flagged `xfail` in its C file is a strict expected failure: it exits non-zero and prints `REASON: ...` while the gap exists. Every other
scenario passes; those document behaviour the review found to be fine, or characterise the core.

## How to re-run, and how long

```
python3 -I tests/review/d1/run_d1.py            # about 2 minutes (the ten-minute park is 60-90 s of it); --fast: about 1 minute
python3 -I tests/review/d1/coverage.py --cc gcc-15 --gcov gcov-15 --d1 --annotate --scratch /some/scratch --out cov.md   # about 6 minutes
for f in tests/review/repro_RV-D1-*.py; do python3 -I $f > /dev/null; echo "$f $?"; done                                  # about 1 minute
```

Nothing is written into the repository; builds go to `LINTOOLS_PAIR_SCRATCH` (default: the system temporary directory) and are removed.

## Notes

* The scenarios here build against either version of `tests/bench/vbus.c` (with or without the first-header-after-wake switch and the wake pulse model); the ones whose output
  depends on the model say so in their comments (`second_gts_to_sleeping_node` prints the setting).
  The report's numbers come from a frozen copy (time and `git log -1` recorded there).
* Do not derive expected values from `tests/refmodel.py`: where a scenario needs the expected wire bytes it uses `tests/bench_scenario.py` through the
  repository's `bench_common.h` (as the existing benches do); everything specific to this audit (slot counts, idle instants, sequences) is computed in the C files
  from the profile and the LDF.
