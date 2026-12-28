<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Validating a port: the ladder

How to show that a port of the stack is right, in an order that finds each kind of fault where it is cheapest to find. Every step says what it proves, what it needs and what it
leaves behind as evidence; the format of that evidence is in [`tests/results/README.md`](../tests/results/README.md), where a step is called a rung. The contract being validated is the table in
[`BENCH.md`](BENCH.md) ("The `LIN_DRV_*` contract", 19 symbols) and `spec/lincp-profile.md` section 11; [`PORTING.md`](PORTING.md) section 7 is the short form of this page.

## Rules that hold at every step

* **One variable at a time.** Between two runs change the compiler, or the part, or the core, or the port, or the peer; never two of them. A result that changes then has one
  suspect.
* **A known-good peer.** On hardware the other node on the bus is one that has run the same schedule before. When a new node misbehaves against a known-good peer, the fault is on the
  new side. Two untested nodes never share a bus: each passes alone first.
* **A reference run first.** If a reference implementation exists (another LIN stack on the same schedule, a LIN tester), run the whole scenario set on it before the first run of the
  port and keep the logs, the images and the timings. "The same result as the reference" is then a comparison and not a recollection.
* **Measure, do not infer.** Baud rate, break length, tick period and response start are read from a counter, an analyzer or an oscilloscope.
* **Silicon-specific results do not carry over.** A second part of the same family, even with the same peripheral, is a new target (another SCI version, another interrupt module,
  another clock): it repeats the steps from the build on.
* **Freeze what can be frozen.** Keep the image of every configuration that was run, its checksum, the tool versions (the version strings the tools print), the generated
  configuration and the LDF it came from, the commit and the patches applied to the core.

## The steps

| # | Step | Where it runs | Proves | Cannot prove |
|---|---|---|---|---|
| 1 | Host models | host, no hardware | the port's logic meets the contract and the profile against a model of the hardware | that the model equals the chip; preemption; the target compiler's code and layout; real timing |
| 2 | Build with the real compiler | host, target tool chain | the sources compile and link for the target without message, layouts and placement are right, sizes fit | that anything works |
| 3 | Bring-up on a part | part, transceiver, analyzer | the hardware facts the port relies on are true on silicon | behaviour against another node over many frames |
| 4 | Against a reference node | part and a known-good node | frames, timeouts, sleep and wake, errors, both roles, several interfaces | rare events over a long time |
| 5 | Soak | same as step 4, for hours | counters stay flat; resources stay inside the budget | nothing beyond the schedule that was run |

### Step 1. Host models

Needs: a host C compiler (gcc or clang), Python 3.11 or newer, and for a hardware-specific port a register-level model of its UART, timer and, where present, interrupt module or
coprocessor, written from the reference manual.

* **Link against the contract.** `tests/test_port_contract.py` compiles the core and a generated configuration against `tests/stubs/lin_port_stub.c` and requires no undefined and
  no duplicate symbol. Swap the port in for the stub and link the same way: the 19 symbols of the contract table are all the core needs.
* **Run the bench against the port.** The bench programs in `tests/bench/` run unmodified against an external driver when the bus model is built without its own
  (`-DVB_EXTERNAL_DRIVER`, `tests/bench/vbus_ext.h`). Every scenario runs on the port's engine over the models, in both settings of the first-header-after-wake switch, plain and
  under AddressSanitizer and UBSan, with the sweeps (timer phase, wake-pulse length, idle window). `tests/ports/s12x-xgate/` and `tests/ports/s12-sci/` are worked examples: the UART,
  timer and coprocessor models in their `sim/` directories, the port's own scenarios (parity and checksum vectors, the contract's return values, the registers after init, a wrong clock
  or tick period refused, framing, overrun, noise and bit errors counted, latencies of the coprocessor thread and of the hand-off to the CPU) and the build. The properties covered
  are in [`BENCH.md`](BENCH.md), "Which properties it covers".
* **Run the static checks the port needs.** The single-writer check (every shared field has one writer), the layering lint (which register is touched from where), the subset check
  of a coprocessor engine, a strict C90 compile (`-std=c90 -pedantic -Wall -Wextra -Wconversion -Werror`) of the engine.
* **Check the model against the manual.** A model that is wrong in the same way as the code passes every test. Read the model against the reference manual, register by register, and
  list what it does not do (a break detected after 10 bit times against a model that reports it at the end of the break; a one-byte transmit buffer against a model that accepts any
  number of writes; an interrupt priority rule; a flag that clears on a read sequence). The worked example is section 6 of
  [`reviews/parts/f2-port-host-claims.md`](reviews/parts/f2-port-host-claims.md); a model gap that cannot be closed goes into the port's documents as "not shown on the host".

Evidence: the log of the host suite and the commit it ran on; the record's "host suite" row. The label this earns: **host-simulated**.

### Step 2. Build with the real compiler

Needs: the target's compiler and linker (for an S12X part with a coprocessor, the compiler of each core), the shims or headers the compiler lacks (`ports/shims/hc12/` is an example),
a linker parameter file.

* Compile and link the core, the generated configuration and the port with the options of the real build. No message from a port file; no message from a generated file.
* Check what only the target tool chain can show: the layout of every structure shared between two compilers (the same structure can have a different size in each; a size and an
  `offsetof` check per compiler turns that into a compile error); the section and the address of every shared object (an object a coprocessor reads must be in memory it can reach and
  at an even address if it makes word accesses); the sizes of code, constants, data and stack against the budget ([`footprint.md`](footprint.md)); for a coprocessor engine the listing
  (no multiply, divide or library call where the instruction set has none). The compiler's own rules are in [`compilers.md`](compilers.md).
* Build once with the real compiler as early as possible, even before the models are complete: its messages and layouts are the part the host cannot show.

Evidence: the build log, the linker map, the image's sha256 and the sizes from the map (the record's "Images and sizes" section). The label this earns, with step 1: **builds**.

### Step 3. Bring-up on a part

Needs: the part on a board with a LIN transceiver, a debugger or a serial console to read the port's counters, a LIN analyzer or an oscilloscope, a flasher. Nothing else on the bus,
or only the analyzer.

Checks, in order:

1. the clock and the baud rate, measured (a bit time of 52.08 us at 19200; the S12 ports refuse a rate that is more than 0.5 % out as commander or 1.5 % as responder, LP-2.1);
2. `l_sys_init` and `l_ifc_init` return 0; the node state is idle; the interrupts, vectors and priorities are the ones the port documents;
3. read-back: the node's own break, sync and PID come back with no `LIN_READBACK_ERROR`;
4. on the wire: a break of at least 13 bit times (about 677 us at 19200), a sync byte `0x55`, a PID with correct parity, the response and its checksum (classic for PIDs `0x3C` and
   `0x7D`, enhanced for all others), the response starting after the space the standard allows;
5. the tick period read from a pin or a counter against `TIME_OUT_UNIT_US`, with the other interrupts of the application running;
6. the generated frame table against a bus monitor's decode: every id and PID the same.

Proves: the hardware facts a port has to settle ([`HARDWARE-MATRIX.md`](HARDWARE-MATRIX.md), the transceiver and timing facts) are true on this part and board.

Evidence: the debugger or serial capture and the analyzer capture as raw logs, the image's sha256, the measured clock and baud rate in the record's "Target" section.

### Step 4. Against a reference node

Needs: a known-good node of the other role (another board, a LIN tester, or a bus model on a PC with a LIN interface), a LIN cable, and the reference run described under the rules.
Run the same scenarios on both and compare.

1. **The port as responder against a known commander:** answers to its ids, no answer to ids it does not own (the reserved ids 62 and 63 included), a header with a parity error is
   ignored, absent and partial responses, a response cut short by the next header, timeouts at several tick phases (expiry on tick n+1), checksum errors in both directions.
2. **The port as commander against a known responder:** every slot starts at the schedule's time, values arrive both ways, a schedule switched at a slot boundary, a header after a long
   park.
3. **Sleep and wake in both directions:** the go-to-sleep frame, idle supervision between 4 s and 10 s from the last transition on the bus (`T:idle_window_from_transition`), a wake-up
   pulse of 250 us or more wakes and one under 150 us does not (`T:wake_pulse_thresholds`), a header sent from sleep (LP-11.6), the first header after a wake-up break (processed or lost: the
   standard allows both).
4. **Errors:** injected framing errors, overruns, noise and a bit error on transmit give the right events and move the right counters and nothing else.
5. **Several interfaces and mixed roles:** both interfaces busy at once with no cross-talk, one interface asleep while the other works, a node that is commander on one interface and
   responder on the other.
6. **Both sides new:** only after each side has passed alone against a known-good peer.

Proves: that the port interoperates with an independent implementation, which no host model can show, and that it does so in the roles and with the interfaces the application uses.

Evidence: one result per scenario (PASS, FAIL or NOT RUN with the reason) in the record, the raw logs of the node and of the analyzer, and the reference node's results for the same
scenarios.

### Step 5. Soak

Needs: step 4 passed; the same setup left running for hours, with the port's counters sampled at a fixed interval.

* Zero framing, overrun, noise, checksum, read-back and bit errors, and no lost event, command or tick, over the whole run; every id of the schedule seen as often as the others.
* Counters read as a delta over a window, not as an absolute value after a re-initialisation.
* Resources measured and inside the budget: the deepest stack (a watermark, not only a listing), the longest interrupt or coprocessor thread, the latency from a PID event to the
  core's decision, the number of ticks that ran late and were replayed.
* A run that is repeated is a new run with a new record; a failing soak is kept like any other.

Evidence: the counter samples as a raw log, the length and the frame count of the run in the record, the resource figures.

## Pass criteria (every step)

Same observable results as the reference run for the same scenario; zero framing, overrun and read-back errors over the soak; timing within the standard's limits and not worse than the
reference (measured, not inferred); no change in the application-level outcomes the schedules drive (for a LIN-CP node under SAE J3068: version negotiation, the `Init` and `Op`
schedules, sleep and wake, the handling of `TnoLIN`). A port is labelled **tested** on hardware, as of a revision, a part and a date, once it has run on a part and left a record; the label states what the run
covered, and what of this ladder it did not reach. It is **builds** after step 2 and **host-simulated** after step 1 only (`HARDWARE-MATRIX.md`). A result is `PASS` only for an item that ran to its end on the stated target; an item that was skipped is `NOT RUN`.

## Where the ports stand

| Port | Label | What exists |
|---|---|---|
| `ports/s12x-xgate/` (MC9S12XET256, byte engine on the XGATE) | **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20 | the host suite over register-level models of the SCI, PIT and XGATE (step 1); builds with the HC12 and XGATE compilers (step 2); on a part, an hour each as J3068 SE commander and as EV responder against a J3068 reference node, every error counter at 0 (steps 3 to 5, without sleep and wake): `tests/results/s12x-xgate/2026-12-20-xet256-commander-soak/RECORD.md` and `tests/results/s12x-xgate/2026-12-20-xet256-responder-soak/RECORD.md`. With an early build of the port: an hour of traffic and sleep and wake in both directions, `tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`. Not yet done on a part: a longer soak, idle sleep by bus silence, sleep and wake of the present files |
| `ports/s12-sci/` (MC9S12XET256 with the engine on the CPU, MC9S12G96) | XET256: **Tested** on hardware as of `1b8a28a`, MC9S12XET256, 2026-12-20. G96, lite build: **Tested** on hardware as of `1b8a28a`, MC9S12G96, 2026-12-11 | the host suite over the SCI, interrupt-module and tick-timer models of each part (step 1) and a build for each part (step 2); on the XET256, the open-core build, an hour each as J3068 SE commander and as EV responder with every error counter at 0 and no sleep and wake (`tests/results/s12-sci/2026-12-20-mc9s12xet256-commander-soak/RECORD.md`, FAIL on one line that listed an earlier round's ids, and `tests/results/s12-sci/2026-12-20-mc9s12xet256-responder-soak/RECORD.md`); on the G96, the lite build as commander with sleep and wake (`tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md`). Not yet done: sleep and wake in the XET256 records, a G96 responder, the open-core build on a G96 |
| `ports/lpc55-flexcomm/` (LPC5536, engine on the CPU) | **Tested** on hardware as of `168a95c`, LPC5536, 2026-12-11 | the host suite over register-level models of the FLEXCOMM USART, CTIMER, NVIC and SYSCON (step 1), a build for the Cortex-M33 in eleven configurations (step 2), and runs on an LPC5536: an hour as responder with sleep and wake and every error counter at 0 (`tests/results/s12-sci/2026-12-11-mc9s12g96-commander-soak/RECORD.md`), a 10-minute responder soak under a second EVSE controller, and, on earlier builds, as commander against an S12 responder (645 s, and a 600 s soak with the node's own break, delimiter and bit time measured on the wire). Not done: an hour as commander; the break and bit time on the wire are open points of the soak's record; the changed recovery of a late timer tick has not run on a part. The records are under `tests/results/lpc55-flexcomm/` |
| `ports/s08pa-sci/` (PA32-class MC9S08PA, one lite-core responder) | **Tested** on hardware as of `1b8a28a`, PA32-class MC9S08PA, 2026-12-12 | the host suite over a model of the SCI and MTIM0 (step 1), a build for the MC9S08PA16 (step 2), and on a PA32-class part an hour as a J3068 EV with sleep and wake (`tests/results/s08pa-sci/2026-12-12-mc9s08pa32-class-ev-soak-power-on/RECORD.md`). Open: the SCI1 receive routine's 294.5 µs against 250 µs. Not done: a run on a PA16, a field build |

A port that follows this ladder leaves a directory per run under `tests/results/<port>/` in the format of [`tests/results/README.md`](../tests/results/README.md); until it does, its
README says which step it has reached.
