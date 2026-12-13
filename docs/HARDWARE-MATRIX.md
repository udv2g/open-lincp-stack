<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Hardware support matrix

The target families a LIN node can be built on, the peripheral each uses for LIN, what a port to it has to provide, and where this repository stands. "BSD core today" is what NXP's
open `mcux-lin_stack` (vendored in `upstream/`) already covers; "Port" is the work in this repository.

| Target family | Peripheral / mode | BSD core today | Port (a planned path is marked as such) |
|---|---|---|---|
| S08 GPIO bit-bang | 9S08QD4 | no | `ports/s08-gpio` (planned) |
| S08 SLIC | 9S08EL32 | no | `ports/s08-slic` (planned) |
| S08 SCI v2 / v4 | 9S08AW16A/AW60; SG32, SG8, DZ60, DZ128, EL32, MP16, LG32, SC4, RN60 | no | `ports/s08-sci` (planned) |
| S08PA SCI | MC9S08PA16, PA32, PA60: SCI modules (two on the PA16, three on the PA32 and PA60) with LIN break detect and a 13-bit break, **no bit-error detect** (it is not the S12 SCI v5) | no | `ports/s08pa-sci` (the lite core, the only core that fits: [`footprint.md`](footprint.md) section 5): **builds** (HC08 compiler, the MC9S08PA16), **host-simulated** (records: `tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/` and `.../2026-12-02-host-model/`), and run on a part three times: first a bench image as the responder of a LIN-CP evaluation board with a PA32-class part, five power-ups, every response good (record: `tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/`), then a bench image ran on a PA32-class part as a J3068 EV under an EVSE controller: version 2, Init, and an hour in Op answering every header with every error counter at 0, then three sleep-and-wake cycles, on a part started from the debugger; its record's verdict is FAIL on one line as written, torn counter reads by the bench's own reader, not the part (record: `tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/`), and a repeat of that run with four changes, among them a start by a power cycle and the idle-sleep line: its record's verdict is FAIL on one line as written, the SCI1 receive routine's longest run of 294.5 µs against a 250 µs line, its cause still open (record: `tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/`) |
| **S12 SCI v5** | S12G (GN32, G64, G96, G128, G240), P128, HY64, XS/XE/XD/XF/XEQ/XET, XHY | no | `ports/s12-sci`: its lite build (two lite-core commanders on the MC9S12G96) **builds** (HC12 compiler); the port **host-simulated** (MC9S12XET256 with the engine on the CPU, MC9S12G96, and the lite build) (records: `tests/results/s12-sci/2026-12-04-mc9s12g96-cw52-lite-2/` and `.../2026-12-04-host-model/`); a bench image of the lite build ran once on a part, as the LIN commander of an MC9S12G96 on a J3068 pilot wire: a 62-minute soak with four (three captured) sleep-and-wake cycles, every error counter of both nodes at 0; its record's verdict is FAIL on one line as written, the break delimiter at the mid level of a slow wire, which an outside reading of LIN 2.2A (2.3.1.1, Table 6.8) finds within the specification (record: `tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/`); the open-core build compiled for both parts in whole-project builds, with no record here |
| **S12X SCI v5 + XGATE** | XEP100, XEQ512, XET256, XDP512, XF512 | no | `ports/s12x-xgate`: **tested** on the MC9S12XET256 (record: `tests/results/s12x-xgate/2026-10-20-xet256/`, a run of an early build of the port) |
| S12 SCI v6 / S12Z | ZVL, ZVH, VR, ZVM*, ZVHY, ZVMA/B | no | `ports/s12z-sci` (planned) |
| LIN-PHY SoCs | MM912F634, G634, H634, J637, Z1J638 | no | not planned |
| Kinetis KEA UART | SKEAZN84, SKEAZN642, SKEAZ1284 | no (the KEA UART is not the LPUART) | `ports/kea-uart` (planned) |
| **LPUART** (Kinetis, LPC, i.MX RT, S32K family) | NXP SDK driver `fsl_lin_lpuart` | **yes** (SDK driver, external) | validate the upstream path and document the SDK dependency |
| **LPC55S3x FLEXCOMM USART** | LPC55S36, LPC5536, LPC5528 | no | `ports/lpc55-flexcomm`: **builds** (arm-none-eabi-gcc, Cortex-M33), **host-simulated**, and run on an LPC5536 as a commander against an S12 responder, as a responder under an S12 master, and as a responder under a second EVSE controller (records: `tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/`, `.../2026-11-23-lpc5536-commander-soak/`, `.../2026-11-10-lpc5536-responder/` and `.../2026-12-10-lpc5536-responder-soak/`; `ports/lpc55-flexcomm/DESIGN.md` section 13: minutes of traffic with every error counter at 0; the Init schedule did not complete with the S12 master; under the second controller the board negotiated the version, completed the Init schedule and answered the Op schedule for 660 s with every error counter at 0; no sleep and wake; its own break, delimiter and bit time measured on the wire in the 2026-11-23 soak, 675.6 us, 50.2 us at a 6 V threshold and 0.50 % fast, which that record lists as open points, not as passes); written from the reference manual, with NXP's SDK read to cross-check |
| **STM32 USART (LIN mode)** | for example F0/F4/G0/L4; pick one family first | no | `ports/stm32-usart` (planned): hardware break detect (LBD), 13-bit break, optional auto-baud |

`ports/template/` is the skeleton to start a new port from. Every port needs the part's reference manual, a board with a LIN transceiver and a known-good node to test against
([`PORT-AND-TEST-LADDER.md`](PORT-AND-TEST-LADDER.md)). The S08PA's SCI (two modules on the PA16, three on the PA32 and PA60; LIN break detect and a 13-bit break, **no bit-error detect**) is not the S12SCIV5 of the S12 rows:
read-back of the node's own bytes has to be done in software there.

A port's size depends on the core. The open core needs the 19 symbols of the seam (17 functions and the 2 helpers `LIN_MakeChecksumByte` and `LIN_AutoBaudCapture`; the table is in
[`BENCH.md`](BENCH.md)); the lite core needs 11 operations, 2 entry points and a critical-section pair ([`SCOPE-LIN-CP-PROFILE.md`](SCOPE-LIN-CP-PROFILE.md) section 4).

## Transceivers and timing facts that every port must settle

* Break generation: 13+ bit times low, through a 13-bit break if the peripheral has one, else the baud-rate switch trick.
* Sync/PID framing and the 0x3D→0x7D PID case (a bug fixed upstream in 2.1.0; keep a regression test).
* Read-back error detection on TX (bus-contention check): requires RX loopback sampling.
* Timeout tick: the core's `lin_lld_timeout_service` cadence is set in the generated `TIME_OUT_UNIT_US`.
* Wake-up pulse length and bus-idle (T-no-LIN) behaviour: J3068 sessions depend on it.
* Sleep/wake and the transceiver's TXD-dominant timeout.

## What "supported" means in the README

A cell is **tested** only if a named test in `tests/` ran against that silicon and the run left a record (the format is in `tests/results/README.md`). The one port labelled **tested** above was run by its authors; its record is `tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`, with the bus captures and a decoder that checks them. It is a run of an early build of the port, which has been revised since; a run of the present files is not done yet.
Otherwise **builds** (compiled and linked for that target) or **host-simulated** (run against register-level models only). A port that has not been run on a part is labelled that way:
this repository does not claim support it cannot show.
