<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Footprint: what the stack costs in RAM and code

For choosing a core and a part, and for knowing where the bytes go when a port does not fit. Figures were measured on S12 parts with the HC12 compiler
(sizes are in bytes and move with the compiler and its options) unless marked **[CALC]**, which means calculated from measured sizes and not
built. They are examples of the shape of the cost, not promises for your target. The generated tables depend on your LDF.

## 1. The open core, per interface

A commander interface of the open core with a CPU-interrupt port (rings 2/4, traces off) costs about **635 bytes per interface plus 30 shared**, split as:

| object | per interface | what |
|---|---:|---|
| port block (`linp_sciN`) | 172 | 92 B of state, counters and buffers, a command ring of 2 x 12 and an event ring of 4 x 14 |
| core state in `lowlevel/lin.c` | 171 | state 36, transport-layer descriptor 61, protocol state 23, master data 22, response buffer 10, timeouts 19 (a gap of the open core: it defines these whatever the build switches say, G-5) |
| port CPU-side state | 28 | one entry per SCI index up to the highest in the build |
| schedule bookkeeping | 9 | the commander's current schedule |
| frame data buffer | 176 | the application's signals at their lengths: **depends on your LDF** (22 frames in the measured case), the same on any core |
| frame flags and updating flags | 46 | one byte per frame in each of two tables (23 frames) |
| identifier copy and driver configuration | 33 | RAM copies of the identifier list (24) and the user configuration (9) |
| shared, once | 30 | tick bookkeeping, a few buffers |

So per interface **about 200 bytes are the port (31 %) and 435 are the core's state and the generated tables (69 %)**. In the measured case an 8 KB part
that left 962 bytes of RAM to LIN after the application and a 2 KB stack could host one open-core commander (665 bytes with rings 2/4 and traces off)
but not two (1300). No port lever alone closes a gap of that size: most of the cost is the core's own per-interface state.

## 2. Levers, with what each saves and what it costs

Saved bytes are per interface unless stated. Everything marked "built" is in the S12 ports.

| lever | saves | cost |
|---|---|---|
| Ring depths 2/4 instead of 8/8 (`LINP_CMD_DEPTH`, `LINP_EVT_DEPTH`) | 128 | none for a CPU-interrupt engine: the command ring is emptied inside the critical section, the event ring is drained right after the engine and holds three entries. **An event ring of depth 2 does not work**; keep the event ring at 4 or more and the command ring at 2 or more. Built |
| Trace off (`LINP_TRACE_DEPTH=0`) | 194 once, and about 315 B of code | no trace to read when a frame goes wrong; counters stay. Built |
| CPU-side state sized to the SCIs the build has | 28 per unused SCI index above the highest | none. Built |
| Diagnostic counters off | 46 (and about 50 B of code per interface) **[CALC]** | no error counters at a soak; the bench reads them in about 40 checks, so a build without them is not what the shipped tests prove |
| Frame totals 16 bit instead of 32 | 8 **[CALC]** | an hour of traffic wraps them: not recommended |
| Direct-call mode (no ring storage: commands as arguments, events handed up from the engine's own frame) | 80 less 12 for one staging command **[CALC]** | about 42 B of stack and engine changes in shared sources |
| Identifier list and user configuration in flash | 33 **[CALC]** | safe only if the core never writes them: the identifier list is written by the node-configuration services (a responder's), the configuration by baud-rate adjustment. Profile LP-11.12 requires that a port never writes through the configuration pointer; the generator can emit both `const` (`const_tables`) |
| Core patch: no transport-layer descriptor when the transport layer is off | 61 **[CALC]** | a patch in `patches/` (the open core defines the array whatever the switch); patch 0007 is it |
| A frame subset per interface | 8 data + 2 flags per frame the interface does not use | the generator needs a per-interface frame filter |
| Bit-packed frame and updating flags | 46 to 6 **[CALC]** | a core change; only reasonable in the lite core |
| A smaller stack | whatever the application's stack never touches | measure: fill the stack with a pattern, run a soak, read the untouched bytes |

For two commanders those levers add up, in the measured case, from 1300 bytes to about 870 with direct-call mode, counters off, no transport-layer
descriptor and identifiers in flash **[CALC]**. That fits an 8 KB part barely and leaves no room for a second channel's application state.

## 3. The lite core (`lin-cp-lite`)

The lite core (`lite/`, specified in `spec/lite-core.md`) drops what a LIN-CP node does not use (diagnostics, the transport layer, the configuration
services, byte-wise flag tables). Its core state is **10 bytes per commander interface and 7 to 8 per responder**, against 171 for the open core, and it has no
descriptor array, no updating-flag table and const identifier lists.

| Build (HC12 compiler; core and generated tables, the port not included) | RAM | Code | Const (flash) |
|---|---:|---:|---:|
| 8 KB part, **two commanders** | 390 (buffers 352 = 2 x 176, flags 18, core state 20) | 3346 | 1242 |
| 8 KB part, **one commander** | 195 | 3125 | 634 |
| 16 KB part, two commanders, engine on the CPU | 390 | 3345 | 1242 |
| 8-bit HCS08 part (MC9S08PA32), **one responder** of the example LDF | 184 (buffer 168, flags 9, state 7) | 4557 (stub and anchor included) | 300 + 168 initial values |

With a port's engine block added **[CALC]** (about 180 bytes per interface with rings 2/4 and counters on, plus 21 shared), two commanders come to about 771
bytes (679 with counters off) against 1300 for the open core, and one commander to about 396. The code is larger than the open core's by design of the
compiler: the HC12 compiler turns byte arithmetic through pointers into long sequences, so the lite core alone is 2909 bytes of code for two
commanders against 4199 (the open core, indicative), a saving of 20 % in code on the same compiler.

What these figures do not cover: a lite port's own RAM (the engine's block is the published figure of the S12 ports), the stack depth of the chain interrupt, event,
core and operation, and a board measurement. The costs of the core's own state per interface are the reason to choose the lite core on a part with
less than about 2 KB of RAM left for LIN, or with two commanders on 8 KB.

## 4. What the open core costs, linked

The core, a generated configuration and a stub port (`tests/stubs/lin_port_stub.c`: the 19 symbols, empty bodies) linked for an S12X part with the HC12
compiler. **There is no port in these numbers**, so they are a floor; the port's cost is section 1 (about 200 bytes of RAM per interface for the S12 engines).
These were linked with the core before patches 0002 to 0008, so relink with yours; the tables depend on the LDF (the example LDF has 22 frames per interface).

| configuration | RAM (core + tables) | code | const (flash) |
|---|---:|---:|---:|
| two commanders | 875 | 4199 | 2117 |
| two commanders, **every table mutable** (the XGATE engine must read tables from RAM) | 2931 | 4199 | 61 |
| two responders | 673 | 3012 | 622 |
| one commander, second interface inert | 442 | 4210 | 1060 |
| one responder, second interface inert | 341 | 2998 | 315 |

The jump from 875 to 2931 bytes of RAM is the price of putting the generated tables in RAM for a coprocessor that cannot read flash (see
[`platforms/s12-s12x.md`](platforms/s12-s12x.md) section 5). Keep the tables the engine does not read in flash (`const_tables` in `spec/config.md`).
To get your numbers, build the core, a generated configuration and the stub, link, and read the linker map; the host bench does not measure sizes.

## 5. An 8-bit part: S08PA (the port is `ports/s08pa-sci`, developed around the MC9S08PA16A; its status is in `ports/README.md`)

* **Parts.** MC9S08PA16 has 2048 bytes of RAM; PA32 and PA60 have 4096. An old stack for one responder interface took about 317 bytes of RAM, 2405 of code and 313 of
  const on this family (15 % of the RAM of a PA16).
* **The SCI is not the S12 SCI v5.** There is no alternate register map and **no bit-error detect**: read-back of the node's own header and responses must be done in
  software, by comparing each received byte with the transmitted one in the receive interrupt. Break detection is `LBKDE` / `LBKDIF`; how `BRK13` and the detector
  length interact is for the part's reference manual (the S12 detector fires at 10 bit times, which the profile accepts, LP-2.3; check yours).
* **A port design has to answer, in this order:** the RAM it adds against the old stack (one responder interface of an S12-style engine with rings 2/4, no trace and no
  counters is about 125 bytes of block and 50 of statics, plus the core's responder state and the tables); whether the engine, written in the XGATE's 16-bit C subset,
  compiles for the HCS08; which timer gives the 500 us tick (TPM or MTIM); that the SCI interrupt shares the only interrupt level the CPU has (the I bit), so the
  application's longest interrupt must be shorter than a byte (521 us); and where the shared block lives (the 256-byte direct page makes byte access cheap, and a block
  of about 130 bytes is a large share of it).

The lite core is the only core that fits; its measured figure for one responder of the example LDF is in section 3. See [`HARDWARE-MATRIX.md`](HARDWARE-MATRIX.md).
