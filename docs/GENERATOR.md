<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Generator (`src/lingen/`)

The reference for the generator: its inputs, its outputs, its validators and its exit status. It is written from the public LIN 2.2A specification, `spec/`
(`lincp-profile.md`, `ldf-subset.md`, `model.md`, `config.md`, `interface-names.md`) and the BSD core in `upstream/mcux-lin_stack`; `spec/config.md` is the authority for the
configuration keys and `spec/model.md` section 7 for the validators.

## What it does

```
LDF (LIN-CP subset) ──┐
                      ├─► parse ─► model + validators ─► lin_cfg.h / lin_cfg.c   (open core: upstream/mcux-lin_stack)
TOML config ──────────┘                              ├─► lin_app_names.h         (application-facing names)
                                                     └─► frames.json             (ID, PID, length, positions; for tests)
```

```
python3 -m lingen --ldf bus.ldf --config gen.toml --out build/lin/ [--verbose]
```

`src/` must be on `PYTHONPATH` (or `pip install -e .`; `pyproject.toml` defines the `lingen` script). Python 3.11+, standard library only
(`tomllib`). **Exit status** (`spec/config.md` section 6): **0** generated; **1** an error in the input or an I/O problem, always `file:line: message`, never a traceback
(an unreadable or missing configuration or LDF, a path with a NUL, hostile TOML, an `--out` that cannot be created or written, an LDF the parser cannot digest); **2** command-line usage;
**70** an internal error, a bug in the generator: one `internal error: <type>: <message>` line, nothing left behind. **Output is staged**: every file is written under a temporary name in
the output directory and renamed only when all four are complete (a target that cannot be replaced is found first, a failure in the middle puts the earlier generation back), so a failed
run leaves the files of the earlier run untouched and a reader never sees an empty or truncated file. **Warnings** go to
stderr and do not change the exit status; **informational lines** (model.md severity I: accepted deviations) are printed only with `--verbose`.

`--ldf` may be given several times when the interfaces use different LDFs; the configuration's `ldf` key then picks one by file name. With
exactly one `--ldf` every interface uses it (one LDF on both interfaces is fine). With no `--ldf`, each interface's `ldf` path is read relative to
the configuration file. Two `--ldf` files with the same base name are an error (the base name is the selector); an `--ldf` that no interface selects is a warning. Every configuration
error names the line of the key however it is written (plain, dotted, quoted, spaced or inside an inline table); only LF and CRLF end a line (U+2028, U+2029 and U+0085 do not). A section
name is `A-Z a-z 0-9 _ . , $ -` and nothing else, not even a trailing newline.

## Configuration file (`spec/config.md` is the authority)

TOML; every error names the file and the line of the key; a key not listed is an error.

```toml
[core]                          # optional
kind            = "open"        # the open BSD core (track A) or "lite" (lin-cp-lite, track B: the section "The lite emitter" below)
timeout_unit_us = 500           # period of the driver's timeout tick (macro TIME_OUT_UNIT_US)
section_style   = "gnu"         # "gnu": __attribute__((section("NAME")));  "pragma": #pragma DATA_SEG / CONST_SEG NAME
state_in_cfg    = false         # define g_lin_tl_descriptor_array, g_lin_protocol_state_array, g_lin_master_data_array here
                                # (false: the open core's lowlevel/lin.c defines them; true only with a patched lin.c or a driver double)
profile_checks  = "error"       # the J3068 schedule checks V-17, V-18: "error" or "warn"
patches         = []            # patches/ entries the core carries (names below): the build refuses a claim the core does not carry and a patched core refuses a missing claim

[interface.LI0]                 # at least one real interface; LI1 optional; LI1 may be the only one
ldf             = "bus.ldf"     # optional when exactly one --ldf is given
node            = "Cmdr"        # a node of the LDF
role            = "commander"   # or "responder": a property of the interface, may differ per interface
hardware        = 0             # hardware instance index the port binds to; LI0 and LI1 differ (V-20)
baud            = 19200         # optional; must equal the LDF's LIN_speed (the profile's only value)
time_base_ms    = 1             # commander only: T_act, the actual period of the application's l_sch_tick call; any positive decimal, read exactly (default: the LDF's Master time base)
idle_timeout_ms = 5000          # responder: 4000..10000, default 5000; the realised window must be 4 s <= n*U and (n+1)*U < 10 s (V-19: 10000 is never accepted). commander: 0 = disabled (the default); any other value is an error
data_section    = "XGATE_DATA"  # optional: section for mutable objects
const_section   = "XGATE_CONST" # optional: section for const objects
const_tables    = true          # false: frame table, schedule tables, schedule data, identifier lists and driver configurations are emitted mutable (data section); true: all const (flash, LP-11.12)
signal_flags    = "none"        # extension, not part of the profile: "subscribed" or "all" adds per-signal flags
inert           = false         # true: the interface keeps its names but has no hardware, buffers or state (below)
```

The defaults are `signal_flags = "none"`, `state_in_cfg = false`, and `idle_timeout_ms` 5000 for a responder and disabled for a commander. `time_base_ms` is **the actual period at which the application
calls `l_sch_tick`**, not a label; see "Two time bases" below. On the stock open core a commander's idle counter cannot be turned off: the generator emits the maximum (65535 ticks, 32.8 s at 500 µs) and
prints **one** warning per build naming the commander interfaces (V-19, gap G-9). With `patches/0001-commander-no-idle-sleep.patch` applied to the core and
`core.patches = ["commander-no-idle-sleep"]` in the configuration the gap is closed and the warning does not appear.

**`core.patches`** names the patches of `patches/` the core carries: `commander-no-idle-sleep` (0001, G-9), `commander-flag-after-data` (0002, G-10), `s12-build-adaptations` (0003, G-7 item 3),
`driver-event-guards` (0004, G-12), `sleep-and-idle` (0005, G-11, G-13, G-14), `commander-bus-activity` (0006, RV-D1-08: a commander's status word shows bus activity only when there was some; no generator warning depends on it), `no-tl-descriptor` (0007, G-5 RAM note: the transport-layer descriptor array and its two `l_sch_tick` sites exist only with the layer, so 61 bytes of RAM per interface less on the S12; with `state_in_cfg = true` the claim also stops the generator defining the array), `idle-through-timeouts` (0008, G-20, RV-B-14: a responder's idle count runs in every awake node state and a response timeout does not restart it, so the window V-19 computes holds from the last event for a header or a response cut off too; the generator has no rule or warning that depends on it). **A claim is checked at build time, in both directions** (RV-D1-09): `lin_cfg.h` defines
`LIN_CFG_CLAIMS_<NAME>` for every claimed patch and every patched `lowlevel/lin.c` refuses to compile without its claim (`#error`); `lin_cfg.c` refuses a claim for which the core does not define
`LIN_CORE_CARRIES_<NAME>` (announced by the patched `include/lin.h`). A configuration for a core with all eight patches claims all eight (`tests/fixtures/bench_*.toml`); a build that applies every patch in `patches/` lists all eight in `core.patches`.

### Two time bases

A cluster has two time bases and the generator keeps them apart:

* **`T_decl`**, the declared base, is the `Master:` time base of the LDF. It only decides how many time bases a schedule entry lasts: **`n = delay / T_decl`**, which must be an
  exact integer, 1 ≤ n ≤ 255 (V-12a; an 8-bit field in the core). `n` is what is stored in the schedule table.
* **`T_act`**, the actual base, is `time_base_ms` of a commander interface, the period at which the application really calls `l_sch_tick` (default `T_decl`). A slot lasts
  **`n · T_act`** on the wire. Everything that is about time on the wire uses it: the strict slot rule (V-12b, `n·T_act > jitter + T_Frame_Maximum(N)`), the go-to-sleep slot (the
  smallest `n` with `n·T_act > jitter + T_Frame_Maximum(8)`), and the J3068 checks V-17 (period of a schedule) and V-18 (status frame gap).

`time_base_ms` is any positive real number given as a decimal and read **exactly** (TOML floats are read as the decimal digits written, never as binary doubles; `1.0833` is 10833/10000),
and it need not be a whole number of microseconds. `LIN_LIx_TIME_BASE_US` is `T_act` rounded to the nearest microsecond (halves up); the validators use the exact value, not the
rounded one. V-13 stays a warning (more than 1 % between `T_act` and `T_decl`, in either direction; exactly 1 % is silent); it is an error only for `time_base_ms` on a
responder or for two commanders with different `T_act` (one timer ticks both). The warning is printed once per build and pair of bases, naming every interface it applies to.

| Vector (all exact) | Result |
|---|---|
| `T_decl` = `T_act` = 0.125 ms, jitter 0, N = 4: `T_Frame_Maximum` = 6.125 ms | n = 49 invalid, n = 50 valid (`T:slot_strict_boundary`) |
| `T_decl` = `T_act` = 0.1 ms, jitter 0.1625 ms, N = 1: need = 4.1 ms exactly | n = 41 invalid, n = 42 valid (binary floats get 41 wrong) |
| `T_decl` 1 ms, `T_act` 1.0833 ms, a `delay 10 ms` slot | n = 10, lasts 10.833 ms (`T:legacy_tick_accepted`) |
| the same, N = 8 and `delay 9 ms` | **error V-12c** at every `T_act`: n = 9 declared bases = 9 ms is not longer than 9.0417 ms; the LDF-level check ignores `T_act`, so the wire time 9.7497 ms does not save it |
| `T_decl` 1 ms, `T_act` 0.9 ms, a `delay 10 ms` slot, N = 8 | passes V-12c (10 ms), **error V-12b**: 10 x 0.9 = 9 ms on the wire is not longer than 9.0417 ms |
| go-to-sleep slot, N = 8, jitter 0 | 10 ticks at 1 ms (10 ms); 9 ticks at 1.0833 ms (9.7497 ms) (`T:go_to_sleep_slot_actual_tick`) |
| go-to-sleep slot at the 8-bit limit | `T_act` = 0.035458 ms: 255 ticks (valid); 0.035457 ms: 256 (error) |
| schedule `Op` of a J3068/2 LDF, 52 declared ms (10, 11, 10, 11, 10) | 56.3316 ms at 1.0833 ms: passes V-17 and V-18 |
| `time_base_ms` 1.0005 / 1.0004999 / 0.9995 / 1.0833 / 1.0835 | `LIN_LIx_TIME_BASE_US` 1001 / 1000 / 1000 / 1083 / 1084 |

An application that calls `l_sch_tick` from a timer of about 1.0833 ms while its LDF declares 1 ms is therefore a valid input: `time_base_ms = 1.0833` over a J3068/2 LDF generates and
prints one V-13 warning (`T:legacy_tick_accepted`). Calling `l_sch_tick` from a 1 ms tick removes the warning; the generator needs no change for it.

### Inert interfaces (single-channel products)

```toml
[interface.LI0]  node="Cmdr" role="commander" hardware=0 time_base_ms=1
[interface.LI1]  node="Cmdr" role="commander" inert=true
```

An inert interface needs only `ldf`, `node`, `role`; every other key is an error on it (V-21). For that interface the generator defines every accessor,
frame-flag macro and schedule id so shared application code compiles, but: reads return the signal's LDF initial value as a constant; writes evaluate their
argument once and store nothing; flag tests read false, clears do nothing; schedule ids and the handle `LIx` are 255; the macro `LIN_LIx_IS_INERT` is 1; and
nothing is allocated (no buffer, flag, state, schedule data, hardware binding) or counted in `LIN_NUM_OF_IFCS`, `LIN_NUM_OF_MASTER_IFCS`,
`LIN_NUM_OF_SLAVE_IFCS`, `HARDWARE_INSTANCE_COUNT`. At most one interface is inert; handles of real interfaces are their order among the real ones (a config with
only `[interface.LI1]` gives `LI1` the handle 0 and defines no `LI0_*` names). Passing an inert handle to a core function is a programming error.

## Generated files

All C-side files start with `Generated by lin-tools <version> from sha256:<digest>`, the SPDX line and the copyright line. The digest covers the LDF bytes (per
interface, in order) and the configuration bytes; file names, paths and dates are not in the output, so the same inputs give byte-identical output anywhere. Order
that is not semantic is sorted: frames by ID, schedule tables and signals by name; slot order inside a schedule is kept.

C rules (spec LP-12.2): C90 constructs only (no `//`, no declarations after statements, no designated initialisers, no `inline`, no enumerations), every numeric macro
and literal has a `U`/`UL` suffix (16-bit `int` safe), null pointers are written `LIN_CFG_NULL` (`((void *)0)`: a plain `0` draws the HC12 compiler's message C4800), no dependence on
`<stdint.h>`. The files compile with `gcc`/`clang -std=c99 -Wall -Wextra -Wdeclaration-after-statement` without warnings (`tests/test_compile.py`) **and** with
the HC12 compiler of CodeWarrior for S12(X) 5.2 (`chc12`) with no message from a generated file, in four configurations including pragma sections and an inert interface (that build
is not part of the public test suite). What an old compiler needs for the open core itself is in `spec/lincp-profile.md` G-7 and [`compilers.md`](compilers.md).

### `lin_cfg.h`, `lin_cfg.c` (open core)

What `upstream/mcux-lin_stack/include/lin.h` declares as generated:

* switches: `SUPPORT_MASTER_MODE` / `SUPPORT_SLAVE_MODE` follow the roles used; `SUPPORT_PROTOCOL_21 1`; `SUPPORT_PROTOCOL_J2602`, `SUPPORT_TRANSPORT_LAYER`,
  `SUPPORT_DIAG_CLASS_II/III`, `SUPPORT_DIAG_SERVICE` all 0, so every transport/diagnostic field is zero or NULL;
* counts and sizes (real interfaces only): `LIN_NUM_OF_IFCS`, `LIN_NUM_OF_MASTER_IFCS`, `LIN_NUM_OF_SLAVE_IFCS`, `HARDWARE_INSTANCE_COUNT`, `LIN_NUM_OF_FRMS`,
  `LIN_NUM_OF_SCHD_TBL`, `LIN_FRAME_BUF_SIZE`, `LIN_FLAG_BUF_SIZE`, `MAX_LENGTH_SERVICE`, `TIME_OUT_UNIT_US`, plus `LIN_LIx_HARDWARE_INSTANCE`, `LIN_LIx_IS_COMMANDER`,
  `LIN_LIx_TIME_BASE_US` for the application's timer and port, and `LIN_LIx_IS_INERT` for an inert interface;
* the handle types (`l_ifc_handle`, `l_frame_handle`, `l_schedule_handle`, ... all `l_u8`);
* the tables `g_lin_protocol_user_cfg_array`, `g_lin_node_attribute_array`, `g_lin_frame_data_buffer` (all ones with the initial signal values packed over them),
  `g_lin_flag_handle_tbl` (one byte when `signal_flags = "none"`: a zero-length array is not C), `g_lin_frame_flag_handle_tbl`, `g_lin_frame_updating_flag_tbl`,
  `g_buffer_backup_data`, `g_lin_virtual_ifc`, `g_lin_hardware_ifc` (unused hardware instances hold 255), `timerGetTimeIntervalCallbackArr` (all NULL: no auto-baud), and,
  only with `state_in_cfg = true`, the per-interface state arrays;
* `lin_cfg_sig_rd` / `lin_cfg_sig_wr` and one `lin_cfg_wr_<LIx>_<signal>` per multi-frame signal: the helpers behind the signal accessors (below).

Layout: frame handles, schedule handles, frame-buffer offsets and flag offsets are global over the real interfaces, because the core indexes
`g_lin_frame_flag_handle_tbl` and friends by frame handle alone; each interface owns a contiguous range (`frame_start`, `schedule_start`), so two interfaces never share
a mutable element. Frame table entries per interface, ordered by frame ID: every frame the node publishes or subscribes to, every frame its schedules use (commander), and
the **go-to-sleep command (id 60, type diagnostic)** last. It is what lets the core send and recognise the command with the transport layer off; id 61 (SlaveResp) is
deliberately absent, so a header for it is ignored (`T:id61_ignored`). A commander's schedule range is `LIN_NULL_SCHEDULE`, `GOTO_SLEEP_SCHEDULE` (one slot carrying
`00 FF FF FF FF FF FF FF`, **the smallest number of actual time bases valid under the strict slot rule for 8 bytes**, 10 at 1 ms and jitter 0, 9 at 1.0833 ms), then the LDF's schedules.
Slot delays are stored as the integer `n` of declared time bases; the comment next to each slot in `lin_cfg.c` gives its length on the wire, `n·T_act`.

### Inventory of the generated objects

Every object with storage that `lin_cfg.c` defines, with its size for **an example dual-commander build** (one J3068/2 LDF of 22 frames and 7 schedules on both interfaces, `LI0` hardware 2,
`LI1` hardware 0, `signal_flags = "none"`, `state_in_cfg = false`, default `const_tables = true`, no sections named): `LIN_NUM_OF_IFCS` 2, `LIN_NUM_OF_FRMS` 46 (2 x 22 LDF frames + 2 go-to-sleep entries),
`LIN_NUM_OF_SCHD_TBL` 18 (2 x (NULL, go-to-sleep and the LDF's 7)), `LIN_FRAME_BUF_SIZE` 352, `HARDWARE_INSTANCE_COUNT` 3, 146 schedule slots (2 x 73). **Size model** (HC12/HCS12X, CodeWarrior):
`l_u8` and `l_bool` 1 byte, `l_u16` 2, `l_u32` 4, enums 2, data pointers 2, no padding, so `lin_frame_t` 11, `lin_schedule_t` 5, `lin_schedule_data_t` 10, `lin_user_config_t` 9,
`lin_protocol_user_config_t` 25 (with `SUPPORT_TRANSPORT_LAYER 0`), `lin_node_attribute_t` not needed here. The model reproduces the linker map of that build (measured on an example application)
**exactly for the const tables (2056 B) and for what stays const when `const_tables = false` (61 B)**; for any other compiler, take the sizes from its map: the counts and formulas are exact.

Placement keys act on the whole object kind, all-or-nothing, and must be equal on both interfaces (V-14): `data_section` puts the objects marked "data" in a named section (`__attribute__((section))` or
`#pragma DATA_SEG`, per `core.section_style`), `const_section` the ones marked "const", and `const_tables = false` turns the five marked "table" into data objects placed by `data_section` (LP-11.12: the identifier lists and the driver configurations are in the group with the three tables, because no profile node writes them). No object has a key of its own: per-object placement is not offered.

| Object | What it is | Mutable? | Size: formula, value for the build | Placed by |
|---|---|---|---|---|
| `g_lin_frame_data_buffer` | frame data of every unconditional frame of every real interface: all ones with the initial signal values packed over them (bits no signal covers are recessive, LIN 2.2A 2.3.3, LP-5.7: a 2-byte frame with a 4-bit signal of value 5 at bit 0 starts as `F5 FF`); `volatile`; signal accessors, the core and the port all read and write it | mutable | `LIN_FRAME_BUF_SIZE` = sum of the data lengths of the unconditional frames in the tables = 352 B (176 per interface) | `data_section` |
| `g_lin_flag_handle_tbl` | one byte per signal flag (extension, `signal_flags`); one byte when there are none (a zero-length array is not C) | mutable | `max(1, signal flags)` = 1 B | `data_section` |
| `g_lin_frame_flag_handle_tbl` | one frame flag per frame table entry (set on receive or transmit, cleared by the application) | mutable | `LIN_NUM_OF_FRMS` x 1 = 46 B | `data_section` |
| `g_lin_frame_updating_flag_tbl` | per frame: which bytes a signal write is changing (the core reads `g_buffer_backup_data` meanwhile) | mutable | `LIN_NUM_OF_FRMS` x 1 = 46 B | `data_section` |
| `g_buffer_backup_data` | the previous bytes of the frame being written (one buffer for the whole node, gap G-4) | mutable | 8 B | `data_section` |
| `s_lin_user_config_LIx` (`static`) | `lin_user_config_t` of an interface: baud rate, role, auto-baud off, no timer callback; one per real interface. The core's pointer to it is not const-qualified, so `g_lin_protocol_user_cfg_array` holds `(lin_user_config_t *)&s_lin_user_config_LIx`; **a port must not write through the pointer it gets in `LIN_DRV_Init`** (LP-11.12; the bench's driver model fails a scenario that does, `driver_config_untouched`) | const (table) | 9 B x real interfaces = 18 B | `const_section` of that interface; mutable in `data_section` with `const_tables = false` |
| `s_lin_ids_LIx` (`static`) | the identifiers of an interface's frame table (index 0 unused), the core's `list_identifiers_RAM_ptr`, which only its diagnostic services write (compiled out with `SUPPORT_DIAG_SERVICE 0`); referenced through `(l_u8 *)s_lin_ids_LIx` | const (table) | `(1 + frame table entries of the interface)` = 24 B each, 48 B | `const_section` of that interface; mutable in `data_section` with `const_tables = false` |
| `s_lin_sch_LIx_<S>` (`static`, one per schedule except `LIN_NULL_SCHEDULE`) | slots of a schedule: frame handle, number of declared time bases `n`, eight diagnostic bytes (go-to-sleep carries `00 FF .. FF`) | const (table) | 10 B x slots: 146 x 10 = 1460 B (Init 9, Op 5, Op252 21, Op252Req 13, Op252Resp 13, Op3 7, Ver 4, go-to-sleep 1 slots, twice) | `const_section`; with `const_tables = false` mutable in `data_section` |
| `s_lin_frames` (`static`) | frame table of all interfaces: type, length, response direction, buffer offset, flag offset and count; global frame handles index it | const (table) | `LIN_NUM_OF_FRMS` x 11 = 506 B | `const_section`; mutable in `data_section` with `const_tables = false` |
| `s_lin_schedules` (`static`) | schedule table of all commanders: slot count, kind, pointer to the slots | const (table) | `LIN_NUM_OF_SCHD_TBL` x 5 = 90 B (1 entry for `LIN_NULL_SCHEDULE` and `GOTO_SLEEP_SCHEDULE` too) | `const_section`; mutable in `data_section` with `const_tables = false` |
| `g_lin_protocol_user_cfg_array` | per interface: protocol and language version, role, first frame and schedule handle, counts, idle timeout in ticks, pointers to the tables above | const | `LIN_NUM_OF_IFCS` x 25 = 50 B | `const_section` (never mutable) |
| `g_lin_node_attribute_array` | responders only: NAD, product and serial numbers, `response_error` (not wired, G-1) and transport timing | const | `LIN_NUM_OF_SLAVE_IFCS` x `sizeof(lin_node_attribute_t)`; 0 here (the build has no responder) | `const_section` |
| `g_lin_virtual_ifc` | interface handle to hardware instance number | const | `LIN_NUM_OF_IFCS` x 4 = 8 B | `const_section` |
| `g_lin_hardware_ifc` | hardware instance to interface handle (255 for an unused instance) | const | `HARDWARE_INSTANCE_COUNT` x 1 = 3 B | `const_section` |
| `timerGetTimeIntervalCallbackArr` | per interface the auto-baud timer callback: all NULL (no auto-baud) | const | `LIN_NUM_OF_IFCS` x pointer = 4 B | `const_section` |
| with `core.state_in_cfg = true` only: `g_lin_tl_descriptor_array` (not with the claim `no-tl-descriptor`: patch 0007's core has none), `g_lin_protocol_state_array`, `g_lin_master_data_array` | the core's per-interface run-time state; by default `lowlevel/lin.c` defines them (G-5) and the generator emits nothing | mutable | `LIN_NUM_OF_IFCS` (masters for the third) x `sizeof` of the core's structures; the S12 link of this build shows 359 B of near RAM besides `SHARED_NEAR_DATA` | `data_section` |

Totals for the build with the model: the three tables 2056 B (1460 + 506 + 90), the identifier lists and driver configurations 66 B (48 + 18), the always-const objects 61 B (50 + 8 + 3), the callback array 4 B,
the mutable data objects 451 B. By default that is 451 B mutable and 2187 B const; with `const_tables = false` 2573 B mutable and 65 B const. Measured on an example application with the identifier lists and driver
configurations still mutable (the model then gave 517 B mutable and 2121 B const by default): the linker map had the tables (2056 B) and the always-const objects (61 B) exactly, and 522 B (default) and 2578 B
(`const_tables = false`) mutable, 5 B more than the model in both, 4 B of which may be the callback array that its linker did not report as const. Making those two kinds const, together with patch 0007, made
the linked image smaller by 94 B per interface on the MC9S12G96 (two commanders: near RAM 8530 to 8342) and by 95 B on the XET256 (near RAM 5362 to 5172), the linker's figures (identifier list and configuration
33 or 34 with alignment, descriptor 61); `const_tables = false` gives back only the 33 or 34 per interface. Code, not data: `lin_cfg_raw_rd` (`static`), `lin_cfg_sig_rd`, `lin_cfg_sig_wr` and one
`lin_cfg_wr_<LIx>_<S>` per multi-frame signal.
`lin_cfg.h` and `lin_app_names.h` define only macros and inline-free declarations: no storage.

### `lin_app_names.h` (application names, `spec/interface-names.md`)

| Name | Meaning |
|---|---|
| the API functions | `l_sys_init`, `l_ifc_init`, `l_ifc_wake_up`, `l_ifc_read_status`, and in a build with a commander `l_sch_set`, `l_sch_tick`: **declared by the core's `lin_common_api.h`, which this header includes**. The core's `lin.h` declares none of them, and an application that includes only `lin_app_names.h` would get implicit declarations: on the HC12 the 8-bit arguments of `l_sch_set` then travel as 16-bit words and a commander silently never starts a schedule (`T:app_names_declares_the_api`, `tests/test_app_names_header.py`; [`compilers.md`](compilers.md) section 3). In a responder-only build `l_sch_set` and `l_sch_tick` do not exist (the core declares them under `SUPPORT_MASTER_MODE`) |
| `LI0`, `LI1` | interface handles (255 if inert) |
| `LIx_<schedule>`, `LIx_LIN_NULL_SCHEDULE`, `LIx_GOTO_SLEEP_SCHEDULE` | schedule ids; on a responder interface they exist (value 0) so shared application code that names them compiles; **in a build that has a commander interface** `l_sch_set` ignores a responder interface, **in one without it `l_sch_set` and `l_sch_tick` are not declared** and a call does not compile (a responder has no schedule: LIN 2.2A 7.2.4.1/7.2.4.2 "master node only", LP-4.3; `T:responder_only_has_no_schedule_api`); 255 on an inert interface |
| `l_u8_rd_LIx_S()` / `l_u8_wr_LIx_S(v)` | scalar signals of 1..8 bits (also `l_bool_*` for 1 bit); `l_u16_*` for 9..16 bits. Byte arrays have no accessors |
| `l_flg_tst_LIx_F_flag()` / `l_flg_clr_LIx_F_flag()` | **frame flag**: frame `F` has been received or transmitted without error since cleared (the core's `g_lin_frame_flag_handle_tbl`). Always present. Test-then-clear can lose an event on track A (G-8) |
| `S_<frame>` | a signal the LDF packs into several frames is read, written and flagged per frame under this name (for example `EvAwake_EvStatus`) |
| `l_flg_tst/clr_LIx_S_flag()` | **signal flag**: an opt-in extension (`signal_flags`), not part of the profile and not part of the carried-over names. A signal flag with the same name as a frame flag is an error (V-09) |

Plain `S` of a multi-frame signal: the write macro writes every instance the node can reach (this is how an application sets a start value on either role; it calls the generated
function `lin_cfg_wr_<LIx>_<S>`, so the argument is evaluated once and the macro opens no block, which the HC12 optimiser warns about); the read macro exists only for a signal the
node publishes (first instance); there is no plain read of a received multi-frame signal (it does not compile, `T:multiframe_plain_read_rejected`).

Only signals the node publishes or subscribes to exist on an interface. A read of one byte is a single volatile access; a multi-byte read is repeated until two reads agree; a write
snapshots the old bytes into the core's `g_buffer_backup_data` and sets the frame's `g_lin_frame_updating_flag_tbl` bits while it changes the buffer, so the core never answers with a
half-written signal (`T:signal_write_in_progress` shows the response side; a real preemption needs hardware). Sleep-state constants (`LIN_NODE_SLEEP_MODE`) belong to the core or port header,
never to a generated file (A3).

### `frames.json`

For every interface: node, role, inert flag, handle, hardware instance, time base, frame range; for every frame its name, ID, **PID**, length, publisher, subscribers, handle, buffer
offset, flag offset/count and, per signal, bit offset, byte, bit within the byte, width, kind, publisher, subscribers, buffer offset and flag index; for every schedule its handle and
slots (frame ID, `ticks` = n, `delay_ms` = the length on the wire, `n·T_act`); per interface also `time_base_us` (rounded), `time_base_ms` (T_act) and `declared_time_base_ms` (T_decl). No frame's ID is otherwise visible in the C tables (a swapped id would otherwise go unnoticed), so the tests compare this file with the standard's table.

## The lite emitter (`core.kind = "lite"`, spec `lite-core.md` section 6)

`core.kind = "lite"` makes the generator write the tables for `lite/` (the minimal core of track B) instead of the open core's: the same LDF, the same configuration keys, the same validators V-01 to V-23, **four files**:

| File | Content |
|---|---|
| `lite_cfg.h` | `LITE_NIFC`, `LITE_NCMD`, `LITE_NRSP` (the counts that decide which API the build has), `LITE_TMO_HDR` (the header timeout's count k), `TIME_OUT_UNIT_US`, `HARDWARE_INSTANCE_COUNT`, per interface `LIN_LIx_HARDWARE_INSTANCE`, `LIN_LIx_IS_COMMANDER`, `LIN_LIx_TIME_BASE_US` (`LIN_LIx_IS_INERT` on an inert one), and the declarations of the tables and of the plain multi-frame write functions |
| `lite_cfg.c` | per real interface the **mutable** objects (the frame data buffer of its frames at their lengths with the initial values packed over all ones, the packed frame flags, the core's state: 10 bytes for a commander, 8 for a responder) and the **const** tables in flash (frame table **ending with the go-to-sleep entry, id 60**, the 64-byte **id index** that gives an identifier's table entry in one load, slots, schedules, the response_error carriers), one `lite_ifc_t` per interface, and the response timeout counts k by data length (`lite_tmo_resp`, the partial-response timeout counted from the first byte) and the no-start abort counts (`lite_tmo_nostart`: `max(k_response(N), floor((23.6 + 4 (N + 1)) * T_Bit / U) + 3)`, lite-core.md section 5, RV-L-22); offsets and flag indexes start at 0 on each interface |
| `lin_app_names.h` | the same names as for the open core (`interface-names.md`), over the lite core's functions, plus `l_flg_take_LIx_F_flag()` (the atomic test-and-clear); it includes `lite_api.h`, which declares the API (`l_sch_set` and `l_sch_tick` only if an interface is a commander) |
| `frames.json` | unchanged (the open core's layout: handles and offsets global over the interfaces; the lite tables are per interface) |

What the lite core needs and the open core's output has and the lite output has **not**: no identifier list, no driver-configuration record, no transport-layer descriptor, no backup buffer, no updating-flag table, no per-signal flags. **Rules:** `core.patches` must be empty and `core.state_in_cfg` must not be set (both are errors naming the key's line, `config.md` section 2); `core.timeout_unit_us` is the tick of `lite_timeout_tick()`; **the timeout counts are k = floor(T/U) + 2** (a counter armed with k expires at the k-th following tick: 6 for the header and 15 for an 8-byte response at 500 µs) and must fit one byte (V-15: at most 255); `signal_flags` other than `"none"` is an error (no per-signal flags for lite); **V-14 is lifted** (the lite state is per interface, so `data_section`, `const_section` and `const_tables` may differ between the interfaces); **V-15 uses the lite core's limits** (254 frame table entries per interface with the go-to-sleep entry, 254 schedules with the two built-in ones, 254 slots per schedule, idle k at most 65535); V-23 (a responder node without a `response_error` attribute) is a **warning** because the lite core wires `response_error` natively (it stays informational for the open core), V-16 and the G-9 warning of a commander do not apply. A responder's `idle_timeout_ms` becomes the count `k = n + 1`, `n = ceil(T_cfg / U)` (V-19's realised window is the same); the window the core realises is `(n·U, (n+1)·U]` (V-19 unchanged). The placement keys work as for the open core: the mutable objects go to `data_section`, the tables to `const_section` (`const_tables = false` makes the frame, slot, schedule and carrier tables mutable).

Tests: `tests/test_lite_gen.py` (files, determinism, strict C90 builds of every shape of build with the core, `frames.json` against the open core's, the layout, placement, the errors and warnings, the timeouts and idle ticks against an independent computation, random signal layouts through the generated accessors and the core with sanitizers, `T:app_names_declares_the_api` and `T:responder_only_has_no_schedule_api` for the lite header, inert interfaces).

## Errors, warnings, notes

Every message starts `<file>:<line>: `. The file is the one that contains the offending text (the LDF for LDF problems, the configuration for configuration problems; a problem
that involves both names both).

### `unsupported (outside the LIN-CP profile)`

```
<file>:<line>: unsupported (outside the LIN-CP profile): <construct>
```

Raised by the parser at the line of the construct; the generator stops and writes nothing. These are never ignored silently (`spec/ldf-subset.md` section 5).

| `<construct>` | Cause |
|---|---|
| `sporadic frames (Sporadic_frames)` | a `Sporadic_frames` section |
| `event-triggered frames (Event_triggered_frames)` | an `Event_triggered_frames` section |
| `node composition (Node_composition)` | a `Node_composition` section |
| `signal groups (Signal_groups)` | a `Signal_groups` section |
| `Channel_name postfix (Channel_name)` | `Channel_name = ...;` (it renames every object) |
| `schedule command MasterReq` (also `SlaveResp`, `AssignNAD`, `ConditionalChangeNAD`, `DataDump`, `SaveConfiguration`, `AssignFrameIdRange`, `FreeFormat`, `AssignFrameId`) | that command in a schedule table |
| `LIN_protocol_version "<v>" (accepted: "2.1", "2.2")` | any other protocol version |
| `LIN_language_version "<v>" (accepted: "2.1", "2.2")` | any other language version |
| `LIN_speed <n> kbps (accepted: 19.2 kbps)` | any other speed |

Accepted and ignored: `Diagnostic_signals`, `Diagnostic_frames`, `Signal_encoding_types`, `Signal_representation`, and the content of `Node_attributes` other than
`response_error`. A schedule that uses a diagnostic frame (`MasterReq`, `SlaveResp`) is rejected by the table above. Numbers are limited to 40 characters and an exponent of 30
(a hand edit like `1e999999999 ms` is an error, not a hang); time base, jitter and slot delay to 1 000 000 ms.

### Validators (`spec/model.md` section 7)

| ID | Rule | Sev. |
|---|---|---|
| V-01..V-08 | unique names; scalar 1..16 / array 8..64 bits; initial values fit; publisher and subscribers exist; frame id 0..59 unique, size 1..8, reserved frame names; signals inside the frame, published by the frame's publisher, no overlap, once per frame, arrays byte-aligned; schedule slots name declared frames, reserved schedule names; `response_error` is a 1-bit signal published by that slave | E |
| V-09 | generated names do not collide (`S_F` against another signal, a frame flag against a signal flag), and no signal/frame/schedule name starts with `LI0_`, `LI1_`, `l_`, `lin_`, `LIN_` | E |
| V-10, V-11 | node exists; a commander's node is the Master, a responder's a Slave; `baud` equals the LDF's 19.2 kbit/s | E |
| V-12 | (a) every delay is an exact whole multiple n of the declared time base `T_decl`, 1 ≤ n ≤ 255, and (c) `n·T_decl` is strictly greater than `jitter + T_Frame_Maximum(N)`: (a) and (c) are properties of the LDF and are checked for **every** interface whatever its role (responder-only and inert builds included); (b) `n·T_act` is **strictly greater** than `jitter + T_Frame_Maximum(N)`, commanders only (exact rational arithmetic: at 0.125 ms and N = 4, 49 bases is invalid and 50 valid; the message prints the delay as written and names the smallest valid slot) | E |
| V-13 | both commanders share one actual time base; `time_base_ms` on a responder is an error; an actual time base more than 1 % from the LDF's declared one (once per build) | E, E, W |
| V-14 | placement keys (section, const policy) equal on both real interfaces (the core's arrays are shared) | E |
| V-15 | capacity of the open core that a profile design can reach: 254 schedule tables **counting the two built-in ones**, 254 slots per schedule, 254 signal flags if enabled (at the `signal_flags` key), 65535 idle ticks; the 254 frame entries and 65535 buffer bytes cannot be reached (at most 122 and 960) and are assertions of the generator, not validators | E |
| V-16, V-23 | responder with / without `response_error`: not wired on track A (accepted deviation G-1); V-23 is informational (LIN 9.2.2.2 makes the attribute mandatory, a core that wires it natively would raise it to a warning) | I |
| V-17 | J3068 LDFs (a schedule named `Ver`, `Init` or `Op`): no schedule's period is a multiple of 20 ms or 1/60 s (formal, exact); **a period within one `T_act` of such a multiple is a warning** whatever `profile_checks` says | E (`profile_checks = "warn"`: W); near miss: W |
| V-18 | schedule `Op`: `SeStatus` and `EvStatus` at least nine times per second: longest gap, wrap-around included, at most 1000/9 ms | E (`warn`: W) |
| V-19 | responder idle 4000..10000 ms **and its realised interval inside the window** (RV-B-09): n = ceil(T_cfg / U) ticks of `timeout_unit_us` U, the core sleeps the node in (n·U, (n+1)·U], and the generator refuses unless **n·U ≥ 4 s (closed) and (n+1)·U < 10 s (open)**, exact arithmetic (after the range 4000..10000 ms and V-15): for an ideal port that is 4 s < t < 10 s, the standard's own test, and a late event report only adds to the upper end, so no port can sit on it; 10000 ms is never accepted. The largest whole-millisecond values accepted are 9999, 9998, 9996 and 9996 ms at 500, 1000, 2000 and 3000 µs; 9999 ms at 1000 µs and 9997 and 9998 ms at 2000 µs end at exactly 10 s and are refused. The error names the interval and the end that failed. **Margin warning:** an accepted configuration with **less than 1 ms** to either end (n·U − 4 s or 10 s − (n+1)·U) draws one warning per interface naming both margins (4000 ms at 500, 1000 and 2000 µs, 9999 ms at 500 µs); it never changes the exit status, and the default 5000 ms at 500 µs draws nothing. The port's own event latency and its tick accuracy are not known here: the port states them and its test shows 4 s < t < 10 s from the last bus transition (LP-8.3, LP-11.9). Commander 0; on a stock core a commander gets the maximum counter and one warning per build (none with `core.patches` naming `commander-no-idle-sleep`) | E / W |
| V-20, V-21 | `LI0` and `LI1` use different hardware instances; an inert interface takes no role-specific option, at most one is inert, at least one is real | E |
| V-22 | a signal mapped to no frame: no accessors | W |

## Core constraints the generator works around (spec `lincp-profile.md` section 13)

* **G-1 `response_error` is not wired** (`num_frame_have_esignal` is 0). Accepted deviation; the xfail bench test `response_error_set_clear` records it.
* **G-2 shared arrays**: one array per kind of state, indexed by global frame handle; both interfaces' arrays live in the same section, so placement keys must be equal (V-14). Not a gap for the S12X.
* **G-3, G-4** one baud rate; one `g_buffer_backup_data[8]`: signal writes must come from one context (`T:single_writer_context`, a lint over application code, not in this repository).
* **G-5** state arrays are defined by `lowlevel/lin.c`: `state_in_cfg` defaults to false.
* **G-10** a commander's frame flag appeared before its data: **closed by patch 0002** (`commander-flag-after-data`): data first, flag second, in the same `l_sch_tick` (`T:flag_implies_data`).
* **G-11** a schedule selected after a long park started n-1 ticks late: **closed by patch 0005**: a parked commander's countdown keeps running, so a schedule selected after the last slot ran out starts at the next tick (`T:sch_start_latency`).
* **G-12** an event naming an id the node does not own indexed the tables with 0xFF, and a failed `l_ifc_init` left `l_sch_set` storing through NULL: **closed by patch 0004** (`T:foreign_id_event_ignored`, `T:failed_init_safe`).
* **G-13** a node's own wake-up pulse did not restart its idle count: **closed by patch 0005** (`T:own_wake_up_restarts_idle`); every event restarts the count (`T:idle_restart_on_any_event`).
* **G-14** the commander slept after its go-to-sleep frame only if the NULL schedule was active at that moment: **closed by patch 0005** (`T:commander_sleeps_any_schedule`); a failed frame is not a completed command.
* **RV-D1-08** (not a numbered gap; review defect, NIT) a commander's status word showed bus activity at every tick, also in a silent NULL schedule: **closed by patch 0006** (`T:commander_silent_bus_no_activity`, with `T:commander_header_is_activity`, `T:commander_foreign_traffic_is_activity`, `T:commander_wake_pulse_is_activity` and the trace comparison `T:commander_status_trace`). The status word stays optional (LP-7.4); the J2602 branch never set the bit and is unchanged.
* **G-9** idle supervision applies to every node and a counter tops out at 32.8 s: on the *stock* open core a parked commander sleeps after 32.8 s. **Closed by `patches/0001-commander-no-idle-sleep.patch`**: supervision only for slaves; the bench scenario `commander_no_idle_sleep` passes with it and fails without it (`tests/test_patches.py`, `BenchStockCoreControl`).

## Tests

`python3 -I -m unittest discover -s tests` (from the repository root); `sh tools/ci/run_all.sh` runs the same suite as CI. Parser and every
profile reject; PID table against the standard; validators and configuration errors (file, line); `frames.json` against hand-checked values; the strict slot boundary, go-to-sleep slot, J3068
schedule checks, defaults per role, limits, inert interfaces; the later validator rules and the defects found by the independent review (`tests/test_generator_rules.py`: LDF syntax rules, V-12a/c on every role, V-15, V-17 near misses, the V-19 window, exit status 70, staged output, line numbers of every key form, -Wconversion and `-Warray-bounds` clean output, unused bits recessive); the two time bases (`tests/test_time_bases.py`: the legacy 1.0833 ms tick, exact reading and rounding of `time_base_ms`, V-13 around 1 %, the 255-slot limit); the port contract (`tests/test_port_contract.py`); a bit-level reference model of signal packing against the emitted C accessors on 12 random clusters; byte-identical output
across runs, directories, input names and non-semantic input order; seeded fuzzing of the parsers; the CLI; `tests/test_app_names_header.py` (`T:app_names_declares_the_api` and `T:responder_only_has_no_schedule_api`: a unit that includes only `lin_app_names.h` calls the API in every build kind, and a responder-only build has no schedule API); `tests/test_compile.py` (unmodified `coreapi/`, `transport/`, `diagnostic/` of the open
core with the stubs of `tests/stubs/`, gcc and clang `-std=c99 -Wall -Wextra`, also under sanitizers); and the host bench (`docs/BENCH.md`). The fixtures in `tests/fixtures/` were written for this repository.
