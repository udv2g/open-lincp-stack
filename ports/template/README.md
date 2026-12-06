<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# ports/template/: the skeleton of a port, for an imaginary UART

A starting point for a port of the open core to a new MCU. It is not a working driver: it is the *shape* of one, for a UART that does not exist (three instances, a data, a status, a control and a
baud register), so that the hardware part is a short list of hooks and the rest is already in place. It compiles as it stands and links with the core and a generated configuration; nothing moves a
byte until you fill the hooks. The contract it implements is `docs/BENCH.md`, "The `LIN_DRV_*` contract" (the 19 symbols, the 8 rules); `tests/stubs/lin_port_stub.c` is the same 19 symbols with empty
bodies.

| file | what |
|---|---|
| `tport_hal.h` | **the hardware layer**: every register and every hardware action is a macro here, each marked with a TODO number. The default registers are a RAM array, so the file builds on a host; `-DTPORT_MMIO` switches to memory-mapped registers |
| `tport_port.c` | **the port**: the 19 symbols, with no register access of their own. Finished: the state the core hands to `LIN_DRV_Init`, the node state, the events and their order, the timeout counter (expiry on tick n+1), sleep and wake, parity and checksum, and the header half of the byte engine (break, sync, PID, also the commander's own read-back). Yours: the data phases and the error events in `tport_on_byte`, and the vectors that call `tport_uart_isr` |
| `README.md` | this page |

## What to do, in this order

Rename `tport_`/`TPORT_` to your own prefix when you copy the directory, and keep a step's code compiling before you go to the next.

1. **TODO 1**: `TPORT_INSTANCES` (every `hardware = N` of your configuration must be below it) and `TPORT_CLOCK_HZ`. The clock has no default: the application
   defines it, and a build without it stops. Your manifest's `[clock]` table says so (`default = "none"`, `set_by = "application"`, and `tolerance` naming the
   section where you state your baud tolerance with your clock source and temperature range; `docs/PORT-CONTRACT.md` section 12).
2. **TODO 2**: the register map of your UART (offsets, status and control bits, each with its page in the reference manual) and the base addresses; define `TPORT_MMIO`.
3. **TODO 3**: `TPORT_BAUD_DIVISOR` for 19200 baud (the profile has one bit rate) and its error, and `TPORT_UART_INIT`.
4. **TODO 4**: send a break (13 to 26.6 bit times, then a delimiter) and a wake-up pulse (250 us to 5 ms). A UART with no break generator sends `0x00` at a lower baud rate; the header says how.
5. **TODO 5**: detect a break (11 bit times of your own clock, 9.5 where the clock allows) without taking a data byte `0x00` for one.
6. **TODO 6**: interrupt mask per instance (`l_sys_irq_disable` and `l_sys_irq_restore` end here), a critical section that saves and restores, a free-running counter.
7. **TODO 7**: the data phases of the byte engine (`tport_on_byte`) and the error events (`tport_uart_isr`): receive and check the checksum, send with read-back, report every byte an idle node sees,
   wake from a pulse. Each comment says which rule of the contract it is.
8. **TODO 8**: call `tport_uart_isr` from the UART's vector, and call the core's `lin_lld_timeout_service` from a periodic timer interrupt every `LIN_TIME_OUT_UNIT_US` (500 us).
9. Then prove it: the host bench of `tests/bench/` (`docs/BENCH.md`) runs the same scenarios against the reference driver model and against a port linked in its place; the port suites under
   `tests/ports/` do that for the S12 ports, with a register-level model of their UART as `sim/`. Write the same for yours before you trust it on a bus, and keep a record of the run in the
   format of `tests/results/README.md`.

## Building it into a program

The core (`upstream/mcux-lin_stack/`: `coreapi/`, `transport/`, `diagnostic/` and `lin.c` of `lowlevel/`, with `patches/*.patch` applied to a copy, in order) + the generated `lin_cfg.c`
(`PYTHONPATH=src python3 -m lingen --ldf bus.ldf --config gen.toml --out build/lin/`, see `docs/GENERATOR.md`) + `tport_port.c`. Include paths: the core's `include/`, the generated directory, this directory, and a directory with a `fsl_common.h`
(`tests/stubs/fsl_common.h` is a stand-in that gives the core the types it takes from a vendor SDK). **Always compile `lin_j2602_proto.c`**, also when the profile is off: the common API
calls into it. The port source is written in C90 for the compilers of small parts; the core's `lin_driver.h` needs `inline` and `bool`, so such a compiler gets `-Dinline=` and a `<stdbool.h>`
(`ports/shims/hc12/` has one).

## What the test says, and what it does not

`tests/test_port_template.py` builds the template as strict C90 (`-std=c90 -pedantic -Wall -Wextra -Werror`, both register variants), checks that it defines exactly the 19 symbols and no
other global but `tport_uart_isr` and `tport_regs`, links it with the core and each of the three generated configurations of `tests/test_port_contract.py`, and checks its parity and
checksum functions against the vectors of `docs/BENCH.md` and an independent reference. It does **not** run a frame: the skeleton has no UART behind it. That is your step 9.
