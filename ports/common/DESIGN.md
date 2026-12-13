<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Shared port skeleton (`ports/common`): design

**Built.** The tree of section 2 exists; the three ports that existed before it (`s12x-xgate`, `s12-sci`, `lpc55-flexcomm`) compile from it, and their builds compile
to the same tokens and, for the eleven LPC55 target images, to the same bytes as before (section 12); the S08PA port, written after it, compiles from it too. Section 16 says where the built tree differs from this design; the contract a port is written against is
[`../../docs/PORT-CONTRACT.md`](../../docs/PORT-CONTRACT.md), which follows the code where the two differ. This is the design of the shared layer that
[`../s08pa-sci/DESIGN.md`](../s08pa-sci/DESIGN.md) section 6 asks for (items 1 to 7). The rest of this file is the design as it was written before the shared layer was built,
kept for its reasons; its present tense describes the tree before the move.

**Sources.** The byte engine and the CPU side as they are (`ports/s12x-xgate/src/linp_engine.c`, `linp_cpu.c`, `linp_seam.c`, `linp_data.c` and the headers of
`ports/s12x-xgate/include/`), the three ports that compile them (`ports/s12x-xgate/`, `ports/s12-sci/`, `ports/lpc55-flexcomm/`) with their `DESIGN.md`, `INTEGRATION.md` and
`MANIFEST.toml`, `ports/s12-sci/RAM-STRATEGY.md` section 3, the S08PA design and its register model (`tests/ports/s08pa-sci/`), the lite core and its seam
(`lite/include/lite_seam.h`, `lite/DESIGN.md`, `spec/lite-core.md`) and the build record `tests/results/lpc55-flexcomm/2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/`.
Tags: **[CODE]** read in the repository's sources at the time of writing; **[CALC]** arithmetic on figures named next to it; **[DESIGN]** a
choice this document makes, with its reason. `tests/test_ports_common_design.py` checks the facts of the tables marked *checked* against the sources, so this design and the
code cannot drift apart.

## 1. What the skeleton is, and what it is not

* **One shared engine directory**, `ports/common/engine/`, holding the byte engine, the open-core adapter (the CPU side), the seam helpers and the shared blocks, which today
  live in `ports/s12x-xgate/` and are reached by the other ports through include-path shadowing. Moved, not rewritten.
* **Compile-time switches** in that engine, each **off by default**, that give the S08PA port what it needs: direct-call delivery (section 4), a responder-only role set
  (section 5), the hardware-layer hooks of an SCI without bit-error detect and with a break detector that hides bytes (section 6), and smaller counter sets (section 9.5).
* **A lite adapter** (`linp_adapt_lite.c`, section 7) that binds the engine to the lite core's seam in direct-call form.
* **A port check and shared tests** (section 10), **a manifest schema 2 and a board hook** (section 11).
* **A byte-identity rule** (section 12): with every new switch off, each of today's builds compiles to the same bytes as before the move. The work stops if that cannot be shown.

It is **not**: a rewrite of the engine; a split of the CPU side into an engine part and an open-core adapter (one was proposed; it is left out here because it
would change the translation units of today's builds and with them their object code: section 14); a change of the `LIN_DRV_*` or lite seams; the unification of the
critical-section primitives or of the device facts (separate changes); direct-call mode for the open core (refused by the switch for now, section 4.7).

## 2. Layout

### 2.1 The tree after the move

```
ports/common/
  DESIGN.md                      this file
  README.md                      the status and how a port uses the tree (built)
  engine/include/                linp_config.h linp_diag.h linp_engine.h linp_proto.h linp_shared.h   (moved)
                                 linp_inst_dc.h                                                         (new: the direct-call block, section 4.5)
  engine/src/                    linp_engine.c linp_cpu.c linp_seam.c linp_data.c                       (moved)
                                 linp_adapt_lite.c                                                      (new: section 7)
  hal/                           linp_sci_v5.h                                                          (moved: the S12SCIV5 register sequences, used by two ports)
tests/ports/common/              the shared checks of section 10 (new)
tools/check_port.py              the port check (new)
```

### 2.2 Which files move *(checked)*

| file before the move | after the move | compiled by |
|---|---|---|
| `ports/s12x-xgate/include/linp_config.h` | `ports/common/engine/include/` | all three ports |
| `ports/s12x-xgate/include/linp_diag.h` | `ports/common/engine/include/` | all three |
| `ports/s12x-xgate/include/linp_engine.h` | `ports/common/engine/include/` | all three |
| `ports/s12x-xgate/include/linp_proto.h` | `ports/common/engine/include/` | all three |
| `ports/s12x-xgate/include/linp_shared.h` | `ports/common/engine/include/` | all three |
| `ports/s12x-xgate/include/linp_sci_v5.h` | `ports/common/hal/` | `s12x-xgate`, `s12-sci` |
| `ports/s12x-xgate/src/linp_engine.c` | `ports/common/engine/src/` | all three (the XGATE compiler for `s12x-xgate`) |
| `ports/s12x-xgate/src/linp_cpu.c` | `ports/common/engine/src/` | all three |
| `ports/s12x-xgate/src/linp_seam.c` | `ports/common/engine/src/` | all three |
| `ports/s12x-xgate/src/linp_data.c` | `ports/common/engine/src/` | all three |

**Stay where they are**, because only their own port compiles them: `ports/s12x-xgate/include/linp_hal.h`, `ports/s12x-xgate/src/linp_xgate_threads.c`,
`ports/s12x-xgate/src/linp_isr_s12x.c`; every file of `ports/s12-sci/` and `ports/lpc55-flexcomm/`, including the one-line wrappers (`linp_engine_s12sci.c`,
`linp_cpu_flexcomm.c`, ...) that include the shared sources **by base name**. Because the wrappers name the file and not its directory, the move needs no change to any wrapper's
code; only the build's include path changes.

### 2.3 The include-path rule

Today the S12 SCI and LPC55 ports put their own `include/` **before** `ports/s12x-xgate/include/` so that the shared sources' `#include "linp_hal.h"` finds the port's own
hardware layer and not the XGATE port's (the wrappers refuse the other order with `LINP_HAL_IS_S12SCI` / `LINP_HAL_IS_FLEXCOMM`). After the move **no port's include path
names another port's directory**:

| port | include path, in order |
|---|---|
| `s12x-xgate` | `ports/s12x-xgate/include`, `ports/common/engine/include`, `ports/common/hal`, then `ports/common/engine/src` for the sources the XGATE wrapper of the application includes |
| `s12-sci` | `ports/s12-sci/include`, `ports/common/engine/include`, `ports/common/hal`, `ports/common/engine/src` |
| `lpc55-flexcomm` | `ports/lpc55-flexcomm/include`, `ports/common/engine/include`, `ports/common/engine/src` |
| `s08pa-sci` (written after the move) | `ports/s08pa-sci/include`, `ports/common/engine/include`, `ports/common/engine/src` |

So each build has exactly one `linp_hal.h` on its path, and the shadowing hazard of today (a wrong order silently compiles the other port's hardware layer, caught only by
the wrapper's guard) is gone. The guards stay: they are the same text, and a future port might still put a wrong directory first.

### 2.4 The skeleton of a port (`ports/<mcu>/`)

Unchanged from `ports/template/`, restated with the names this design fixes:

```
ports/<mcu>/
  README.md  DESIGN.md  INTEGRATION.md
  MANIFEST.toml                  schema 2 (section 11)
  include/linp_hal.h             the port's hardware layer under the shared name: selects its config and its register layer, defines LINP_HAL_IS_<PORT>
  include/linp_<mcu>_config.h    build-time configuration, included first by every wrapper
  include/linp_board.h           the board hook's prototypes (section 11.2)
  src/linp_<part>_<x>.c          one-line wrappers that include a shared source after the port's config (engine, adapter, seam, data)
  src/linp_hal_<mcu>.c           the port's register code that is not a macro
  src/linp_isr_<mcu>.c           the interrupt routines: thin, host-compilable
tests/ports/<mcu>/
  portspec.toml                  section 10.1
  sim/                           the part's register model (the only per-port model code)
```

## 3. The switches

Every new behaviour of the shared sources is selected by one of these macros. Each has a default that is **today's behaviour**, given with `#ifndef` in `linp_config.h`
(the existing pattern), and each new statement in a shared source sits inside an `#if` on its switch whose off-branch is today's text. That is what makes the byte-identity
check of section 12 possible: with every switch at its default, the preprocessor output of every translation unit is the same token sequence as before.

| switch | values | default (today) | what it changes | set by |
|---|---|---|---|---|
| `LINP_DIRECT_CALL` | 0, 1 | **0** | 1: no rings, no epochs, no frame sequence; events go to the adapter at the end of each SCI-flag handler; commands are a function call (section 4) | the port's config |
| `LINP_ROLE_SET` | `LINP_ROLES_BOTH` (3), `LINP_ROLES_RESPONDER` (1) | **`LINP_ROLES_BOTH`** | responder only: the commander's modes, fields and command are compiled out (section 5) | the port's config |
| `LINP_ONE_INSTANCE` | 0, 1 | **0** | 1: one interface; `base`, `sci`, `slot` leave the block (the hardware layer uses constants); requires `LINP_DIRECT_CALL` 1 | the port's config |
| `LINP_COUNTERS` | 0 none, 1 the common set, 2 full | **2** | the engine's counter block (section 9.5) | the application |
| `LINP_HAS_BIT_ERROR` | 0, 1 | **1** | 0: no bit-error flag is read or handled; an overrun while sending is a read-back error (section 6.2) | the port's hardware layer |
| `LINP_HAS_BREAK_WINDOW` | 0, 1 | **0** | 1: the break detector hides bytes, so the engine calls the hardware layer's break-detect and frame-window sequences at its mode changes (section 6.3) | the port's hardware layer |
| `LINP_CUT_FRAME` | `LINP_CUT_DETECTOR` (0), `LINP_CUT_RELOCK` (1), `LINP_CUT_FE00` (2) | **`LINP_CUT_DETECTOR`** | what a `0x00` with a framing error inside a frame means (section 6.4); only meaningful with `LINP_HAS_BREAK_WINDOW` 1 | the port (S08PA: `RELOCK`) |
| `LINP_EDGE_ACTIVITY` | 0, 1 | **0** | 1: the engine counts an RxD edge flag it clears as bus activity (section 6.5) | the port's hardware layer |
| `LINP_NO_ID` | an id value | **`0U`** | the `id` the engine puts on an event of the header phase; the lite adapter sets `0xFFU` (`LITE_ID_NONE`) (section 7.2) | the adapter |
| `LINP_IRQ_MODEL` | `LINP_IRQ_ONE_LEVEL`, `LINP_IRQ_RAISED_DOORBELL` | per port (section 9) | declares the interrupt model; checked against the build (`LINP_RAISED`, `LINP_DIRECT_CALL`) at compile time | the port's config |

Combinations refused at compile time (`#error`, each with a host test that the build stops): `LINP_DIRECT_CALL` 1 with `LINP_ENGINE_ON_XGATE` 1 (the XGATE cannot call the
CPU); `LINP_DIRECT_CALL` 1 with `LINP_RAISED` 1 or `LINP_IRQ_MODEL` raised (the engine's interrupt would run the core above its level, section 9); `LINP_DIRECT_CALL` 1 with
the open-core adapter `linp_cpu.c` (section 4.7); `LINP_ONE_INSTANCE` 1 without `LINP_DIRECT_CALL` 1, or with more than one `LINP_SCIn_ENABLED`; `LINP_CUT_FRAME` other than
`LINP_CUT_DETECTOR` without `LINP_HAS_BREAK_WINDOW` 1.

## 4. Direct-call mode (S08PA item 1)

### 4.1 What the engine does today [CODE]

The engine posts each event into a per-SCI ring (`ev_post`: 14-byte entries with the epoch and the tick stamp, data by value), asks for the CPU's hand-off
(`notify_if_fresh` → `LINP_XG_NOTIFY_CPU`), and takes commands from a second ring (`take_cmds` → `do_cmd`), checking that a decision belongs to the frame still waiting for
it (`c->a == p->fseq`). On the CPU-engine ports the hand-off is a function call made by the interrupt routine after the engine returns (`linp_cpu_handoff`), and a command
is run by the producer inside its critical section (`LINP_CMD_KICK`). So the rings exist only to carry data between two contexts that, on a one-level CPU, are the same
context.

### 4.2 The hook's form [DESIGN]

The form of `ports/s12-sci/RAM-STRATEGY.md` section 3, lever (a): **events handed on from the engine's own pass, commands as a call**, with one slot per event and no
ring. Concretely:

* **Events: a two-entry latch, delivered at the end of each handler.** In direct-call mode `ev_post(p, ev, id, n, data)` writes `(ev, id)` into a latch of two entries in the
  block (`dc_ev[2]`, `dc_id[2]`, `dc_n`: 5 bytes) and returns. `linp_engine_sci` calls `dc_flush(p)` right after each of its three handlers (`on_byte`, `on_berr`,
  `on_break`) returns, which hands each latched event, in order, to the adapter's hook `LINP_DC_DELIVER(p, ev, id, n, data)`. For `LINP_EV_RX_COMPLETED`, `n` is `p->n` and
  `data` is the engine's response buffer; for every other event `n` is 0 and `data` is 0.
* **Why at the end of a handler and not inside `ev_post`.** Several handlers change the engine's state *after* they post (`rx_complete` posts, then goes idle; the header
  errors post, then go idle) [CODE]. A core that calls an operation from inside the event (the lite core's go-to-sleep command arrives as `RX_COMPLETED` and makes it call
  `lite_port_sleep`) would then have its mode overwritten by the handler's own `to_idle` a moment later. At the end of a handler the engine's state for that byte is final, so
  whatever the core commands from inside the event stands. This keeps every existing statement of the handlers as it is.
* **Two entries are enough** [CODE]: `on_byte` posts at most two events (an overrun, then one of the others), `on_break` at most two (a wake-up or a short response, then
  `BREAK_OK`), `on_berr` at most one. A third post in one handler is dropped and counted (`evdrop` where counters are kept); a host test drives every path and asserts the
  latch never held more than two.
* **Commands: `linp_engine_op(p, op, a, n, d)`.** A new entry of the engine, compiled only in direct-call mode: it builds a `linp_cmd_t` in its own stack frame (12 bytes of
  stack, no static RAM) and calls the existing `do_cmd(p, &c)`. The decision check of `do_cmd` becomes, in direct-call mode only, "the frame is awaiting a decision and none
  was made" (`m == LINP_M_AW && p->n == 0xFF`) instead of the frame-sequence comparison; nothing can be stale when the decision is made inside the event that asked for it.
* **The safety net.** After `dc_flush` delivers `PID_OK`, if the engine is still in `LINP_M_AW` with no decision (`n == 0xFF`), the engine takes the frame as ignored
  (`to_idle`, `ign = 1`): the lite core always decides inside the event (`lite_seam.h`), and this is the adapter's "no call: ignore" of `lite/DESIGN.md` section 10 moved
  into the engine, so the adapter needs no state.

### 4.3 What is compiled out

`cmd_head`, `cmd_tail`, `evt_head`, `evt_tail`, `epoch`, `ep`, `fseq`, `fresh`, `t_pid`, `cmd_seen`, the two pads and both rings; `linp_engine_cmd` and `linp_engine_tick`
(the tick is the adapter's, section 7.4); `notify_if_fresh`; the decision-time counters `dec_n`, `dec_last`, `dec_max` (nothing waits for a decision). `linp_glob` exists only
if the engine trace is on (`LINP_XG_TRACE` and `LINP_TRACE_DEPTH`).

### 4.4 Ordering against the lite seam's rules

* **Rule 2** (an operation never calls `lite_event` from inside itself): in direct-call mode no operation posts an event synchronously. `SEND` writes the first byte and
  returns (its event comes with the last echo); `RECV` at the decision finds no response byte yet (the decision is made before the next byte can arrive), so `rx_complete`
  does not run inside it; `IGNORE`, `ABORT`, `IDLE`, `SLEEP`, `WAKEUP`, `INIT`, `DEINIT` post nothing [CODE]. A host test calls every operation in every mode and asserts the
  latch is empty afterwards.
* **Rule 3** (`lite_event`, `lite_timeout_tick` and `l_sch_tick` do not preempt one another): required by the interrupt model `LINP_IRQ_ONE_LEVEL`, which direct-call mode
  forces (section 9).
* **Rule 4** (data valid only during the call): `RX_COMPLETED`'s `data` points into the engine's buffer, valid until the next break; `lite_port_send` copies its `data` into the
  engine's buffer inside the call (`do_cmd`'s existing copy loop).

### 4.5 The block in direct-call mode

`linp_shared.h` keeps today's `linp_inst_t` text in the `#else` branch of `#if LINP_DIRECT_CALL`; the `#if` branch includes `linp_inst_dc.h`, a second definition of the
same type with the same field names (so the engine's code compiles against either), its own size check and the tag `W:ENG` on every field (there is one context, so the
single-writer rule of the ring build has nothing to check; `check_single_writer.py` runs on ring builds only, as today). Fields by switch [CALC, one-byte fields unless said]:

| fields | bytes | kept when |
|---|---:|---|
| `mode`, `rx_cnt`, `id`, `pid`, `n`, `k`, `ign`, `activity` | 8 | always |
| `dc_ev[2]`, `dc_id[2]`, `dc_n` (the latch) | 5 | always in direct-call mode |
| `pend[9]` | 9 | always |
| `txb[9]` | 9 | **not** with `LINP_ROLES_RESPONDER`: then `txb` is `pend` (section 5) |
| `hid`, `hsleep` | 2 | `LINP_ROLES_BOTH` |
| `base` (2), `sci`, `slot` | 4 | not with `LINP_ONE_INSTANCE` |
| `cnt` | 0, 28 or 46 | `LINP_COUNTERS` 0, 1, 2 |

The S08PA build (direct-call, responder only, one instance, counters off) is **23 bytes**: the 18 that `../s08pa-sci/DESIGN.md` section 8.1 counts, plus the 5-byte latch.
Its LIN total becomes 184 + 23 = **207 bytes, 110 under the 317-byte target** (235 with the common counter set, 82 under) [CALC]. The S08PA design's "18" assumed delivery
from inside `ev_post`; section 4.2 says why this design does not do that.

### 4.6 What each port gets

`s12x-xgate`, `s12-sci`, `lpc55-flexcomm`: nothing; the switch is 0. `s08pa-sci`: `LINP_DIRECT_CALL` 1. The S12 G96 lite build could use it later
(lever (a) saves 148 bytes there, `RAM-STRATEGY.md` section 3); this design does not.

### 4.7 Direct-call with the open core: refused for now

`linp_cpu.c` (the `LIN_DRV_*` adapter) serves events from the ring after the engine returns, replays ticks, and keeps an epoch so that a stale event never reaches the open
core. A direct-call open-core adapter would need its own design (the open core calls `LIN_DRV_*` from inside its callback, from `l_sch_tick` and from the main loop; its
timeout service is driven per instance). Nothing needs it yet, so `linp_cpu.c` refuses `LINP_DIRECT_CALL` 1 with an `#error` that says so.

## 5. The responder-only role set (S08PA item 2)

With `LINP_ROLE_SET` = `LINP_ROLES_RESPONDER` the engine compiles out [CODE]: the modes `LINP_M_HB`, `LINP_M_HS`, `LINP_M_HP` and every branch that tests them (in `on_break`,
`on_berr`, `on_byte`); the command `LINP_OP_HEADER`; the fields `hid` and `hsleep`; the choice of `hid` in `readback_error` (the id is `p->id`); the use of
`LINP_SCI_SEQ_BREAK` (a responder sends no break; the S08PA hardware layer still sets `BRK13` at init, `../s08pa-sci/DESIGN.md` section 3.5). A `HEADER` command is then
unknown (`do_cmd`'s final `else`), and the lite adapter refuses `lite_port_header` and a commander role at `lite_port_init` (section 7.1).

**One buffer** [DESIGN]: with the responder role set *and* direct-call mode, `txb` is `pend`. A responder either sends or receives a response, never both; in direct-call mode
the decision comes before any response byte (section 4.4), so `SEND` never overwrites a byte that was held for a later `RECV`. The engine names the two buffers through
`LINP_TXB(p)` and `LINP_RXB(p)`, which expand to `p->txb` and `p->pend` when the condition is false, so the off-build's tokens are unchanged. In a ring build (S12, LPC55) bytes
can arrive while the decision is on its way (`LINP_M_AW` holds them), so the two buffers stay separate there; the combination is refused for ring builds.

## 6. The hardware-layer contract, version 2 (S08PA item 3)

### 6.1 What the engine uses today [CODE] *(checked)*

As `ports/s12-sci/DESIGN.md` section 1.4 lists: `LINP_RD(p, off)`, `LINP_WR(p, off, v)`; the offsets `LINP_SCI_SR1`, `LINP_SCI_ASR1`, `LINP_SCI_DRL`; the flags
`LINP_SR1_RDRF`, `LINP_SR1_OR`, `LINP_SR1_NF`, `LINP_SR1_FE`, `LINP_ASR1_BKDIF`, `LINP_ASR1_BERRIF`, `LINP_ASR1_RXEDGIF`; the sequences `LINP_SCI_SEQ_INIT`,
`LINP_SCI_SEQ_BREAK`, `LINP_SCI_SEQ_DEINIT`; `LINP_TIME16()`, `LINP_XG_PIT_ACK()`, `LINP_XG_NOTIFY_CPU(ch)`, and on the host `LINP_FHL()`. These keep their names and meaning;
version 2 adds the following.

### 6.2 `LINP_HAS_BIT_ERROR`

0 for an SCI with no bit-error flag (the S08PA's: `../s08pa-sci/DESIGN.md` section 2). Then: `on_berr` and the `BERRIF` test of `linp_engine_sci`'s round are compiled out,
and `LINP_ASR1_BERRIF` need not be defined; the read-back is the engine's echo compare, which **already** writes a response byte only after the previous byte's echo was compared
(`tx_next` is called from the `LINP_M_TX` branch of `on_byte` after the compare) [CODE], so the "one byte in flight" rule needs no new code, only a host test that pins it on
the S08PA model (a dominant bit under the node's own byte is found at that byte, and nothing more is written); and an overrun while sending is a read-back error (the S08PA
design's table in section 3.7), since without a bit-error flag a lost echo is the only sign of a collision. With 1 (the S12 SCI, and the LPC55's virtual SCI, whose
hardware layer raises a virtual `BERRIF` from its echo watchdog) nothing changes.

### 6.3 `LINP_HAS_BREAK_WINDOW` and the two sequences

1 for an SCI whose break detector hides bytes while it is on (the S08PA's `LBKDE`). Then the engine calls, from `set_mode` when the mode actually changes:

* `LINP_SCI_SEQ_BREAK_DETECT(p)` when the new mode is `LINP_M_IDLE` (detector on: a new header is looked for);
* `LINP_SCI_SEQ_FRAME_WINDOW(p)` for every other mode except `LINP_M_OFF` (detector off, bytes on; on the S08PA it also clears `LBKDIF` in the same write).

One place covers every transition the S08PA design lists: a break (idle → `RS`), the end of a frame, an ignored frame and every error (→ idle, which re-arms the detector at
the decision for an ignored frame), sleep (bytes on, so a wake-up pulse arrives as a character), the wake-up pulse out (`WK`: its echo must be received), init (off → idle).
With 0, `set_mode` is today's text. The S12 SCI keeps 0: its detector works with `RDRF` on.

### 6.4 Flags by logical name, and acknowledging them

The flag names stay logical: the S08PA hardware layer defines `LINP_SCI_ASR1` as `SCIx_S2`, `LINP_ASR1_BKDIF` as `LBKDIF` (0x80) and `LINP_ASR1_RXEDGIF` as `RXEDGIF`
(0x40), with `LINP_SCI_SR1`, `LINP_SCI_DRL` and the four `SR1` flags at the same offsets and bits as on the S12 SCI (`tests/ports/s08pa-sci/sim/s08pa_model.h`).

**The acknowledge needs a hook** [DESIGN, from the register maps]. The engine clears a break, bit-error or edge flag with `LINP_WR(p, LINP_SCI_ASR1, flag)` [CODE]: a plain
write of the flag's bit, correct on the S12 SCI, whose `SCIASR1` holds only flags. The S08PA's `SCIx_S2` holds the two write-1-to-clear flags **and control bits** (`LBKDE`,
`BRK13`, `RXINV`, `RWUID`): a plain write of `LBKDIF` would also write `LBKDE` and `BRK13` to 0. So the engine's three acknowledgements become `LINP_SCI_ACK(p, flag)`,
whose default is `LINP_WR(p, LINP_SCI_ASR1, flag)` (the same tokens as today), and which the S08PA hardware layer defines as a write of the flag with the register's control
bits as the engine's mode requires (`BRK13` always; `LBKDE` in `LINP_M_IDLE` only).

**Writing the data register needs a hook too.** The S08PA sends a byte written to `SCIx_D` only if `SCIx_S1` was read with `TDRE` set first (`../s08pa-sci/DESIGN.md`
section 10, A5); the engine writes the first response byte and the wake-up pulse from a command, outside the receive routine that reads `SCIx_S1`. So `sci_put` becomes
`LINP_SCI_SEQ_PUT(p, b)`, default `LINP_WR(p, LINP_SCI_DRL, b)`; the S08PA layer reads `SCIx_S1` first.

**The cut-frame policy** `LINP_CUT_FRAME`, with `LINP_HAS_BREAK_WINDOW` 1: a character `0x00` with a framing error inside the frame window is a break that cut the frame.
`LINP_CUT_RELOCK` (the S08PA default): report it (`LINP_EV_SHORT_RESPONSE` if at least one response byte was received, `LINP_EV_FRAME_ERROR` otherwise) and go idle, which
re-arms the detector (6.3); the header after it is lost or kept according to the part (reading A1 of the S08PA design). `LINP_CUT_FE00`: report it the same way and then take
the character as the break (`on_break`), so the sync byte is expected next; allowed only on a crystal clock, which the S08PA port checks in its own configuration
(`../s08pa-sci/DESIGN.md` section 3.3). `LINP_CUT_DETECTOR` (default): today's handling, where the hardware's break flag reports the break.

### 6.5 `LINP_EDGE_ACTIVITY` and the edge poll

The engine's round clears `RXEDGIF` whenever it finds it set and does not count it [CODE]. The S08PA design polls `RXEDGIF` in the tick to restart the idle count while the
detector hides bytes (its section 3.6); an edge that the receive routine cleared first would then be lost to the tick. With `LINP_EDGE_ACTIVITY` 1 the round's acknowledgement
of `RXEDGIF` also increments `activity`, and the tick's poll (`LINP_SCI_EDGE_TAKE(p)`, a hardware-layer macro that reads and clears `RXEDGIF`, section 7.4) covers the edges that
came with no interrupt. Either way the tick sees every edge once.

### 6.6 What each port defines *(checked)*

| name | `s12x-xgate` | `s12-sci` | `lpc55-flexcomm` | `s08pa-sci` (written after the move) |
|---|---|---|---|---|
| `LINP_HAS_BIT_ERROR` | 1 (default) | 1 | 1 (virtual `BERRIF` from the echo watchdog) | **0** |
| `LINP_HAS_BREAK_WINDOW` | 0 | 0 | 0 | **1** |
| `LINP_SCI_SEQ_BREAK_DETECT`, `LINP_SCI_SEQ_FRAME_WINDOW` | not used | not used | not used | `LBKDE` := 1; clear `LBKDIF` and `LBKDE` := 0 |
| `LINP_SCI_ACK(p, f)` | default | default | default | flag with the control bits (6.4) |
| `LINP_SCI_SEQ_PUT(p, b)` | default | default | default | read `SCIx_S1`, write `SCIx_D` |
| `LINP_CUT_FRAME` | `DETECTOR` | `DETECTOR` | `DETECTOR` | `RELOCK` (`FE00` with a crystal) |
| `LINP_EDGE_ACTIVITY` | 0 | 0 | 0 | 1 |
| `LINP_ASR1_BKDIF` / `LINP_ASR1_RXEDGIF` | 0x01 / 0x80 | 0x01 / 0x80 | 0x01 / 0x80 (virtual) | 0x80 / 0x40 (`SCIx_S2`) |

## 7. The lite adapter (S08PA item 4)

`ports/common/engine/src/linp_adapt_lite.c`, compiled through a port's wrapper like the other shared sources, in **direct-call form only** (`#error` otherwise). It has **no
RAM of its own**: the interface-to-instance map is a constant (one interface, `ifc` 0, on the build's one SCI), the decision state is the engine's `n`, the activity state is
the engine's `activity`.

### 7.1 Operations

| seam | engine | refused (non-zero) when |
|---|---|---|
| `lite_port_init(ifc, hw, baud, role)` | `linp_engine_op(INIT, divisor)`; the divisor from `LINP_BUS_HZ` and `baud` | `ifc` ≠ 0, `hw` not the build's instance, `baud` ≠ 19200 or the divisor outside the tolerance (a compile-time check of `LINP_BUS_HZ`, as the ports do today), a commander role in a responder-only build, or the hardware layer's `LINP_INIT_REFUSED_HW()` (the S08PA's clock gates) |
| `lite_port_deinit` | `DEINIT` | |
| `lite_port_header` | `HEADER` | always in a responder-only build |
| `lite_port_send(ifc, n, data)` | `SEND` (the engine copies `data` and adds the checksum) | not inside a `PID_OK` delivery (the engine's own check, 4.2), `n` outside 1 to 8 |
| `lite_port_receive(ifc, n)`, `lite_port_ignore` | `RECV`, `IGNORE` | as `send` |
| `lite_port_abort`, `lite_port_idle`, `lite_port_sleep`, `lite_port_wake_pulse` | `ABORT`, `IDLE`, `SLEEP`, `WAKEUP` | |
| `lite_port_rx_count` | the engine's `rx_cnt` | |
| `lite_cs_enter()`, `lite_cs_leave(saved)` | `LINP_IRQ_SAVE` / `LINP_IRQ_RESTORE` of the hardware layer, as functions | |

The engine reports a refused decision through its own check; the adapter turns the engine's acceptance into the return value by looking at the mode after the call
(`TX`, `RX` or idle with `ign` set: accepted).

### 7.2 Events

`LINP_DC_DELIVER` is the adapter's `lite_event(0, ev, id, n, data)` with two rules: the event numbers pass through unchanged (`lite_seam.h` defines them as the engine's); the
`id` is `LITE_ID_NONE` for every event that names no frame. For that the adapter sets `LINP_NO_ID` to `0xFFU`, and the engine uses `LINP_NO_ID` where it posts the header
phase's id today as the literal `0U` (the framing error in the header, the sync error) [CODE]; `BREAK_OK`, `SYNC_OK`, `PID_ERROR` and `WAKEUP` are mapped to `LITE_ID_NONE` by
the adapter by event number. With the default `0U` the open-core build's tokens are unchanged. `LINP_EV_NOTIFY` is never posted in direct-call mode.

### 7.3 Activity

`LITE_EV_ACTIVITY` is due at least once per tick that saw a byte or an edge, in every mode but sleep, before that tick's `lite_timeout_tick()` (`spec/lite-core.md` section 5).
The adapter's tick (7.4) delivers it when the engine's `activity` is non-zero or the hardware layer's edge poll reports an edge, and then clears `activity`; the engine and the
tick run at one level, so the clear needs no lock.

### 7.4 The tick

`linp_adapt_lite_tick()` is what the port's timer interrupt calls after acknowledging its timer: the activity check of 7.3, then `lite_timeout_tick()`. No tick counter, no
replay: on a one-level CPU a late tick routine runs late, and the S08PA's `TOF` clear keeps one overflow pending rather than losing it (`../s08pa-sci/DESIGN.md` section 4).

## 8. Interaction of the switches, summarised for the S08PA build

`LINP_ENGINE_ON_XGATE` 0, `LINP_DIRECT_CALL` 1, `LINP_ROLE_SET` responder, `LINP_ONE_INSTANCE` 1, `LINP_COUNTERS` 0 (1 for a bench build), `LINP_HAS_BIT_ERROR` 0,
`LINP_HAS_BREAK_WINDOW` 1, `LINP_CUT_FRAME` `RELOCK`, `LINP_EDGE_ACTIVITY` 1, `LINP_NO_ID` 0xFF, `LINP_TRACE_DEPTH` 0, `LINP_IRQ_MODEL` one level. The engine's longest
pass is then `on_byte` → `pid_ok` → `ev_post`, then `dc_flush` → `lite_event` → the core's decision → `lite_port_send` → `linp_engine_op` → `do_cmd` → the copy and the first
byte: the chain the S08PA design budgets in its section 8.1 (stack) and section 5 (latency), plus the 12-byte command in `linp_engine_op`'s frame.

## 9. The interrupt model

### 9.1 The question

The core's state is not reentrant: everything that runs core code (its callback, its timeout service, the application's scheduler tick, and whatever the application builds on
the core) must not preempt anything else that does. Must the **driver's own interrupt** (the one that services the UART) then run at the same level as the code that calls the
scheduler tick?

### 9.2 The answer, from our ports [CODE]

**Not in general: only the code that calls the core must share one level; the driver's interrupt may run above it if it never calls the core and hands its events down to that
level through a doorbell.** Every one of our ports is one of the two forms, and none puts the driver *below* that level (the S12 SCI port refuses it: "held off by every
scheduler pass"):

| port | form | what runs at the core's level | what runs above it | how the build enforces it |
|---|---|---|---|---|
| `s12x-xgate` | **raised with doorbell** | the hand-off and tick interrupts (`INT_XGPRIO` = the scheduler tick's level, both 1 out of reset) | the byte engine, on the XGATE: another processor, preempting nothing on the CPU; its doorbell is the XGATE-to-CPU channel interrupt | `LINP_DiagGet` reports `INT_XGPRIO`; the level rule is the integrator's (`ports/s12x-xgate/DESIGN.md` 3.1, 3.7) |
| `s12-sci` on the S12XET256, default | **one level** | the SCI and tick interrupts, engine and hand-off in the same interrupt (`LINP_SCI_IRQ_LEVEL` = `LINP_TICK_IRQ_LEVEL` = `LINP_RTI_IRQ_LEVEL` = 1) | nothing | `LINP_RAISED` derived 0; below the scheduler's level is an `#error` |
| `s12-sci` on the S12XET256, raised | **raised with doorbell** | the doorbell (PIT channel 1) at `LINP_RTI_IRQ_LEVEL`: callbacks and timeout service | the SCI and tick interrupts, engine only | `LINP_RAISED` derived 1 from the levels; host tests show no event reaches the core outside the doorbell |
| `s12-sci` on the S12G96 | **one level** | as the default above (the part has no priority registers) | nothing possible | raised is an `#error` for this part |
| `lpc55-flexcomm` | **one level** | the Flexcomm and CTIMER interrupts at `LINP_NVIC_PRIO` (no default; the application's one level for the core) | interrupts of the application above it, which must not call the core | `LINP_RAISED` is an `#error`; the 16-entry receive FIFO makes raising unnecessary (8.3 ms of hold-off before an overflow), while the order of a break against the bytes before it needs service within about 0.68 ms (`ports/lpc55-flexcomm/DESIGN.md` section 3) |
| `s08pa-sci` (design) | **one level** | the SCI receive and MTIM0 interrupts; the HCS08 has one level, the I bit | nothing possible | direct-call mode requires it (this section) |

So for an application layer that requires "one interrupt level for every context that calls into it": the core's callback, the driver's timeout service and the application's
tick must be at that level in both forms; the driver's interrupt must also be there in the one-level form (and always in direct-call mode, where the driver's interrupt *is*
the core's callback); in the raised form it may be above, and the port then guarantees by construction that it calls nothing of the core.

**What a soak should watch for in the one-level form**: the application's tick pass and the driver's interrupt hold each other off. The ports already count the symptoms:
receive overruns (`ovr`) when a byte waits more than one byte time, merged ticks (`tick_merged`) when the tick waits more than a period, and on the LPC55 a break served too
late to order it against the bytes before it (`brk_late`). Nonzero values in a soak are the measurement that the one level is too crowded; none of our ports has a figure for an
application tick of 1 ms at that level yet.

### 9.3 The contract parameter

`LINP_IRQ_MODEL`, declared by each port (config header and manifest, section 11), one of:

* `LINP_IRQ_ONE_LEVEL`: the driver's interrupts, the core's callback and timeout service, and the application's scheduler tick share one level. Required by direct-call mode.
* `LINP_IRQ_RAISED_DOORBELL`: the driver's interrupts may run above that level and call nothing of the core; a doorbell at that level serves the core's side.

Values: `s12x-xgate` raised with doorbell; `s12-sci` one level (raised with doorbell when the XET256 build sets its levels so); `lpc55-flexcomm` one level; `s08pa-sci` one
level. The shared engine checks at compile time that the declared model matches `LINP_RAISED` and `LINP_DIRECT_CALL`; `tools/check_port.py` checks that the manifest's
value matches the config's.

### 9.4 What an application-side hardware layer needs from the LPC55 port

Judged from what such a layer is described as providing (interrupt save and restore, an atomic test-and-set and bit-set, a tick period, a free-running counter and its rate,
a delay, a console output, and diagnostic counters) against what `ports/lpc55-flexcomm/` does: **nothing it needs is missing from the port, and two facts the port depends on
are not in such a list**:

1. **The interrupt model and its level.** The LPC55 port has no default level (`LINP_NVIC_PRIO`) and refuses a raised build; a hardware layer that states "one level" should
   also carry *which* level and the model parameter of 9.3, or a second MCU's layer cannot be checked against its LIN port.
2. **The clock state at start-up.** The port's tick and its counter take the main clock; on the part, flash wait states left at the boot ROM's setting made the engine's
   decision latency longer and merged ticks (observed on a part; no published record), and with 1 wait state the published soak measured at most 164 µs and no merged
   tick (`tests/results/lpc55-flexcomm/2026-11-10-lpc5536-commander/`; `ports/lpc55-flexcomm/DESIGN.md` section 5.1). A layer that only states a counter rate
   does not say who sets the clock tree and the flash timing; a start-up-state contract (`docs/PORT-CONTRACT.md` section 12) is where that belongs.

And one gap that is **ours, not the layer's**: the port claims its tick timer as a whole (`LINP_TICK_CTIMER`: match 0 for the tick, matches 1 to 3 for the break one-shots),
but its manifest has no resource claims, so an application that wants a capture input on the same timer is not told it is taken. Manifest schema 2 (section 11) adds the claims.

### 9.5 A common diagnostic counter set *(checked)*

A set every port can fill from counters it already keeps, so one console command and one soak script serve all ports. "Absent" is reported as such (a presence mask), never as
zero.

| common counter | width | `s12x-xgate`, `s12-sci` (`linp_diag_t`) | `lpc55-flexcomm` (adds `linp_fc_diag_t`) | `s08pa-sci` (set 1) |
|---|---|---|---|---|
| ticks | 16 | `tick` | `tick` | absent (no tick counter kept) |
| breaks | 32 | `xg.brk` | `xg.brk` | `brk` |
| frames received / sent | 32 / 32 | `xg.rx_ok` / `xg.tx_ok` | same | `rx_ok` / `tx_ok` |
| framing | 16 | `xg.fe` | `xg.fe` | `fe` |
| overrun | 16 | `xg.ovr` | `xg.ovr` | `ovr` |
| noise | 16 | `xg.nf` | `xg.nf` | `nf` |
| checksum | 16 | `xg.csum` | `xg.csum` | `csum` |
| read-back | 16 | `xg.rdbk` | `xg.rdbk` | `rdbk` |
| header (sync, PID) | 16 | `xg.hdr` | `xg.hdr` | `hdr` |
| short response | 16 | `xg.shrt` | `xg.shrt` | `shrt` |
| wake-ups | 16 | `xg.wake` | `xg.wake` | `wake` |
| ticks merged / lost | 16 / 16 | `tick_merged` / `tick_lost` | same | absent |
| longest engine run (port's counter units, stated) | 16 | `xg.thr_max` | `xg.thr_max` | absent |
| longest decision (port's counter units) | 16 | `xg.dec_max` | `xg.dec_max` | absent (no wait in direct-call mode) |
| node state | 8 | `node_state` | `node_state` | the lite core's node state |
| port-specific block | | `evdrop`, `stale`, `orphan`, `berr`, `cmd_drop`, `evt_stale`, `tick_replayed`, `lag_max` | the above and `brk_late`, `tx_drop`, `wd_fire`, `brk_clr`, `brk_char`, `drain_max`, `clk_fail` | none |

`LINP_COUNTERS` 1 is exactly the engine's part of this set (breaks, frames, the eight error counters: 28 bytes, as the S08PA design counts them); 2 is today's full block.

## 10. The port check and the shared tests (S08PA item 5)

### 10.1 `tests/ports/<mcu>/portspec.toml`

`name`, `core` (`open` or `lite`), the simulation library (sources and include directories), the compile flags of the port's host build, the switches it builds with
(section 3), `NOT_ON_A_PORT` (bench scenarios that cannot run on a port, with the reason, as the S12 ports list them), `EXACT_TIME`, the latency sweep (`LATENCIES`, default
0, 25 and 100 µs), the parts and the hardware instances it uses.

### 10.2 `tools/check_port.py <port>`

Reads the portspec and the manifest and runs, writing one verdict: the **seam link** (open: the 19 `LIN_DRV_*` and helper symbols, as `tests/test_port_contract.py` counts them;
lite: the 11 `lite_port_*` and the critical-section pair) against the core and every generated configuration, no undefined or duplicate symbol; the **bench scenarios** through
the shared runner (10.3) at every latency of the sweep; the port's **own scenarios**; the **layering lint** (one tool from `tests/ports/s12-sci/check_layering.py` and
`tests/ports/lpc55-flexcomm/check_layering_fc.py`, one configuration per port: the shared sources name no part, no register address, no assembler; the port's files name
no other port's directory); the **8-bit audit** (`tests/review/lite/hcs08_audit.py`) over the engine, the adapter and the port's sources when the manifest's `cpu` is an 8-bit
one; the **manifest check** (section 11); the **interrupt-model check** (9.3). The existing per-port suites keep running unchanged; the tool calls them, it does not replace them.

### 10.3 The shared runner

`tests/lite_support.py`'s `build_bench` links the lite bench programs with the bench's own driver model (`tests/lite/lite_uart.c`). It gets a `driver=` argument: a list of
sources and include directories that replaces that model, so a port's engine, adapter, hardware layer and register model drive the same virtual bus through the external-node
hook (`tests/bench/vbus_ext.h`). The same for the open-core runner of the three ports' suites (`portbuild.py`, `sci_build.py`, `fc_build.py`), which already do this per port;
the shared code moves to `tests/ports/common/`.

### 10.4 The first user, before the S08PA port exists

The lite adapter is first run on a model that exists: **the S12 SCI register model** (`tests/ports/s12-sci/sim/`) with the engine in direct-call, responder-only form and
`LINP_HAS_BIT_ERROR` 1, against the lite bench's responder scenarios. That tests sections 4, 5 and 7 without any S08PA code. The S08PA port's H0 then runs the same scenarios on
`tests/ports/s08pa-sci/sim/` (a bit-level line, `RT` sampling, the transceiver board's echo) with its own scenarios added: the cut-frame policy under both readings of A1
(`S08M_OPT_LBKDE_COUNTS_ONGOING_LOW`), the wake-pulse threshold, `no_echo`, `txinv_holds_bus`, the edge poll in idle, and the model's rule counters (dropped `SCIx_D` writes,
characters lost to `FE` or overrun, `TOIE` with `TOF`, gated accesses) at zero after every scenario.

### 10.5 Shared checks (`tests/ports/common/`)

`identity.py` (section 12); `layering.py` (10.2); `manifest.py` (section 11); `seam_link.py`; `irq_model.py`; `counters.py` (the common set of 9.5 is readable from every
port's diagnostics, presence mask included). Each is mutation-checked as the existing lints are: a deliberately broken copy must fail.

## 11. The manifest and the board hook (S08PA items 6 and 7)

### 11.1 `MANIFEST.toml` schema 2

Schema 1 (today's three manifests: `[[files]]` with `from`, `to`, `names`, `what`; `[external]`) stays valid. Schema 2 adds:

| key | meaning | S08PA value |
|---|---|---|
| `core` | `"open"` or `"lite"` | `"lite"` |
| `cpu` | the CPU core | `"hcs08"` |
| `part` | the part the build is budgeted for | `"MC9S08PA16"` |
| `toolchain` | name and version of the compiler the record names | the HCS08 compiler of the build record |
| `interrupt_model` | section 9.3 | `"ONE_LEVEL"` |
| `switches` | the section 3 switches the port builds with | as section 8 |
| `[[toolchain_supplied]]` | `name`, `role` (`derivative-header`, `start-up`), `use = "in place"`: a file the toolchain installation provides and the build uses where it is installed, **never copied into the tree** | the derivative header, the start-up file |
| `[[resource]]` | `kind` (`uart`, `timer`, `timer-channel`, `clock-gate`, `pin-route`), `instance`, `what` | the SCI instance, MTIM0, the gate bits of SCI and MTIM0 it checks |
| `[[isr]]` | `vector` (the toolchain's vector name or the part's number), `routine` | the SCI receive vector, `Vmtim0` |
| `[board_hook]` | the hook functions and whether each is required | section 11.2 |

The vendoring script copies `[[files]]` as today and ignores the new keys; `tools/check_port.py` checks them: every `[[isr]]` routine exists in the port's sources; every
`[[resource]]` instance is the one the config selects; a `[[toolchain_supplied]]` name does not exist anywhere in the repository. The three existing manifests' `from` paths
change with the move (section 2.2); they could stay schema 1 at first (all are schema 2 as built: section 16).

### 11.2 The board hook

The LPC55 port's two functions become the contract for every port, with the same prototypes: `void linp_board_lin_pins(unsigned slot)` (pin routing and pad set-up,
called at each init of the slot, before the UART is touched; required where the part has a routing choice: the S08PA's SCI0 can be routed to two pin pairs) and
`void linp_board_lin_phy(unsigned slot, unsigned on)` (the transceiver's enable, if it has one; optional, behind `LINP_BOARD_HAS_PHY_HOOK`). Each port keeps its own
`include/linp_board.h` (the LPC55's is not moved: section 12); a shared check asserts that every port's prototypes are these. Board facts (pins, the transceiver, an inverting
path) live in the application's implementation of the hook, never in a port's sources.

## 12. Byte identity of today's builds

### 12.1 The claim

With every switch of section 3 at its default, **every build that exists before the move produces the same bytes after it**: the three ports' host builds, the eleven LPC55
target images of the 2026-11-22 build record, and the S12X/XGATE and S12 SCI target builds an integrator makes from the vendored tree.

### 12.2 Why it holds by construction

* The move renames files; it changes no line of a moved file (phase A of section 13 is a pure rename, `git diff -M` 100 % similarity for every moved file).
* The wrappers include the shared sources by base name, so their text does not change; only the build's include path does (2.3).
* No shared or port source uses `__FILE__`, `__LINE__`, `__DATE__`, `__TIME__` or `__COUNTER__` *(checked)*, so a file's new place or new line numbers reach no code.
* Every switch's default is today's behaviour, and every addition to a shared source is inside `#if <switch>` with today's text in the other branch, or is a macro that
  expands to today's tokens (`LINP_SCI_ACK`, `LINP_SCI_SEQ_PUT`, `LINP_TXB`, `LINP_RXB`, `LINP_NO_ID`).
* The identifiers the moving files test in `#if`, `#ifdef` and `defined()` are all the port's own macros except one compiler macro, `__GNUC__` (`linp_proto.h`) *(checked)*.
  `LINP_SCI_BASE_OF` joined them later: `linp_cpu.c` gives the XGATE port's SCI bases only when its hardware layer has not (a target build takes them from the part header).
  `LINP_BREAK_BITS` and `LINP_SCI_BREAK_14` joined them later: `hal/linp_sci_v5.h` gives the 14-bit break sequences (and its own `LINP_SCI_SEQ_PUT`) only when
  the S12 SCI port's configuration sets `LINP_BREAK_BITS` 14; unset (the XGATE port) or 13, its sequences are today's text.
  `LINP_TEST_NOTE_ACTIVITY` joined them later: a host build's test hook that `linp_cpu.c` defines as `((void)0)` unless the hardware layer has (the LPC55 port's host
  build notes the CPU side's activity report to the bench with it); a target build expands it to nothing.
  So the host preprocessor, run with `-undef` and the target's own macro set, sees what the target compiler sees.

### 12.3 The identity check

Three levels, each against a base revision (`B`, before the change) and the revision under test (`T`), both checked out from git into scratch directories:

1. **Tokens, every translation unit of every configuration (host; decisive).** `tests/ports/common/identity.py` takes its configurations from the build helpers themselves
   (the host builds of `portbuild.py`, `sci_build.py` and `fc_build.py` in every configuration their suites build; the eleven configurations of `fc_port_target.CONFIGS`; the
   integrator builds of the XGATE port and of the S12 SCI port for the XET256 at level 1, the XET256 raised and the G96, preprocessed with `-undef`, without `__GNUC__`, with
   the macros those manifests and `INTEGRATION.md` files give), runs the host preprocessor on each translation unit (each wrapper and each source the build compiles) with
   that configuration's macros and the include path of `B` and of `T` respectively, and compares the **C token sequences** (comments, white space and line markers dropped).
   Pass: equal for every unit. The list of configurations and units is printed with a count, and a deliberately changed copy of one shared source must make it fail.
2. **Vendored trees (host).** For each of the three manifests, the vendored tree (`[[files]]` flattened into `port/include`, `port/src`) of `B` and of `T`, compared file by
   file. Pass after phase A: byte for byte equal (the moved files are unchanged and land under the same names). After phase B the moved files differ only inside switch blocks,
   which level 1 covers; the report lists those files. Since an integrator builds the XGATE and S12 SCI target images from exactly this tree, level 1 and 2 together are the
   proof for those images: there is **no published image of the S12X engine to compare with** (the S12X record of 2026-10-20 is an unstamped bench image).
3. **LPC55 target images.** Repeat the record's two commands (`make_target_record.py` into an empty directory, then the `fc_port_target.py` unit tests) on `T`, with the
   record's toolchain (arm-none-eabi-gcc 14.2.1 20241119, ld 2.44), and compare `images.log`: pass when **all eleven** `image.elf` and `image.bin` sha256 equal those of
   `tests/results/lpc55-flexcomm/2026-11-22-lpc5536-arm-none-eabi-gcc-14.2/images.log` (for example the default image c0: `image.elf` da6c66a5…a452, `image.bin`
   c47d5232…82fb). The record notes that its images did not change with the build directory's name, so the new source paths are not expected to reach them; the build logs
   and `sources.sha256` will name the new paths and are not compared. This needs a host with that toolchain; where none is available the check
   reports this level **not run** and levels 1 and 2 stand.

Optional: the XGATE compiler's object of `linp_engine.c` through the port's wrapper, built from `B` and from `T` (a compile probe of clean
sources only), compared section by section. Not required: level 1 already shows the compiler gets the same input.

**Stop rule.** Any difference at level 1, 2 (after phase A) or 3 stops the change: it reports the configuration, the unit and the first differing token, and does not "fix" the
baseline.

## 13. Phases, as built

The skeleton was built in five phases, in this order, each closed by the public checks named here before the next.

| phase | what | checks that cover it |
|---|---|---|
| **A. The move** | the ten files of 2.2 moved to `ports/common/engine/` and `ports/common/hal/` with no line of a moved file changed; the include paths of the build helpers, lints and review scripts that named them; the manifests' `from`; the wrappers' comments and the text of their include-order `#error`s | `tests/ports/common/identity.py` levels 1 and 2 (section 12); `tests/test_ports_common_design.py` (every file of the move table at exactly one place); the three port suites |
| **B. The switches** | sections 3 to 6: `LINP_DIRECT_CALL`, `linp_inst_dc.h`, `LINP_ROLE_SET`, `LINP_ONE_INSTANCE`, `LINP_COUNTERS`, the hardware-layer hooks and their defaults, `LINP_IRQ_MODEL` and the refused combinations | identity level 1 for every existing configuration; `tests/ports/common/engine_switches.py` (the engine in direct-call mode on the S12 SCI hardware layer, and each refused combination stopping the build); the three port suites |
| **C. The lite adapter** | section 7 (`ports/common/engine/src/linp_adapt_lite.c`) and the shared runner's `driver=` (10.3) | `tests/ports/common/lite_dc.py` (the lite bench's scenarios through the real engine on the S12 SCI register model at latencies 0, 25 and 100 µs); `tests/test_lite_diff.py`; identity level 1 |
| **D. The port check** | sections 10 and 11: `tools/check_port.py`, `tests/ports/common/`, manifest schema 2, the portspecs, the board-hook prototype check | `python3 -I tools/check_port.py <port>` for each port; `tests/ports/common/port_check_mutants.py` (each check fails on its mutant); identity level 1 |
| **E. Close** | identity level 3 (the LPC55 images; section 16); `ports/common/README.md`; the status row in `ports/README.md`; section 16 of this file | identity level 3; the repository's suites (`python3 -I -m unittest discover -s tests -p 'test_*.py'`) |

**Order**: A before B (B's identity check needs A's tree as its base, and A is a pure rename), C after B (it needs the switches), D after C (its first lite user is C's
test). The S08PA port's hardware layer, interrupt routines and wrappers were written against this tree afterwards.

## 14. Alternatives considered

* **Deliver events from inside `ev_post`** (no latch). 5 bytes less RAM, but several handlers change the mode after posting, so a command from inside the event would be
  undone, or those handlers' statements would have to be reordered for the direct-call build only. Rejected (4.2).
* **A per-interrupt event list on the stack** (lever (a)'s "three events of 14 bytes in the interrupt's frame"). No static RAM, but `ev_post` would need a pointer to it (2
  bytes in the block anyway) and 14-byte entries carry data the direct-call build reads from the block. The two-entry latch of 5 bytes is smaller in total.
* **Split `linp_cpu.c` into an engine part and an open-core adapter now** (an `adapt_open.c`). It changes today's translation units, and with them static
  function placement and inlining in every port's objects, so byte identity could no longer be shown by token comparison. Deferred to a change that may alter images and says so.
* **Keep the engine in `ports/s12x-xgate/` and add the switches there.** No move, but the S08PA port would reach into another port's directory, and the include-path
  shadowing stays. Rejected: the move is the point of the skeleton.
* **Empty default macros for the break-window sequences, called unconditionally.** Simpler engine text, but `MACRO(p);` with an empty expansion leaves a `;` behind, which
  changes the token sequence of today's builds. Rejected in favour of `#if`.

## 15. Open points

* **A1 to A6 of the S08PA design** are readings of the part; this design gives each a switch or a test, not an answer.
* **The longest engine pass in direct-call mode** on the HCS08 (a byte time is 521 µs): bounded at H1 from the compiler's listing, measured at the first hardware rung.
* **Identity level 3** needs the LPC55 record's toolchain on the host that runs it; without it the check reports that level not run.

## 16. As built

Every phase of section 13 is built: A the move, B the switches, C the lite adapter, D the port check, E this close. Where the built tree differs from the sections
above:

* **The block in direct-call mode** is 22 bytes for the S08PA set (frame state 8, latch 5, one buffer 9), with no separate byte of mode flags: one less than the "23"
  of section 4.5, so the S08PA's LIN total is 184 + 22 = 206 bytes, 111 under the 317-byte target (234 with the common counter set) (`../s08pa-sci/DESIGN.md` section 8.1).
* **The hardware layer's switches and hooks** (`LINP_HAS_BIT_ERROR`, `LINP_HAS_BREAK_WINDOW`, `LINP_CUT_FRAME`, `LINP_EDGE_ACTIVITY`, `LINP_SCI_ACK`, `LINP_SCI_SEQ_PUT`,
  `LINP_IRQ_MODEL`) get their defaults in `linp_engine.c` after `linp_hal.h`, not in `linp_config.h`, so that a hardware layer included after the configuration can define
  them. `LINP_NO_ID` defaults to 0 in a ring build and to `0xFF` in direct-call mode, whose only adapter is the lite one.
* **Refused as well**: the full counter block below 2 in a ring build (the open-core adapter's diagnostics read it), and the lite adapter outside direct-call mode or with
  more than one SCI. `LINP_IRQ_MODEL` follows from the build unless a port declares it, and a declared model must match.
* **Byte identity, level 2**: phase A rewords the wrappers' comments and `#error` text (section 13), so their vendored copies differ in those lines; `identity.py` holds
  the moved files to byte equality and a port's own file to equality outside comments and `#error` lines. **Level 3**: the 2026-11-22 record predates a change to the
  CPU side merged later that day (the refusals of an uninitialised instance), so the base revision no longer builds the record's images. The check compared the eleven
  images of the base revision and of the revision under test instead, both built with the record's commands and toolchain: equal, all 22 hashes.
* **Manifests**: the XGATE, S12 SCI and LPC55 manifests are schema 2 (as are the S08PA port's and the S12 SCI lite build's). `selected_by` names the configuration macro of a `[[resource]]` a configuration chooses.
* **The open-core runners' shared code** (section 10.3) is not moved into `tests/ports/common/`: the three suites run as they were. The lite runner has `driver=`.
* **The direct-call tests** of phase B drive the engine through the S12 SCI hardware layer against a scripted register file (every path, one scenario per process);
  the lite bench of phase C runs on the S12 SCI register model itself.
