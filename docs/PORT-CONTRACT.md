<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Port contract, version 1

What a port of the LIN stack to a new MCU must provide, what it may leave to defaults, and which check holds it to each rule. A port is written against the shared
port skeleton of [`../ports/common/`](../ports/common/) (its design: [`../ports/common/DESIGN.md`](../ports/common/DESIGN.md)); the guide to writing one is
[`PORTING.md`](PORTING.md). This contract is the skeleton **as built**: where it and the design differ, this file and the code are right.

**Version 1** covers the ports that exist (`s12x-xgate`, `s12-sci` with its lite build `s12-sci/lite`, `lpc55-flexcomm`, `s08pa-sci`) and the direct-call form a new
port is written in. It adds the start-up clock and its trim (section 12), the timing budget (section 13), the bit-error count in the common counter set (C3), the RAM
cost of the trace settings (T1), a port's own register header and start-up file (M4), the check of a hand-kept vector list (M6) and the interrupt level the driver
shares with every caller of the core (I3); section 15 lists the changes from version 0. A rule changes only with a new version of this file; a port says which version
it was checked against in its README. A port written before version 1 stays valid: where it does not meet a rule new in version 1, the check reports a **warning**
for that port, named in the rule's row, never a pass.

Every rule has an id and names the check that enforces it. "The build" means a compile-time `#error` or a compile error that stops every build that breaks the rule,
each with a host test that the build does stop (`tests/ports/common/engine_switches.py`). **`check_port`** means `python3 -I tools/check_port.py <port>`, whose checks
live in `tests/ports/common/` and are each shown to fail on a deliberately broken copy (`tests/ports/common/port_check_mutants.py`). A rule no tool checks says so and why.
A problem the check prints as `warning:` does not fail it (a version-1 rule a port written before version 1 does not meet yet).

## 1. What a port is

| id | rule | checked by |
|---|---|---|
| P1 | A port is a directory `ports/<mcu>/` with `include/` and `src/`, a `MANIFEST.toml`, `README.md`, `DESIGN.md`, `INTEGRATION.md`, and a host suite `tests/ports/<mcu>/` with a `portspec.toml` and the part's register model in `sim/`. | check_port `manifest` P1 (the directories, the three documents, the portspec's model directory) |
| P2 | `include/linp_hal.h` is the port's hardware layer under the shared name. It defines `LINP_HAL_IS_<PORT>`, and every wrapper of `src/` checks it after the include, so a build that finds another port's `linp_hal.h` first stops. | the build (each wrapper's `#error`) |
| P3 | The shared sources are compiled through one-line wrappers in `src/` that include the port's configuration header first, then `linp_config.h`, `linp_hal.h`, then the shared source **by base name**. A port that compiles the shared sources directly (the XGATE port) says so in its portspec (`compiles_shared`). | check_port `layering` L2 (no include by a path); check_port `seam-link` (the vendored tree compiles and links) |
| P4 | The include path is, in order: the port's `include/`, `ports/common/engine/include`, `ports/common/hal` (only a port that uses the S12SCIV5 sequences), `ports/common/engine/src`. No port's include path names another port's directory. | check_port `layering` L2 (the `#include` lines, and the include path the port's `INTEGRATION.md` states); the build (P2) |
| P5 | The portspec's lists of bench scenarios that cannot run on a port (`not_on_a_port`) are the suite's own, each with its reason in the suite. | check_port `portspec` P1 |
| P6 | A port may hold a second build in a subdirectory `ports/<mcu>/<build>/` with its own `include/`, `src/` and `MANIFEST.toml` (`port` is its directory under `ports/`, `"<mcu>/<build>"`, as for every port; its `[[files]]` may take files of the port's own `include/`), and its own portspec (`tests/ports/<mcu>/portspec-<build>.toml` with `port_dir = "<mcu>/<build>"`). Its `README.md`, `DESIGN.md` and `INTEGRATION.md` may be the port's. The seam-link check compiles the build's vendored tree: the `[[files]]` groups from `src/` directories under `ports/<mcu>/` (a portspec's `sources` and `incs` are used only by a test fixture without a manifest), so a manifest that leaves out a source the build needs fails. | check_port with `--spec` (P1, M0 `port`, M8, L2, seam-link on the vendored tree) |

## 2. The hardware layer (version 2)

The byte engine (`ports/common/engine/src/linp_engine.c`) reaches the UART only through macros of the port's hardware layer. The names are logical: a part whose
registers differ defines them for its own registers.

### 2.1 What every port defines

| id | names | meaning | checked by |
|---|---|---|---|
| H1 | `LINP_RD(p, off)`, `LINP_WR(p, off, v)` | read and write one register of the instance `p` (unless one instance, H6, through `p->base`) | the build |
| H2 | `LINP_SCI_SR1`, `LINP_SCI_ASR1`, `LINP_SCI_DRL` | the offsets of the status register, the alternate status register (break, bit error, edge) and the data register | the build |
| H3 | `LINP_SR1_RDRF`, `LINP_SR1_OR`, `LINP_SR1_NF`, `LINP_SR1_FE`, `LINP_ASR1_BKDIF`, `LINP_ASR1_RXEDGIF`, and `LINP_ASR1_BERRIF` unless H8 is 0 | the flags; a flag the part lacks is defined to a bit the part never sets | the build |
| H4 | `LINP_SCI_SEQ_INIT(p, sbr_hi, sbr_lo)`, `LINP_SCI_SEQ_DEINIT(p, was_on)`, and `LINP_SCI_SEQ_BREAK(p)` with the commander role | statement lists (no braces): configure the UART with the divisor, silence it, send one break | the build |
| H5 | `LINP_TIME16()`, `LINP_IRQ_SAVE(sv)`, `LINP_IRQ_RESTORE(sv)`, and on the host `LINP_FHL()` | a free-running 16-bit time stamp; the critical section around the core (the lite adapter's `lite_cs_enter`/`lite_cs_leave` are these); the host's first-header switch | the build |
| H6 | with `LINP_ONE_INSTANCE` 1: `LINP_RD`/`LINP_WR` reach the one UART by constants (the block has no `base`); otherwise `LINP_SCI_BASE_OF_INSTANCE(hw)` | where the instance's registers are | the build |

A ring-build port (the open core, section 5) also defines the hooks of its CPU side: `LINP_XG_NOTIFY_CPU(ch)`, `LINP_XG_PIT_ACK()`, `LINP_XG_SWT_CLEAR()`,
`LINP_CMD_KICK()`, `LINP_CMD_WAIT()`, `LINP_CPU_TRIGGER_XGATE()`, `LINP_PIT0_SETUP(load)`, `LINP_IRQ_ROUTE_SETUP()`, `LINP_IRQ_ROUTE_SCI(ch)`, `LINP_IRQ_LEVEL_OF(sci)`,
`LINP_INIT_REFUSED_ENGINE(c)`, `LINP_INIT_REFUSED_BLOCKS()`, `LINP_NEED_EVEN_BLOCKS`, `LINP_ADDR_SKEW`, the channel names `LINP_CH_SCI0` to `LINP_CH_SCI2`, `LINP_CH_PIT0`,
`LINP_CH_SWT0`, and on the host the `LINP_TEST_*` hooks; `ports/s12-sci/include/linp_hal_s12sciv5.h` and `ports/lpc55-flexcomm/include/linp_hal_flexcomm.h` are the two
worked examples (the XGATE port's own values are in `linp_cpu.c`). Checked by the build.

### 2.2 What a port may define (defaults are the S12 SCI's behaviour)

The engine gives each of these its default **after** `linp_hal.h`, so the hardware layer (or the port's configuration header) may define it.

| id | name | default | when a port defines it | checked by |
|---|---|---|---|---|
| H7 | `LINP_SCI_ACK(p, flag)` | `LINP_WR(p, LINP_SCI_ASR1, flag)` | the register that holds the break, bit-error and edge flags also holds control bits (a plain write of the flag would clear them) | the build; `engine_switches.py` (every build of `c/dc_engine.c`) |
| H8 | `LINP_HAS_BIT_ERROR` | 1 | 0: the UART has no bit-error flag. The engine then neither reads nor handles one, and an overrun while the node's own byte is on the bus is a read-back error (a lost echo is the only sign of a collision). | the build (values 0 or 1); `engine_switches.py`, scenario `overrun_while_sending` |
| H9 | `LINP_HAS_BREAK_WINDOW`, with `LINP_SCI_SEQ_BREAK_DETECT(p)` and `LINP_SCI_SEQ_FRAME_WINDOW(p)` | 0 | 1: the break detector hides bytes while it is on. The engine calls the detector-on sequence whenever its mode becomes idle and the frame-window sequence for every other mode but off. A limit of this version: the commander's mode HB (its break sent, the echo awaited) is one of those other modes, and a break flag in HB is cleared unread, so on a UART that reports its own break only through the detector's flag HB ends only by a bit error. H9 1 serves a responder; a port that is also a commander keeps H9 0 and handles the break in its hardware layer, until HB takes the break flag with H9 (a later change of the shared engine). | `engine_switches.py`, scenario `break_window` |
| H10 | `LINP_CUT_FRAME` | `LINP_CUT_DETECTOR` | with H9 1: what a `0x00` with a framing error inside the frame window is. `LINP_CUT_RELOCK`: a short response (a response byte had come) or a framing error, then idle. `LINP_CUT_FE00`: the same, then the character is taken as the break. | the build (`LINP_CUT_FRAME` other than the detector needs H9 1); `engine_switches.py`, scenario `cut_frame` under both policies |
| H11 | `LINP_EDGE_ACTIVITY` | 0 | 1: an RxD edge flag the engine clears counts as bus activity | `engine_switches.py`, scenario `edge_activity` |
| H12 | `LINP_SCI_SEQ_PUT(p, b)` | `LINP_WR(p, LINP_SCI_DRL, b)` | writing the data register needs a status read first | the build |
| H13 | `LINP_SCI_EDGE_TAKE(p)` | 0 | read and clear the edge flag in the lite adapter's tick (a detector that hides bytes, H9) | not checked by a tool: only a port with H9 needs it, and its own suite shows the idle count restarting |
| H14 | `LINP_INIT_REFUSED_HW()` | 0 | non-zero: the lite adapter's `lite_port_init` refuses (a clock gate is off) | not checked by a tool: a port's own suite tests its refusal |
| H15 | `LINP_SCI_TX_DONE(p)` | undefined | with H9 1: non-zero when the transmitter is idle. The engine keeps the detector on while its wake-up pulse goes out (mode WK: no echo comes, and a break that meets the pulse is flagged), the lite adapter's tick ends WK when this is non-zero, and in the other modes with the detector off a break flag is only cleared. Only the lite adapter uses it: the CPU side of the ring build (`linp_cpu.c`) does not end WK by it, so a ring-build port with H9 1 ends WK in its own hardware layer until WK ends by `LINP_SCI_TX_DONE` in `linp_cpu.c` (a later change of the shared engine) | not checked by a tool: only a port with H9 needs it, and its own suite shows WK ending and the break that meets the pulse taken |

### 2.3 The part header

A target build takes the part's registers from the header the project's toolchain or SDK provides: the project selects the part there. The S08PA, S12X/XGATE and LPC55
ports and the S12 SCI port's lite build do; the S12 SCI port's open-core build takes them from its own part tables.

| id | rule | checked by |
|---|---|---|
| PH1 | A target build includes the project's part header by name (a toolchain's `derivative.h`, an SDK's `fsl_device_registers.h`), used where it is installed, never copied into the repository (M4: `[[toolchain_supplied]]`), and reaches every register, base and interrupt number by the header's name. A port whose register header is its own (M4: `[[own]]`, generated from the reference manual) includes that header instead, and PH2 and PH3 hold for it as they do for the toolchain's. | each port's suite (the target branch against a stand-in of our own); the build |
| PH2 | An instance or a module the port uses that the selected part does not have stops the build with an `#error` that names it. | each port's suite (a stand-in without the instance) |
| PH3 | The port's own tables (written from the reference manual, the host models' facts) agree with the header wherever both have a fact: addresses, bits, vectors. | `tools/check_part_header.py PORT --header FILE` (`tools/part_header/PORT.toml`); at compile time where the compiler can compare (an SDK header), on the target build's link map where it cannot (the S08PA port's record) |

## 3. The switches

Set by the port's configuration header (which every wrapper includes first) or the application's `-D`. Every switch's default is the engine as the three ports written before the switches (`s12x-xgate`, `s12-sci`, `lpc55-flexcomm`)
have it, and with every switch at its default each of their builds compiles to the same tokens as before the switches existed (section 10).

| id | switch | values (default first) | effect |
|---|---|---|---|
| W1 | `LINP_DIRECT_CALL` | 0, 1 | 1: no rings, no epochs, no frame sequence. The engine latches at most two events per SCI-flag handler and hands them to the adapter (`LINP_DC_DELIVER`) when the handler returns; a command is `linp_engine_op(p, op, a, n, d)`. |
| W2 | `LINP_ROLE_SET` | `LINP_ROLES_BOTH`, `LINP_ROLES_RESPONDER` | responder only: the commander's modes, fields and the header command are compiled out; with W1 the response is sent from the receive buffer |
| W3 | `LINP_ONE_INSTANCE` | 0, 1 | 1: one interface, the block has no `base`, `sci`, `slot` (H6) |
| W4 | `LINP_COUNTERS` | 2, 1, 0 | the engine's counters: the full block (46 bytes), the common set (28 bytes: breaks, frames, eight error counters), none |
| W5 | `LINP_NO_ID` | 0 (ring build), 0xFF (direct-call) | the id on a header-phase event that names no frame (a framing error in the header, a sync error) |
| W6 | `LINP_IRQ_MODEL` | from the build (section 4) | the interrupt model the port declares |

**Settings every new port decides.** Three settings of `linp_config.h` predate the switches above. Their defaults are the XGATE port's, so a port whose engine runs on
its CPU sets them in its configuration header:

| name | default | what a CPU-engine port sets, and why |
|---|---|---|
| `LINP_ENGINE_ON_XGATE` | 1 | 0: the engine runs in the CPU's interrupts. Left at 1, a direct-call build stops with R1's message ("the XGATE cannot call the CPU"), and a ring build is taken as raised with a doorbell (I1) |
| `LINP_TRACE_DEPTH` | 16 | the trace ring's entries (a power of two), or 0 for none. Each entry is 6 bytes in `linp_glob` (8 + 6 x depth bytes, `linp_shared.h`'s size check), and `linp_glob` exists even in direct-call mode while the engine's trace is on. A RAM-budgeted port sets 0 |
| `LINP_XG_TRACE` | 1 | 0: the engine writes no trace entries (its code is smaller). With `LINP_TRACE_DEPTH` 0 the engine's trace is off whatever this says |

**The RAM cost of the trace.** At the defaults the trace ring is 8 + 6 x 16 = **104 bytes** of RAM (`linp_glob`), and the engine's code carries the trace writes.
Both are instruments for bring-up, not for a product: a port whose RAM is tight (an 8-bit part, or any port whose application states a RAM budget) ships with
`LINP_TRACE_DEPTH` 0 and `LINP_XG_TRACE` 0 in its configuration header, and a bench build may turn them on. The S08PA ships with both at 0 and the S12 SCI lite
build with `LINP_TRACE_DEPTH` 0 (which turns the trace off whatever `LINP_XG_TRACE` says); the open-core ports keep the defaults (their host builds set a deeper
ring for the tests).

| id | rule | checked by |
|---|---|---|
| T1 | A port whose `cpu` is an 8-bit one ships with `LINP_TRACE_DEPTH` 0: in force in its engine unit when the portspec's defines do not set it. | check_port `settings` T1; not checked by a tool for other ports: whether RAM is tight is the application's budget, which no file of the port states |

The engine's block in direct-call mode (`ports/common/engine/include/linp_inst_dc.h`) is 22 bytes for a responder on one interface without counters, 50 with the common
set; `engine_switches.py` checks the size of each of the seven builds it runs.

**Refused combinations** (each stops the build with its own message; `engine_switches.py`, `EngineRefusedCombinations`, compiles each, and each with the combination
made right):

| id | combination | why |
|---|---|---|
| R1 | W1 1 with the engine on the XGATE | the XGATE cannot call the CPU |
| R2 | W1 1 in a raised build, or with W6 not one level | in direct-call mode the engine's interrupt runs the core |
| R3 | W1 1 with the open-core adapter `linp_cpu.c` | the open core calls the driver from its callback, its tick and the main loop; a direct-call form of it has no design yet |
| R4 | W3 1 without W1 1, or with more than one `LINP_SCIn_ENABLED` | |
| R5 | `LINP_CUT_FRAME` other than the detector without H9 1 | without a break window the hardware's break flag reports the break |
| R6 | W4 below 2 without W1 1 | the open-core adapter's diagnostics read the full counter block |
| R7 | a value outside a switch's list | |
| R8 | W6 declared and not the build's (one level declared on the XGATE or in a raised build; raised declared where there is no doorbell) | |
| R9 | the lite adapter without W1 1; `LINP_LITE_INTERFACES` other than 1 or 2; 1 with other than one SCI enabled; 2 with `LINP_ONE_INSTANCE` 1 or no SCI enabled | the lite core decides inside the event; the adapter serves the core's interfaces: one on the build's SCI (the default with one SCI enabled), or two on the SCIs their inits name (the default with more) |

## 4. The interrupt model

| id | rule | checked by |
|---|---|---|
| I0 | A port is one of two forms. **One level** (`LINP_IRQ_ONE_LEVEL`): the driver's interrupts, the core's callback and timeout service and the application's scheduler tick run at one interrupt level and never preempt one another. **Raised with a doorbell** (`LINP_IRQ_RAISED_DOORBELL`): the driver's interrupts may run above that level, call nothing of the core, and a doorbell interrupt at that level serves the core's side. A driver interrupt below the core's level is never allowed. | the build (the S12 SCI hardware layer refuses a level below; R2, R8); not checked by a tool for a new port's levels: the port's own configuration must refuse them |
| I1 | `LINP_IRQ_MODEL` follows from the build unless the port declares it: the engine on the XGATE, or `LINP_RAISED` 1 from the hardware layer, is raised with a doorbell; every other build is one level. Direct-call mode requires one level. | the build (R2, R8); check_port `irq-model` I1, for every build the portspec lists |
| I2 | The port declares its model: in a schema 2 manifest (`interrupt_model`), else in its portspec. It is the model of the port as shipped. A port that declares none fails. | check_port `irq-model` I2 |

| I3 | **Every context that calls the LIN core is a core context**, and core contexts never preempt one another: the core's scheduler tick (`l_sch_tick`, and any layer above the core whose own tick calls it), the core's callback and timeout service, and the main-loop calls of the core's API inside their critical section. A layer above the core that requires "one interrupt level for every context that calls into it" therefore names the same level as the core's contexts. **The driver's interrupt that runs the core's callback is a core context and shares that one level**: at it exactly, never above it (it would preempt `l_sch_tick` in the middle of the core's state) and never below it (I0). The raised form is the one way to put the driver's interrupts above that level: they then call nothing of the core, and the doorbell interrupt that serves the core runs at the one level. | the build, per port (below); check_port `irq-model` I1, I2 for the declared form; not checked by a tool: that the application's own tick, and a layer's above the core, run at the level the port's configuration names (the application's vector set-up), which the port's diagnostics read back where the part has levels (`d.xgprio`) |

The ports, from their own sources:

* `lpc55-flexcomm`, one level (raised is refused). One NVIC priority, `LINP_NVIC_PRIO`, is "the NVIC priority of the LIN interrupts and of every other context
  that calls the core" and has no default: the application names it (`LINP_NVIC_PRIO` in `ports/lpc55-flexcomm/include/linp_flexcomm_config.h`, whose `#error`
  stops a build without it); `LINP_RAISED` stops the build (its `#error` in the same file). The port writes that priority for each slot's Flexcomm interrupt and for
  the tick's CTIMER interrupt (`linp_hal_irq_route_sci` and `linp_hal_irq_route_setup` in `ports/lpc55-flexcomm/src/linp_hal_flexcomm.c`, through `nvic_set_priority`),
  and its routines run the engine and then the core's callback in the same interrupt (the header comment of `ports/lpc55-flexcomm/src/linp_isr_flexcomm.c`).
* `s12-sci` on the MC9S12XET256, one level by default, raised as an option. The SCI and tick levels default to the RTI's, the level of the interrupt that calls
  `l_sch_tick` (`LINP_SCI_IRQ_LEVEL`, `LINP_TICK_IRQ_LEVEL` and `LINP_RTI_IRQ_LEVEL` in `ports/s12-sci/include/linp_s12sci_config.h`). A level above the RTI's makes the
  build raised (`LINP_RAISED` in `ports/s12-sci/include/linp_hal_s12sciv5.h`), with a doorbell at the RTI's level (`linp_hal_irq_route_setup` in
  `ports/s12-sci/src/linp_hal_s12sci.c`); a level below it stops the build (the `#error` "a LIN interrupt below the RTI's level" in `linp_hal_s12sciv5.h`).
* `s12-sci` on the MC9S12G96, and its lite build, one level by the hardware: the part has no interrupt priority levels (`LINP_PART_HAS_INT_LEVELS` 0 in
  `ports/s12-sci/include/linp_part_g96.h`), so a raised build stops (the `#error` for `LINP_RAISED && !LINP_PART_HAS_INT_LEVELS` in `linp_hal_s12sciv5.h`); the interrupts
  are served in vector order and never nest.
* `s12x-xgate`, raised with a doorbell: the engine runs on the XGATE, above every CPU level, and calls nothing of the core; the five XGATE-to-CPU routines that
  serve the core run at `INT_XGPRIO`, which must equal the level of the interrupt that calls `l_sch_tick` (the header comments of
  `ports/s12x-xgate/src/linp_isr_s12x.c` and `ports/common/engine/src/linp_cpu.c`).
* `s08pa-sci`, one level by the hardware: the HCS08 has one interrupt level, the I bit, and neither routine clears it (`ports/s08pa-sci/DESIGN.md` section 2;
  the header comment of `ports/s08pa-sci/src/linp_isr_s08pa.c`).

So no port of ours runs the core's callback at a level other than that of the code that calls `l_sch_tick`, and the two forms are the only two. **What one level
costs.** The driver's pass (the engine, the core's callback and, for a responder, its decision and the copy of the response) runs ahead of every other interrupt at
that level; on a part without levels (the HCS08, the G96) that is every interrupt of the application. A one-level port states its longest pass (section 13) so the
application can budget it. In the one-level form the receive overrun (`ovr`), merged ticks (`tick_merged`) and, on the LPC55, late breaks (`brk_late`) are the
counters that show the level is too crowded.

## 5. The two engine forms and the seams

**Ring build** (`LINP_DIRECT_CALL` 0, the open core): the engine posts events into a ring and takes commands from one; the CPU side `linp_cpu.c` is the open core's
`LIN_DRV_*` adapter; the port's interrupt routines call `linp_engine_sci(p)` and `linp_engine_tick()` and then the CPU side's hand-off and tick (or a doorbell does).
**Direct-call build** (the lite core): `linp_engine_sci(p)` delivers the events itself; the lite adapter `linp_adapt_lite.c` is the seam; the port's timer interrupt calls
`linp_adapt_lite_tick()` after acknowledging its timer.

| id | rule | checked by |
|---|---|---|
| S1 | An open-core port defines exactly once each of the 19 symbols of the contract table in [`BENCH.md`](BENCH.md) ("The symbols a port must define"); a lite-core port defines the 11 `lite_port_*` functions and `lite_cs_enter`, `lite_cs_leave` of [`../lite/include/lite_seam.h`](../lite/include/lite_seam.h). | check_port `seam-link` S1, against the core and three generated configurations (two commanders, two responders, one interface with an inert one) |
| S2 | A port defines no other global name outside `linp_*` and `LINP_*`, except the functions its seam header declares. | check_port `seam-link` S2 |
| S3 | The vendored tree links with the core and each configuration with no undefined and no duplicate symbol (the register model's functions and the application's board hook stand in). | check_port `seam-link` S3 |
| S4 | Direct-call: an operation never delivers an event from inside itself, and the latch is empty when the interrupt returns; at most two events per handler. | `engine_switches.py`, scenarios `ops_post_nothing` (every operation in every mode) and every scenario's latch check |
| S5 | Direct-call: the decision (send, receive, ignore) is taken only inside the PID event and only once; a frame the core did not decide is ignored. A command the core gives from inside an event stands. | `engine_switches.py`, scenarios `decision_once`, `safety_net`, `command_inside_event` |
| S6 | The lite adapter: event numbers pass unchanged; the id of `BREAK_OK`, `SYNC_OK`, `PID_ERROR`, `WAKEUP` and of a header-phase error is `LITE_ID_NONE`; the activity event comes at most once per tick that saw a byte or an edge, in every mode but sleep, before the core's timeout service; `lite_port_init` refuses an interface other than 0 (with two interfaces: other than 0 or 1), a UART the build does not enable or, with two interfaces, one bound to the other interface, a rate other than 19200 bit/s, a commander in a responder-only build, and a bus clock that gives no divisor within 1.5 % (0.5 % for a commander). | the build (the event numbers and the divisor are compile-time checks); `lite_dc.py`: every lite bench scenario with the responder on the engine (the S12 SCI register model) and the commander on the bench's model, at interrupt latencies of 0, 25 and 100 us, plain and sanitized |
| S7 | The seam's own rules (`lite_seam.h` rules 1 to 5; the `LIN_DRV_*` contract of `BENCH.md`). | as the cores' own tests check them (`tests/test_lite_bench.py`, `tests/test_bench.py`, the port suites) |

## 6. The manifest

`ports/<mcu>/MANIFEST.toml` is the port's record of the files an integrator needs. The vendoring copies its `[[files]]` and ignores every other key.

| id | rule | checked by |
|---|---|---|
| M0 | Schema 1 (every manifest): `schema`, `port` (the directory under `ports/`), `title`; `[[files]]` groups of exactly `from` (under `ports/` or `tests/stubs`), `to`, `names`, `what`, every named file existing, no two landing on one vendored path; `[external]` headers each with a reason. | check_port `manifest` |
| M1 | Schema 2 adds `core` (`"open"` or `"lite"`), `cpu`, `part`, `toolchain`. | check_port `manifest` M1 |
| M2 | `interrupt_model`: `"ONE_LEVEL"` or `"RAISED_DOORBELL"` (and I2). | check_port `manifest` M2, `irq-model` I2 |
| M3 | `[switches]`: only switches of section 3. | check_port `manifest` M3 |
| M4 | `[[toolchain_supplied]]`: `name`, `role` (`derivative-header`, `start-up`, `device-source`: the part's register definitions as a source file, or `runtime-library`: the compiler's run-time library), `use = "in place"`; a file the toolchain installation provides is used where it is installed and is **never** in the repository. **`[[own]]`** (version 1): a port's own register header (`role = "derivative-header"`) or start-up file (`role = "start-up"`), `name`, `path` (under the port's directory, shipped by a `[[files]]` group) and `source`, the reference manual and its revision the file is generated from, which the file names in its text. An own file is generated from the reference manual, which it names as its source. A build has one register header and one start-up file: a role is either own or toolchain-supplied. An own register header still meets PH2 (an instance or a module the selected part lacks stops the build with an `#error` that names it: the header names the parts it covers, and the hardware layer refuses any other) and PH3 (where the project's toolchain has a header of the same part, `tools/check_part_header.py` compares the two). | check_port `manifest` M4 (no toolchain-supplied file is tracked; an own file exists, is shipped, names its source, and its role is not also toolchain-supplied); not checked by a tool: how an own file was generated |
| M5 | `[[resource]]`: `kind` (uart, timer, timer-channel, clock-gate, pin-route), `instance`, `what`; a resource a configuration chooses has `selected_by = "MACRO=VALUE"` and the port's configuration has that value. | check_port `manifest` M5 |
| M6 | `[[isr]]`: `vector` (the toolchain's vector name or the part's number, as the hardware layer names it) and `routine`, which the port's sources define. **A vector list kept by hand** (version 1: a table in the port's `INTEGRATION.md`, a `vectors.json`, a C vector table) is checked against `[[isr]]`, never copied from it: the manifest names it (`vector_list`, a path under the port's directory). A `.json` list (`{vector: routine}`) must be the `[[isr]]` list pair for pair; any other file must name every `[[isr]]` routine and no other name with the routines' prefix (`isr_prefix`, default `LINP_isr_`): for such a file the names are checked, and the pairing is checked for a `.json` list only. The S08PA, S12 SCI, XGATE and LPC55 ports name their `INTEGRATION.md` (its vector table). | check_port `manifest` M6 |
| M9 | `[clock]` (version 1): `constant`, `default`, `set_by`, `tolerance` (section 12). | check_port `clock` K1 to K5 |
| M7 | `[board_hook]`: only `linp_board_lin_pins` and `linp_board_lin_phy`, each `{ required = true or false }`. | check_port `manifest` M7 |
| M8 | Every file of the port's `include/` and `src/` is named; every quoted include of a shipped file is shipped, in the core, or declared `[external]` (and then only under an `#if`). | the vendoring's own check for an open-core port (not published); check_port `manifest` M8 for a lite-core port (the core is `lite/include`) |

Every port's manifest is schema 2. A schema-2 manifest written before version 1 has no `[clock]` and fails K1; every port of the repository has one.

## 7. The board hook

| id | rule | checked by |
|---|---|---|
| B1 | A port whose part has a pin-routing choice has `include/linp_board.h` declaring exactly `void linp_board_lin_pins(unsigned slot);` (pin routing and pad set-up, called at each init of the slot before the UART is touched) and, only behind `#if defined(LINP_BOARD_HAS_PHY_HOOK) && LINP_BOARD_HAS_PHY_HOOK`, `void linp_board_lin_phy(unsigned slot, unsigned on);` (the transceiver's enable). | check_port `board-hook` B1 |
| B2 | The header declares nothing else: board facts (pins, the transceiver, an inverting path) are the application's, in its implementation of the hook. | check_port `board-hook` B2 (the header: no other declaration, variable, type or macro beyond its include guard and the transceiver hook's `#if`); not checked by a tool for the port's sources, whose pin and transceiver names a reviewer reads |
| B3 | A port whose portspec says `board_hook = "none"` has no such header. | check_port `board-hook` B3 |

## 8. The common counter set

One set every port fills from counters it already keeps, so one console command and one soak script serve all ports: ticks, breaks, frames received and sent, framing,
overrun, noise, checksum, read-back, header, short response, wake-ups, ticks merged and lost, the longest engine run, the longest decision, the node state and (version 1)
the bit-error interrupts, 18 counters; bit `i` of the presence mask is counter `i` in that order, so the bit-error count is bit 17 and every version-0 mask keeps its
meaning. A counter a port does not keep is **absent**, said by the presence mask, never reported as zero.

| id | rule | checked by |
|---|---|---|
| C1 | Each counter the table maps for the port is a field of the port's diagnostics of at least the set's width (32 bits for breaks and frames, 8 for the node state, 16 for the rest). | check_port `counters` C1 |
| C2 | The table says, for every counter of the set, which field fills it or that it is absent. Open-core ports fill all 18 (mask 0x3FFFF); a direct-call port with `LINP_COUNTERS` 1 fills the eleven engine counters and the core's node state (mask 0x10FFE), with `LINP_COUNTERS` 2 the same and the bit-error count where C3 allows it (mask 0x30FFE), and with `LINP_COUNTERS` 0 the node state only (mask 0x10000). The check reads the port's `LINP_COUNTERS` from its portspec's defines, else from its engine unit. | check_port `counters` C2 |
| C3 | The bit-error count (`berr`: bit-error interrupts the engine took, a superset of the read-back errors it caused plus those with nothing in flight) is kept only where the UART has the flag (`LINP_HAS_BIT_ERROR` 1, H8) and the counter block has the field (`linp_diag_cnt_t.berr` of an open-core port, `linp_xgcnt_t.berr` of a direct-call port with `LINP_COUNTERS` 2). A port without the flag (the S08PA: `LINP_HAS_BIT_ERROR` 0, its read-back is the engine's echo compare, counted in `rdbk`) or a direct-call port with the common block (`LINP_COUNTERS` 1, which has no such field) reports it **absent**. On the LPC55 the flag is the port's echo watchdog (`ports/lpc55-flexcomm/include/linp_hal_flexcomm.h` line 35: nothing came back), so its count means "a byte sent whose echo never came". | check_port `counters` C1 (the field and its width), C3 (a table that maps it on a port without the flag fails) |

The table is in `tests/ports/common/counters.py`. Reading the set at run time (the console command) is not part of version 1.

## 9. Layering

| id | rule | checked by |
|---|---|---|
| L1 | The shared sources (`ports/common/engine`, `ports/common/hal`) name no part of any port, reach no register by address, and hold no assembler. | check_port `layering` L1 (the union of every portspec's `part_names` and `register_names`, at the start of a name and after each `_` inside one; an address `0x0NNNU` or one in a portspec's `register_pages`); the S12 SCI and LPC55 suites' own lints |
| L2 | No file of a port includes a file by a path. | check_port `layering` L2 |
| L3 | The port's interrupt routines (the portspec's `isr`) touch no register and no shared field, and call the engine. | check_port `layering` L3 (no `LINP_RD`/`LINP_WR`, `LINP_SCI_*` hook, accessor named `*_RD`/`*_WR`, `volatile`, member access, or name of the port's `part_names` and `register_names`) |
| L4 | Assembler only in the hardware-layer files the portspec names (`asm_in`). | check_port `layering` L4 |
| L5 | The engine stays in the restricted C its smallest target needs (unsigned char and short arithmetic, no division, no recursion, no function pointers). | the XGATE subset check (`tests/ports/s12x-xgate/check_xgate_subset.py`) for ring builds; for an 8-bit cpu, check_port runs `tests/review/lite/hcs08_audit.py` over the engine, the adapter and the port and lists its findings (a list for a reviewer, never a failure) |

## 10. Changing the shared engine

| id | rule | checked by |
|---|---|---|
| E1 | A change to a shared source keeps every existing build's preprocessed tokens unless it says it changes them: a new behaviour goes behind a switch whose default branch is today's text, or is a macro that expands to today's tokens. | `tests/ports/common/identity.py --base <rev>`: the tokens of every translation unit of every configuration the port suites build, of the eleven LPC55 target configurations and of the integrator builds, compared between two revisions; and the vendored trees file by file (a moved shared file byte for byte, a port's own file in all but comments and `#error` text, and a shared file the change names (`--allow-level2`) token for token in every branch of its old switches once the macros new since the base are resolved to their defaults). Its self-test changes one statement and must fail. A change under an old switch (one the base has) names it: `--changed-switch NAME=VALUE` compares the allowed files with NAME at the kept VALUE in both copies, in every combination of the other switches; a switch new in the step with a conditional default is `--new-switch NAME=VALUE`. A build whose output the change alters is listed, never excused by a switch: `--changed-units` for units changed as a whole (a target build moved to the part header), `--accept FILE` for the token hunks a unit may differ by; every other difference fails. Level 1 includes the lite core's direct-call builds. |
| E2 | Every field of a ring build's shared block has one writer, tagged `W:CPU`, `W:XG` or `W:INIT`; a direct-call block's fields are all the engine's (`W:ENG`). | `tests/ports/s12x-xgate/check_single_writer.py` (ring builds; it reads the switch blocks as the ring build has them) |
| E3 | No shared or port source uses `__FILE__`, `__LINE__`, `__DATE__`, `__TIME__` or `__COUNTER__`. | `tests/test_ports_common_design.py` |

## 11. Running the port check

```sh
python3 -I tools/check_port.py lpc55-flexcomm                 # every check and the port's suite
python3 -I tools/check_port.py s12-sci --no-suite --json out.json
```

The portspec (`tests/ports/<mcu>/portspec.toml`) gives the check what it cannot read from the manifest: the host build's defines, the register model's directory,
the unit that compiles the engine, the interrupt routines' file, the files allowed assembler, the port's part-name pattern and its part header's register names
(`part_names`, `register_names`) and register pages (`register_pages`), the board-hook requirement, the builds
whose interrupt model is checked, the suite and its module, and the latency sweep.

## 12. The start-up clock and trim

The baud divisor and the tick are computed at build time from one number, the clock the UART and the tick timer count. That number is a **build constant the
application owns**: the application sets up the clock source and its trim (and, where the part has them, the FLL or PLL, its lock wait and the flash timing) before
it initialises the LIN interface, and the port takes the resulting clock as that constant. The port does not set up, trim or measure the clock.

| id | rule | checked by |
|---|---|---|
| K1 | The manifest's `[clock]` names the build constant (`constant`: `LINP_BUS_HZ`, or the port's equivalent from which the port defines `LINP_BUS_HZ`, as the LPC55's `LINP_FC_HZ`), its `default` (`"none"`: a build that does not define it stops; or the value the port gives it), who sets the clock up (`set_by`) and its `tolerance` statement (K5). | check_port `clock` K1 |
| K2 | **The application owns the clock source and its trim** (`set_by = "application"`). The port never writes the oscillator, the FLL or PLL, the internal reference's trim or the system clock dividers, and never waits for a lock. It may select and divide the function clock of a module it uses from a source the application leaves running (the LPC55's `LINP_FC_CLKSEL` and `LINP_FC_CLKDIV`, from the 12 MHz FRO by default), and it may read a clock gate and refuse to start when it is off (the S08PA's `SCG_C1`, `SCG_C3`). | check_port `clock` K2 (the declaration); not checked by a tool: that the port's sources write no clock register (the names differ per part; the register writes are in the hardware layer, L3, where a reviewer reads them) |
| K3 | `LINP_BUS_HZ`, which the divisor is computed from, has the value of the constant in the port's build. | check_port `clock` K3 (the engine unit preprocessed) |
| K4 | **The constant is the truth or the baud rate is wrong.** The build checks that the stated value gives 19 200 bit/s within 1.5 % (a responder) or 0.5 % (a commander) (S6, the open core's `LIN_DRV_Init`), but it cannot see a stated value that is not the clock the part runs at: then every bit is off by the difference. An S08PA build for a 16 MHz bus (divisor 52) on a part whose application has trimmed its reference for a 16.5888 MHz bus (864 x 19 200) sends 3.85 % fast by the arithmetic, outside LP-2.1 (observed on a part; no published record); built for 16.5888 MHz, the divisor is exact. A port's `default` is what its configuration gives when the application does not define the constant. **A port written against version 1 gives none** (`default = "none"`, as the S08PA's `#error`): a default that is not the board's clock is a wrong rate no build stops. The ports written before version 1 keep their defaults for now, except the S12 SCI port's MC9S12G96 builds, full and lite, which give none: the build stops with an `#error` that names `LINP_BUS_HZ` (`ports/s12-sci/include/linp_s12sci_config.h`; `ports/s12-sci/LITE.md` section 10). The XET256 and XGATE builds keep the engine's 48 MHz, a bus clock the part runs at; an application that runs its S12X at another bus clock (24 MHz, say) defines `LINP_BUS_HZ`, or every bit is off by the ratio; the LPC55's 12 MHz (`LINP_FC_HZ`) stays, because it is the frequency of the clock the port itself selects by default (the 12 MHz FRO, `LINP_FC_CLKSEL` 2, `LINP_FC_CLKDIV` 0), a fact of the port rather than a guess at the board; it is wrong only when an application changes that select or divider and not `LINP_FC_HZ`. | check_port `clock` K4 (the declared default is what the build without the constant gives, or the build stops with a message that names it); a default fails every port except the three builds written before version 1 that keep one (`s12x-xgate`, `s12-sci`'s open-core build on the XET256, `lpc55-flexcomm`), which the check lists |
| K5 | **The port states its baud tolerance** against LP-2.1 (a responder within 1.5 % of 19 200 bit/s, a commander within 0.5 %): for each clock source it supports, the divisor's error plus the clock's own error over a stated temperature range, and how each figure was worked out (calculated from the data sheet, or measured, with the record). Where the internal clock cannot hold the limit over the product's range, the statement says so and gives the range where it can. `tolerance` names the section of the port's document that holds it. The S08PA's (`ports/s08pa-sci/DESIGN.md` section 3.1): the divisor's +0.16 % at 8, 16 and 20 MHz plus the trimmed internal clock's 1 % from 0 to 70 °C and 2 % over the full range; so a build on the internal clock meets LP-2.1 from 0 to 70 °C only, and on a product whose ambient range is -30 to +50 °C, from 0 to +50 °C only. | check_port `clock` K5 (the section exists and gives a percentage and a temperature in °C); **a warning** for `s12x-xgate`, `s12-sci` (its open-core build) and `lpc55-flexcomm`, which state the divisor's error but not their clock's error over temperature (`tolerance = "not stated"`); "not stated" fails any other port |
| K6 | **A crystal or ceramic resonator** is one answer where the internal clock cannot hold the tolerance over the product's range; re-synchronising a responder's baud rate to each frame's sync field is the other, not yet in this contract. A port that supports one says so in its tolerance statement (a row with the crystal's figure) and in a build switch where the port's behaviour depends on it (the S08PA's `LINP_S08PA_CRYSTAL`, which allows the cut-frame policy `LINP_CUT_FE00`, H10); the pins the crystal takes and the application's clock set-up for it are the board's and the application's. | not checked by a tool: K5 checks that the statement exists; whether a board has the crystal is a board fact |
| K7 | **The port never trims or touches the clock in a product build.** A trim of the clock for one unit (for example a per-unit trim of an internal reference so that its bus lands on a divisor-friendly frequency) is a **bench aid**: it lives in a bench image outside the port's shipped files, the run's record states it as a bench aid and names the unit, and it is never offered as a product design. A trim the application stores at production (a programmer's stored trim value that the application copies into the trim registers at start-up) is the application's clock set-up, and the port's constant is the frequency that trim gives. | not checked by a tool: a bench image is outside the port's `[[files]]` (M8 and the vendoring check what the port ships); the record's reviewer reads the record |

## 13. The timing budget

**A budget, not a measurement.** Nothing in this section is a limit a check enforces: the host models have no instruction time. It says what a port must stay
under, what has been measured on a part and what has not.

* **One byte time.** At 19 200 bit/s a byte is 520.8 us (ten bits of 52.08 us). A UART with one receive buffer behind the shift register (the S12 SCI, the S08
  SCI) completes the next character one byte time after it flags the last, so the interrupt that reads it must run within that time: the longest pass of the LIN
  interrupt (the engine, and in the one-level form the core's callback, a responder's decision and the copy of the response) **plus the longest other interrupt
  at that level** must stay below one byte time, with margin. An overrun is counted (`ovr`), never silent. The LPC55's receive FIFO holds more (8.3 ms of bytes,
  `ports/lpc55-flexcomm/DESIGN.md` section 7), so there the budget is the 0.68 ms break-order window of its section 5.3.
* **The tick.** The core's timeout service runs in the tick interrupt every `LINP_TICK_US` (500 us); a tick pass longer than the tick period merges ticks
  (`tick_merged`), and the open-core ports count what the core's timeouts ran slow by (`tick_lost`).
* **Measured on a part, in this repository:** the XGATE port on an MC9S12XET256 over a one-hour soak: the engine's longest XGATE thread run `thr_max` 9 us and
  the time from the PID event to the core's decision `dec_max` 268 to 274 us (`tests/results/s12x-xgate/2026-10-20-xet256/RECORD.md`, its soak paragraph). The LPC55 port as a commander: `dec` at most 3 932 counts of 41.67 ns
  (164 us) in a 645 s soak (`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/RECORD.md`). The S08PA bench image: 182 to 196 bytes of its 320-byte stack in
  use, for the image as a whole (`tests/results/s08pa-sci/2026-12-01-mc9s08pa32-class-responder/RECORD.md`).
* **Not measured:** the longest pass of the S12 SCI port (either part), the LPC55 port and the S08PA port, the stack depth of the S12 SCI and LPC55 ports on a
  part, and the decision latency of a direct-call port. Each is measured at the port's first hardware rung, or bounded from the compiler's listing, and reported with its build.

| id | rule | checked by |
|---|---|---|
| TB1 | A port states its longest LIN-interrupt pass and its tick pass against one byte time, measured on a part (with the record) or bounded from the listing, or says "not measured". | not checked by a tool: a budget until a bench measures it (the counters `ovr`, `tick_merged` and `tick_lost` show a broken budget in a soak) |

## 14. Not in version 1

* **Timing on a part as a checked limit**: section 13 is a budget; the measurements come with each port's hardware rungs.
* **The interrupt level a one-level port uses**: the port's configuration refuses a level below the core's (I0); that the application's own tick, and a layer above
  the core, run at the same level is the integrator's (I3).
* **A check that a port's sources write no clock register** (K2): it needs each part's clock register names as a list the check can read.
* **Reading the counter set at run time** (the console command; section 8).
* **A direct-call form of the open core** (R3) and a split of `linp_cpu.c` into an engine part and an adapter.

## 15. Changes from version 0

* Section 12, **the start-up clock and trim** (K1 to K7), and the manifest's `[clock]` (M9), with check_port `clock`; every port's manifest has a `[clock]`.
* Section 13, **the timing budget** (TB1), as a budget with what is and is not measured.
* Section 8: the **bit-error count** joins the common counter set as its 18th counter (bit 17 of the mask; C2's masks; C3).
* Section 3: the **RAM cost of the trace settings** and T1, with check_port `settings`.
* M4: the **`[[own]]`** register header and start-up file beside `[[toolchain_supplied]]`; PH1 names it.
* M6: a **hand-kept vector list** is checked against `[[isr]]` (`vector_list`); the four ports name their `INTEGRATION.md`.
* Section 4: **I3**, the level the driver's interrupt shares with every caller of the core, with the ports' facts.
* check_port: a `warning:` problem does not fail its check; the version-1 rules that a port written before version 1 does not meet are warnings for that port
  (K5 for `s12x-xgate`, `s12-sci`'s open-core build and `lpc55-flexcomm`), and those builds keep their default clock (K4), except the S12 SCI port's G96 builds, full and lite, which give none; the S12 SCI lite build also states its tolerance. The check lists these builds; any other port that
  gives a default clock or does not state its tolerance fails. The template (`ports/template/`) gives no default clock.
* Section 12 of version 0 ("Not in version 0") is section 14; its start-up clock item is answered by section 12, its timing item by section 13.
