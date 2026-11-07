<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/port/ : review material for the S12X/XGATE port

Two harnesses share this directory:

* **Host claims of the port** (reproducers `f2/repro_RV-F-A*.py`, `port_f.c`, `portlib.py`, `run_port_repros.py`): see `README-F2.md`.
* **Mutation testing of the port's own tests** (everything below). Its reproducers are named `repro_RV-F3-<n>.py`; the host-claims reproducers are `f2/repro_RV-F-A<n>.py`.

# Can the S12X port's host tests fail? (mutation testing)

Report: `docs/reviews/parts/f3-port-mutants.md`. Everything is stdlib Python and C99; nothing writes into the repository (work happens in a scratch directory, `--work DIR`; `TMPDIR` is
honoured). Run from the repository root with `python3 -I`. The port under test is `ports/s12x-xgate/` (the XGATE byte engine `linp_engine.c`, the CPU side `linp_cpu.c`, the seam `linp_seam.c`,
the headers); the tests under test are the host tests of `tests/ports/s12x-xgate/` (`port_tests.py`, `port_own.py`, `port_checks.py`, driven by `tests/test_port_s12x_xgate.py`, about 150 seconds
as one unittest run).

| File | What |
|---|---|
| `mutate_port.py` | The harness. A mutant is one textual replacement in a throw-away COPY of `ports/s12x-xgate/`. The copy is built by the repository's own `tests/ports/s12x-xgate/portbuild.py` `build()` (only its `PORT` variable is pointed at the copy for the duration of one build), once per test class (9 builds: own, pair, dualcmd, dualresp, last, live asserts, no trace, idle 4000, idle 9999) plus the 4 builds of `PortBaudDivisor`; the compiled scenario programs then run one scenario per process, in parallel threads, with the first-header setting both ways, the latency settings of the tests, the tests' own sweep grids, and stop at the first failing job. The static tests of `port_checks.py` (single writer, XGATE subset, strict C90 with gcc and clang, what the engine object refers to, no read-only data) run on the copy as well. Verdicts: KILLED (by a scenario, a static check, or the build gate: a warning in our files under the tests' strict flags), SURVIVED, DISCARDED (compile error), EQUIV_OBJ (identical objects). Survivors get a second pass with the tests' sanitizer flags and a pass over the review scenarios below. Resumable (`results.jsonl`), seeded (`--random N --seed S`). |
| `mutants.py` | The hand-chosen catalogue (100 mutants: 13 protocol/seam, 45 engine, 33 CPU side, 9 headers), each with a one-line description and a prediction written before the mutant was run. |
| `kill_port.c`, `kill_port.py` | Review scenarios for the gaps that matter (same conventions as `tests/ports/s12x-xgate/c/port_bench.c`); each passes on the unmutated port and fails on its mutant. `kill_port.py` builds with the repository's `portbuild.build()`, once unmutated and once per mutant, and runs the scenario (or the static check). |
| `check_hal_constants.py` | Static review check: the macros of `linp_hal.h`, the SCI register bases and the S12X register addresses against a table from the MC9S12XE reference manual (the host models share the macros with the engine, so no host test can see a wrong one). |
| `check_publish_order.py` | Static review check: the order in which the rings are published and released (the host models run a thread to completion, so no host test can see a wrong order inside a thread). |
| `check_glue_wiring.py` | Static review check: `linp_xgate_threads.c` and `linp_isr_s12x.c` (compiled only with `LINP_TARGET_S12X`, so by no host test) wire each channel to its own block, flag and entry point. |
| `real_suite.py` | Runs the repository's real runner `tests/test_port_s12x_xgate.py` (95 tests, about 150 s) against a copy with one mutant: the cross-check of `mutate_port.py` (`real_suite.py none` or `real_suite.py ID`). |
| `fixtures/*_sci2.toml` | The repository's bench configurations with LI0 on SCI2 (`hardware = 2`, the interface no host test of the repository uses). The repository's tests build no configuration that uses SCI2; `mutate_port.py review` builds the repository's own bench programs against these. |
| `repro_lib.py`, `repro_RV-F3-<n>.py` | One reproducer per test gap (18): applies the mutant to a throw-away copy and runs the repository's own tests for the port; **exits 1 while a mutant survives, 0 once something kills it, 2 when the harness cannot run** (a build error or a failure of the UNMUTATED port is exit 2, never a kill). |

## How to re-run (Apple M-series, 10 cores; wall clock)

```
python3 -I tests/review/port/mutate_port.py check                                    # every catalogue entry applies exactly once (seconds)
python3 -I tests/review/port/mutate_port.py baseline --work DIR                      # the unmutated port passes every job (811 jobs, 482 sanitized; about 1.5 min)
python3 -I tests/review/port/mutate_port.py run --jobs 6 --threads 3 --random 12 --seed 20261020 --work DIR     # all hand-chosen + 12 seeded mutants, then the sanitizer pass (about 25 min)
python3 -I tests/review/port/mutate_port.py review --jobs 6 --threads 3 --random 12 --seed 20261020 --work DIR  # the survivors against the review scenarios (about 3 min)
python3 -I tests/review/port/mutate_port.py report --work DIR                        # the tables of the report (markdown)
python3 -I tests/review/port/mutate_port.py one E05 --work DIR                       # one mutant, every job, no stop at the first failure
python3 -I tests/review/port/kill_port.py                                            # the review scenarios: pass unmutated, fail mutated (30 s)
python3 -I tests/review/port/repro_RV-F3-8.py                                        # one reproducer (1 to 4 minutes: it runs every job of the repository's tests per mutant)
```

A single mutant that survives takes about 20 s alone on the 10-core machine for the whole job list (40 to 95 s with six mutants in parallel); a killed one takes 10 to 20 s, most of it the
static tests and the nine builds before the first scenario runs.

## Which jobs the harness runs (and what it does not)

The job lists are rebuilt from the tests' own constants (`port_tests.LATENCIES`, `SCENARIO_ENV`, `EXACT_TIME`, `NOT_ON_A_PORT`, `port_own.WAKE_LENGTHS`) and the sweep grids of the test
methods, which are written into `plan_jobs()` of `mutate_port.py` (a grid that changes in the tests must be changed there: `baseline` fails when a scenario the tests run no longer exists,
not when a grid changes). Not run: the sanitized classes' latency and sweep jobs (the sanitizer pass runs every job of own, pair, dualcmd and dualresp, which is what the Sanitized classes run, in
a sanitized build), `PortBaudDivisor`'s per-test split (the four builds and their expectations are run), and the self-tests of the checkers (`test_the_check_finds_a_violation` and the like: they
test the checkers, not the port).
