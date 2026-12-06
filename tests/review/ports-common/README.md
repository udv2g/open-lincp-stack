<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Review of the shared port skeleton (`ports/common`) and the port contract at version 0

* `test_findings.py`: one reproducer per finding (RV-PC-01 to RV-PC-12); a test fails while its defect is present.
  `python3 -I -m unittest discover -s tests/review/ports-common -p test_findings.py -v`
* `check_port_sweep.py`: one deliberately broken copy per rule of `docs/PORT-CONTRACT.md` (an existing port, or the probe below) and whether the check the contract
  names fails it. A list, exit 0.
* `defaults_resolve.py BASE [TIP]`: the shared sources of TIP with only the switches of `ports/common` resolved to their defaults, compared with BASE (C code token
  for token; directives listed). Exit 0 when the code is unchanged.
* `s08shape/`: a port shaped like the S08PA design (direct-call responder on one interface, no bit-error flag, a break window), written with only the names the
  contract lists; it compiles and links with the shared engine, the lite adapter and the shared data.
* `c/dc_repro.c`: the direct-call scenarios of the findings, on the harness of `tests/ports/common/c/dc_engine.c`.

Scratch copies and builds go under `build/` of the checkout; the tree is never edited.
