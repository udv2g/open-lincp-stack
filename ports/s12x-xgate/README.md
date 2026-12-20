<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12X port with XGATE (MC9S12XE)

The port seam of the open core (`LIN_DRV_*`, `upstream/mcux-lin_stack/include/lin_driver.h`) for the MC9S12XET256 with the **byte engine on the XGATE**: the SCI interrupt of each LIN interface runs an XGATE thread that handles break, sync, PID, the response with read-back, errors, wake-up pulses and sleep, and hands events to the core's callback
through a pair of single-producer rings; the CPU side turns the core's calls into commands. Written from the MC9S12XE reference manual, the bench's contract (`docs/BENCH.md`) and the profile (`spec/lincp-profile.md`).

| document | for |
|---|---|
| `DESIGN.md` | who runs what, the XGATE C subset and what the XGATE compiler accepts, the shared data and the single-writer rule, the hand-off, the tick, the SCI register by register, sleep and wake, instrumentation, memory |
| `INTEGRATION.md` | how an application builds with it, vectors and channels, the seam names, sizes, the ten bring-up checks with expected numbers, what the host could not show, the XGATE compiler findings |
| `../../tests/ports/s12x-xgate/README.md` | the host tests and the S12X builds |
| `../../docs/platforms/s12-s12x.md` | the facts about the part: SCI, timers, interrupts, XGATE |

```
include/  linp_config.h  build-time configuration (SCI mask, bus clock, tick, ring depths, options)
          linp_shared.h  the shared blocks, ring entries, op and event vocabulary, the one-writer tags, the layout checks
          linp_hal.h     the only place registers are touched (S12X) or modelled (host)
          linp_sci_v5.h  the three register sequences of the engine on an S12SCIV5 (shared with ports/s12-sci)
          linp_proto.h   parity and checksum, used by the engine and by the CPU side's seam functions
          linp_engine.h  the engine's three entry points      linp_diag.h  the instrumentation readable without the LIN stack
src/      linp_cpu.c  linp_seam.c  linp_data.c  linp_isr_s12x.c      CPU side (HC12 compiler)
          linp_engine.c  linp_xgate_threads.c                        XGATE side (XGATE compiler; the engine is plain C and also builds for the host and for a CPU interrupt)
```

**Status.** **Tested** on a part: an XET256 with a LIN transceiver, against a reference LIN node, ran an hour with every error counter at 0; sleep and wake worked in both directions (`INTEGRATION.md` section 6; the record with the bus captures is [`tests/results/s12x-xgate/2026-10-20-xet256/`](../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md), a run of an early build of the port). The port's present files ran on an XET256 on 2026-12-20 as a J3068 SE commander and as a J3068 EV responder against a J3068 reference node: each reached Op at version 2 and held it for an hour with every error counter of the port at 0 ([commander](../../tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md), [responder](../../tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md)). Those runs had no sleep and wake, so the port's sleep and wake on a part stand on the early build's run only. **Host-simulated**: every scenario of the bench, both first-header settings, sanitizers,
against register-level models of the SCI, PIT and XGATE. **Builds**: the port and the open core compile and link with the HC12 and XGATE compilers of CodeWarrior for S12(X) 5.2. The bench build of 2026-12-20, whose images ran on a part, compiled and linked with 0 errors; three of its warnings come from a port file: C4443, "Undefined Macro 'LINP_RAISED' is taken as 0", at lines 69, 78 and 81 of `ports/common/engine/src/linp_engine.c`, where an `#if` tests `defined(LINP_RAISED) && LINP_RAISED` and this port does not define `LINP_RAISED` (C4443 is the compiler's warning that a macro an `#if` names is not defined and is read as 0; the records' "Tool versions": [commander](../../tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md), [responder](../../tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md)). What the host models and the part runs have not shown is listed in `INTEGRATION.md` section 7.

The engine, the CPU side and the seam of this port also run **from CPU interrupts** on parts without the XGATE: `../s12-sci/` (the MC9S12XET256 with the XGATE out of the loop, and the MC9S12G96); it compiles these sources through one-line wrappers and adds its own hardware layer.
