<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Mutation testing of the LPC55 FLEXCOMM port's host tests (`RV-LPCM-`)

Can the host suite of `ports/lpc55-flexcomm/` fail? Two questions, both answered on copies (nothing in the repository is changed):

1. **The port's own mutations** (`tests/ports/lpc55-flexcomm/fc_port_mutations.py`): each applied to a copy, the program it names built by the suite's own `fc_build.build()`
   (with the entry's `port_defines`, if it has them),
   its named runs run on it (killed: a non-zero exit or `SIM VIOLATION`), and the same runs on an unmutated copy built the same way (the control, which must pass).
2. **Seeded mutants** (`mutants.py`): 54 one-place edits placed by hand on behaviours the catalogue has no mutation for (receive errors, break and sync, switching off and on,
   the interrupt priority, the clock and time constants, the tick and the drain), and 30 operator mutants drawn with a fixed seed from the operator sites of
   `linp_hal_flexcomm.c` and `linp_isr_flexcomm.c` that the default host build compiles. Each is judged by tier 1 (every scenario of the port's own program and of
   `bench_pair`, both first-header modes) and, if it survives, tier 2 (`fc_port_own.py` and `fc_port_tests.py` in full, through `suite_on_copy.py`). The kill rate is
   compared with a floor of 85 %; a kill the suite makes only outside the port's contract (`NOT_A_KILL` in `run_mutants.py`) is not counted.

The build for the target (`fc_port_target.py`) needs `arm-none-eabi-gcc` and is not part of either tier.

| file | what |
|---|---|
| `run_mutants.py` | `check`, `catalogue`, `seeded`, `control`, `report`, `floor` (exit 1 while the kill rate, without `NOT_A_KILL`, is below 85 %) |
| `mutants.py` | the seeded catalogue (family S) and the seed and size of the random family (R) |
| `suite_on_copy.py` | the port's host suites against a copy of the port and of the models (`--only=module.Class` for one class) |
| `test_findings.py` | one test per row `RV-LPCM-02` to `-08`: fails while the row's mutants survive, or (rows -07 and -08) while the behaviour it checks is present; row -01 (the kill rate against the floor) is checked by `run_mutants.py floor` |

```sh
python3 -I tests/review/lpc55-mutations/run_mutants.py check                         # seconds
python3 -I tests/review/lpc55-mutations/run_mutants.py catalogue --jobs 4             # about a minute
python3 -I tests/review/lpc55-mutations/run_mutants.py seeded --jobs 6 --out S.json   # about an hour (a survivor takes ten minutes of tier 2)
python3 -I tests/review/lpc55-mutations/run_mutants.py floor S.json
python3 -I -m unittest discover -s tests/review/lpc55-mutations -p test_findings.py   # a few minutes; LPCM_FULL=1 adds tier 2
```

Copies and builds go to `--work` (default `$TMPDIR/lin-lpcm-work`).
