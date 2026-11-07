# ports/

One directory per MCU/peripheral implementing the port seam of the open core: the 17 `LIN_DRV_*` functions of `upstream/mcux-lin_stack/include/lin_driver.h`, the two the core's inline helpers need
(`LIN_MakeChecksumByte`, `LIN_AutoBaudCapture`) and `LIN_ProcessParity` (the contract, as the core uses it, is in `docs/BENCH.md`, "The `LIN_DRV_*` contract"; the executable form of it is `tests/bench/vbus.c`),
written from the MCU reference manual and the BSD interface of the core. [`../docs/PORTING.md`](../docs/PORTING.md) is the guide to writing the next one.

Status words as in [`../docs/HARDWARE-MATRIX.md`](../docs/HARDWARE-MATRIX.md): **tested** means run on a part, **builds** means compiled and linked for the target, **host-simulated** means run against register-level models only.

| directory | what | status |
|---|---|---|
| `s12x-xgate/` | MC9S12XE (XET256) SCI with the byte engine on the XGATE (`DESIGN.md`, `INTEGRATION.md`) | **tested** on an XET256 with a LIN transceiver against a reference node (an hour of traffic with every error counter at 0; sleep and wake in both directions); **builds** with the HC12 and XGATE compilers; **host-simulated** against register-level models of the SCI, PIT and XGATE with every bench scenario. What the host and the part have not shown is listed in `INTEGRATION.md` |
| `s12-sci/` | the same byte engine run from CPU interrupts, for S12(X) parts without the XGATE: MC9S12XET256 with the XGATE out of the loop and MC9S12G96; one HAL for the S12SCIV5 with a part table each (`DESIGN.md` section 1 compares the two reference manuals and says which SCI versions are not read). Reuses `s12x-xgate/`'s engine and CPU side, does not copy them | **builds** with the HC12 compiler for both parts; **host-simulated** against register-level models of both; **not run on a part** |
| `template/` | the skeleton of a port for an imaginary UART, compiling and linking as it stands (`template/README.md`) | **builds**; not a driver |
| `shims/hc12/` | `stdint.h` and `stdbool.h` for the HC12 compiler, which has neither | |

Planned, not started: `lpc55-flexcomm`, `stm32-usart`, S08 SCI ports, `kea-uart`, `s12z-sci`. Start from `template/`.
