<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Review of the Tier 1 fixes (`RV-T1R-`)

Reproducers for the review of the Tier 1 wrap-up fixes (the LPC55 tick catch-up, the idle-window scenarios on a ring build, the G96 bus clock, the
bench driver model's sync and PID, the lite core's mask, LR152). Nothing here changes the repository: every script builds a copy. "TREE" is a copy
of the repository at a commit, for example `git archive BASE | tar -x -C build/base` (`build/` is ignored); BASE and TIP are the commits before and after the fixes in the maintainers' development history, which is not published: neither is a commit of this repository.

| file | what |
|---|---|
| `test_findings.py` | one test per row `RV-T1R-01` to `-04`; each fails while its defect is present |
| `repro_tick.py [REV]` | the LPC55 tick catch-up: the fix's two scenarios with `linp_hal_flexcomm.c` from REV (fail at BASE, pass at TIP), and TR-01 (RV-T1R-01: are the skipped periods counted as merged?) |
| `repro_idle_window.py TREE {lpc55\|lite} [--exact]` | the three idle-window scenarios on the LPC55 ring build or the lite core; `--exact` restores the exact last-event check (RV-T1R-02) |
| `repro_g96_clock.py TREE` | a G96 build, full and lite, without `LINP_BUS_HZ` stops with the message that it has no default; an XET256 build gets 48 MHz |
| `mask_c2705.c` | the lite core's mask rewrite (`(l_u8)~K` to `(l_u8)(0xFFU ^ K)`) gives the same byte for every input, with a 16-bit and a 32-bit int |
| `repro_lr152.py TREE` | the lite mutant LR152 against TREE's `core_unit.c`, plain and sanitized |
| `repro_lone_break.py` | RV-T1R-03: another node's break with no sync and no PID (RV-LC-37's title) against only the sync lost (its reproducer) |
| `repro_brk_char_count.py` | RV-T1R-04: the LPC55 seeded survivor R15 against the suite's check of `brk_char` and against an upper bound |

```sh
python3 -I -m unittest discover -s tests/review/tier1-fixes -p test_findings.py
python3 -I tests/review/tier1-fixes/repro_tick.py BASE; python3 -I tests/review/tier1-fixes/repro_tick.py TIP
cc -std=c99 -Wall -Wextra -Ilite/include tests/review/tier1-fixes/mask_c2705.c -o build/mask && build/mask
```
