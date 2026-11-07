<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# The open core: where it falls short of the LIN-CP profile, and the patches that close it

The core in `upstream/mcux-lin_stack` is NXP's BSD-3-Clause LIN stack, vendored unchanged. It was written for one UART family and for the whole LIN 2.1 / J2602
feature set, and checking it against the LIN-CP profile (`spec/lincp-profile.md`) and against ISO 17987 found places where it does not do what a LIN-CP node
needs. This page lists them as **gaps** (`G-n`), says what happens, and says whether a patch in `patches/` closes it, the lite core handles it, or the gap is
accepted. If you port or use the open core, you need to know them; if you write a port, section 3 says what the patches ask of it.

Defects found by review carry an `RV-` id; each has a host reproducer under `tests/review/` and a row in `docs/reviews/DEFECTS.md`.

## 1. The patches

Apply `patches/*.patch` in name order with `patch -p1` to a copy of the snapshot (`patches/README.md`). Each is one concern, ties to a profile requirement and has a bench
test that fails on the stock core. The generator is told which patches the core carries (`core.patches` in `spec/config.md`) so its warnings match.

| Patch | Closes | What it does |
|---|---|---|
| 0001 `commander-no-idle-sleep` | G-9 (LP-8.4) | idle supervision only for responders: a commander parked in the NULL schedule never sleeps by itself |
| 0002 `commander-flag-after-data` | G-10 (RV-D1-01) | a commander sets a frame's flag in the same tick that makes the frame's data visible, after it (before: at receive completion, up to a tick earlier, so an application that reads data on seeing the flag read the previous frame) |
| 0003 `s12-build-adaptations` | G-7 item 3 (RV-A-04) | the `DEV_ASSERT` statements of 17 functions move below the declarations so a C90 compiler builds the core; nothing is removed |
| 0004 `driver-event-guards` | G-12 (RV-D1-03, RV-D1-04) | an event naming an id the node does not own touches no table; `l_sch_set`, `l_sch_tick` and `l_ifc_goto_sleep` do nothing before a successful `l_ifc_init` |
| 0005 `sleep-and-idle` | G-11, G-13, G-14 (RV-D1-02, RV-D1-05, RV-D2-12, RV-D2-14) | a commander sleeps after its own go-to-sleep frame whatever schedule is active; a node's own wake-up pulse restarts its idle count; a parked commander's slot countdown keeps running |
| 0006 `commander-bus-activity` | G-15 (RV-D1-08) | a commander's status bit 4 (bus activity) is set only if the tick sent a header or a driver event or the node's own wake-up pulse arrived since the last tick, not at every tick of a silent NULL schedule |
| 0007 `no-tl-descriptor` | G-5 RAM note | the transport-layer descriptor array (61 bytes per interface) and its two uses in `l_sch_tick` exist only when the transport layer is on; with it off nothing changes but the RAM |
| 0008 `idle-through-timeouts` | G-20 (RV-B-14) | a responder's idle count runs in every awake state and a response-timeout report no longer restarts it: after a header or a response cut off, the node sleeps within the window of ISO 17987-6 PT-CT 64.4 to 64.7 instead of up to 10 ms late |

## 2. The gaps

| Gap | What happens on the stock core | Status |
|---|---|---|
| G-1 | `response_error`: the core uses one offset table both as an absolute index into the shared frame buffer and as a frame-relative index into an 8-byte response buffer; with an interface at buffer offset above 0 the second use writes out of bounds | **Accepted deviation**: the generator leaves the signal off (an xfail test records it). The lite core implements it. A core patch (frame-relative offsets) is the route if conformance needs it |
| G-2 | One array for each kind of state, indexed by a global frame handle, no per-interface placement | No gap when every shared array is in coprocessor-visible RAM (`data_section`); the cost is footprint only |
| G-3 | The timeout service reads interface 0's bit rate | Acceptable: one rate |
| G-4, G-4b, G-8 | One backup buffer for all frames with unprotected concurrent writes; no critical sections around `l_sch_set` / `l_sch_tick`; frame flags set in an interrupt and cleared by the application unprotected | Acceptable under the single-writer rule and main-loop-only `l_sch_set` (profile LP-10); the lite core stages writes |
| G-5 | `lowlevel/lin.c` defines the state arrays, and the transport-layer descriptor array whatever the build switch says | The generator does not define them by default; patch 0007 removes the descriptor array when the layer is off |
| G-6 | `number_of_configurable_frames` counts the go-to-sleep entry; id 61 is absent | Kept: the generator reproduces the behaviour |
| G-7 | The core is C99 (declarations after statements, `static inline`, `<stdbool.h>`) | Builds with a C90 HC12 compiler with three mechanical adaptations: shims for `stdint.h` and `stdbool.h` (`ports/shims/hc12/`), `-Dinline=`, and patch 0003 ([`compilers.md`](compilers.md)) |
| G-9 to G-15, G-20 | see section 1 | Closed by patches 0001 to 0008 |
| G-16 | A commander shows bus activity for the timeout of a partial response (a few bytes arrived, then silence), although a response timeout is not activity (LP-7.4 e) | **Not met, no patch**; the lite core meets it |
| G-17 | `l_sch_set(LIN_NULL_SCHEDULE, entry >= 1)` and the go-to-sleep schedule with an entry are ignored, so a request to park can be lost | **Not met, no patch**; the lite core takes any entry |
| G-18 | A responder that loses a byte or has a response cut short does not always report an error in its status word | **Not met, no patch**; the lite core always reports it |
| G-19 | A commander sets the error bit (bit 0, "error in response") for a mismatch in the echo of its own header, which carries no response | **Not met, no patch**; the lite core sets no bit |

## 3. What the patches ask of a port

* **Report an event for every byte received or transmitted and every edge recognised while idle** (profile LP-11.9). Patch 0005 restarts a node's own idle count when it sends a wake-up
  pulse; for everything else the core restarts the count on each event it is *given*, so an event the port does not report keeps the node awake or lets it sleep early.
* **Event timing and the idle window.** The time from the last bus transition to sleep is the core's interval shifted by the port's event lateness (`L`, an event reported late) and earliness
  (`E`, a dominant stretch reported before it ends, as a UART break at its threshold or a wake-up pulse at its start does). A configuration whose margins are smaller than the port's
  `L`, or than `E` plus the tick error, fails the idle-window test; that is the port's result to report, not the generator's (`T:idle_window_from_transition`, ISO 17987-6 PT-CT 64 and 65).
  Patch 0008 removes the core's own contribution (the frame timeout) from that interval after a cut header or response.
* **A failed `LIN_DRV_Init` must be safe** (LP-11.10): patch 0004 guards the core, and `l_ifc_wake_up` is passed straight to the driver, so the port must refuse it on an instance that is not initialised.
* **Link `lin_j2602_proto.c` always, and define `LIN_ProcessParity`, `LIN_MakeChecksumByte` and `LIN_AutoBaudCapture`** (profile LP-11.11, [`PORTING.md`](PORTING.md) rule 12).

## 4. Rules for patches

One concern per patch; a patch that no requirement needs does not belong; when NXP's repository takes a fix, drop ours and update `upstream/UPSTREAM.md`; every patch has a bench test that
fails on the stock core (the stock-core controls in `tests/test_bench.py`; for 0003, `tests/test_patches.py`). `tools/patches/build_patches.py` regenerates the patch files from their edits
(`--check` compares the committed files with its output); `patches/SHA256SUMS` holds their digests.
