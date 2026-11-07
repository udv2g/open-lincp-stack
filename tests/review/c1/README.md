<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/c1: semantic correctness of the generator

Everything here is stdlib Python 3.11+ and is run from the repository root with `python3 -I`. Nothing writes inside the repository (temporary
directories only) and nothing here is collected by `unittest discover -s tests` or by `tools/ci/run_all.sh`.
The oracle is `tests/review/oracle.py` (the independent reference arithmetic) plus the model in `oracle_gen.py`, written from `spec/` and the public rules;
none of it imports `lingen` or reads `tests/refmodel.py`.

| File | What it is | Time |
|---|---|---|
| `prop_generator.py` | seeded property test: random valid clusters and configurations, LDF/TOML text rendered by the harness itself, generator output compared field by field with the oracle (frames.json, lin_cfg.h, lin_cfg.c tables and initial buffer, lin_app_names.h handles/flags), plus invalid variants that must be refused, plus (every Nth case) a C program driving the generated accessors | 5,100 cases, about 3,300 invalid variants and about 770 compiled programs: 3 minutes on 9 jobs |
| `rmodel.py` | the random model, the LDF and TOML renderers | |
| `oracle_gen.py` | the expectation (`expect(case, "spec")` is spec revision 3, `"legacy"` is the older one-time-base rule) | |
| `cacc.py` | builds and runs the C accessor test (clang or gcc, `-std=c99 -O1 -Wall -Wextra`, ASan+UBSan on one case in four) | |
| `exhaustive_layouts.py` | every scalar layout: frame sizes 1..8, widths 1..16, every offset (3,676 layouts, 62 LDFs), five values each through the write macros of the commander interface and random bytes read through the macros of the responder interface; whole buffer compared after every step | 2 minutes |
| `validator_matrix.py` | part 2: 208 rows, V-01 .. V-23 and the nine canonical `unsupported` strings, each with the marker that fixes the expected `file:line` | 5 s |
| `real_ldfs.py` | part 3: the generator over real-world `J3068*.ldf` files (read-only; the directory is `LINTOOLS_APP_DIR`, optional, or the first argument; prints SKIP without it) with 11 configurations each | 5 s |
| `mutate_generator.py` | how many deliberate bugs in a scratch copy of `src/lingen` does `prop_generator.py` catch | 43 mutants, about 15 minutes with three processes |

```
python3 -I tests/review/c1/prop_generator.py --seeds 101,102,103 --cases 1700 --c-every 6 --strict-r35     # the headline run
python3 -I tests/review/c1/prop_generator.py --seeds 1 --cases 300 --c-every 0                              # a 3 second smoke run
python3 -I tests/review/c1/exhaustive_layouts.py                                                            # all 3,676 layouts
python3 -I tests/review/c1/validator_matrix.py --md /tmp/matrix.md --json /tmp/matrix.json
python3 -I tests/review/c1/real_ldfs.py
python3 -I tests/review/c1/mutate_generator.py --cases 400 --c-every 3                                      # kill rate of the harness
```

`--strict-r35` makes a generator that still follows the older rule (slot count from the actual instead of the declared time base) a failure; without it
such cases are reported as `KNOWN_STATE`. `C1_LINGEN_SRC=<dir containing lingen/>` runs every script against another copy of the generator (used by the
mutation run). A failing case is kept under `--keep DIR` (the LDF, the TOML and the output); the seed `S:N` of a failure reproduces it with
`rmodel.make_case("S", N)`.

The reproducers of the defects are `tests/review/repro_RV-C1-NN.py` (each exits non-zero while its defect is present).
