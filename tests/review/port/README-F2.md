<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# tests/review/port/ : host-claims reproducers for the S12X/XGATE port (this file: README-F2.md)

Reproducers and scenarios that check the S12X/XGATE port's host claims against the reference manual and the port's own documents. **Files of this harness:** this file, `portlib.py` and `port_f.c` (in this directory),
`run_port_repros.py` (a forwarder to `f2/run_f2.py`) and everything in **`f2/`**: `repro_RV-F-A1.py` .. `repro_RV-F-A9.py` and `run_f2.py`. The mutation-testing harness of the port's own tests
(`mutate_port.py`, `mutants.py`, `kill_port.*`, `repro_RV-F3-*.py`, `repro_lib.py`, `fixtures/`) shares the directory: see `README.md`. The report is `docs/reviews/parts/f2-port-host-claims.md`.
Nothing here is collected by `python3 -I -m unittest discover -s tests` (no `test_*.py`) and nothing writes into the repository: builds go into a temporary directory.

```
python3 -I tests/review/port/f2/run_f2.py                  # one row per reproducer: PRESENT / FIXED / ERROR
python3 -I tests/review/port/f2/run_f2.py --strict         # exit 1 while any defect is present
python3 -I tests/review/port/f2/repro_RV-F-A4.py           # one reproducer; prints what it saw
```

Each `f2/repro_RV-F-A<n>.py` exits **1 while the defect is present**, 0 when fixed, 2 when it cannot run here. Standard library only, `python3 -I` from the repository root.
The C scenarios (`port_f.c`: orphan_semantics, get_transmit_status_8, tick_loss_is_silent) are built the way `tests/ports/s12x-xgate/portbuild.py` builds the port's own: the unmodified bench core and generated
tables, the port's real engine, CPU side and seam, over the register-level models in `tests/ports/s12x-xgate/sim/`. `portlib.py` (the shared helper) and `port_f.c` stay in this directory; the scripts in `f2/` add
this directory to their import path.

| ID | severity | what | kind |
|---|---|---|---|
| RV-F-A1 | MAJOR (latent) | nothing makes the shared blocks start at even addresses; a misaligned XGATE word access is an access error | presence check of a guard (heuristic) |
| RV-F-A2 | MINOR | the static single-writer check misses six kinds of violating write | mutation of a copy of the port |
| RV-F-A3 | MINOR | the XGATE C subset check misses seven kinds of construct outside the subset | snippets fed to the checker |
| RV-F-A4 | MINOR | the `orphan` counter counts the response bytes of ignored frames; the soak criterion "all 0" fails on a clean three-node bus | host scenario (C) |
| RV-F-A5 | NIT | `LIN_DRV_GetTransmitStatus` returns 0 remaining during an 8-byte response | host scenario (C) |
| RV-F-A6 | MINOR | the documents say the models implement XGSEM and the interrupt controller's level rule; they do not | presence check on documents and sim.c |
| RV-F-A7 | MINOR | `LIN_DRV_Init` checks `XGMCTL.XGE` only; the CPU leg also needs `XGIE`; the documents never name it | presence check |
| RV-F-A8 | NIT | ring and trace depths must be powers of two; non-powers of two compile | compile of the engine |
| RV-F-A9 | NIT | a late XGATE tick thread loses PIT time-outs silently; the counter called lossless runs slow and no counter says so | host scenario (C) |
