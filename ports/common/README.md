<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# ports/common: the shared port skeleton

The byte engine, its two adapters and the shared blocks that every port compiles, with the switches a new port selects its form by. The contract a port is written
against is [`../../docs/PORT-CONTRACT.md`](../../docs/PORT-CONTRACT.md); the design and its reasons are [`DESIGN.md`](DESIGN.md).

**Status: built.** It runs on parts inside the four ports (their records); it has no record of its own. The four ports compile from this tree; the three that existed before it (`s12x-xgate`, `s12-sci`, `lpc55-flexcomm`) compile each of their
builds to the same tokens as before the tree existed (the eleven LPC55 target images are byte-identical, `DESIGN.md` section 12). The direct-call form and the lite adapter run on the host against the S12 SCI register model
with every lite bench scenario; the S08PA port (`../s08pa-sci/`), the first to use them, has run once on a part in a bench image
(its record: [`tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/`](../../tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md)), not yet in a field build.

```
engine/include/   linp_config.h    build-time configuration and the switches, with their defaults and the combinations refused
                  linp_shared.h    the engine's block (ring build) and the vocabulary (events, commands, modes)
                  linp_inst_dc.h   the engine's block in direct-call mode
                  linp_engine.h    the engine's entry points
                  linp_proto.h     PID parity and checksum, shared by the engine and the seam
                  linp_diag.h      the open-core adapter's diagnostics
engine/src/       linp_engine.c    the byte engine
                  linp_cpu.c       the open core's LIN_DRV_* adapter (ring build only)
                  linp_seam.c      LIN_ProcessParity, LIN_MakeChecksumByte, LIN_AutoBaudCapture
                  linp_data.c      the shared blocks
                  linp_adapt_lite.c  the lite core's seam (direct-call build only)
hal/              linp_sci_v5.h    the S12SCIV5 register sequences (the XGATE and S12 SCI ports)
```

## How a port uses it

* Its wrappers (`ports/<mcu>/src/linp_*_<mcu>.c`) include the port's configuration header, `linp_config.h`, `linp_hal.h`, then one shared source by base name.
* Its include path is its own `include/`, `engine/include`, `hal/` if it uses the S12SCIV5 sequences, and `engine/src` for the wrappers; never another port's directory.
* An open-core port compiles `linp_engine.c`, `linp_cpu.c`, `linp_seam.c` and `linp_data.c` through its wrappers. A lite-core port sets `LINP_DIRECT_CALL 1`
  (and usually `LINP_ROLE_SET LINP_ROLES_RESPONDER`, `LINP_ONE_INSTANCE 1`) and compiles `linp_engine.c`, `linp_adapt_lite.c` and `linp_data.c`.
* Its manifest names the shared files it ships, and `python3 -I tools/check_port.py <mcu>` checks it against the contract.

## Tests

`tests/test_ports_common.py` runs `tests/ports/common/`: the engine in every switch combination against a scripted SCI (`engine_switches.py`, `tests/ports/common/c/dc_engine.c`), the
refused combinations, the lite bench with its responder on the engine (`lite_dc.py`), and every check of `tools/check_port.py` on broken copies
(`port_check_mutants.py`). `tests/ports/common/identity.py --base <rev>` compares every port build's tokens between two revisions (run it on any change to this tree).
