<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# Interface names carried over for source compatibility

**Status:** revision 5, 2026-10-21. The names were collected from the sources of an example application (found by grep and
cross-checked against the J3068/2 LDF). This is **the single list** of identifiers carried over from the legacy flow: the
generator's application-names header and every core must provide exactly these so existing application code builds unchanged; names the example application does not use are not
carried over. Behaviour of these names is in `lincp-profile.md`.

The function names `l_sys_init`, `l_ifc_init`, `l_sch_set`, `l_sch_tick`, `l_ifc_wake_up` and the family `l_<type>_rd/wr` are the LIN API names (LIN 2.2A §7.2;
ISO/TR 17987-5). The per-signal macro *spelling* (`<type>_<rd|wr>_<ifc>_<signal>`) is the convention of the legacy flow, which applications paste together in wrapper macros; it is carried over as an
interface.

## 1. Functions called directly by application code

| Name | Used for | Notes |
|---|---|---|
| `l_sys_init()` | one-time stack initialisation | |
| `l_ifc_init(ifc)` | bring up an interface | `ifc` is `LI0` or `LI1` (§3); never an inert handle |
| `l_sch_set(ifc, schedule, entry)` | select the schedule that runs next | commander only (**declared only in a build that has a commander interface**, LIN 7.2.4.2: master node only; section 1a); semantics: `lincp-profile.md` LP-3.3, atomicity LP-10.3 |
| `l_sch_tick(ifc)` | advance the commander's schedule one time base | called from the periodic timer (LP-3.1); declared only in a build that has a commander interface (LIN 7.2.4.1, section 1a) |
| `l_ifc_wake_up(ifc)` | send the wake-up signal | LP-8.5 |
| node-state query | `lin_lld_get_state(ifc)`, compared with the constant **`LIN_NODE_SLEEP_MODE`** | **Ownership:** the constant belongs to the core or port header that defines the node states, never to the generator and never hard-coded in an application. An application that copies the value into its own `#define LIN_NODE_SLEEP_MODE` **must remove it** when the core changes (the open core's value is `LIN_NODE_STATE_SLEEP_MODE` = 0x01); a hand-written compatibility header may alias `LIN_NODE_SLEEP_MODE` to the core's value. Track B exposes the same query under its own name with the same meaning ("this interface is in bus sleep"). **Only the sleep value is part of the interface:** every other node-state value and its numbering belong to the core and the port; an application, a console or a script compares against the core's names, never against a number it copied from another stack |
| enter-low-power | `lin_lld_set_low_power_mode(ifc)` | used by the commander's sleep logic after the go-to-sleep frame has left (LP-8.2); a track B core does this itself, and the call stays as a harmless compatibility function |
| status word | `l_ifc_read_status(ifc)` and the core's mask for **bit 3** (open core: `GO_TO_SLEEP_SET`, 0x0008, LIN 2.2A table 7.1; the name belongs to the core or port header, as the sleep constant above) | **responder application: detect that the go-to-sleep command arrived** (replaces the legacy stack's polled array `lin_goto_sleep_flg[]`, which is **not** carried over and has no equivalent name). Read-reset; the bit is set by the command only, readable while the node is asleep (`lincp-profile.md` LP-7.4, `T:responder_go_to_sleep_bit`). The node-state query above is the other indication and cannot tell the command from sleep after bus inactivity. Every other bit of the word is not part of the interface (a commander's bit 4 is fixed by LP-7.4 but no application reads it) |

### 1a. Which header declares what

The application includes **one generated header for the API and the names, `lin_app_names.h`**. After including it alone, every function of the table above that the build's roles provide has its **prototype in scope**: `l_sys_init`, `l_ifc_init`, `l_ifc_wake_up` and `l_ifc_read_status` in every build, `l_sch_set` and `l_sch_tick` in a build that has a
commander interface. No other LIN include is needed for them, and **a call through an implicit declaration is an error, not a warning**: on the S12(X) compiler an undeclared function is called with its 8-bit arguments widened to 16-bit words, and `l_sch_set` then silently never starts a schedule (message C1801). In the open core the generated header gets
the prototypes by including the core's `lin_common_api.h` after the generated configuration header; that is how this core does it, and any other core must give the same result by its own means. **An application that includes the core's `lin.h` alone gets no API declarations** (the open core's `lin.h` declares the driver-level calls, not the API): an application's `#include "lin.h"` of the legacy stack
becomes `#include "lin_app_names.h"` at migration.
Not declared by the application-names header, as the core or port defines them: the **node-state query** (`lin_lld_get_state`) and the **enter-low-power call** (`lin_lld_set_low_power_mode`) (open core: `lin.h`), the **node-state constants** with the sleep value (open core: `lin_driver.h`); the application includes the core's or port's own header for them.
The status-word mask `GO_TO_SLEEP_SET` is declared with the API (open core: `lin_common_api.h`) and so comes with `lin_app_names.h`.
**`l_sch_set` and `l_sch_tick` in a build with no commander interface:** not declared at all (LIN 7.2.4.1 and 7.2.4.2 give both "master node only" availability, and a responder has no schedule, LP-4.3). An application that calls them there **does not compile**, which is the right outcome; in a build that has a commander
interface they exist and ignore a responder interface (LP-4.3). Test: `T:app_names_declares_the_api`, `T:responder_only_has_no_schedule_api`.

Not used in the example application and therefore **not provided**: any `ld_*` function, `l_bytes_*`, `l_ifc_goto_sleep`, `l_ifc_rx`/`l_ifc_tx`, `l_ifc_aux`,
event-triggered or sporadic helpers, `l_sys_irq_*` (see `lincp-profile.md` LP-10.3 for who supplies them).

## 2. Signal, frame-flag and multi-frame access

For every signal `S` published or subscribed by the interface's node on interface `LIx` (x = 0 or 1), as declared in the LDF, and every frame `F` the node publishes or subscribes to:

| Pattern | Meaning |
|---|---|
| `l_u8_rd_LIx_S()` / `l_u8_wr_LIx_S(v)` | read / write a signal of 8 bits or fewer (1-bit signals use `l_bool_*`) |
| `l_u16_rd_LIx_S()` / `l_u16_wr_LIx_S(v)` | signal of 9..16 bits |
| `l_bool_rd_LIx_S()` / `l_bool_wr_LIx_S(v)` | single-bit signal |
| `l_flg_tst_LIx_F_flag()` | **frame flag**: frame `F` has been received (subscriber) or transmitted (publisher) without error since the flag was cleared |
| `l_flg_clr_LIx_F_flag()` | clear it |
| `l_flg_take_LIx_F_flag()` | **not a LIN API name (added for the lite core):** returns the frame flag and clears it in one critical section, so that no completion between "found set" and "clear" is lost (LP-6.2); the open core does not provide it |
| `l_<type>_rd_LIx_S_F()`, `l_<type>_wr_LIx_S_F(v)` | **per-frame access** to the instance of a signal `S` that the LDF packs into several frames: read, write |

**Rules:**

* **Flags are frame flags.** The names the application passes to the flag macros are frames of the J3068/2 LDF; none is a signal. Signal flags
  (`l_flg_tst/clr_LIx_<signal>_flag`) are **not in the carried-over set**. A generator may offer
  them as an opt-in extension (`config.md`, `signal_flags`, default `"none"`); their names are then not part of this interface and no application may depend on them.
* **Multi-frame signals.** The J3068/2 LDF has 10 signals in more than one frame (`EvAwake`, `EvResponseError`, `EvStatusVer`/`Init`/`Op` and `SeStatusVer`/`Init`/`Op` in two frames each,
  `EvSelectedVersion` in eight, `SeSelectedVersion` in six). Naming rule: the per-frame form appends `_<frame>` to the signal name (`EvAwake_EvStatus`). Plain `S`
  **write** writes every instance the node can reach (also as a start value on the subscribing role); plain `S` **read** exists only for a signal
  the node publishes; a plain read of a received multi-frame signal does not compile (`lincp-profile.md` LP-5.5).
  Per-frame read/write/flag names exist for every instance the node publishes or subscribes to. If `S_F` equals another identifier the generator stops (`model.md` V-09).
* Read macros are expressions; write macros are statements. The interface is part of the name (`LIx`), not an argument. Signal types follow the declared width.
  Byte-array signals have no accessors (not used by the example application).

Applications typically reach these names through wrapper macros that paste the interface handle (`ch` = 0 or 1) into the name.

## 3. Interface and schedule identifiers

*(`LIN_LIx_TIME_BASE_US` and the other `LIN_LIx_*` constants of the generator are read by tests and ports, not called by the application: they are the generator's, `model.md` section 2, and not part of this interface; RV-L-20.)*

* Interface handles: `LI0` and, in dual builds, `LI1`. Every per-interface generated name is prefixed with its handle. An **inert** interface (`config.md` §4) keeps all its names and has the handle value 255.
* Schedule identifiers `LIx_<schedule-name>` are passed to `l_sch_set`. The J3068/2 LDF's: `Ver`, `Init`, `Op`, `Op252`, `Op252Req`, `Op252Resp`, `Op3`.
* Two schedule identifiers are supplied by the generator for every commander interface, not by the LDF: `LIx_GOTO_SLEEP_SCHEDULE` (started at entry 0 by the sleep logic; sends the go-to-sleep command,
  `lincp-profile.md` LP-8.2) and `LIx_LIN_NULL_SCHEDULE` (no headers; the standard's own name is `L_NULL_SCHEDULE`; the carried-over name is the legacy `LIN_NULL_SCHEDULE`). On a responder interface the identifiers exist
  (value 0) so shared application code that names them compiles. In a build that has a commander interface `l_sch_set` ignores a responder interface (LP-4.3); in a build with **no** commander interface `l_sch_set` and `l_sch_tick` are not declared at all (section 1a), so a call does not compile (a responder has no schedule).
* Reserved prefixes the LDF author must not use for object names: `LI0_`, `LI1_`, `l_`, `lin_`, `LIN_`.

## 4. What is *not* an interface

How the generated tables are laid out, the names of internal arrays and macros (the open core's `g_lin_*` objects and the vendor's generated table and offset-macro names), enum ordering, buffer and flag offsets: not used by application code, therefore
**not carried over**. Each core defines its own. The generator's internal helper functions (`lin_cfg_*`, e.g. the plain write of a multi-frame signal) are likewise internal: the prefix `lin_` is reserved (`model.md` V-09) and they are not an interface.

## 5. Open points

1. The list was collected from the sources of one example application. Applications of other families may use further names; collect them from those sources before relying on the list.
2. Whether `l_ifc_goto_sleep`-style entry points should exist for other applications (the example application does not use them).
