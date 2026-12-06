<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Compiler notes: C dialect, old embedded compilers, the XGATE subset

What the sources assume of a compiler, and what bit us on the compilers we used: the HC12 compiler (S12/S12X CPU), the XGATE compiler (S12X coprocessor) and, on the host,
gcc and clang. The rules are in the profile (`spec/lincp-profile.md` LP-12.2); this page gives the reasons and the traps.

## 1. The dialect everything is written in

Everything we generate or write for the profile (generated files, the lite core, ports, shims) builds with an old embedded C compiler with **no warnings from our files**, and with gcc and
clang `-std=c99 -Wall -Wextra`:

* C90 constructs only: `/* */` comments, no declarations after statements, no designated initialisers, no enumerations in generated code, no `inline`;
* bit-field members of type `int` or `unsigned int` only;
* no dependence on `<stdint.h>` or `<stdbool.h>`: the HC12 tool chain ships neither, so `ports/shims/hc12/` supplies them (use your own on another compiler);
* every numeric macro and literal has a `U` or `UL` suffix, so the code is safe with a 16-bit `int`;
* null pointers in generated tables are written through one macro (`LIN_CFG_NULL`, `((void *)0)`): a plain `0` as a pointer or function-pointer initialiser draws one "implicit
  cast" warning per initialiser on the HC12 compiler;
* the one allowed suppression is documented: with `section_style = "pragma"` the generated file starts with a pragma that disables the compiler's "other segment than in previous
  declaration" message, because the core's `lin.h` declares the shared arrays without a segment.

On the host the test harness turns any warning in our files into a failure, under both gcc and clang. gcc cannot prove that a 64-bit intermediate fits 32 bits where clang can, so an
unnecessary-looking cast (for example around a baud-divisor computation) is deliberate.

## 2. Building the open core with an old compiler

The core in `upstream/` is C99. Three mechanical adaptations let it build on a C90-only compiler with no errors (9 of 9 objects in the case measured):

1. supply `stdint.h` and `stdbool.h` (the shims);
2. compile with `-Dinline=` (the core uses `inline` in seven places, in `lin.h`, `lin_driver.h` and `lowlevel/lin_driver.c`). The inline helpers then become ordinary static functions, so
   the linker needs the symbols they call: define **all 19** seam symbols, including `LIN_MakeChecksumByte` and `LIN_AutoBaudCapture` ([`PORTING.md`](PORTING.md) rule 12);
3. patch 0003 moves the 21 `DEV_ASSERT` statements that precede declarations below them ([`core-gaps-and-patches.md`](core-gaps-and-patches.md)).

Always compile and link `lin_j2602_proto.c`, also with J2602 switched off: the common API calls a function from it outside any switch.

## 3. The trap: calling the API through an implicit declaration

On the HC12 compiler, **a call to an undeclared function is accepted and its 8-bit arguments are widened to 16-bit words**. `l_sch_set(ifc, schedule, entry)` then silently never starts a schedule
(compiler message C1801, a warning that is easy to miss). The open core's `lin.h` declares the driver-level calls and **not** the application API; the API prototypes come from
`lin_common_api.h`. The generated `lin_app_names.h` includes it after the configuration header, so an application that includes `lin_app_names.h` alone sees every function its build
provides (`spec/interface-names.md` section 1a). Treat an implicit declaration as an error in your build flags where the compiler allows it. A build with no commander interface does not
declare `l_sch_set` and `l_sch_tick` at all, so an application that calls them there does not compile, which is intended.

## 4. The XGATE compiler and the two compilers' layouts

Facts found by building the byte engine for the XGATE coprocessor (S12X) with its compiler and linking it with the HC12 half:

* **Structure layout differs.** The XGATE compiler pads a structure to an even size and aligns a 16-bit member to an even offset; the HC12 compiler packs. The same structure was 290 bytes
  in one object and 282 in the other (a 13-byte entry), and the linker complained about it. Give every shared structure an even size and its 16-bit members even offsets, and make a
  difference a **compile error** on each compiler (a size check, `LINP_CHECK_SIZE` in `ports/common/engine/include/linp_shared.h`). Keep the RAM regions of the linker file aligned to 2
  (`ALIGN 2[1:1]`), or the shared blocks can land on odd addresses.
* **A load or store reaches 0 to 31 bytes from its pointer in one instruction**; further out costs an extra add. Put the hot fields of a structure in its first 26 bytes and the rings last
  (this took 216 bytes of code out of the engine).
* **Named objects are relocated to their XGATE address by the linker.** Code that names a shared object loads the XGATE-view address (CPU + `0xC000`) with no adjustment in the source; the
  `#pragma DATA_SEG` around the `extern` declarations tells the compiler which section the object lives in, `#pragma CODE_SEG` puts the code into RAM. A pointer the CPU hands to the XGATE
  would need an adjustment; the port hands over none.
* **Pragma placement.** A `#pragma CODE_SEG` placed after the prototypes of the functions it then defines draws "other segment" (C4200): put the pragma before the includes. A
  `do { } while (0)` macro or a constant condition draws "condition always false" (C4001): use a function, or `#if`. An unused `interrupt` parameter draws C5703: `(void)param`.
* **The calling convention** saves what a function uses on the XGATE stack (the return-address register and up to two more, then locals). Keep the call graph acyclic and check the deepest
  chain against the stack size each XGATE priority group has (76 of 126 bytes in the port).
* **Flag registers that clear by writing 1.** A bit operation (read-modify-write) on such a register clears every other pending flag in it: write the register with a plain store. A lint
  (`tests/ports/s12-sci/check_layering.py`) refuses a bit operation on the timer's flag registers.

## 5. The XGATE C subset

The engine is one translation unit written to the least the XGATE compiler and the instruction set allow, checked on the host by `tests/ports/s12x-xgate/check_xgate_subset.py` (on the
preprocessor's output, so a macro's body is looked at where it is used) and by a C90-pedantic compile:

* types `unsigned char` and `unsigned short` only; no `int`, `long`, `float`, `signed`; no bit-fields;
* **no multiply, divide or remainder** (the XGATE has none of the three instructions); ring-entry sizes of 12 and 14 bytes are indexed by shifts and adds (`h * 14` is two shifts and
  a subtract) and a product of two constants folds;
* **no 32-bit arithmetic**: a frame total is two 16-bit halves with a carry; a shift count is a constant below 16; no structure assignment (the compiler calls a block-copy routine);
* every loop has a constant bound (`for (i = 0U; (i < n) && (i < 8U); i++)`), and there is no `switch`, no function pointer, no recursion, no library call, no static local and no initialised
  local array;
* register access only through the macros of one hardware-layer header (`include/linp_hal.h`), so the same engine compiles for the XGATE, for a CPU interrupt and for the host models;
* shared data is mutable RAM in a named section and the engine has no `const` data: the XGATE reaches flash only through a window that maps the start of one flash block (RM-XE 3.4.2.4.1), so the
  engine and every table it reads live in RAM.

The listing of a good build has no `MUL`, no `DIV` and no call to a library routine: every `JAL` goes to a function of the file. `tests/ports/s12x-xgate/port_map_lint.py` reads a linker map and
fails on an odd shared block, a block outside the shared section, or an XGATE function that uses a library routine.

## 6. Checking a port without the target compiler

The host builds catch most of this early: `tests/ports/s12x-xgate/` and `tests/ports/s12-sci/` compile the real port sources for the host with register-level models, run the subset check, the
single-writer check (`check_single_writer.py`: every shared field has one writer) and the layering lint; a C90 `-pedantic -Wconversion -Werror` compile of the engine runs in the suite. What they
cannot show is the target compiler's own messages and layout: build once with the real compiler as early as you can.
