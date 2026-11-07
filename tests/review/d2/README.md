<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/d2: can the bench fail? (mutation testing) and stress / invariants (soak)

Mutation testing of the bench and the stress soak. Report: `docs/reviews/parts/d2-report.md`. Everything here is stdlib Python and C99; nothing writes into the
repository (work happens in a scratch directory, `--work DIR`; `TMPDIR` is honoured). Run from the repository root with `python3 -I`.

| File | What |
|---|---|
| `mutate.py` | Mutation testing of the host bench. Builds each mutant in its own scratch directory with `tests/test_bench.py` `build()` itself (only `core_copy`, `generate_into` and `BENCH` are redirected for the build), runs every scenario of `bench_pair`, `bench_dualcmd`, `bench_dualresp` under both first-header modes, the timer-phase sweep (the suite's grids), the wake-pulse sweep and the stock-core control, and compares with the unmutated build. KILLED / SURVIVED / DISCARDED (does not compile or draws a warning in our files) / EQUIV_OBJ (object files identical to the unmutated build). Survivors get a second pass with ASan+UBSan. Resumable (`results.jsonl` in the work directory), seeded (`--random N --seed S` adds mechanical operator and constant mutants of the four core files). |
| `mutants.py` | The hand-chosen catalogue: 66 mutants of the core (family a), 46 of the generated tables (b), 39 of the driver model `vbus.c`/`vbus.h` (c). Each has a one-line description and a prediction written before the run. |
| `reach.py` | gcov line coverage of the core under the bench (tells a survivor whose line is never run from one that is run but not observed). |
| `kill_d2.c`, `kill.py` | Bench scenarios (same conventions as `tests/bench/bench_pair.c`) that kill the survivors that matter: each passes on the unmutated build and fails on its mutant. `kill.py` builds and shows both. One further scenario is a strict expected failure that demonstrates RV-D2-12. |
| `soak.c`, `soak.py` | The long soak with random faults and per-tick invariants, linked against the unmodified `tests/bench/vbus.c` and the generated tables of the three bench configurations. `soak.c` takes the hardware instance numbers from the generated configuration (the bench fixtures put LI0 on instance 2, so a node's index is not its instance; the oracle's fault records name listeners by instance). `soak.py` builds (plain or `--san`), runs many seeds in parallel and aggregates. `soak.py --mutant ID` builds the core with a mutant of `mutants.py`: is the soak able to see what the bench missed? |
| `check_last_event.py` | Guard (`--selftest` checks it): every C helper that takes the maximum of `last_ns[kind]` of the bench driver model must also read `idle_byte_last_ns` (since RV-B-15 a byte that reaches an idle node is a `LIN_NO_EVENT` callback counted apart, so the per-kind arrays miss it). It flags the pre-fix helpers of `tests/review/d1/d1_pair.c` and `soak.c` and nothing on the tree. |
| `repro_lib.py` | Helper of `tests/review/repro_RV-D2-NN.py`. |

## How to re-run (Apple M-series, 8 performance cores; times are wall clock with 6 parallel jobs)

```
python3 -I tests/review/d2/mutate.py check                                   # every catalogue entry applies (seconds)
python3 -I tests/review/d2/mutate.py baseline --work DIR                     # unmutated baseline, plain and sanitized (1.5 min)
python3 -I tests/review/d2/mutate.py run --jobs 6 --random 60 --work DIR     # all 151 hand-chosen + 60 seeded mutants, then the sanitizer pass (about 35 min)
python3 -I tests/review/d2/mutate.py run --family a --jobs 6 --work DIR      # one family (a: about 15 min, b: 8 min, c: 7 min)
python3 -I tests/review/d2/reach.py --work DIR --out DIR/reach.json          # gcov of the core under the bench (1 min)
python3 -I tests/review/d2/mutate.py report --work DIR --cov DIR/reach.json  # kill-rate tables, survivors, kill matrix
python3 -I tests/review/d2/kill.py                                           # the scenarios that close the gaps: pass unmutated, fail mutated (1 min)

python3 -I tests/review/d2/soak.py --ticks 1000000 --seeds 12 --work DIR     # 10^6 ticks per configuration, 3 configurations (3 min); 3.3x10^6 ticks per configuration = 10^7 in all: 10 min
python3 -I tests/review/d2/soak.py --san --ticks 300000 --seeds 6 --work DIR # the same under -fsanitize=address,undefined (5 min)
python3 -I tests/review/d2/soak.py --indep --configs dualcmd,dualresp --ticks 600000 --seeds 12 --work DIR   # independence of the two buses (LP-9.2), 3 episodes per episode
python3 -I tests/review/d2/soak.py --mutant A12 --ticks 600000 --seeds 6 --work DIR   # does the soak see mutant A12?
./BUILD/bench --seed 104 --ticks 200000 --trace 72380 72420   # one run, per-tick trace of both nodes (any of soak.py's binaries under DIR)
```

`tests/review/repro_RV-D2-01..11.py` are the test-gap reproducers (each applies its mutant(s) to a throw-away build and runs the repository's own
scenarios; exit 1 while the mutant survives, under 15 s); `repro_RV-D2-12.py` is the one core defect.

Freezing: results in the report name the version of the bench they were
obtained on; to be independent of concurrent edits copy `src tests upstream patches tools spec` to a scratch directory (`rsync -a`) and run these scripts from
the copy: all paths are relative to the script's own location.
