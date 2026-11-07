# tests/review/lite/: the lite core: helpers, reproducers' library, and the readiness harnesses

Helpers and harnesses for the review of the lite core specification (`spec/lite-core.md`). Standard library only; nothing writes into the repository.

| File | What | Run |
|---|---|---|
| `lc.py` | helpers of `../repro_RV-L-*.py` (read the spec, find a section, exit 1 while findings remain) | imported |
| `diffcmp.py`, `selftest_diffcmp.py` | the comparison rules for the open-core against lite differential run (log format in the docstring) and its 13-case self-test | `python3 -I tests/review/lite/selftest_diffcmp.py` (instant) |
| `trace_gen.py` | seeded random stimulus traces (schedule switches, writes, faults, pulses, silences) | `python3 -I tests/review/lite/trace_gen.py SEED [N]` |
| `hcs08_audit.py` | heuristic list of lines that matter on an 8-bit CPU (32-bit, variable shifts, mul/div, library calls, promotions, argument counts) | `python3 -I tests/review/lite/hcs08_audit.py --per-byte lite_event` |

`../r10/const_strict_flags.py` checks the generated const lists (LP-11.12) under stricter flags. The executors that replay a trace on the two cores are not in this directory (they need `lite_seam.h`).
