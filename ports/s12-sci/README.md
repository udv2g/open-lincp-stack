<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# S12 SCI port: the byte engine from CPU interrupts (MC9S12XET256 without the XGATE, MC9S12G96)

The port seam of the open core (`LIN_DRV_*`, `upstream/mcux-lin_stack/include/lin_driver.h`) for the S12(X) parts **without the XGATE**: the shared byte engine of `ports/common/` (break, sync, PID, response with read-back, errors, wake-up pulses, sleep) runs from the SCI interrupt of each LIN interface and from a timer interrupt, and the hand-off to the core's callback, which is an XGATE-to-CPU interrupt in the XGATE port, is a function call. The targets are the MC9S12XET256 with the XGATE out of the loop and the MC9S12G96 (no XGATE at all); the general route to a port is `docs/PORTING.md`. Written from the MC9S12XE and MC9S12G reference manuals, the bench's contract (`docs/BENCH.md`) and the profile (`spec/lincp-profile.md`).

**It does not copy the engine.** The engine, the CPU side (the 17 `LIN_DRV_*` calls, the hand-off, the tick, the diagnostics) and the seam functions are the XGATE port's own files, compiled here through one-line wrappers with this port's configuration and hardware layer in front; code that reads the diagnostics (`LINP_DiagGet`) works on both ports unchanged.

| document | for |
|---|---|
| `DESIGN.md` | **section 1: which SCI block version each part family has** (the two manuals compared register by register, what could not be read, the layering and the contract of a new SCI version's HAL), how the two ports share the engine, who runs what, critical sections and atomicity (LP-10 re-derived), the interrupt priority option, the tick, memory |
| `INTEGRATION.md` | how an application builds with it for each part (macros, vector table entries, priority option, what the application changes), sizes against the XGATE port, the ten bring-up checks with the numbers expected, what the host could not show |
| `LITE.md` | **the lite build** (`lite/`): two commanders of the lite core on the SCIs of an MC9S12G96 (the EVSE side's two interfaces), the shared engine in direct-call form, the shared lite adapter once per SCI, register addresses from the project's derivative header in a target build, the RAM against `RAM-STRATEGY.md`'s budget |
| `RAM-STRATEGY.md` | the RAM budget of a two-commander build on an 8 KB part: the measured budget of an example application, the levers with bytes saved and cost, what a lite core would not need per interface, and a reference note on the S08PA |
| `../../tests/ports/s12-sci/README.md` | the host tests and the builds |
| `../../docs/platforms/s12-s12x.md` | the facts about the parts: SCI, timers, interrupts and priorities |

```
include/  linp_s12sci_config.h   build-time configuration (part, interrupt levels, SCI version) that the wrappers include first
          linp_hal.h             the hardware layer, same name as the XGATE port's on purpose (this directory first on the include path); selects linp_hal_s12sci<version>.h
          linp_hal_s12sciv5.h    the S12SCIV5 hardware layer (the S12SCIV5 offsets and flags; the three register sequences of the engine are ports/common/hal/linp_sci_v5.h)
          linp_part_xet256.h     the part tables: SCI base addresses and vectors, tick timer, counter, interrupt module
          linp_part_g96.h
src/      linp_hal_s12sci.c      the register code of a part that is neither the SCI nor a plain access: tick timer, interrupt module, doorbell (one function set per part)
          linp_isr_s12sci.c      the interrupt routines: one per LIN SCI, the tick, the doorbell
          linp_engine_s12sci.c  linp_cpu_s12sci.c  linp_seam_s12sci.c     wrappers of the shared sources of ports/common/engine/src
lite/     the lite build (LITE.md): its own include/, src/ and MANIFEST.toml; it uses linp_hal_s12sciv5.h and linp_part_g96.h above unchanged
```

**Status.** The lite build for the MC9S12G96 (`lite/`, `LITE.md`) **builds** with the HC12 compiler of CodeWarrior for S12(X) 5.2, with no message from a file of the port or of the shared sources ([record](../../tests/results/s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/RECORD.md)). The port, its open-core build on both parts and its lite build, is **host-simulated** ([record](../../tests/results/s12-sci/2026-12-04-host-model/RECORD.md)): the host tests run every scenario of the bench on **both parts**, both first-header settings, the dual-interface and idle-window classes, the wake-up and break tests, sweeps and sanitizers, against register-level models of the S12SCIV5, the interrupt module, the PIT and the TIM, and the lite build's scenarios with two commanders on the G96's model. A bench image of the lite build ran once on a part, as the LIN commander of an MC9S12G96 on a J3068 pilot wire: a 62-minute soak with four (three captured) sleep-and-wake cycles, every error counter of both nodes at 0 ([record](../../tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md)). That record's verdict is FAIL on one line as written: the break delimiter measures 46.2 to 47.4 us at the mid level of a slow wire against the soak's own line of 52 us, and an outside reading of LIN 2.2A (2.3.1.1, Table 6.8) finds it within the specification. The port is not yet **tested** in the sense of the XGATE port's record.
The open-core build for both parts compiled and linked, with no message from any of the port's, the shared or the generated files, in whole-project builds of example applications (`INTEGRATION.md` sections 5 and 8); those builds have no record here. The XGATE port, whose engine this one runs, has run on a part (its record: [`tests/results/s12x-xgate/2026-10-20-xet256/`](../../tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md)).
