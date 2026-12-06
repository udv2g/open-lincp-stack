<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/c2: robustness, output quality and code quality of `src/lingen`

Harnesses for the generator's robustness (report: `docs/reviews/parts/c2-report.md`; reproducers: `tests/review/repro_RV-C2-NN.py`).
Standard library only; run with `python3 -I`; scratch output goes to `--work DIR` (default `$C2_WORK` or the system temp directory; never the
repository). The command line under test is `PYTHONPATH=src python3 -m lingen --ldf F --config C --out DIR`
(`-I` would ignore `PYTHONPATH`, so `python3 -I -m lingen` cannot find the package; the harnesses use `-m lingen` without `-I` for the child).
`C2_SRC=/path/to/src` points every harness at a frozen copy of `src/`; running a harness from a
frozen copy of the whole repository (`tests/review/c2/` inside it) does the same for the fixtures, stubs and core.

| File | What it does | Typical run time |
|---|---|---|
| `c2common.py`, `fuzzdriver.py` | helpers: run the CLI, classify (traceback, timeout, exit status, `file:line`, output written on error, non-determinism, C text rules, `clang -fsyntax-only`), de-duplicate failures by signature, delta-debug one input per signature | |
| `fuzz_ldf.py` | grammar-aware LDF fuzzer (tokens dropped, duplicated, swapped; every number x ~60 forms x units; comments, line ends, BOM, NUL, invalid UTF-8, non-ASCII, huge numbers, nesting, scale cases up to 1 MB / 100k signals / 100k-character names) over `bus.ldf` and, when `LINTOOLS_APP_DIR` is set, the `*.ldf` files there | 22,000 cases and 12 large ones: 3 min with 5 jobs |
| `fuzz_cfg.py` | TOML fuzzer: every key of `spec/config.md` x 160 typed values (also on both interfaces at once for the keys V-14 ties together), deletions, structural and textual mutations; every accepted case is compiled | 9,150 cases: 1 min with 5 jobs |
| `compile_matrix.py` | output audit: 22 configurations (more when `LINTOOLS_APP_DIR` brings configurations) x gcc 15 / clang x -O0 -O2 -Os x sanitizers, `-std=c90 -pedantic -Wall -Wextra -Wconversion -Wshadow -Werror` on the generated files only (core headers as `-isystem`), core counted separately, link and run of an accessor exerciser | 1.5 min with 5 jobs |
| `int16_audit.py` | 16-bit `int` audit: `clang --target=msp430-none-elf -fsyntax-only` over every configuration, and an interpreter of the emitted helper functions and read macros with C90 rules for a 16-bit int / 32-bit long (with 8 mutants of the helper text as self-test) | 15 s |
| `hygiene.py` | determinism (hash seed, locale, TZ, cwd, relative and symlinked paths, leaks of paths / user / host / time), output-directory states, half-written output, races, CLI usage, static scan for syntax newer than Python 3.11 | 1 min |
| `coverage_run.py` | line and branch coverage of `src/lingen` under `python3 -I -m unittest discover -s tests` with `sys.monitoring` (children `python -m lingen` included); does not modify the repository | 6 min |
| `test_c2_gaps.py` | 23 tests for branches the suite never reaches; they pass today | 0.1 s |

Run times, except that of `coverage_run.py`, were measured with the repository's fixtures only (no `LINTOOLS_APP_DIR`) on a machine with 10 cores.

Re-run everything (from the repository root, with a scratch directory `W`):

```sh
W=/some/scratch/dir
python3 -I tests/review/c2/fuzz_ldf.py --count 22000 --seed 20261017 --jobs 5 --big 12 --work $W/ldf
C2_AVOID_UDIGITS=1 python3 -I tests/review/c2/fuzz_ldf.py --count 24000 --first 8893 --seed B20261017 --jobs 5 --big 0 --work $W/ldfB
python3 -I tests/review/c2/fuzz_cfg.py --random 4000 --seed 20261017 --jobs 5 --compile-every 1 --work $W/cfg
python3 -I tests/review/c2/compile_matrix.py --work $W/matrix --jobs 5
python3 -I tests/review/c2/int16_audit.py --work $W/int16
python3 -I tests/review/c2/hygiene.py --work $W/hyg
python3 -I tests/review/c2/coverage_run.py --out $W/cov            # runs the whole suite once, slow tests included
python3 -I -m unittest discover -s tests/review/c2 -p test_c2_gaps.py
sh tests/review/run.sh                                            # the reproducers
```

Notes on method.

* `fuzz_*.py --mode inproc` (default) calls `lingen.__main__.main(argv)` in a worker process, which is the body of the command line (same exception
  handling), with a SIGALRM for the 20 s limit; every failing case (up to 25 per failure signature) and every 11th case is repeated through the real
  subprocess command line and the two must agree (they did in every case). `--mode cli` runs every case as a subprocess (about 100 times slower).
  Cases are a function of `(--seed, index)`; `--replay INDEX --work DIR` rebuilds the files of one case. Index numbering depends on the harness
  version (the sweeps are sized by the number forms); the harness used for the numbers in the report is the one named there.
* `C2_AVOID_UDIGITS=1` removes the non-ASCII decimal digits from the generators: one lexer crash (RV-C2-01) is hit by about 4 % of the cases and
  would otherwise mask what lies behind it.
* A timeout seen in a parallel run is repeated alone before it is reported.
* `LINTOOLS_APP_DIR` (optional): a directory of real-world LDFs (`*.ldf`) and generator configurations (`lingen/*.toml`); this repository ships neither. `fuzz_ldf.py` adds every `*.ldf` in it to its corpus; `fuzz_cfg.py`, `compile_matrix.py`, `int16_audit.py` and `hygiene.py` pair the `lingen/*.toml` files with the first LDF whose name ends in `LI0.ldf` (the race check of `hygiene.py` takes the first configuration only). Without the directory, or without such files, the harnesses use the repository's fixtures only.
* The interpreter of `int16_audit.py` is a model of C90 integer rules written for this review; its self-test shows it flags 7 of 8 mutants of the
  helper text (the eighth is an equivalent mutant). It establishes nothing about code generation, only about the arithmetic of the emitted source.
