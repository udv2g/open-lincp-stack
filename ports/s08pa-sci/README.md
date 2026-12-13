<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# ports/s08pa-sci/: the S08PA SCI port of the lite core

One LIN-CP **responder** interface of the lite core (`lite/`) on one SCI of an **MC9S08PA16** (2048 bytes of RAM, flash 0xC000 to 0xFFFF; the same image runs on a
PA32 or PA60), built on the shared port skeleton: the byte engine of `../common/engine/` in direct-call, responder-only, one-instance form with the lite adapter
(`linp_adapt_lite.c`), the tick from MTIM0, wired at logic level to a LIN-CP transceiver (a separate LIN-CP transceiver board, or the one on a LIN-CP evaluation
board that carries the part). Checked against port contract version 1 ([`../../docs/PORT-CONTRACT.md`](../../docs/PORT-CONTRACT.md)).

**Status: builds** ([record](../../tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/RECORD.md)), **host-simulated**
([record](../../tests/results/s08pa-sci/2026-12-02-host-model/RECORD.md)); run on a part three times: first ([record](../../tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md): a bench image with the port,
as the responder of a LIN-CP evaluation board, five power-ups at room temperature); then a bench image as a J3068 EV under an EVSE controller
([record](../../tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/RECORD.md): version 2, Init, an hour in Op answering every header with every error counter at 0, then three sleep-and-wake cycles,
on a part started from the debugger; the record's verdict is FAIL on one line as written, torn counter reads by the bench's own reader, not the part); and a repeat of that run with four changes, among them a start by a power cycle and the
idle-sleep line ([record](../../tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md): FAIL on one line as written, the SCI1 receive
routine's longest run of 294.5 µs against a 250 µs line, its cause still open). It is not yet **tested**
here: both hour records are FAIL as written, the 2026-12-11 run's part was started from the debugger, and the image of this tree has not run. The build record is the port, the lite core and a one-responder configuration compiled with the HC08 compiler and the
toolchain's own MC9S08PA16 header and linked with its start-up, device source and run-time library, with no message from a port file and the vectors
read back from the image. The host record is the port's suite on a register-level model of the part's SCI and MTIM0 (`tests/ports/s08pa-sci/`): every
scenario of the lite bench with the responder on the port, at three interrupt latencies, and the port's own cases on the model's bit-level line.
`INTEGRATION.md` section 6 says what one bench run of an image with the port on a part has measured, and what nothing has shown yet; what a part must
still settle is listed in `DESIGN.md` section 10.

| file | what |
|---|---|
| [`DESIGN.md`](DESIGN.md) | the design: the part's facts used (section 2), the SCI's break detect and frame window (`LBKDE`/`LBKDIF`), `BRK13`, the read-back in software (the SCI has no bit-error detect), the MTIM0 tick, contexts, what the port needs from the shared skeleton, the LIN-CP transceiver rule, the RAM and flash budget, the verification plan and the readings of the manual a part must settle |
| [`INTEGRATION.md`](INTEGRATION.md) | building the port into an application: the files and include path, the configuration, the vectors, the board hook, the clock and the start-up, the interrupt level |
| [`MANIFEST.toml`](MANIFEST.toml) | the files an integrator copies, the switches the port sets, the resources it claims, its vectors, the toolchain-supplied files it uses in place |
| `include/linp_s08pa_config.h` | the port's configuration: the SCI (`LINP_S08PA_SCI`), the bus clock (`LINP_BUS_HZ`, required), the crystal flag, the counter set; and the engine's form, fixed |
| `include/linp_hal.h` | the hardware layer under the shared name: registers by the part header's names on the part (by address on the host model), the `LBKDE` sequences, the `SCIx_S2` acknowledge that keeps its control bits, the data write after an `SCIx_S1` read |
| `include/linp_board.h` | the board hook the application implements: the SCI's pins (and an inverting path), and the transceiver's enable if it has one |
| `src/linp_isr_s08pa.c` | the two interrupt routines: the SCI's receive vector and MTIM0 |
| `src/linp_hal_s08pa.c` | MTIM0's set-up and acknowledge, the RxD edge poll, the clock-gate check, the critical section (the port's only assembler) |
| `src/linp_engine_s08pa.c`, `linp_adapt_lite_s08pa.c`, `linp_data_s08pa.c` | the wrappers of the shared engine, the lite adapter and the engine's block |

RAM: the engine's block is the port's only object in RAM, 22 bytes (50 with the common counter set). With the lite core and its tables for one responder of the
example LDF (184 bytes, measured with the HCS08 compiler) that is 206 bytes for all of LIN.

The toolchain-supplied header of the part and start-up file of the HCS08 compiler are used in place from the toolchain's installation; they are not, and will
not be, in this tree. The project selects the part in its `derivative.h`; on the part the port reaches every register by the name that header gives it, and an
SCI or timer the part does not have stops the build (`INTEGRATION.md` section 3).
