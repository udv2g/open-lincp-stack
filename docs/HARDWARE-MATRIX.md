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
| S08PA SCI | MC9S08PA16, PA32, PA60: SCI modules (two on the PA16, three on the PA32 and PA60) with LIN break detect and a 13-bit break, **no bit-error detect** (it is not the S12 SCI v5) | no | `ports/s08pa-sci` (the lite core, the only core that fits: [`footprint.md`](footprint.md) section 5): **Tested** on hardware as of `1b8a28a`, PA32-class MC9S08PA, 2026-12-12: a bench image as a J3068 EV under an EVSE controller, started by a power cycle: an hour in Op with every error counter at 0, sleep and wake and the idle sleep (record: `tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/`, verdict FAIL on one line: the SCI1 receive routine's longest run of 294.5 µs against a 250 µs line, cause open); earlier runs: `tests/results/s08pa-sci/2026-12-11-mc9s08pa32-class-ev-soak/` (the hour from a debugger start) and `tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/` (five power-ups on a LIN-CP evaluation board). Built with the HC08 compiler for the MC9S08PA16, not run on one (records: `tests/results/s08pa-sci/2026-12-02-mc9s08pa16-cw63/` and `tests/results/s08pa-sci/2026-12-02-host-model/`) |
| **S12 SCI v5** | S12G (GN32, G64, G96, G128, G240), P128, HY64, XS/XE/XD/XF/XEQ/XET, XHY | no | `ports/s12-sci`: open-core build: **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20, the engine on the CPU, an hour each as J3068 SE commander and as EV responder with every error counter of the port at 0, no sleep and wake (records: `tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/`, verdict FAIL on one line that listed the ids of an earlier round of the bench application, and `tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/`). Lite build (two lite-core commanders): **Tested** on hardware as of `1b8a28a`, MC9S12G96, 2026-12-11: a 62-minute soak as commander with sleep and wake (record: `tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/`). The open-core build has not run on a G96 |
| **S12X SCI v5 + XGATE** | XEP100, XEQ512, XET256, XDP512, XF512 | no | `ports/s12x-xgate`: **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20: an hour each as J3068 SE commander and as EV responder in Op at version 2 with every error counter of the port at 0 (records: `tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/` and `tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/`); sleep and wake in both directions last ran on an early build of the port (record: `tests/results/s12x-xgate/2026-10-20-xet256/`) |
| S12 SCI v6 / S12Z | ZVL, ZVH, VR, ZVM*, ZVHY, ZVMA/B | no | `ports/s12z-sci` (planned) |
| LIN-PHY SoCs | MM912F634, G634, H634, J637, Z1J638 | no | not planned |
| Kinetis KEA UART | SKEAZN84, SKEAZN642, SKEAZ1284 | no (the KEA UART is not the LPUART) | `ports/kea-uart` (planned) |
| **LPUART** (Kinetis, LPC, i.MX RT, S32K family) | NXP SDK driver `fsl_lin_lpuart` | **yes** (SDK driver, external) | validate the upstream path and document the SDK dependency |
| **LPC55S3x FLEXCOMM USART** | LPC55S36, LPC5536, LPC5528 | no | `ports/lpc55-flexcomm`: **Tested** on hardware as of `168a95c`, LPC5536, 2026-12-11: an hour as responder with sleep and wake, every error counter at 0 (record: `tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/`); a 10-minute responder soak under a second EVSE controller, version negotiated, Init complete and Op (record: `tests/results/lpc55-flexcomm/2026-12-10-lpc5536-responder-soak/`); as commander, on earlier builds, against an S12 responder (records: `tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/` and `tests/results/lpc55-flexcomm/2026-11-23-lpc5536-commander-soak/`; the break, 675.6 us, the delimiter, 50.2 us at a 6 V threshold, and the bit rate, 0.50 % fast, are open points of the soak's record). The recovery of a late timer tick has changed since `168a95c` and has not run on a part (`ports/lpc55-flexcomm/DESIGN.md` section 13). Written from the reference manual, with NXP's SDK read to cross-check |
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

A port is labelled **Tested on hardware as of** a revision, a part and a date when it has run on that part and the run left a record (the format is in `tests/results/README.md`). The revision is one of this repository's: the port's files, the shared engine, the core patches and the generator at that revision are what ran, or build the same bytes as what ran. The label says that the port ran on the part; what the run covered is stated beside it (the role, how long, sleep and wake, open points), and a run does not cover what it does not name. Every run used a bench application, not a product. A later change to a port's files does not remove the label, which names its revision; it is stated beside the label until a run covers it.

Otherwise **builds** (compiled and linked for that target) or **host-simulated** (run against register-level models only). A port that has not been run on a part is labelled that way: this repository does not claim support it cannot show.
