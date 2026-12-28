<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# LPC55 FLEXCOMM port: the byte engine from CPU interrupts (LPC5536)

The port seam of the open core (`LIN_DRV_*`, `upstream/mcux-lin_stack/include/lin_driver.h`) for the FLEXCOMM USART of the NXP LPC553x / LPC55S3x family, first part **LPC5536** (Cortex-M33): the shared byte engine of `ports/common/` (break, sync, PID, response with read-back, errors, wake-up pulses, sleep) runs from the Flexcomm interrupt of each LIN interface and from a CTIMER interrupt, and the hand-off to the core's callback is a function call in the same interrupt.

**It does not copy the engine, and it does not change it.** The engine, the CPU side (the 17 `LIN_DRV_*` calls, the hand-off, the tick, the diagnostics) and the seam functions are the shared files of `ports/common/engine/`, compiled here through one-line wrappers, as `ports/s12-sci/` does. This port adds a hardware layer that gives the engine the **view of an S12 SCI** built from the FLEXCOMM's FIFO, status and control registers (`DESIGN.md` section 2); code that reads the diagnostics (`LINP_DiagGet`) works on every port that runs the engine.

| document | for |
|---|---|
| `DESIGN.md` | the FLEXCOMM USART against the S12 SCI, the virtual SCI view, who runs what, critical sections (LP-10 re-derived), the baud rate and the clock, the break out and in, **the read-back and the echo watchdog**, the tick and the time stamp, the board hook, and **the open points to settle on a part** (section 11) |
| `INTEGRATION.md` | how an application builds with it (macros, vector table entries, clocks, the board hook), the bring-up checks with the numbers expected, what the host cannot show |
| `../../tests/ports/lpc55-flexcomm/` | the tests |

```
include/  linp_flexcomm_config.h   build-time configuration (slots, Flexcomm modules, clocks, NVIC priority) that the wrappers include first
          linp_hal.h               the hardware layer, same name as the XGATE port's on purpose (this directory first on the include path)
          linp_hal_flexcomm.h      the virtual SCI view, the time base, the macros the shared sources use
          linp_regs_lpc553x.h      the registers the port touches, from the reference manual (FLEXCOMM USART, SYSCON clocks, CTIMER, IOCON, NVIC)
          linp_part_lpc5536.h      the part table: Flexcomm bases and interrupts, CTIMER bases and interrupts, limits
          linp_board.h             the board hook: pins and transceiver, implemented by the application
src/      linp_hal_flexcomm.c      the register code: the engine's three registers and three sequences from FLEXCOMM operations, the break, the echo watchdog, the tick, the NVIC
          linp_isr_flexcomm.c      the interrupt routines: one per LIN slot, and the tick
          linp_engine_flexcomm.c  linp_cpu_flexcomm.c  linp_seam_flexcomm.c     wrappers of the shared sources of ports/common/engine/src
```

**Status.** **Tested** on hardware as of `168a95c`, LPC5536, 2026-12-11: the responder of the S12 SCI lite build's hour-long soak, with sleep and wake (three cycles captured) and every error counter at 0 ([that record](../../tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md); [10-minute responder soak](../../tests/results/lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/RECORD.md) under a second EVSE controller: version 2, Init complete and Op). As commander against an S12 responder it ran on earlier builds, without sleep and wake ([first run](../../tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/RECORD.md), [10-minute soak](../../tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/RECORD.md)); the board's own break, delimiter and bit time were measured on the wire in that soak, and its record lists them as open points, not as passes. A first responder run under an S12 master is in [`.../2026-11-10-lpc5536-responder/`](../../tests/results/lpc55-flexcomm/2026-11-10-lpc5536-responder/RECORD.md) (the Init not completing there because the bench application supplied no EV ratings: `DESIGN.md` section 13). Changed since `168a95c` and not yet run on a part: the recovery of a tick held off past its catch-up bound.

Host and build: the real engine, CPU side and this port's register code run over register-level models of the FLEXCOMM USART with its FIFOs, the CTIMER, the NVIC, SYSCON and IOCON, and the bench of `tests/bench/` passes through them in the default build and under each reading of the manual's open points (`tests/ports/lpc55-flexcomm/README.md` lists what that shows and what it cannot). Built for the target with arm-none-eabi-gcc 14.2.1 for a Cortex-M33 (`tests/results/lpc55-flexcomm/2026-11-30-lpc5536-arm-none-eabi-gcc-14.2/`: no message in eleven configurations, 19 628 bytes of flash and 1 648 of RAM for the default image). The models were written from the manual, so they show the port against the manual and not against the silicon; the open points of `DESIGN.md` section 11 that the runs settled are marked there (O-1, O-4, O-5), the others are still open.
**The port claims only the parts it has been run on: the LPC5536, as a commander and as a responder (Init not completed with an S12 master: `DESIGN.md` section 13).**

**Known differences from the S12 ports, stated and not hidden:**

* **Read-back is byte-granular.** The FLEXCOMM USART has no bit-error detector; the engine's echo compare aborts the frame at the next byte boundary, where LP-2.6 asks for an abort on the bit. The same gap as the S08PA's software read-back (`docs/HARDWARE-MATRIX.md`). An echo that never comes is turned into a read-back error by the **echo watchdog**, so a dead transceiver stalls nothing (`DESIGN.md` 5.4).
* **A LIN interrupt above the core's level is not offered** (no doorbell): the 16-entry receive FIFO makes it unnecessary; what a hold-off costs instead is the order of a break against the bytes before it, which needs the interrupt served within about 0.68 ms of the break being detected (`DESIGN.md` 5.3).
* **The generator's `hardware` key is a slot** (0 to 2) that the build maps to a Flexcomm module (`LINP_SLOT0_FLEXCOMM` ...).
* **Several facts the manual states two ways or not at all were open points** (`DESIGN.md` section 11). The runs on a part settled two of them (`DESIGN.md` section 13: the receive break in LIN mode for the commander's own break, the flag at both edges); the clock-unlock register's behaviour was observed on a part (no published record) and stays an open point; the transmit break's length and delimiter and the bit time were measured in the soak and stay open points there; whether the FIFO interrupt is a level or an edge, and writing the baud generator with the USART disabled, are still open. Each is a build option, not a rewrite.
